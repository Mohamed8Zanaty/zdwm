use crate::media::*;
use serde_json::Value;
use std::{
    io::{BufRead, BufReader, Read},
    os::unix::process::CommandExt,
    path::PathBuf,
    process::{Command, Stdio},
    sync::{Arc, Mutex, mpsc::Sender},
    thread,
    time::{Duration, Instant},
};

#[derive(Default)]
pub struct Control {
    pid: i32,
    stopping: Option<Instant>,
    pub paused: bool,
}
pub type Handle = Arc<Mutex<Control>>;
impl Control {
    fn signal(&self, sig: i32) {
        if self.pid > 0 {
            // Each command leads a private process group, including ffmpeg and qjs.
            unsafe {
                libc::kill(-self.pid, sig);
            }
        }
    }
    pub fn cancel(&mut self) {
        self.stopping.get_or_insert_with(Instant::now);
        self.signal(libc::SIGCONT);
        self.signal(libc::SIGINT);
        self.paused = false;
    }
    pub fn toggle(&mut self) {
        if self.stopping.is_some() {
            return;
        }
        self.paused = !self.paused;
        self.signal(if self.paused {
            libc::SIGSTOP
        } else {
            libc::SIGCONT
        });
    }
}
// Drain both pipes while polling for cancellation, even during a stalled request.
fn run<T: Send>(
    handle: &Handle,
    cmd: &mut Command,
    read: impl FnOnce(BufReader<std::process::ChildStdout>) -> T + Send,
) -> Result<T, String> {
    let mut child = loop {
        let mut state = handle.lock().unwrap();
        if state.stopping.is_some() {
            return Err("Cancelled".into());
        }
        if !state.paused {
            let child = cmd
                .process_group(0)
                .stdin(Stdio::null())
                .stdout(Stdio::piped())
                .stderr(Stdio::piped())
                .spawn()
                .map_err(|e| format!("{} · {e}", cmd.get_program().to_string_lossy()))?;
            state.pid = child.id() as i32;
            break child;
        }
        drop(state);
        thread::sleep(Duration::from_millis(80));
    };
    let stdout = child.stdout.take().unwrap();
    let stderr = child.stderr.take().unwrap();
    thread::scope(|scope| {
        let out = scope.spawn(move || read(BufReader::new(stdout)));
        let err = scope.spawn(move || {
            BufReader::new(stderr)
                .lines()
                .map_while(Result::ok)
                .filter(|s| !s.trim().is_empty())
                .last()
                .unwrap_or_default()
        });
        let status = loop {
            let mut state = handle.lock().unwrap();
            if state
                .stopping
                .is_some_and(|t| t.elapsed() > Duration::from_millis(1200))
            {
                state.signal(libc::SIGKILL)
            }
            match child.try_wait() {
                Ok(None) => {}
                result => {
                    state.signal(libc::SIGKILL);
                    state.pid = 0;
                    break result;
                }
            }
            drop(state);
            thread::sleep(Duration::from_millis(65));
        };
        let value = out.join().unwrap();
        let error = err.join().unwrap();
        if handle.lock().unwrap().stopping.is_some() {
            return Err("Cancelled".into());
        }
        if status
            .map_err(|e| e.to_string())?
            .is_some_and(|s| s.success())
        {
            Ok(value)
        } else if error.is_empty() {
            Err("Command failed".into())
        } else {
            Err(error)
        }
    })
}

