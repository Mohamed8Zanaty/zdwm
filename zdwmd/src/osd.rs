//! Reusable, click-through X11 notification with the Emerald Cairo/Pango artwork.
use cairo::{Context, LineCap, LineJoin, Operator, Surface};
use glib::translate::{ToGlibPtr, from_glib_full};
use libc::{c_int, c_ulong, c_void};
use pango::{FontDescription, Layout};
use serde_json::Value;
use std::{
    f64::consts::{PI, TAU},
    ptr::NonNull,
    time::{Duration, Instant},
};

type Popup = *mut c_void;
unsafe extern "C" {
    fn popup_new(
        d: *mut c_void,
        w: c_int,
        h: c_int,
        surface: *mut *mut cairo::ffi::cairo_surface_t,
    ) -> Popup;
    fn popup_position(p: Popup, scale: c_int);
    fn popup_present(p: Popup, opacity: c_ulong, redraw: c_int, show: c_int);
    fn popup_hide(p: Popup);
    fn popup_free(p: Popup);
    fn pango_cairo_create_layout(ctx: *mut cairo::ffi::cairo_t) -> *mut pango::ffi::PangoLayout;
    fn pango_cairo_show_layout(ctx: *mut cairo::ffi::cairo_t, item: *mut pango::ffi::PangoLayout);
}

#[derive(Clone, Copy, PartialEq)]
pub enum Kind {
    Volume,
    Microphone,
    Brightness,
}

#[derive(Clone, Copy, PartialEq)]
pub struct Reading {
    pub kind: Kind,
    pub value: u32,
    pub muted: bool,
}

struct Window(NonNull<c_void>);
impl Drop for Window {
    fn drop(&mut self) {
        unsafe { popup_free(self.0.as_ptr()) }
    }
}

pub struct Osd {
    ctx: Context,
    title: Layout,
    label: Layout,
    window: Window,
    scale: i32,
    reading: Option<Reading>,
    level: f64,
    end: Instant,
    next_frame: Instant,
    dirty: bool,
    raise: bool,
}

const FADE: Duration = Duration::from_millis(140);
const FRAME: Duration = Duration::from_millis(16);

impl Osd {
    // Owned by X11 and dropped before its connection is closed.
    pub unsafe fn new(display: *mut c_void) -> Option<Self> {
        let scale = std::env::var("GDK_SCALE")
            .ok()
            .and_then(|s| s.parse::<i32>().ok())
            .unwrap_or(1)
            .clamp(1, 8);
        let mut raw = std::ptr::null_mut();
        let window = Window(NonNull::new(unsafe {
            popup_new(display, 360 * scale, 84 * scale, &mut raw)
        })?);
        let surface = unsafe { Surface::from_raw_full(raw) }.ok()?;
        surface.set_device_scale(scale as f64, scale as f64);
        let ctx = Context::new(&surface).ok()?;
        let layout = || unsafe { from_glib_full(pango_cairo_create_layout(ctx.to_raw_none())) };
        Some(Self {
            title: layout(),
            label: layout(),
            ctx,
            window,
            scale,
            reading: None,
            level: 0.,
            end: Instant::now(),
            next_frame: Instant::now(),
            dirty: true,
            raise: false,
        })
    }

    pub fn show(&mut self, reading: Reading) {
        if self.reading.is_none_or(|old| old.kind != reading.kind) {
            self.level = 0.;
        }
        self.dirty |= self.reading != Some(reading);
        self.reading = Some(reading);
        self.raise = true;
        self.end = Instant::now() + Duration::from_millis(1250);
    }

    pub fn frame(&mut self, cfg: &crate::Settings, theme_changed: bool) -> Option<Duration> {
        let reading = self.reading?;
        let now = Instant::now();
        let left = self.end.saturating_duration_since(now);
        let p = self.window.0.as_ptr();
        if left.is_zero() {
            unsafe { popup_hide(p) };
            self.reading = None;
            return None;
        }
        // Bursts can complete faster than a frame. Keep the latest reading
        // and deadline, while advancing the animation at its original rate.
        if self.raise && !theme_changed && now < self.next_frame {
            return Some(self.next_frame - now);
        }
        self.next_frame = now + FRAME;
        if self.raise {
            unsafe { popup_position(p, self.scale) };
        }
        let target = if reading.muted {
            0.
        } else {
            reading.value.min(100) as f64
        };
        let redraw = self.dirty || theme_changed || self.level != target;
        if redraw {
            self.level += 0.31 * (target - self.level);
            if cfg.reduced_motion || (self.level - target).abs() < 0.25 {
                self.level = target;
            }
            if self.dirty || theme_changed {
                configure(&self.title, &cfg.typography, "title");
                configure(&self.label, &cfg.typography, "button");
                self.title.set_text(match reading.kind {
                    Kind::Volume => "Volume",
                    Kind::Microphone => "Microphone",
                    Kind::Brightness => "Brightness",
                });
                self.label.set_text(&if reading.muted {
                    "MUTED".into()
                } else {
                    format!("{}%", reading.value)
                });
            }
            if let Err(err) = self.draw(reading, &cfg.palette) {
                eprintln!("OSD draw failed: {err}");
                unsafe { popup_hide(p) };
                self.reading = None;
                return None;
            }
            self.ctx.target().flush();
        }
        let alpha = (left.as_secs_f64() / FADE.as_secs_f64()).min(1.);
        unsafe {
            popup_present(
                p,
                (alpha * u32::MAX as f64) as c_ulong,
                redraw.into(),
                self.raise.into(),
            )
        };
        self.dirty = false;
        self.raise = false;
        Some(if self.level == target && left > FADE {
            left - FADE
        } else {
            FRAME.min(left)
        })
    }

