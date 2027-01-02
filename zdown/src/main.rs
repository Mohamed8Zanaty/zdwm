mod media;
mod theme;
mod worker;
use gtk::{
    Box as Row, Button, DropDown as Combo, Label,
    Orientation::{Horizontal, Vertical},
    gdk, gio, glib, pango,
    prelude::*,
};
use media::*;
use std::{
    cell::{Cell, RefCell},
    fs,
    path::PathBuf,
    process::Command,
    rc::Rc,
    sync::mpsc,
    time::Duration,
};
use worker::{Event, Handle};

fn label(text: &str, class: &str) -> Label {
    let l = Label::builder()
        .label(text)
        .xalign(0.)
        .ellipsize(pango::EllipsizeMode::End)
        .build();
    if !class.is_empty() {
        l.add_css_class(class)
    }
    l
}
fn describe(l: &Label, s: &str) {
    l.set_text(s);
    l.set_tooltip_text(Some(s))
}
fn button(text: &str, icon: &str) -> Button {
    let b = Button::new();
    let row = Row::new(Horizontal, 7);
    row.set_halign(gtk::Align::Center);
    row.append(&gtk::Image::from_icon_name(icon));
    if !text.is_empty() {
        row.append(&Label::new(Some(text)))
    }
    b.set_child(Some(&row));
    b
}
fn combo(values: &[&str]) -> Combo {
    Combo::from_strings(values)
}
fn prefs() -> PathBuf {
    glib::user_config_dir().join("zdown/preferences.json")
}
fn launch(exe: &str, args: &[&str]) -> Result<(), String> {
    let mut child = Command::new(exe)
        .args(args)
        .spawn()
        .map_err(|e| format!("{exe} · {e}"))?;
    std::thread::spawn(move || {
        let _ = child.wait();
    });
    Ok(())
}

