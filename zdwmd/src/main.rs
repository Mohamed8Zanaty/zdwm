mod audio;
mod battery;
mod bus;
mod controls;
mod ipc;
mod osd;
mod system;
mod x11;

use bus::Indicator;
use gio::{BusType, DBusConnection};
use glib::{ControlFlow, IOCondition, MainContext, MainLoop, SourceId};
use serde::Deserialize;
use std::{
    cell::{Cell, RefCell},
    env, fs,
    path::{Path, PathBuf},
    rc::{Rc, Weak},
    time::Duration,
};

const MODULES: [&str; 13] = [
    "cpu", "ram", "temp", "wifi", "bt", "volume", "light", "battery", "keys", "music", "bell",
    "clock", "power",
];
const FALLBACKS: [&str; 13] = [
    "CPU", "RAM", "Temp", "Wi-Fi", "BT", "Vol", "Light", "Bat", "", "Music", "DND", "", "Power",
];
const INDICATORS: [(usize, Indicator, u64, bool); 4] = [
    (3, Indicator::Wifi, 3, true),
    (4, Indicator::Bluetooth, 3, true),
    (9, Indicator::Music, 2, false),
    (10, Indicator::Bell, 2, false),
];

#[derive(Deserialize, PartialEq)]
#[serde(default)]
struct Settings {
    clock: String,
    interval: u64,
    modules: Option<Vec<String>>,
    battery_alerts: bool,
    keyboard: String,
    reduced_motion: bool,
    palette: serde_json::Value,
    typography: serde_json::Value,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            clock: "%a %d %b  %H:%M".into(),
            interval: 3,
            modules: None,
            battery_alerts: true,
            keyboard: "us,eg".into(),
            reduced_motion: false,
            palette: Default::default(),
            typography: Default::default(),
        }
    }
}

impl Settings {
    fn enabled(&self, index: usize) -> bool {
        self.modules
            .as_ref()
            .is_none_or(|modules| modules.iter().any(|m| m == MODULES[index]))
    }
}

struct BusSlot {
    kind: BusType,
    bus: RefCell<Option<bus::Bus>>,
    connecting: Cell<bool>,
}

impl BusSlot {
    fn new(kind: BusType) -> Self {
        Self {
            kind,
            bus: RefCell::new(None),
            connecting: Cell::new(false),
        }
    }

    fn connection(&self) -> Option<DBusConnection> {
        self.bus
            .borrow()
            .as_ref()
            .filter(|b| !b.connection.is_closed())
            .map(|b| b.connection.clone())
    }
}

#[derive(Default)]
struct Job {
    scheduled: Cell<bool>,
    busy: Cell<bool>,
    again: Cell<bool>,
}

struct App {
    display: RefCell<x11::X11>,
    main_loop: MainLoop,
    settings: RefCell<Settings>,
    generated: Option<PathBuf>,
    session_socket: Option<PathBuf>,
    state: PathBuf,
    supplies: PathBuf,
    fields: RefCell<[String; 13]>,
    icons: bool,
    speakers: bool,
    ticker: RefCell<Option<SourceId>>,
    tick: Cell<u64>,
    cpu: RefCell<system::Cpu>,
    battery: RefCell<battery::Monitor>,
    warning_pending: Cell<bool>,
    detailed_label: RefCell<String>,
    auto_power: RefCell<Option<battery::AutoPower>>,
    auto_switch: bool,
    audio: RefCell<audio::Monitor>,
    controls: controls::Controls,
    audio_pending: Cell<bool>,
    jobs: [Job; 4],
    system: BusSlot,
    session: BusSlot,
}