    fn draw(&self, reading: Reading, palette: &Value) -> Result<(), cairo::Error> {
        let ctx = &self.ctx;
        let color = |role: &str, default: u32| {
            let rgb = palette[role]
                .as_str()
                .and_then(|s| u32::from_str_radix(s.trim_start_matches('#'), 16).ok())
                .unwrap_or(default);
            let channel = |shift: u32| ((rgb >> shift) & 255) as f64 / 255.;
            ctx.set_source_rgb(channel(16), channel(8), channel(0));
        };
        let rounded = |x: f64, y: f64, w: f64, h: f64, radius: f64| {
            let r = radius.min(w / 2.).min(h / 2.);
            ctx.new_path();
            for (i, (a, b)) in [
                (x + w - r, y + r),
                (x + w - r, y + h - r),
                (x + r, y + h - r),
                (x + r, y + r),
            ]
            .into_iter()
            .enumerate()
            {
                ctx.arc(a, b, r, (i as f64 - 1.) * PI / 2., i as f64 * PI / 2.);
            }
            ctx.close_path();
            ctx.fill()
        };
        let line = |points: &[(f64, f64)]| {
            ctx.move_to(points[0].0, points[0].1);
            for &(x, y) in &points[1..] {
                ctx.line_to(x, y);
            }
            ctx.stroke()
        };
        let mute = reading.muted;
        let accent = || {
            if mute {
                color("error", 0xff8096)
            } else {
                color("primary", 0x00dfa2)
            }
        };
        ctx.set_operator(Operator::Source);
        ctx.set_source_rgba(0., 0., 0., 0.);
        ctx.paint()?;
        ctx.set_operator(Operator::Over);
        if mute {
            color("error", 0x69323e)
        } else {
            color("border", 0x18644e)
        }
        rounded(0., 0., 360., 84., 17.)?;
        color("surface", 0x080f0e);
        rounded(1., 1., 358., 82., 16.)?;
        if mute {
            color("elevated", 0x351d25)
        } else {
            color("selection", 0x0b3027)
        }
        rounded(16., 16., 52., 52., 13.)?;
        ctx.set_line_cap(LineCap::Round);
        ctx.set_line_join(LineJoin::Round);
        ctx.set_line_width(2.3);
        accent();
        match reading.kind {
            Kind::Brightness => {
                ctx.arc(42., 42., 6.5, 0., TAU);
                ctx.stroke()?;
                for i in 0..8 {
                    let a = i as f64 * PI / 4.;
                    line(&[10.5, 13.5].map(|r| (42. + r * a.cos(), 42. + r * a.sin())))?;
                }
            }
            Kind::Microphone => {
                rounded(37.5, 29., 9., 16., 4.5)?;
                ctx.arc(42., 41., 8.5, 0., PI);
                ctx.stroke()?;
                line(&[(42., 50.), (42., 54.)])?;
                line(&[(38., 54.), (46., 54.)])?;
                if mute {
                    line(&[(31., 53.), (53., 31.)])?;
                }
            }
            Kind::Volume => {
                line(&[
                    (30., 38.),
                    (35., 38.),
                    (41., 32.),
                    (41., 52.),
                    (35., 46.),
                    (30., 46.),
                    (30., 38.),
                ])?;
                if mute {
                    line(&[(46., 39.), (53., 46.)])?;
                    line(&[(46., 46.), (53., 39.)])?;
                } else {
                    for r in [7., 12.] {
                        ctx.arc(41., 42., r, -0.73, 0.73);
                        ctx.stroke()?;
                    }
                }
            }
        }
        let (tw, th) = self.title.pixel_size();
        let (lw, lh) = self.label.pixel_size();
        let scale = 1f64
            .min(239. / (tw + lw) as f64)
            .min(34. / th.max(lh) as f64);
        let text = |layout: &Layout, x, height| {
            ctx.save()?;
            ctx.translate(x, 30. - height as f64 * scale / 2.);
            ctx.scale(scale, scale);
            ctx.move_to(0., 0.);
            unsafe {
                pango_cairo_show_layout(ctx.to_raw_none(), layout.to_glib_none().0);
            }
            ctx.restore()
        };
        color("text", 0xe2f4ee);
        text(&self.title, 85., th)?;
        accent();
        text(&self.label, 340. - lw as f64 * scale, lh)?;
        color("border", 0x20352f);
        rounded(85., 51., 255., 7., 3.5)?;
        if self.level > 0. {
            accent();
            rounded(85., 51., 255. * self.level / 100., 7., 3.5)?;
        }
        Ok(())
    }
}

fn configure(layout: &Layout, fonts: &Value, role: &str) {
    let families = fonts["families"]
        .as_array()
        .map(|names| {
            names
                .iter()
                .filter_map(Value::as_str)
                .collect::<Vec<_>>()
                .join(",")
        })
        .unwrap_or_else(|| {
            "JetBrains Mono,Noto Sans Arabic,JetBrainsMono Nerd Font,Symbols Nerd Font Mono".into()
        });
    let (weight, size) = if role == "title" {
        ("SemiBold", 17)
    } else {
        ("Medium", 15)
    };
    let weight = fonts[role]["weight"].as_str().unwrap_or(weight);
    let size = fonts[role]["px"].as_u64().unwrap_or(size);
    layout.set_font_description(Some(&FontDescription::from_string(&format!(
        "{families} {weight} {size}px"
    ))));
}
