use gtk::{gdk, glib, prelude::*};
use std::{
    ffi::{c_int, c_ulong, c_void},
    fs,
    time::Duration,
};

// dwm honors the X11 dialog hint on first map and centers floating clients.
#[link(name = "X11")]
unsafe extern "C" {
    fn XInternAtom(d: *mut c_void, name: *const libc::c_char, only: c_int) -> c_ulong;
    fn XChangeProperty(
        d: *mut c_void,
        w: c_ulong,
        property: c_ulong,
        ty: c_ulong,
        format: c_int,
        mode: c_int,
        data: *const u8,
        n: c_int,
    ) -> c_int;
    fn gdk_x11_display_get_xdisplay(display: *mut gdk::ffi::GdkDisplay) -> *mut c_void;
    fn gdk_x11_surface_get_xid(surface: *mut gdk::ffi::GdkSurface) -> c_ulong;
}
pub fn setup(window: &gtk::ApplicationWindow) {
    window.connect_realize(|w| {
        if let Some(surface) = w.surface()
            && surface.display().type_().name().contains("X11")
        {
            // Both GDK objects are alive throughout this callback on the GTK thread.
            unsafe {
                let d = gdk_x11_display_get_xdisplay(surface.display().as_ptr());
                let xid = gdk_x11_surface_get_xid(surface.as_ptr());
                let key = XInternAtom(d, c"_NET_WM_WINDOW_TYPE".as_ptr(), 0);
                let dialog = XInternAtom(d, c"_NET_WM_WINDOW_TYPE_DIALOG".as_ptr(), 0);
                XChangeProperty(d, xid, key, 4, 32, 0, (&dialog as *const c_ulong).cast(), 1);
            }
        }
    });
    let css = gtk::CssProvider::new();
    gtk::style_context_add_provider_for_display(
        &gtk::prelude::WidgetExt::display(window),
        &css,
        gtk::STYLE_PROVIDER_PRIORITY_APPLICATION + 1,
    );
    let path = glib::user_config_dir().join("zdwm/generated/status.json");
    let mut previous = None;
    let mut refresh = move || {
        let stamp = fs::metadata(&path).and_then(|m| m.modified()).ok();
        if previous == Some(stamp) {
            return;
        }
        previous = Some(stamp);
        let data: serde_json::Value = fs::read(&path)
            .ok()
            .and_then(|b| serde_json::from_slice(&b).ok())
            .unwrap_or_default();
        let mut style = include_str!("style.css").to_owned();
        for (name, fallback) in [
            ("background", "#0B1412"),
            ("surface", "#111E1B"),
            ("elevated", "#192B25"),
            ("primary", "#34D399"),
            ("text", "#E6F4EF"),
            ("muted", "#A0BDB3"),
            ("border", "#2B433C"),
            ("hover", "#203931"),
            ("error", "#FF889D"),
        ] {
            let val = data["palette"][name]
                .as_str()
                .filter(|s| {
                    s.len() == 7
                        && s.starts_with('#')
                        && s[1..].bytes().all(|c| c.is_ascii_hexdigit())
                })
                .unwrap_or(fallback);
            style = style.replace(&format!("@{name}"), val);
        }
        css.load_from_data(&style);
    };
    refresh();
    glib::timeout_add_local(Duration::from_secs(1), move || {
        refresh();
        glib::ControlFlow::Continue
    });
}