impl App {
    fn new(display: x11::X11) -> Rc<Self> {
        let generated = env::var_os("ZDWM_GEN").map(PathBuf::from);
        let state = env::var_os("XDG_STATE_HOME")
            .filter(|v| !v.is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                PathBuf::from(env::var_os("HOME").unwrap_or_default()).join(".local/state")
            })
            .join(if generated.is_some() {
                "zdwm"
            } else {
                "zanaty-dwm"
            });
        let icons = x11::has_font(c":charset=f2db");
        let speakers = icons && x11::has_font(c":charset=f057f-f0581");
        let mut cpu = system::Cpu::default();
        cpu.sample();
        Rc::new(Self {
            display: RefCell::new(display),
            main_loop: MainLoop::new(None, false),
            settings: RefCell::default(),
            generated,
            session_socket: env::var_os("ZDWM_SOCKET")
                .filter(|v| !v.is_empty())
                .map(PathBuf::from),
            state,
            supplies: PathBuf::from(battery::SUPPLIES),
            fields: RefCell::default(),
            icons,
            speakers,
            ticker: RefCell::default(),
            tick: Cell::new(0),
            cpu: RefCell::new(cpu),
            battery: RefCell::default(),
            detailed_label: RefCell::default(),
            warning_pending: Cell::new(false),
            auto_power: RefCell::new(Some(battery::AutoPower::default())),
            auto_switch: env::var("XDG_CURRENT_DESKTOP")
                .is_ok_and(|value| value.eq_ignore_ascii_case("dwm")),
            audio: RefCell::default(),
            controls: Default::default(),
            audio_pending: Cell::new(false),
            jobs: Default::default(),
            system: BusSlot::new(BusType::System),
            session: BusSlot::new(BusType::Session),
        })
    }

    fn socket_present(&self) -> bool {
        self.session_socket
            .as_ref()
            .is_none_or(|path| path.exists())
    }

    fn run(self: &Rc<Self>) {
        if !self.socket_present() {
            return;
        }
        for signal in [libc::SIGINT, libc::SIGTERM] {
            let loop_ = self.main_loop.clone();
            glib::unix_signal_add_local(signal, move || {
                loop_.quit();
                ControlFlow::Break
            });
        }
        let app = Rc::downgrade(self);
        glib::unix_fd_add_local(
            self.display.borrow().fd(),
            IOCondition::IN | IOCondition::HUP | IOCondition::ERR,
            move |_, condition| {
                let Some(app) = app.upgrade() else {
                    return ControlFlow::Break;
                };
                if condition.intersects(IOCondition::HUP | IOCondition::ERR) {
                    app.main_loop.quit();
                    std::process::exit(0); // Closing a dead Xlib connection triggers its fatal I/O handler.
                }
                app.x_events();
                ControlFlow::Continue
            },
        );
        let app = Rc::downgrade(self);
        glib::timeout_add_seconds_local(1, move || {
            let Some(app) = app.upgrade() else {
                return ControlFlow::Break;
            };
            if !app.socket_present() {
                app.main_loop.quit();
                return ControlFlow::Break;
            }
            app.power_step();
            app.audio_step();
            ControlFlow::Continue
        });
        let _listener = ipc::Listener::start(self)
            .map_err(|err| eprintln!("zdwmd: commands unavailable: {err}"));
        self.refresh();
        self.power_step();
        self.main_loop.run();
    }

    fn x_events(self: &Rc<Self>) {
        let (reload, keyboard, lost) = self.display.borrow().events();
        if lost {
            self.main_loop.quit();
        } else if reload {
            if let Some(timer) = self.ticker.borrow_mut().take() {
                timer.remove();
            }
            self.refresh();
        } else if keyboard {
            let value = self.display.borrow().keyboard();
            self.set(8, format!("5{value}"));
            self.publish();
        }
    }

    fn refresh(self: &Rc<Self>) {
        let tick = self.tick.get();
        let settings_changed = self.reload_settings();
        if settings_changed {
            self.render_frame(None, true);
        }
        let settings = self.settings.borrow();
        let interval = settings.interval.clamp(1, 30);
        let alerts = settings.battery_alerts;
        let audio = settings.enabled(5);
        drop(settings);

        self.connect_bus(true);
        self.connect_bus(false);
        for (job, &(index, indicator, cycle, _)) in INDICATORS.iter().enumerate() {
            if !self.settings.borrow().enabled(index) {
                self.fields.borrow_mut()[index].clear();
            } else if tick % cycle == 0 || settings_changed {
                if self.fields.borrow()[index].is_empty() {
                    self.set(index, indicator.fallback().into());
                }
                self.schedule(job, Duration::ZERO);
            }
        }

        self.set(0, format!("0 {}%", self.cpu.borrow_mut().sample()));
        self.set(1, format!("1 {:.1}G", system::memory()));
        let temp = system::temperature();
        let color = if temp.is_some_and(|n| n >= 85) { 7 } else { 2 };
        self.set(
            2,
            format!(
                "{color} {}",
                temp.map_or_else(|| "?".into(), |n| format!("{n}°"))
            ),
        );
        self.set(
            6,
            format!(
                "5 {}",
                system::brightness().map_or_else(|| "?".into(), |n| format!("{n}%"))
            ),
        );
        if alerts && (tick % 4 == 0 || settings_changed) {
            self.sample_battery();
        } else if !alerts {
            self.detailed_label.borrow_mut().clear();
        }
        let detailed = self.detailed_label.borrow();
        self.set(
            7,
            if detailed.is_empty() {
                battery::basic(&self.supplies)
            } else {
                detailed.clone()
            },
        );
        let keyboard = self.display.borrow().keyboard();
        self.set(8, format!("5{keyboard}"));
        self.set(
            11,
            format!("6 {}", system::clock(&self.settings.borrow().clock)),
        );
        self.set(12, "7".into());
        if audio {
            self.audio_step();
        } else {
            if !self.audio_busy() {
                *self.audio.borrow_mut() = audio::Monitor::default();
            }
            self.fields.borrow_mut()[5].clear();
        }
        self.publish();

        self.tick.set(tick.wrapping_add(1));
        let app = Rc::downgrade(self);
        *self.ticker.borrow_mut() = Some(glib::timeout_add_local_once(
            Duration::from_secs(interval),
            move || {
                if let Some(app) = app.upgrade() {
                    app.ticker.borrow_mut().take();
                    app.refresh();
                }
            },
        ));
    }

    fn reload_settings(&self) -> bool {
        let Some(settings) = self.generated.as_ref().and_then(|dir| {
            serde_json::from_slice::<Settings>(&fs::read(dir.join("status.json")).ok()?).ok()
        }) else {
            return false;
        };
        if settings == *self.settings.borrow() {
            return false;
        }
        self.settings.replace(settings);
        true
    }

    fn set(&self, index: usize, value: String) {
        self.fields.borrow_mut()[index] = field(index, value, self.icons);
    }

    fn publish(&self) {
        self.display.borrow_mut().publish(&*self.fields.borrow());
    }

    fn bus(&self, system: bool) -> &BusSlot {
        if system { &self.system } else { &self.session }
    }

    fn connect_bus(self: &Rc<Self>, system: bool) {
        if !system
            && env::var_os("DBUS_SESSION_BUS_ADDRESS").is_none_or(|address| address.is_empty())
        {
            return;
        }
        let slot = self.bus(system);
        if slot.connection().is_some() || slot.connecting.replace(true) {
            return;
        }
        let kind = slot.kind;
        let app = Rc::downgrade(self);
        MainContext::default().spawn_local(async move {
            let connection = gio::bus_get_future(kind).await.ok();
            let Some(app) = app.upgrade() else { return };
            let slot = app.bus(system);
            slot.connecting.set(false);
            *slot.bus.borrow_mut() = connection.map(|connection| {
                let app = Rc::downgrade(&app);
                bus::Bus::new(connection, system, move |indicator| {
                    if let Some(app) = app.upgrade() {
                        app.schedule(indicator as usize, Duration::from_millis(40));
                    }
                })
            });
            if slot.connection().is_some() {
                for (job, &(_, _, _, on_system)) in INDICATORS.iter().enumerate() {
                    if on_system == system {
                        app.schedule(job, Duration::ZERO);
                    }
                }
                if !system && app.settings.borrow().battery_alerts {
                    app.sample_battery();
                    let label = app.detailed_label.borrow().clone();
                    app.set(7, label);
                    app.publish();
                }
            }
        });
    }

    fn schedule(self: &Rc<Self>, index: usize, delay: Duration) {
        let job = &self.jobs[index];
        let (field, _, _, _) = INDICATORS[index];
        if !self.settings.borrow().enabled(field) {
            return;
        }
        if job.busy.get() {
            job.again.set(true);
        } else if !job.scheduled.replace(true) {
            let app = Rc::downgrade(self);
            glib::timeout_add_local_once(delay, move || {
                if let Some(app) = app.upgrade() {
                    app.refresh_indicator(index);
                }
            });
        }
    }

    fn refresh_indicator(self: &Rc<Self>, index: usize) {
        let job = &self.jobs[index];
        let (field, indicator, _, system) = INDICATORS[index];
        job.scheduled.set(false);
        if !self.settings.borrow().enabled(field) {
            return;
        }
        job.busy.set(true);
        let connection = self.bus(system).connection();
        let state = self.state.clone();
        let app = Rc::downgrade(self);
        MainContext::default().spawn_local(async move {
            let label = indicator.read(connection.as_ref(), &state).await;
            let Some(app) = app.upgrade() else { return };
            let job = &app.jobs[index];
            job.busy.set(false);
            if app.settings.borrow().enabled(field) {
                app.set(field, label);
                app.publish();
            }
            if job.again.replace(false) {
                app.schedule(index, Duration::from_millis(40));
            }
        });
    }

    fn audio_step(self: &Rc<Self>) {
        if !self.settings.borrow().enabled(5) {
            return;
        }
        let volume = self.sample_audio();
        self.set(5, audio::label(volume, self.speakers));
    }

    fn sample_audio(self: &Rc<Self>) -> Option<(u32, bool)> {
        let app = Rc::downgrade(self);
        let wake: Rc<dyn Fn()> = Rc::new(move || Self::audio_event(&app));
        self.audio.borrow_mut().sample(&wake)
    }

    fn audio_event(weak: &Weak<Self>) {
        let Some(app) = weak.upgrade() else { return };
        if app.audio_pending.replace(true) {
            return;
        }
        let weak = weak.clone();
        glib::timeout_add_local_once(Duration::from_millis(40), move || {
            if let Some(app) = weak.upgrade() {
                app.audio_pending.set(false);
                app.audio_step();
                app.publish();
            }
        });
    }

    fn sample_battery(self: &Rc<Self>) {
        let (label, warning) = self.battery.borrow_mut().sample(&self.supplies);
        *self.detailed_label.borrow_mut() = label;
        if let Some(warning) = warning {
            self.notify(warning);
        }
    }

    fn notify(self: &Rc<Self>, warning: battery::Warning) {
        let Some(connection) = self.session.connection() else {
            return;
        };
        if self.warning_pending.replace(true) {
            return;
        }
        let app = Rc::downgrade(self);
        MainContext::default().spawn_local(async move {
            let success = bus::notify(
                Some(&connection),
                &warning.title,
                &warning.message,
                warning.critical,
            )
            .await;
            if let Some(app) = app.upgrade() {
                app.warning_pending.set(false);
                if success {
                    app.battery.borrow_mut().delivered(warning);
                }
            }
        });
    }

    fn power_step(self: &Rc<Self>) {
        if !self.auto_switch {
            return;
        }
        let Some(mut power) = self.auto_power.borrow_mut().take() else {
            return;
        };
        let system = self.system.connection();
        let session = self.session.connection();
        let off = self.state.join("ac-switch.disabled");
        let root = self.supplies.clone();
        let app = Rc::downgrade(self);
        MainContext::default().spawn_local(async move {
            power
                .step(&root, &off, system.as_ref(), session.as_ref())
                .await;
            if let Some(app) = app.upgrade() {
                app.auto_power.replace(Some(power));
            }
        });
    }
}