struct Ui {
    win: gtk::ApplicationWindow,
    url: gtk::Entry,
    source: Row,
    mixed: Combo,
    preview: gtk::Picture,
    placeholder: gtk::Image,
    title: Label,
    channel: Label,
    info: Label,
    playlist: Row,
    list: gtk::ListView,
    checked: RefCell<Vec<bool>>,
    selected: Label,
    settings: Row,
    quality: Combo,
    format: Combo,
    dest: Label,
    dir: RefCell<PathBuf>,
    preferred: Cell<u64>,
    download: Button,
    play: Button,
    open: Button,
    pause: Button,
    cancel: Button,
    retry: Button,
    status: Label,
    detail: Label,
    progress: gtk::ProgressBar,
    overall: gtk::ProgressBar,
    media: RefCell<Option<Media>>,
    last: RefCell<Option<PathBuf>>,
    retry_job: RefCell<Option<Job>>,
    active: RefCell<Option<Handle>>,
    tx: mpsc::Sender<Event>,
    closing: Cell<bool>,
}
impl Ui {
    fn message(&self, s: &str, error: bool) {
        describe(&self.status, s);
        if error {
            self.status.add_css_class("error")
        } else {
            self.status.remove_css_class("error")
        }
    }
    fn cap(&self) -> u64 {
        self.quality
            .selected_item()
            .and_downcast::<gtk::StringObject>()
            .map(|s| s.string())
            .and_then(|s| s.trim_end_matches('p').parse().ok())
            .unwrap_or_default()
    }
    fn fmt(&self) -> String {
        FORMATS[self.format.selected() as usize].to_string()
    }
    fn save(&self) {
        let path = prefs();
        let data = serde_json::json!({"destination":*self.dir.borrow(),"quality":self.preferred.get(),"format":self.fmt()});
        if let Err(e) = fs::create_dir_all(path.parent().unwrap())
            .and_then(|_| fs::write(path.with_extension("tmp"), data.to_string()))
            .and_then(|_| fs::rename(path.with_extension("tmp"), path))
        {
            self.message(&format!("Preferences · {e}"), true)
        }
    }
    fn quality_menu(&self) {
        let fmt = self.fmt();
        let video = matches!(fmt.as_str(), "MP4" | "WebM");
        let preferred = self.preferred.get();
        let heights = self
            .media
            .borrow()
            .as_ref()
            .map(|m| m.heights(&fmt))
            .unwrap_or_else(|| STANDARD.into_iter().collect());
        let options = gtk::StringList::new(&[if video { BEST } else { "Audio only" }]);
        let mut selected = 0;
        if video {
            for h in heights {
                if h == preferred {
                    selected = options.n_items()
                }
                options.append(&format!("{h}p"));
            }
        }
        self.quality.set_model(Some(&options));
        self.quality.set_selected(selected);
        self.quality.set_sensitive(video);
        self.preferred.set(preferred);
        self.info();
    }
    fn info(&self) {
        if let Some(m) = self.media.borrow().as_ref() {
            let mut parts = vec![m.duration.clone()];
            if let Some(n) = m.estimate(&self.fmt(), self.cap()) {
                parts.push(format!("≈ {}", bytes(n)))
            }
            let skipped = m.items.iter().filter(|i| !i.available).count();
            if skipped > 0 {
                parts.push(format!("{skipped} unavailable"))
            }
            describe(&self.info, &parts.join("   ·   "));
        }
    }
    fn selection(&self) {
        let count = self.checked.borrow().iter().filter(|v| **v).count();
        self.selected.set_text(&format!("{count} selected"));
        self.download
            .set_sensitive(count > 0 && self.active.borrow().is_none());
    }
    fn check_all(&self, on: bool) {
        let media = self.media.borrow();
        let Some(m) = media.as_ref() else { return };
        *self.checked.borrow_mut() = m.items.iter().map(|i| on && i.available).collect();
        if m.playlist {
            let model = gtk::StringList::new(&[]);
            for i in &m.items {
                model.append(&format!("{:03}    {}", i.index, i.title))
            }
            self.list
                .set_model(Some(&gtk::NoSelection::new(Some(model))));
        }
        self.selection();
    }
    fn clear(&self) {
        self.media.take();
        self.retry_job.take();
        self.last.take();
        self.checked.borrow_mut().clear();
        self.playlist.set_visible(false);
        self.retry.set_visible(false);
        self.play.set_visible(false);
        self.list.set_model(None::<&gtk::NoSelection>);
        self.download.set_sensitive(false);
        self.preview.set_visible(false);
        self.placeholder.set_visible(true);
        describe(&self.title, "Ready to fetch");
        describe(&self.channel, "YouTube videos, Shorts and playlists");
        describe(&self.info, "");
        self.detail.set_text("");
        self.progress.set_fraction(0.);
        self.overall.set_visible(false);
        self.message(
            if self.url.text().is_empty() {
                "Paste a link to get started"
            } else {
                "Fetch to see available formats"
            },
            false,
        );
    }
    fn busy(&self, h: Option<Handle>, downloading: bool) {
        let busy = h.is_some();
        self.active.replace(h);
        if busy {
            gtk::prelude::GtkWindowExt::set_focus(&self.win, None::<&gtk::Widget>);
        }
        for w in [&self.source, &self.settings, &self.playlist] {
            w.set_sensitive(!busy)
        }
        self.retry
            .set_visible(!busy && self.retry_job.borrow().is_some());
        self.pause.set_visible(downloading);
        self.pause.set_label("Pause");
        self.cancel.set_visible(busy);
        self.cancel.set_sensitive(true);
        self.pause.set_sensitive(true);
        self.download.set_visible(!busy);
        self.selection();
        if !busy && self.closing.get() {
            self.win.destroy()
        }
    }
    fn fetch(&self) {
        if self.active.borrow().is_some() {
            return;
        }
        self.clear();
        if quickjs().is_none() {
            self.message("Missing dependency · QuickJS", true);
            return;
        }
        let Some(link) = parse(&self.url.text()) else {
            self.message("Enter a valid YouTube video or playlist URL", true);
            return;
        };
        let playlist = link.video.is_none() || (link.list.is_some() && self.mixed.selected() == 1);
        let url = if playlist { link.list } else { link.video }.unwrap();
        self.message("Fetching details…", false);
        let h = Handle::default();
        self.busy(Some(h.clone()), false);
        worker::fetch(h, self.tx.clone(), url, playlist);
    }
    fn start(&self, job: Job) {
        for name in ["yt-dlp", "ffmpeg", "ffprobe"] {
            if glib::find_program_in_path(name).is_none() {
                self.message(&format!("Missing dependency · {name}"), true);
                return;
            }
        }
        self.save();
        self.retry_job.take();
        self.overall.set_visible(job.playlist);
        self.overall.set_fraction(0.);
        self.progress.set_fraction(0.);
        self.detail.set_text("");
        let h = Handle::default();
        self.busy(Some(h.clone()), true);
        worker::queue(h, self.tx.clone(), job);
    }
    fn stop(&self) {
        if let Some(h) = self.active.borrow().as_ref() {
            h.lock().unwrap().cancel();
            self.message("Cancelling…", false);
            self.cancel.set_sensitive(false);
            self.pause.set_sensitive(false);
        }
    }
    fn event(&self, event: Event) {
        match event {
            Event::Loaded(m) => {
                describe(&self.title, &m.title);
                describe(&self.channel, &m.channel);
                self.playlist.set_visible(m.playlist);
                self.media.replace(Some(m));
                self.check_all(true);
                self.quality_menu();
                self.message("Choose your download settings", false);
            }
            Event::Thumbnail(bytes) => {
                if let Ok(tex) = gdk::Texture::from_bytes(&glib::Bytes::from_owned(bytes)) {
                    self.preview.set_paintable(Some(&tex));
                    self.preview.set_visible(true);
                    self.placeholder.set_visible(false);
                }
            }
            Event::Ready => self.busy(None, false),
            Event::Error(e) => {
                self.busy(None, false);
                self.message(&e, e != "Cancelled")
            }
            Event::Start(n, total, title) => {
                self.message(&format!("{n} / {total}    {title}"), false);
                self.overall.set_fraction((n - 1) as f64 / total as f64);
                self.progress.set_fraction(0.);
                self.detail.set_text("Preparing streams…");
            }
            Event::Progress(f, s) => {
                self.progress.set_fraction(f);
                self.detail.set_text(&s)
            }
            Event::File(p) => {
                self.last.replace(Some(p));
                self.play.set_visible(true)
            }
            Event::Done(retry, msg, cancelled) => {
                let failed = retry.is_some() && !cancelled;
                if !cancelled {
                    self.overall.set_fraction(1.);
                    if !failed {
                        self.progress.set_fraction(1.)
                    }
                    if !self.closing.get() {
                        let _ = launch(
                            "notify-send",
                            &[
                                "-a",
                                "zdown",
                                "-i",
                                "zdown",
                                "--",
                                "zdown",
                                &glib::markup_escape_text(&msg),
                            ],
                        );
                    }
                }
                self.retry_job.replace(retry);
                self.busy(None, false);
                self.message(&msg, failed);
                self.detail.set_text(if cancelled {
                    "Partial files kept for resume"
                } else {
                    ""
                });
            }
        }
    }
}
fn build(app: &gtk::Application) {
    if let Some(w) = app.active_window() {
        w.present();
        return;
    }
    let win = gtk::ApplicationWindow::builder()
        .application(app)
        .title("zdown")
        .icon_name("zdown")
        .default_width(680)
        .default_height(500)
        .build();
    theme::setup(&win);
    let header = gtk::HeaderBar::new();
    header.set_title_widget(Some(&label("zdown", "title")));
    let icon =
        gtk::Image::from_file(glib::user_data_dir().join("icons/hicolor/scalable/apps/zdown.svg"));
    icon.set_pixel_size(25);
    header.pack_start(&icon);
    win.set_titlebar(Some(&header));
    let root = Row::new(Vertical, 13);
    root.add_css_class("main");
    win.set_child(Some(&root));
    let source = Row::new(Horizontal, 8);
    root.append(&source);
    let url = gtk::Entry::builder()
        .placeholder_text("YouTube video or playlist URL")
        .hexpand(true)
        .build();
    let mixed = combo(&["Single video", "Playlist"]);
    mixed.set_visible(false);
    let paste = button("Paste", "edit-paste-symbolic");
    let fetch = button("Fetch", "edit-find-symbolic");
    source.append(&url);
    source.append(&mixed);
    source.append(&paste);
    source.append(&fetch);
    let card = Row::new(Horizontal, 16);
    card.add_css_class("preview");
    root.append(&card);
    let thumb = gtk::Overlay::new();
    thumb.add_css_class("thumb");
    thumb.set_overflow(gtk::Overflow::Hidden);
    thumb.set_size_request(160, 90);
    thumb.set_hexpand(false);
    card.append(&thumb);
    let preview = gtk::Picture::builder()
        .content_fit(gtk::ContentFit::Cover)
        .hexpand(true)
        .build();
    let placeholder = gtk::Image::builder()
        .icon_name("video-x-generic-symbolic")
        .pixel_size(34)
        .hexpand(true)
        .build();
    thumb.add_overlay(&preview);
    thumb.add_overlay(&placeholder);
    let summary = Row::new(Vertical, 6);
    summary.set_hexpand(true);
    summary.set_valign(gtk::Align::Center);
    card.append(&summary);
    let title = label("", "title");
    let channel = label("", "");
    let info = label("", "subtle");
    summary.append(&title);
    summary.append(&channel);
    summary.append(&info);
    let playlist = Row::new(Vertical, 6);
    root.append(&playlist);
    let tools = Row::new(Horizontal, 8);
    playlist.append(&tools);
    let selected = label("", "subtle");
    selected.set_hexpand(true);
    tools.append(&selected);
    let all = Button::with_label("Select All");
    let none = Button::with_label("Deselect All");
    tools.append(&all);
    tools.append(&none);
    let factory = gtk::SignalListItemFactory::new();
    let list = gtk::ListView::new(None::<gtk::NoSelection>, Some(factory.clone()));
    playlist.append(
        &gtk::ScrolledWindow::builder()
            .min_content_height(100)
            .hscrollbar_policy(gtk::PolicyType::Never)
            .vexpand(true)
            .child(&list)
            .build(),
    );
    let data: serde_json::Value = fs::read(prefs())
        .ok()
        .and_then(|b| serde_json::from_slice(&b).ok())
        .unwrap_or_default();
    let settings = Row::new(Horizontal, 12);
    root.append(&settings);
    let quality = combo(&[BEST]);
    let format = combo(&FORMATS);
    format.set_selected(
        FORMATS
            .iter()
            .position(|s| data["format"] == *s)
            .unwrap_or(0) as u32,
    );
    let dir = data["destination"]
        .as_str()
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
        .or_else(|| glib::user_special_dir(glib::UserDirectory::Downloads))
        .unwrap_or_else(|| glib::home_dir().join("Downloads"));
    let dest = label("", "");
    dest.set_ellipsize(pango::EllipsizeMode::Middle);
    dest.set_hexpand(true);
    describe(&dest, &dir.to_string_lossy());
    let browse = Button::new();
    let folder_row = Row::new(Horizontal, 8);
    folder_row.append(&gtk::Image::from_icon_name("folder-symbolic"));
    folder_row.append(&dest);
    browse.set_child(Some(&folder_row));
    browse.set_hexpand(true);
    for (name, w) in [
        ("Quality", quality.upcast_ref::<gtk::Widget>()),
        ("Format", format.upcast_ref()),
        ("Destination", browse.upcast_ref()),
    ] {
        let field = Row::new(Vertical, 6);
        field.append(&label(name, "subtle"));
        field.append(w);
        settings.append(&field)
    }
    let bottom = Row::new(Vertical, 8);
    bottom.set_valign(gtk::Align::End);
    bottom.set_vexpand(true);
    root.append(&bottom);
    let status = label("", "");

    let detail = label("", "subtle");
    let progress = gtk::ProgressBar::new();
    let overall = gtk::ProgressBar::new();
    overall.set_tooltip_text(Some("Playlist progress"));
    bottom.append(&status);
    bottom.append(&progress);
    bottom.append(&overall);
    bottom.append(&detail);
    let actions = Row::new(Horizontal, 8);
    root.append(&actions);
    let download = button("Download", "folder-download-symbolic");
    download.add_css_class("action");
    download.set_hexpand(true);
    let play = button("Play", "media-playback-start-symbolic");
    let open = button("", "folder-open-symbolic");
    open.set_tooltip_text(Some("Open in Yazi"));
    let pause = Button::with_label("Pause");
    pause.set_hexpand(true);
    let cancel = Button::with_label("Cancel");
    let retry = Button::with_label("Retry");
    for b in [&open, &play, &retry, &pause, &cancel, &download] {
        actions.append(b)
    }
    let (tx, rx) = mpsc::channel();
    let ui = Rc::new(Ui {
        win,
        url,
        source,
        mixed,
        preview,
        placeholder,
        title,
        channel,
        info,
        playlist,
        list,
        checked: RefCell::default(),
        selected,
        settings,
        quality,
        format,
        dest,
        dir: RefCell::new(dir),
        preferred: Cell::new(data["quality"].as_u64().unwrap_or(0)),
        download,
        play,
        open,
        pause,
        cancel,
        retry,
        status,
        detail,
        progress,
        overall,
        media: RefCell::default(),
        last: RefCell::default(),
        retry_job: RefCell::default(),
        active: RefCell::default(),
        tx,
        closing: Cell::new(false),
    });
    ui.clear();
    ui.quality_menu();
    ui.busy(None, false);
    macro_rules! cb {
        ($this:ident,$body:expr) => {
            glib::clone!(
                #[weak]
                $this,
                move |_| $body
            )
        };
    }
    factory.connect_setup(glib::clone!(
        #[weak]
        ui,
        move |_, obj| {
            let row = obj.downcast_ref::<gtk::ListItem>().unwrap();
            let check = gtk::CheckButton::new();
            check.set_child(Some(&label("", "")));
            check.connect_toggled(glib::clone!(
                #[weak]
                ui,
                #[weak]
                row,
                move |c| {
                    if let Some(v) = ui.checked.borrow_mut().get_mut(row.position() as usize) {
                        *v = c.is_active()
                    }
                    ui.selection();
                }
            ));
            row.set_child(Some(&check))
        }
    ));
    factory.connect_bind(glib::clone!(
        #[weak]
        ui,
        move |_, obj| {
            let row = obj.downcast_ref::<gtk::ListItem>().unwrap();
            let c = row.child().and_downcast::<gtk::CheckButton>().unwrap();
            let idx = row.position() as usize;
            let text = row
                .item()
                .and_downcast::<gtk::StringObject>()
                .unwrap()
                .string();
            describe(&c.child().and_downcast::<Label>().unwrap(), &text);
            c.set_sensitive(
                ui.media
                    .borrow()
                    .as_ref()
                    .is_some_and(|m| m.items[idx].available),
            );
            let checked = ui.checked.borrow()[idx];
            c.set_active(checked);
        }
    ));
    all.connect_clicked(cb!(ui, ui.check_all(true)));
    none.connect_clicked(cb!(ui, ui.check_all(false)));
    ui.url.connect_changed(cb!(ui, {
        ui.clear();
        ui.mixed.set_visible(
            parse(&ui.url.text()).is_some_and(|l| l.video.is_some() && l.list.is_some()),
        );
    }));
    ui.mixed.connect_selected_notify(cb!(ui, ui.clear()));
    ui.url.connect_activate(cb!(ui, ui.fetch()));
    fetch.connect_clicked(cb!(ui, ui.fetch()));
    paste.connect_clicked(cb!(ui, {
        let url = ui.url.clone();
        url.clipboard()
            .read_text_async(None::<&gio::Cancellable>, move |r| {
                if let Ok(Some(t)) = r
                    && url.is_sensitive()
                {
                    url.set_text(t.trim())
                }
            });
    }));
    ui.quality.connect_selected_notify(cb!(ui, {
        if ui.quality.selected_item().is_some() && matches!(ui.fmt().as_str(), "MP4" | "WebM") {
            ui.preferred.set(ui.cap())
        }
        ui.info();
    }));
    ui.format
        .connect_selected_notify(cb!(ui, ui.quality_menu()));
    browse.connect_clicked(cb!(ui, {
        let dialog = gtk::FileDialog::builder()
            .title("Choose destination")
            .build();
        dialog.set_initial_folder(Some(&gio::File::for_path(&*ui.dir.borrow())));
        dialog.select_folder(
            Some(&ui.win),
            None::<&gio::Cancellable>,
            glib::clone!(
                #[weak]
                ui,
                move |r| {
                    if let Ok(f) = r
                        && let Some(p) = f.path()
                    {
                        describe(&ui.dest, &p.to_string_lossy());
                        ui.dir.replace(p);
                        ui.save()
                    }
                }
            ),
        );
    }));
    ui.download.connect_clicked(cb!(ui, {
        if let Some(m) = ui.media.borrow().as_ref() {
            let items = m
                .items
                .iter()
                .zip(ui.checked.borrow().iter())
                .filter(|(i, v)| i.available && **v)
                .map(|(i, _)| i.clone())
                .collect();
            ui.start(Job {
                dir: folder(ui.dir.borrow().clone(), m),
                playlist: m.playlist,
                fmt: ui.fmt(),
                cap: ui.cap(),
                items,
            });
        }
    }));
    ui.retry.connect_clicked(cb!(ui, {
        let job = ui.retry_job.borrow().clone();
        if let Some(job) = job {
            ui.start(job)
        }
    }));
    ui.pause.connect_clicked(cb!(ui, {
        if let Some(h) = ui.active.borrow().as_ref() {
            let mut state = h.lock().unwrap();
            state.toggle();
            ui.pause
                .set_label(if state.paused { "Resume" } else { "Pause" });
        }
    }));
    ui.cancel.connect_clicked(cb!(ui, ui.stop()));
    ui.play.connect_clicked(cb!(ui, {
        if let Some(p) = ui.last.borrow().as_ref()
            && let Err(e) = launch("mpv", &["--", &p.to_string_lossy()])
        {
            ui.message(&e, true)
        }
    }));
    ui.open.connect_clicked(cb!(ui, {
        let path = ui
            .last
            .borrow()
            .as_ref()
            .and_then(|p| p.parent().map(PathBuf::from))
            .unwrap_or_else(|| ui.dir.borrow().clone());
        if let Err(e) = fs::create_dir_all(&path)
            .map_err(|e| e.to_string())
            .and_then(|_| {
                if glib::find_program_in_path("zdwm-files").is_some() {
                    launch("zdwm-files", &["--", &path.to_string_lossy()])
                } else {
                    launch(
                        "kitty",
                        &["--class", "zdwm-files", "yazi", &path.to_string_lossy()],
                    )
                }
            })
        {
            ui.message(&e, true)
        }
    }));
    ui.win.connect_close_request(glib::clone!(
        #[weak]
        ui,
        #[upgrade_or]
        glib::Propagation::Proceed,
        move |_| {
            ui.save();
            if ui.active.borrow().is_some() {
                ui.closing.set(true);
                ui.stop();
                glib::Propagation::Stop
            } else {
                glib::Propagation::Proceed
            }
        }
    ));
    ui.win.present();
    glib::timeout_add_local(Duration::from_millis(80), move || {
        for event in rx.try_iter() {
            ui.event(event)
        }
        if ui.win.is_visible() {
            glib::ControlFlow::Continue
        } else {
            glib::ControlFlow::Break
        }
    });
}
fn main() -> glib::ExitCode {
    glib::set_prgname(Some("zdown"));
    glib::set_application_name("zdown");
    let app = gtk::Application::builder()
        .application_id("io.zdwm.zdown")
        .build();
    app.connect_activate(build);
    app.run()
}