pub enum Event {
    Loaded(Media),
    Thumbnail(Vec<u8>),
    Ready,
    Error(String),
    Start(usize, usize, String),
    Progress(f64, String),
    File(PathBuf),
    Done(Option<Job>, String, bool),
}
pub fn fetch(h: Handle, tx: Sender<Event>, url: String, playlist: bool) {
    thread::spawn(move || {
        let mut cmd = yt();
        cmd.args(["--skip-download", "-J"]);
        if playlist {
            cmd.args(["--yes-playlist", "--flat-playlist", "--ignore-errors"]);
        } else {
            cmd.arg("--no-playlist");
        }
        cmd.arg("--").arg(url);
        let result = run(&h, &mut cmd, |mut r| {
            let mut b = Vec::new();
            r.read_to_end(&mut b).map(|_| b)
        })
        .and_then(|b| b.map_err(|e| e.to_string()))
        .and_then(|b| serde_json::from_slice(&b).map_err(|_| "Invalid yt-dlp metadata".to_string()))
        .and_then(|v| Media::read(v, playlist));
        match result {
            Err(e) => {
                let _ = tx.send(Event::Error(e));
            }
            Ok(m) => {
                let id = m.items.iter().find(|i| i.available).unwrap().id.clone();
                let _ = tx.send(Event::Loaded(m));
                let mut cmd = Command::new("curl");
                cmd.args([
                    "-fsS",
                    "--max-time",
                    "5",
                    "--max-filesize",
                    "1048576",
                    &format!("https://i.ytimg.com/vi/{id}/mqdefault.jpg"),
                ]);
                if let Ok(Ok(b)) = run(&h, &mut cmd, |mut r| {
                    let mut b = Vec::new();
                    r.read_to_end(&mut b).map(|_| b)
                }) {
                    let _ = tx.send(Event::Thumbnail(b));
                }
                let _ = tx.send(Event::Ready);
            }
        }
    });
}
fn progress(v: &Value) -> Event {
    if v["status"] == "finished" {
        return Event::Progress(1., "Processing media…".into());
    }
    let done = v["downloaded_bytes"].as_f64().unwrap_or(0.);
    let total = v["total_bytes"]
        .as_f64()
        .or_else(|| v["total_bytes_estimate"].as_f64())
        .unwrap_or(0.);
    let fraction = if total > 0. {
        (done / total).clamp(0., 1.)
    } else {
        0.
    };
    let mut parts = vec![bytes(done)];
    if total > 0. {
        parts[0] = format!(
            "{:.1}%   ·   {} of {}",
            fraction * 100.,
            bytes(done),
            bytes(total)
        )
    }
    if let Some(s) = v["speed"].as_f64() {
        parts.push(format!("{}/s", bytes(s)))
    }
    if let Some(s) = v["eta"].as_f64() {
        parts.push(format!("ETA {}", time(s as u64)))
    }
    Event::Progress(fraction, parts.join("   ·   "))
}
pub fn queue(h: Handle, tx: Sender<Event>, mut job: Job) {
    thread::spawn(move || {
        let total = job.items.len();
        let mut failed = Vec::new();
        let mut error = String::new();
        let mut count = 0;
        let dir = std::fs::create_dir_all(&job.dir);
        for (idx, item) in std::mem::take(&mut job.items).into_iter().enumerate() {
            if h.lock().unwrap().stopping.is_some() {
                failed.push(item);
                continue;
            }
            let _ = tx.send(Event::Start(idx + 1, total, item.title.clone()));
            let mut cmd = job.command(&item);
            let result = match &dir {
                Err(e) => Err(e.to_string()),
                Ok(()) => run(&h, &mut cmd, |r| {
                    let mut path = None;
                    for line in r.lines().map_while(Result::ok) {
                        if let Some(s) = line.strip_prefix("PROGRESS ")
                            && let Ok(v) = serde_json::from_str(s)
                        {
                            let _ = tx.send(progress(&v));
                        }
                        if let Some(s) = line.strip_prefix("FILE ") {
                            path = serde_json::from_str::<PathBuf>(s).ok()
                        }
                    }
                    path
                })
                .and_then(|p| {
                    p.map(|p| job.dir.join(p))
                        .filter(|p| p.is_file())
                        .ok_or("No output file reported".into())
                }),
            };
            match result {
                Ok(p) => {
                    count += 1;
                    let _ = tx.send(Event::File(p));
                }
                Err(e) => {
                    error = e;
                    failed.push(item);
                }
            }
        }
        let cancelled = h.lock().unwrap().stopping.is_some();
        job.items = failed;
        let msg = if cancelled {
            format!("Cancelled · {count} of {total} complete")
        } else if !job.items.is_empty() {
            format!(
                "{count} of {total} complete · {} failed · {error}",
                job.items.len()
            )
        } else {
            format!("Complete · {count} of {total} saved")
        };
        let _ = tx.send(Event::Done(
            (!job.items.is_empty()).then_some(job),
            msg,
            cancelled,
        ));
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn real_progress() {
        let v = serde_json::json!({"downloaded_bytes":512,"total_bytes_estimate":1024,"speed":2048,"eta":65});
        let Event::Progress(f, s) = progress(&v) else {
            panic!()
        };
        assert_eq!(f, 0.5);
        for t in ["50.0%", "2.0 KiB/s", "ETA 1:05"] {
            assert!(s.contains(t))
        }
    }
    #[test]
    fn cancel_paused_process_group() {
        let h = Handle::default();
        let handle = h.clone();
        let worker = thread::spawn(move || {
            run(
                &handle,
                Command::new("sh").args(["-c", "sleep 12 & wait"]),
                |r| r.lines().count(),
            )
        });
        for _ in 0..100 {
            if h.lock().unwrap().pid != 0 {
                break;
            }
            thread::sleep(Duration::from_millis(10));
        }
        let pid = h.lock().unwrap().pid;
        assert!(pid > 0);
        h.lock().unwrap().toggle();
        assert!(h.lock().unwrap().paused);
        h.lock().unwrap().toggle();
        h.lock().unwrap().toggle();
        h.lock().unwrap().cancel();
        assert_eq!(worker.join().unwrap().unwrap_err(), "Cancelled");
        assert_eq!(unsafe { libc::kill(pid, 0) }, -1);
    }
}
