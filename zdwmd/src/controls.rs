use crate::{
    App,
    audio::Change,
    bus,
    ipc::Command,
    osd::{Kind, Reading},
    system,
};
use glib::{MainContext, SourceId};
use std::{
    cell::{Cell, RefCell},
    collections::VecDeque,
    path::Path,
    rc::Rc,
    time::{Duration, Instant},
};

#[derive(Default)]
struct Queue {
    pending: RefCell<VecDeque<Command>>,
    running: Cell<bool>,
}

#[derive(Default)]
pub struct Controls {
    audio: Queue,
    light: Queue,
    session: Queue,
    frame: RefCell<Option<SourceId>>,
    latest: Cell<Option<Kind>>,
}

impl App {
    pub fn audio_busy(&self) -> bool {
        self.controls.audio.running.get()
    }

    fn queue(&self, command: Command) -> &Queue {
        match command {
            Command::Up | Command::Down | Command::Mute | Command::Mic => &self.controls.audio,
            Command::Brighter | Command::Dimmer => &self.controls.light,
            _ => &self.controls.session,
        }
    }

    pub fn enqueue(self: &Rc<Self>, command: Command) {
        if command == Command::Keyboard {
            if self.settings.borrow().keyboard.contains(',') {
                let display = self.display.borrow();
                display.toggle_keyboard();
                self.set(8, format!("5{}", display.keyboard()));
                drop(display);
                self.publish();
            }
            return;
        }
        match command {
            Command::Brighter | Command::Dimmer => self.controls.latest.set(Some(Kind::Brightness)),
            Command::Up | Command::Down | Command::Mute => {
                self.controls.latest.set(Some(Kind::Volume))
            }
            Command::Mic => self.controls.latest.set(Some(Kind::Microphone)),
            _ => (),
        }
        let queue = self.queue(command);
        queue.pending.borrow_mut().push_back(command);
        if queue.running.replace(true) {
            return;
        }
        // Serialize read-modify-write within a device class. A slow MPRIS
        // reply must never hold up audio, the backlight or the display.
        let app = self.clone();
        MainContext::default().spawn_local(async move {
            let queue = app.queue(command);
            loop {
                let next = queue.pending.borrow_mut().pop_front();
                let Some(next) = next else { break };
                match next {
                    Command::Brighter | Command::Dimmer => app.light_action(next).await,
                    Command::Playback(action, panel) => {
                        if let Some(session) = app.session.connection() {
                            bus::playback(&session, &app.state, action, panel).await;
                            app.schedule(bus::Indicator::Music as usize, Duration::ZERO);
                        }
                    }
                    Command::Quiet => {
                        if let Some(session) = app.session.connection() {
                            bus::toggle_quiet(&session).await;
                            app.schedule(bus::Indicator::Bell as usize, Duration::ZERO);
                        }
                    }
                    _ => app.audio_action(next).await,
                }
            }
            queue.running.set(false);
        });
    }

    async fn light_action(self: &Rc<Self>, command: Command) {
        let up = command == Command::Brighter;
        let result = gio::spawn_blocking(move || {
            match system::adjust_light(Path::new("/sys/class/backlight"), up) {
                Ok(n) => Some(n),
                Err(err) if err.kind() == std::io::ErrorKind::PermissionDenied => {
                    // brightnessctl can use the user's existing logind authorization.
                    let mut tool = std::process::Command::new("brightnessctl");
                    tool.args(["-c", "backlight"]);
                    if !up {
                        tool.arg("--min-value=1");
                    }
                    let success = tool
                        .args(["-q", "set", if up { "+5%" } else { "5%-" }])
                        .status()
                        .ok()?
                        .success();
                    if !success {
                        return None;
                    }
                    system::brightness().map(|v| v as u32)
                }
                Err(_) => None,
            }
        })
        .await;
        if let Ok(Some(value)) = result {
            self.feedback(Reading {
                kind: Kind::Brightness,
                value,
                muted: false,
            });
        }
    }

    async fn audio_action(self: &Rc<Self>, command: Command) {
        let deadline = Instant::now() + Duration::from_millis(300);
        let change = loop {
            // A hidden volume block still permits keyboard controls.
            self.sample_audio();
            let change = self.audio.borrow_mut().change(command);
            if !matches!(change, Change::Unavailable) || Instant::now() >= deadline {
                break change;
            }
            glib::timeout_future(Duration::from_millis(15)).await;
        };
        match change {
            Change::WirePlumber(target) => {
                self.feedback(target.reading());
                // Wait asynchronously for the mixer cache to reflect this write
                // before deriving the next step from it.
                let end = Instant::now() + Duration::from_millis(180);
                while Instant::now() < end && !self.audio.borrow().confirmed(target) {
                    glib::timeout_future(Duration::from_millis(4)).await;
                }
                if let Some(actual) = self.audio.borrow().readback(target)
                    && actual != target.reading()
                {
                    self.feedback(actual);
                }
            }
            Change::Pulse => {
                let end = Instant::now() + Duration::from_millis(600);
                loop {
                    let result = self.audio.borrow().pulse_result();
                    if let Some(result) = result {
                        if let Some(reading) = result {
                            self.feedback(reading);
                        }
                        break;
                    }
                    if Instant::now() >= end {
                        self.audio.borrow_mut().cancel_pulse();
                        break;
                    }
                    glib::timeout_future(Duration::from_millis(4)).await;
                }
            }
            Change::Unavailable => {
                // No native write was attempted. Older audio stacks can use
                // the legacy helper without routing back through the socket.
                let name = match command {
                    Command::Up => "vol-up",
                    Command::Down => "vol-down",
                    Command::Mic => "mic",
                    _ => "mute",
                };
                let _ = gio::spawn_blocking(move || {
                    std::process::Command::new("media.sh")
                        .arg(name)
                        .env("ZDWM_LEGACY_MEDIA", "1")
                        .status()
                })
                .await;
            }
            Change::Failed => eprintln!("zdwmd: mixer rejected audio change"),
        }
        if !self.settings.borrow().enabled(5) && self.controls.audio.pending.borrow().is_empty() {
            *self.audio.borrow_mut() = Default::default();
        }
    }

    fn feedback(self: &Rc<Self>, reading: Reading) {
        match reading.kind {
            Kind::Volume if self.settings.borrow().enabled(5) => self.set(
                5,
                crate::audio::label(Some((reading.value, reading.muted)), self.speakers),
            ),
            Kind::Brightness => self.set(6, format!("5 {}%", reading.value)),
            _ => (),
        }
        self.publish();
        if self.controls.latest.get() != Some(reading.kind)
            || std::env::var("XDG_CURRENT_DESKTOP").is_ok_and(|desktop| desktop != "dwm")
        {
            return;
        }
        self.render_frame(Some(reading), false);
    }

    pub fn render_frame(self: &Rc<Self>, reading: Option<Reading>, changed: bool) {
        if let Some(timer) = self.controls.frame.borrow_mut().take() {
            timer.remove();
        }
        let delay = self
            .display
            .borrow_mut()
            .osd_frame(reading, &self.settings.borrow(), changed);
        if let Some(delay) = delay {
            let app = Rc::downgrade(self);
            self.controls
                .frame
                .replace(Some(glib::timeout_add_local_once(
                    delay.max(Duration::from_millis(1)),
                    move || {
                        if let Some(app) = app.upgrade() {
                            app.controls.frame.borrow_mut().take();
                            app.render_frame(None, false);
                        }
                    },
                )));
        }
    }
}
