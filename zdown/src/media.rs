use serde_json::Value;
use std::{collections::BTreeSet, path::PathBuf, process::Command};

pub const FORMATS: [&str; 4] = ["MP4", "WebM", "MP3", "M4A"];
pub const BEST: &str = "Best Available";
pub const STANDARD: [u64; 9] = [144, 240, 360, 480, 720, 1080, 1440, 2160, 4320];

#[derive(Debug, PartialEq)]
pub struct Link {
    pub video: Option<String>,
    pub list: Option<String>,
}
fn valid(s: &str) -> bool {
    !s.is_empty()
        && s.len() <= 128
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-_".contains(&b))
}
fn video_id(s: &str) -> bool {
    s.len() == 11 && valid(s)
}
pub fn parse(input: &str) -> Option<Link> {
    let input = input.trim();
    if input.contains(char::is_whitespace) || input.len() > 4096 {
        return None;
    }
    let raw = input
        .strip_prefix("https://")
        .or_else(|| input.strip_prefix("http://"))
        .unwrap_or(input);
    let (host, path) = raw.split_once('/')?;
    let host = host.to_ascii_lowercase();
    let path = path.split('#').next()?;
    let (path, query) = path.split_once('?').unwrap_or((path, ""));
    let arg = |key: &str| {
        query
            .split('&')
            .filter_map(|v| v.split_once('='))
            .find(|(k, _)| *k == key)
            .map(|(_, v)| v)
    };
    let id = match host.as_str() {
        "youtu.be" => Some(path),
        "www.youtube.com" | "youtube.com" | "m.youtube.com" | "music.youtube.com" => {
            match path.trim_end_matches('/') {
                "watch" => Some(arg("v")?),
                "playlist" => None,
                p => Some(
                    p.strip_prefix("shorts/")
                        .or_else(|| p.strip_prefix("embed/"))?,
                ),
            }
        }
        _ => return None,
    };
    let list = arg("list");
    if id.is_some_and(|s| !video_id(s))
        || list.is_some_and(|s| !valid(s))
        || (id.is_none() && list.is_none())
    {
        return None;
    }
    Some(Link {
        video: id.map(watch),
        list: list.map(|s| format!("https://www.youtube.com/playlist?list={s}")),
    })
}
fn watch(id: &str) -> String {
    format!("https://www.youtube.com/watch?v={id}")
}