fn field(index: usize, value: String, icons: bool) -> String {
    let value = value.replace(['\0', '|'], "");
    if icons || index == 5 || value.is_empty() {
        return value;
    }
    let (color, text) = value.split_at(1);
    let text: String = text
        .chars()
        .filter(|c| !('\u{e000}'..='\u{f8ff}').contains(c))
        .collect();
    format!(
        "{color}{}",
        format!("{} {}", FALLBACKS[index], text.trim()).trim()
    )
}

fn self_test() {
    // Run the headless start-up checks before a managed build selects zdwmd.
    assert_eq!(field(0, "0 42%".into(), false), "0CPU 42%");
    assert_eq!(field(11, "6 يناير".into(), true), "6 يناير");
    assert_eq!(audio::label(Some((42, false)), true), "0󰖀 42%");
    assert!(!system::clock("%Y").is_empty());
    assert!(!battery::basic(Path::new(battery::SUPPLIES)).is_empty());
    x11::has_font(c":charset=f2db");
}

fn main() -> std::process::ExitCode {
    match env::args().nth(1).as_deref() {
        Some("--self-test") => {
            self_test();
            return std::process::ExitCode::SUCCESS;
        }
        Some("send") if env::args().len() == 3 => {
            return match ipc::send(&env::args().nth(2).unwrap()) {
                Ok(()) => std::process::ExitCode::SUCCESS,
                Err(err) if err.kind() == std::io::ErrorKind::InvalidInput => {
                    std::process::ExitCode::from(2)
                }
                Err(_) => std::process::ExitCode::from(69),
            };
        }
        None => (),
        _ => {
            eprintln!("usage: zdwmd [--self-test | send ACTION]");
            return std::process::ExitCode::FAILURE;
        }
    }
    match x11::X11::open() {
        Ok(display) => App::new(display).run(),
        Err(x11::OpenError::AlreadyRunning) => (),
        Err(x11::OpenError::NoDisplay) => {
            eprintln!("zdwmd: cannot connect to X11");
            return std::process::ExitCode::FAILURE;
        }
    }
    std::process::ExitCode::SUCCESS
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fields_keep_color_prefix_and_legacy_fallback_labels() {
        self_test();
        assert_eq!(field(8, "5AR".into(), false), "5AR");
        assert_eq!(field(4, "4 •".into(), false), "4BT •");
        assert_eq!(field(5, "0Vol 42%".into(), false), "0Vol 42%");
        assert_eq!(field(3, String::new(), true), "");
        assert_eq!(field(11, "6 a|b\0".into(), true), "6 ab");
    }
}
