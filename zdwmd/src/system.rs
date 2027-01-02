use std::{ffi::CString, fs, path::Path};

pub fn read(path: impl AsRef<Path>) -> String {
    fs::read_to_string(path)
        .unwrap_or_default()
        .trim()
        .to_owned()
}

pub fn number(path: impl AsRef<Path>) -> Option<i64> {
    read(path).parse().ok()
}

pub fn entries(path: impl AsRef<Path>) -> impl Iterator<Item = std::path::PathBuf> {
    fs::read_dir(path)
        .into_iter()
        .flatten()
        .flatten()
        .map(|entry| entry.path())
}

#[derive(Default)]
pub struct Cpu(Option<(u64, u64)>);

impl Cpu {
    pub fn sample(&mut self) -> u64 {
        let stat = read("/proc/stat");
        let Some(line) = stat.lines().next() else {
            return 0;
        };
        let values: Vec<u64> = line
            .split_whitespace()
            .skip(1)
            .take(8)
            .filter_map(|field| field.parse().ok())
            .collect();
        if values.len() != 8 {
            return 0;
        }
        let current = (values.iter().sum::<u64>(), values[3] + values[4]);
        let Some(previous) = self.0.replace(current) else {
            return 0;
        };
        let total = current.0.saturating_sub(previous.0);
        let idle = current.1.saturating_sub(previous.1);
        if total == 0 {
            return 0;
        }
        (100.0 * (1.0 - idle as f64 / total as f64))
            .round_ties_even()
            .clamp(0.0, 100.0) as u64
    }
}

pub fn memory() -> f64 {
    let info = read("/proc/meminfo");
    let value = |key: &str| {
        info.lines()
            .find_map(|line| {
                line.strip_prefix(key)?
                    .split_whitespace()
                    .next()?
                    .parse::<u64>()
                    .ok()
            })
            .unwrap_or_default()
    };
    value("MemTotal:").saturating_sub(value("MemAvailable:")) as f64 / 1048576.0
}

pub fn temperature() -> Option<i64> {
    entries("/sys/class/hwmon").find_map(|dir| {
        if read(dir.join("name")) == "coretemp" {
            number(dir.join("temp1_input"))
                .filter(|n| *n > 0)
                .map(|n| n / 1000)
        } else {
            None
        }
    })
}

pub fn brightness() -> Option<i64> {
    let dir = entries("/sys/class/backlight").next()?;
    let max = number(dir.join("max_brightness")).filter(|max| *max > 0)?;
    let current = number(dir.join("brightness")).filter(|n| *n >= 0)?;
    Some((100.0 * current as f64 / max as f64).round_ties_even() as i64)
}

pub fn clock(format: &str) -> String {
    let Ok(format) = CString::new(format) else {
        return String::new();
    };
    let mut buffer = [0u8; 4096];
    // The Python bar starts with the C time locale and uses local time.
    unsafe {
        let mut tm = std::mem::zeroed();
        let now = libc::time(std::ptr::null_mut());
        if libc::localtime_r(&now, &mut tm).is_null() {
            return String::new();
        }
        let len = libc::strftime(
            buffer.as_mut_ptr().cast(),
            buffer.len(),
            format.as_ptr(),
            &tm,
        );
        String::from_utf8_lossy(&buffer[..len]).into_owned()
    }
}

// A relative step is rounded at the new hardware level. Even a coarse
// backlight must move at least one unit, and down stops at raw level 1.
fn next_level(raw: i64, max: i64, up: bool) -> i64 {
    let delta = if up { 5.0 } else { -5.0 };
    let percent = raw as f32 / max as f32 * 100.0 + delta;
    let next = (percent / 100.0 * max as f32).round() as i64;
    if up {
        next.max(raw + 1).min(max)
    } else {
        next.min(raw - 1).max(1)
    }
}

pub fn adjust_light(root: &Path, up: bool) -> std::io::Result<u32> {
    use std::io::{ErrorKind, Write};
    let dir = entries(root).next().ok_or(ErrorKind::NotFound)?;
    let file = dir.join("brightness");
    let max = number(dir.join("max_brightness"))
        .filter(|v| *v > 0)
        .ok_or(ErrorKind::InvalidData)?;
    let raw = number(&file)
        .filter(|v| (0..=max).contains(v))
        .ok_or(ErrorKind::InvalidData)?;
    let next = next_level(raw, max, up);
    if next != raw {
        let mut output = fs::OpenOptions::new()
            .write(true)
            .truncate(true)
            .open(&file)?;
        output.write_all(format!("{next}\n").as_bytes())?;
    }
    let actual = number(file).unwrap_or(next);
    Ok((100. * actual as f64 / max as f64).round_ties_even() as u32)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn backlight_burst_uses_raw_limits() {
        let root = std::env::temp_dir().join(format!("zdwmd-light-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let device = root.join("test");
        fs::create_dir(&device).unwrap();
        fs::write(device.join("max_brightness"), "1000").unwrap();
        fs::write(device.join("brightness"), "500").unwrap();
        for expected in (55..=100).step_by(5) {
            assert_eq!(adjust_light(&root, true).unwrap(), expected);
        }
        assert_eq!(adjust_light(&root, true).unwrap(), 100);
        for _ in 0..22 {
            adjust_light(&root, false).unwrap();
        }
        assert_eq!(number(device.join("brightness")), Some(1));
        assert_eq!(next_level(3, 6, true), 4);
        assert_eq!(next_level(3, 6, false), 2);
        fs::remove_dir_all(root).unwrap();
    }
}
