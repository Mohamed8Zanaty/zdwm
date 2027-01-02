use crate::{
    bus,
    system::{entries, number, read},
};
use gio::DBusConnection;
use std::{
    path::{Path, PathBuf},
    time::{Duration, Instant},
};

pub const SUPPLIES: &str = "/sys/class/power_supply";

struct Battery {
    path: PathBuf,
    capacity: i64,
    status: String,
}

fn battery(root: &Path, detailed: bool) -> Option<Battery> {
    let paths = entries(root).filter(|path| {
        path.file_name()
            .is_some_and(|name| name.as_encoded_bytes().starts_with(b"BAT"))
    });
    let path = if detailed {
        let mut paths: Vec<_> = paths.collect();
        paths.sort_unstable();
        paths.into_iter().find(|path| {
            number(path.join("present")) != Some(0)
                && number(path.join("capacity")).is_some_and(|n| (0..=100).contains(&n))
        })?
    } else {
        paths.into_iter().next()?
    };
    let capacity = number(path.join("capacity")).filter(|n| *n >= 0)?;
    let status = read(path.join("status"));
    Some(Battery {
        path,
        capacity,
        status,
    })
}

fn label(sample: &Battery, detailed: bool) -> String {
    let n = sample.capacity;
    let charging = sample.status == "Charging";
    let (low, critical) = if detailed { (20, 10) } else { (30, 15) };
    let color = if charging || n > low {
        0
    } else if n <= critical {
        7
    } else {
        5
    };
    let icon = if charging {
        ""
    } else if n >= 80 {
        ""
    } else if n >= 55 {
        ""
    } else if n >= 30 {
        ""
    } else if n > 10 {
        ""
    } else {
        ""
    };
    format!("{color}{icon} {n}%")
}

pub fn basic(root: &Path) -> String {
    battery(root, false).map_or_else(|| "8 AC".into(), |b| label(&b, false))
}

fn eta(b: &Battery) -> Option<String> {
    let draining = match b.status.as_str() {
        "Discharging" => true,
        "Charging" => false,
        _ => return None,
    };
    let get = |key: &str| number(b.path.join(key)).unwrap_or(-1) as f64;
    let direct = get(if draining {
        "time_to_empty_now"
    } else {
        "time_to_full_now"
    });
    let current = get("current_now");
    let mut watts = get("power_now");
    if watts <= 0.0 && current > 0.0 {
        watts = get("voltage_now") * current / 1e6;
    }
    for (unit, rate) in [("energy", watts), ("charge", current)] {
        let now = get(&format!("{unit}_now"));
        let full = get(&format!("{unit}_full"));
        let seconds = if direct > 0.0 {
            direct
        } else if rate > 0.0 && now >= 0.0 && (draining || full > 0.0) {
            3600.0 * (if draining { now } else { full - now }) / rate
        } else {
            -1.0
        };
        if seconds > 0.0 && seconds < 360000.0 {
            let minutes = (seconds / 60.0).round_ties_even().max(1.0) as u64;
            return Some(format!("{}h {:02}m", minutes / 60, minutes % 60));
        }
    }
    None
}

#[derive(Default)]
pub struct Monitor {
    sent: u8,
}

pub struct Warning {
    bit: u8,
    pub title: String,
    pub message: String,
    pub critical: bool,
}

impl Monitor {
    pub fn sample(&mut self, root: &Path) -> (String, Option<Warning>) {
        let Some(b) = battery(root, true) else {
            return ("8 AC".into(), None);
        };
        let n = b.capacity;
        let eta = eta(&b);
        if matches!(b.status.as_str(), "Charging" | "Full") {
            if n >= 13 {
                self.sent &= !1;
            }
            if n >= 23 {
                self.sent &= !2;
            }
        }
        let critical = n <= 10;
        let bit = if critical { 1 } else { 2 };
        let warning = (b.status == "Discharging" && n <= 20 && self.sent & bit == 0).then(|| {
            let mut message = String::from(if critical {
                "Plug in now"
            } else {
                "Battery running low"
            });
            if let Some(eta) = &eta {
                message.push_str(&format!("  ·  ~{eta} left"));
            }
            Warning {
                bit,
                title: format!("Battery  ·  {n}%"),
                message,
                critical,
            }
        });
        let mut block = label(&b, true);
        if let Some(eta) = eta {
            block.push_str(&format!(" ~{eta}"));
        }
        (block, warning)
    }