#[derive(Clone, Debug)]
pub struct Item {
    pub id: String,
    pub title: String,
    pub index: usize,
    pub available: bool,
}
pub struct Media {
    pub title: String,
    pub channel: String,
    pub duration: String,
    pub items: Vec<Item>,
    pub playlist: bool,
    formats: Vec<Value>,
}
fn string(v: &Value, k: &str) -> String {
    v[k].as_str()
        .unwrap_or_default()
        .replace(['\n', '\r', '\0'], " ")
}
impl Media {
    pub fn read(mut data: Value, playlist: bool) -> Result<Self, String> {
        let item = |v: &Value, i: usize| {
            let id = string(v, "id");
            let title = string(v, "title");
            let available = video_id(&id)
                && !matches!(
                    title.as_str(),
                    "[Private video]" | "[Deleted video]" | "[Unavailable video]"
                )
                && !matches!(
                    v["availability"].as_str(),
                    Some("private" | "premium_only" | "subscriber_only" | "needs_auth")
                )
                && v["is_live"] != true;
            Item {
                id,
                title: if title.is_empty() {
                    "Unavailable video".into()
                } else {
                    title
                },
                index: v["playlist_index"].as_u64().unwrap_or(i as u64 + 1) as usize,
                available,
            }
        };
        let items = if playlist {
            data["entries"]
                .as_array()
                .ok_or("Missing playlist entries")?
                .iter()
                .enumerate()
                .map(|(i, v)| item(v, i))
                .collect()
        } else {
            vec![item(&data, 0)]
        };
        if !items.iter().any(|i| i.available) {
            return Err("No accessible videos found".into());
        }
        let duration = if playlist {
            format!("{} videos", items.len())
        } else {
            data["duration"]
                .as_f64()
                .map(|s| time(s as u64))
                .unwrap_or_default()
        };
        let channel = data["channel"]
            .as_str()
            .or(data["uploader"].as_str())
            .unwrap_or_default()
            .to_owned();
        Ok(Self {
            title: string(&data, "title"),
            items,
            channel,
            duration,
            playlist,
            formats: data["formats"]
                .take()
                .as_array_mut()
                .map(std::mem::take)
                .unwrap_or_default(),
        })
    }
    fn compatible<'a>(&'a self, fmt: &'a str) -> impl Iterator<Item = &'a Value> {
        self.formats.iter().filter(move |v| {
            v["has_drm"] != true && (fmt == "MP3" || v["ext"] == fmt.to_ascii_lowercase())
        })
    }
    pub fn heights(&self, fmt: &str) -> BTreeSet<u64> {
        if self.playlist {
            return STANDARD.into_iter().collect();
        }
        self.compatible(fmt)
            .filter(|v| v["vcodec"] != "none")
            .filter_map(|v| v["height"].as_u64())
            .collect()
    }
    pub fn estimate(&self, fmt: &str, cap: u64) -> Option<f64> {
        let size = |v: &Value| {
            v["filesize"]
                .as_f64()
                .or_else(|| v["filesize_approx"].as_f64())
        };
        let audio = |ext: &str| {
            self.compatible(ext)
                .filter(|v| v["vcodec"] == "none" && v["acodec"] != "none")
                .last()
                .and_then(size)
        };
        if matches!(fmt, "MP3" | "M4A") {
            return audio(fmt);
        }
        let v = self
            .compatible(fmt)
            .filter(|v| {
                v["vcodec"] != "none" && v["height"].as_u64().is_some_and(|h| cap == 0 || h <= cap)
            })
            .max_by_key(|v| v["height"].as_u64())?;
        Some(
            size(v)?
                + if v["acodec"] == "none" {
                    audio(if fmt == "MP4" { "M4A" } else { "WebM" })?
                } else {
                    0.
                },
        )
    }
}
pub fn time(n: u64) -> String {
    if n >= 3600 {
        format!("{}:{:02}:{:02}", n / 3600, n / 60 % 60, n % 60)
    } else {
        format!("{}:{:02}", n / 60, n % 60)
    }
}
pub fn bytes(n: f64) -> String {
    let mut x = n;
    for unit in ["B", "KiB", "MiB", "GiB", "TiB"] {
        if x < 1024. || unit == "TiB" {
            return format!("{x:.1} {unit}");
        }
        x /= 1024.;
    }
    unreachable!()
}
fn clean(s: &str) -> String {
    let mut out = String::new();
    for c in s.trim_matches(['.', ' ']).chars() {
        if out.len() + c.len_utf8() > 160 {
            break;
        }
        out.push(if c.is_control() || matches!(c, '/' | '\\') {
            '_'
        } else {
            c
        })
    }
    if out.is_empty() {
        "untitled".into()
    } else {
        out
    }
}
pub fn folder(dest: PathBuf, media: &Media) -> PathBuf {
    if media.playlist {
        dest.join(clean(&media.title))
    } else {
        dest
    }
}
pub fn quickjs() -> Option<PathBuf> {
    ["qjs", "qjs-qjs", "qjs-ng"]
        .into_iter()
        .find_map(gtk::glib::find_program_in_path)
}
pub fn yt() -> Command {
    let mut cmd = Command::new("yt-dlp");
    cmd.args([
        "--ignore-config",
        "--no-color",
        "--js-runtimes",
        &format!(
            "quickjs:{}",
            quickjs().unwrap_or_else(|| "qjs".into()).display()
        ),
        "--socket-timeout",
        "18",
        "--retries",
        "4",
        "--fragment-retries",
        "4",
    ]);
    cmd
}
#[derive(Clone)]
pub struct Job {
    pub dir: PathBuf,
    pub playlist: bool,
    pub fmt: String,
    pub cap: u64,
    pub items: Vec<Item>,
}
impl Job {
    pub fn command(&self, item: &Item) -> Command {
        let mut cmd = yt();
        let prefix = if self.playlist {
            format!("{:03} - ", item.index)
        } else {
            String::new()
        };
        let title = clean(&item.title).replace('%', "%%");
        // FFmpegExtractAudio deletes the source after conversion. Its input
        // must never resolve to a previously saved WebM or MP4.
        let variant = match self.fmt.as_str() {
            "MP3" | "M4A" => format!(" - {} audio", self.fmt),
            _ if self.cap > 0 => format!(" - {}p", self.cap),
            _ => String::new(),
        };
        let file = format!("{prefix}{title} [{}]{variant}.%(ext)s", item.id);
        cmd.current_dir(&self.dir).args([
            "--no-playlist",
            "--continue",
            "--no-overwrites",
            "--no-post-overwrites",
            "--newline",
            "--progress",
            "--progress-delta", "0.25",
            "--progress-template",
            "download:PROGRESS %(progress.{status,downloaded_bytes,total_bytes,total_bytes_estimate,speed,eta})j",
            "--print", "after_move:FILE %(filepath)j",
            "--no-simulate",
            "-o", &file,
        ]);
        let fmt = self.fmt.to_ascii_lowercase();
        if matches!(fmt.as_str(), "mp3" | "m4a") {
            cmd.args([
                "-f",
                if fmt == "m4a" {
                    "ba[ext=m4a]/ba/b"
                } else {
                    "ba/b"
                },
                "-x",
                "--audio-format",
                &fmt,
                "--audio-quality",
                "0",
            ]);
        } else {
            let cap = if self.cap == 0 {
                String::new()
            } else {
                format!("[height<={}]", self.cap)
            };
            let audio = if fmt == "mp4" { "m4a" } else { "webm" };
            let selector = format!("bv[ext={fmt}]{cap}+ba[ext={audio}]/b[ext={fmt}]{cap}");
            cmd.args(["-f", &selector, "--merge-output-format", &fmt]);
        }
        cmd.arg("--").arg(watch(&item.id));
        cmd
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn canonical_links_only() {
        let mixed = parse("https://youtu.be/aqz-KE-bpKQ?si=abc&list=PL_1").unwrap();
        assert_eq!(
            mixed.video,
            parse("https://m.youtube.com/shorts/aqz-KE-bpKQ")
                .unwrap()
                .video
        );
        assert_eq!(
            mixed.list,
            parse("youtube.com/playlist?list=PL_1").unwrap().list
        );
        for s in [
            "file:///etc/passwd",
            "--exec",
            "https://youtube.com.evil/watch?v=aqz-KE-bpKQ",
            "youtube.com/watch?v=aqz-KE-bpKQ;",
            "youtu.be/123",
            "youtube.com/playlist?list=../",
        ] {
            assert!(parse(s).is_none(), "{s}");
        }
    }
    #[test]
    fn playlist_order_and_safe_paths() {
        let media=Media::read(json!({"title":"../اب","entries":[null,{"title":"[Private video]","id":"aaaaaaaaaaa"},{"title":"فيلم / 100%","id":"abcdefghijk"}]}),true).unwrap();
        assert_eq!(
            media.items.iter().map(|v| v.available).collect::<Vec<_>>(),
            [false, false, true]
        );
        let dir = folder("/tmp".into(), &media);
        assert_eq!(dir, PathBuf::from("/tmp/_اب"));
        let j = Job {
            dir,
            playlist: true,
            fmt: "MP4".into(),
            cap: 720,
            items: media.items,
        };
        let cmd = j.command(&j.items[2]);
        assert!(
            cmd.get_args()
                .any(|s| s.to_string_lossy().starts_with("003 - فيلم _ 100%%"))
        );
        assert!(
            cmd.get_args()
                .any(|s| s.to_string_lossy().contains("height<=720"))
        );
        assert_eq!(
            cmd.get_args().last().unwrap(),
            "https://www.youtube.com/watch?v=abcdefghijk"
        );
    }
    #[test]
    fn audio_conversion_preserves_sibling_videos() {
        let item = Item {
            id: "abcdefghijk".into(),
            index: 1,
            title: "demo".into(),
            available: true,
        };
        let mut job = Job {
            dir: "/tmp".into(),
            playlist: false,
            fmt: String::new(),
            cap: 0,
            items: vec![],
        };
        let mut names = BTreeSet::new();
        for fmt in ["MP4", "MP3", "M4A"] {
            job.fmt = fmt.into();
            let command = job.command(&item);
            let mut args = command.get_args();
            args.find(|s| *s == "-o").unwrap();
            assert!(names.insert(args.next().unwrap().to_owned()));
        }
    }
    #[test]
    fn compatible_streams() {
        let m = Media::read(
            json!({"id":"abcdefghijk","title":"clip","formats":[
                {"height":144,"ext":"mp4","acodec":"none","filesize":10},
                {"height":4320,"ext":"mp4","acodec":"none","filesize":100},
                {"height":2160,"ext":"webm","filesize":60},
                {"height":720,"ext":"mp4","has_drm":true},
                {"ext":"m4a","vcodec":"none","acodec":"aac","filesize":5}
            ]}),
            false,
        )
        .unwrap();
        assert_eq!(m.heights("MP4"), BTreeSet::from([144, 4320]));
        assert_eq!(m.heights("WebM"), BTreeSet::from([2160]));
        assert_eq!(m.estimate("MP4", 720), Some(15.));
        assert_eq!(m.estimate("MP4", 0), Some(105.));
    }
}
