//! One atomic datagram per action. A successful send transfers ownership of
//! the action to the daemon. There is deliberately no retry after delivery.
use crate::App;
use glib::{ControlFlow, IOCondition};
use std::{
    env, fs, io,
    os::{
        fd::AsRawFd,
        unix::{
            fs::{FileTypeExt, MetadataExt, PermissionsExt},
            net::UnixDatagram,
        },
    },
    path::{Path, PathBuf},
    rc::Rc,
    time::Duration,
};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Command {
    Up,
    Down,
    Mute,
    Mic,
    Brighter,
    Dimmer,
    Keyboard,
    Quiet,
    Playback(Playback, bool),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Playback {
    Toggle,
    Play,
    Pause,
    Next,
    Previous,
    Stop,
    Back,
    Forward,
}

impl Command {
    pub fn parse(bytes: &[u8]) -> Option<Self> {
        use Playback::*;
        Some(match bytes {
            b"vol-up" => Self::Up,
            b"vol-down" => Self::Down,
            b"mute" => Self::Mute,
            b"mic" => Self::Mic,
            b"bright-up" => Self::Brighter,
            b"bright-down" => Self::Dimmer,
            b"keyboard" => Self::Keyboard,
            b"quiet" => Self::Quiet,
            b"play-pause" => Self::Playback(Toggle, false),
            b"play" => Self::Playback(Play, false),
            b"pause" => Self::Playback(Pause, false),
            b"next" => Self::Playback(Next, false),
            b"previous" => Self::Playback(Previous, false),
            b"stop" => Self::Playback(Stop, false),
            b"seek-back" => Self::Playback(Back, true),
            b"seek-forward" => Self::Playback(Forward, true),
            b"music-toggle" => Self::Playback(Toggle, true),
            b"music-next" => Self::Playback(Next, true),
            b"music-previous" => Self::Playback(Previous, true),
            _ => return None,
        })
    }
}

fn address() -> io::Result<PathBuf> {
    let display = env::var("DISPLAY").unwrap_or_default();
    let directory = env::var_os("ZDWM_SOCKET")
        .filter(|v| !v.is_empty())
        .and_then(|v| Path::new(&v).parent().map(Path::to_owned))
        .or_else(|| env::var_os("XDG_RUNTIME_DIR").map(PathBuf::from))
        .ok_or(io::ErrorKind::NotFound)?;
    let meta = directory.symlink_metadata()?;
    if !directory.is_absolute()
        || !meta.is_dir()
        || meta.uid() != unsafe { libc::geteuid() }
        || meta.mode() & 0o077 != 0
        || display.is_empty()
        || display.contains('/')
    {
        return Err(io::ErrorKind::PermissionDenied.into());
    }
    Ok(directory.join(format!("zdwmd-{display}")))
}

pub fn send(command: &str) -> io::Result<()> {
    if Command::parse(command.as_bytes()).is_none() {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    let socket = UnixDatagram::unbound()?;
    socket.set_write_timeout(Some(Duration::from_millis(250)))?;
    socket.send_to(command.as_bytes(), address()?)?;
    Ok(())
}

pub struct Listener {
    path: PathBuf,
    source: Option<glib::SourceId>,
}

impl Listener {
    pub fn start(app: &Rc<App>) -> io::Result<Self> {
        let path = address()?;
        // The per-screen X selection has already excluded another live owner.
        if let Ok(meta) = path.symlink_metadata() {
            if !meta.file_type().is_socket() || meta.uid() != unsafe { libc::geteuid() } {
                return Err(io::ErrorKind::AlreadyExists.into());
            }
            let probe = UnixDatagram::unbound()?;
            match probe.connect(&path) {
                Ok(()) => return Err(io::ErrorKind::AddrInUse.into()),
                Err(err) if err.kind() == io::ErrorKind::ConnectionRefused => {
                    fs::remove_file(&path)?
                }
                Err(err) => return Err(err),
            }
        }
        let socket = UnixDatagram::bind(&path)?;
        let mut listener = Self { path, source: None };
        fs::set_permissions(&listener.path, fs::Permissions::from_mode(0o600))?;
        socket.set_nonblocking(true)?;
        let app = Rc::downgrade(app);
        listener.source = Some(glib::unix_fd_add_local(
            socket.as_raw_fd(),
            IOCondition::IN,
            move |_, _| {
                if let Some(app) = app.upgrade() {
                    let mut bytes = [0; 32];
                    for _ in 0..64 {
                        let Ok(n) = socket.recv(&mut bytes) else {
                            break;
                        };
                        if let Some(command) = Command::parse(&bytes[..n]) {
                            app.enqueue(command);
                        }
                    }
                }
                ControlFlow::Continue
            },
        ));
        Ok(listener)
    }
}

impl Drop for Listener {
    fn drop(&mut self) {
        if let Some(source) = self.source.take() {
            source.remove();
        }
        let _ = fs::remove_file(&self.path);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_exact_commands_are_valid() {
        assert_eq!(
            Command::parse(b"music-previous"),
            Some(Command::Playback(Playback::Previous, true))
        );
        for bytes in [
            "",
            "mute\n",
            "mute\0",
            "vol-up; id",
            "play-pause extra",
            "sh",
            "vol-up vol-up",
        ] {
            assert_eq!(Command::parse(bytes.as_bytes()), None);
        }
    }
}