    pub fn delivered(&mut self, warning: Warning) {
        self.sent |= warning.bit | 2;
    }
}

fn source_ac(root: &Path) -> Option<bool> {
    let mut offline = false;
    let mut unknown = false;
    for p in entries(root).filter(|p| read(p.join("type")) == "Mains") {
        match read(p.join("online")).as_str() {
            "1" => return Some(true),
            "0" => offline = true,
            _ => unknown = true,
        }
    }
    if offline && !unknown {
        return Some(false);
    }
    match battery(root, true)?.status.as_str() {
        "Charging" => Some(true),
        "Discharging" => Some(false),
        _ => None,
    }
}

#[derive(Default)]
pub struct AutoPower {
    last: Option<bool>,
    candidate: Option<bool>,
    retries: u8,
    retry_at: Option<Instant>,
}

impl AutoPower {
    fn target(&mut self, ac: Option<bool>, disabled: bool, now: Instant) -> Option<bool> {
        if disabled {
            *self = Self::default();
            return None;
        }
        if ac != self.candidate {
            self.candidate = ac;
            self.retries = 0;
            self.retry_at = None;
            return None;
        }
        ac.filter(|_| ac != self.last && self.retry_at.is_none_or(|when| now >= when))
    }

    fn complete(&mut self, ac: bool, success: bool, now: Instant) -> bool {
        if success {
            self.last = Some(ac);
            return false;
        }
        self.retries += 1;
        self.retry_at = Some(now + Duration::from_secs(5));
        if self.retries < 3 {
            return false;
        }
        self.last = Some(ac);
        true
    }

    pub async fn step(
        &mut self,
        root: &Path,
        off: &Path,
        system: Option<&DBusConnection>,
        session: Option<&DBusConnection>,
    ) {
        let disabled = off.exists();
        let ac = if disabled { None } else { source_ac(root) };
        let Some(ac) = self.target(ac, disabled, Instant::now()) else {
            return;
        };
        let target = if ac { "balanced" } else { "power-saver" };
        let result = async {
            let (name, path, active) = bus::power_profile(system).await?;
            if active == target {
                return Ok(false);
            }
            if off.exists() || source_ac(root) != Some(ac) {
                return Ok(false);
            }
            bus::set_profile(system, name, path, target).await?;
            if bus::active_profile(system, name, path).await? != target {
                return Err("Profile held by another application".into());
            }
            Ok::<_, String>(true)
        }
        .await;
        if off.exists() || source_ac(root) != Some(ac) {
            return;
        }
        let report_failure = self.complete(ac, result.is_ok(), Instant::now());
        match result {
            Ok(true) => {
                bus::notify(
                    session,
                    if ac {
                        "Charger connected"
                    } else {
                        "On battery"
                    },
                    if ac { "Balanced" } else { "Power Saver" },
                    false,
                )
                .await;
            }
            Err(err) if report_failure => {
                bus::notify(
                    session,
                    "Automatic profile failed",
                    &err.chars().take(160).collect::<String>(),
                    false,
                )
                .await;
            }
            _ => (),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn power_debounces_retries_and_reenables() {
        let now = Instant::now();
        let mut power = AutoPower::default();
        assert_eq!(power.target(Some(false), false, now), None);
        assert_eq!(power.target(Some(true), false, now), None);
        assert_eq!(power.target(Some(true), false, now), Some(true));
        for attempt in 0..3 {
            let time = now + Duration::from_secs(5 * attempt);
            assert_eq!(power.target(Some(true), false, time), Some(true));
            assert_eq!(power.complete(true, false, time), attempt == 2);
            assert_eq!(power.target(Some(true), false, time), None);
        }
        assert_eq!(
            power.target(Some(true), false, now + Duration::from_secs(60)),
            None
        );
        assert_eq!(power.target(Some(true), true, now), None);
        assert_eq!(power.target(Some(true), false, now), None);
        assert_eq!(power.target(Some(true), false, now), Some(true));
        power.complete(true, true, now);
        assert_eq!(power.target(Some(true), false, now), None);
    }

    #[test]
    fn battery_thresholds_match_both_labels() {
        let mut b = Battery {
            path: PathBuf::new(),
            capacity: 15,
            status: "Discharging".into(),
        };
        assert_eq!(label(&b, false), "7 15%");
        assert_eq!(label(&b, true), "5 15%");
        b.status = "Charging".into();
        assert_eq!(label(&b, true), "0 15%");
    }
}
