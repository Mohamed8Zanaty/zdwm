//! WirePlumber's default-node and mixer signals, with a native PulseAudio fallback.
//! Optional libraries are loaded on demand, so audio packages can be absent.
use crate::ipc::Command;
use crate::osd::{Kind, Reading};
use gio::ffi::{GAsyncReadyCallback, GAsyncResult, GCancellable};
use glib::{prelude::*, translate::*};
use libc::{c_char, c_int, c_void};
use std::{
    cell::{Cell, RefCell},
    ffi::CStr,
    ptr::{NonNull, null, null_mut},
    rc::Rc,
    time::{Duration, Instant},
};

type Wake = Rc<dyn Fn()>;
type Volume = Option<(u32, bool)>;
type Ptr = *mut c_void;

// The successful dlopen stays resident because WirePlumber registers GTypes.
macro_rules! api {
    ($name:ident, [$($library:literal),+], { $($symbol:ident: $ty:ty),+ $(,)? }) => {
        struct $name { $($symbol: $ty),+ }
        impl $name {
            fn load() -> Option<Self> {
                unsafe {
                    let handles = [$(concat!($library, "\0")),+].map(|name| {
                        NonNull::new(libc::dlopen(name.as_ptr().cast(), libc::RTLD_NOW | libc::RTLD_LOCAL))
                    });
                    let close = || {
                        for handle in handles.iter().flatten() {
                            libc::dlclose(handle.as_ptr());
                        }
                    };
                    if handles.iter().any(Option::is_none) {
                        close();
                        return None;
                    }
                    $(
                        let Some($symbol) = handles.iter().flatten().find_map(|handle| {
                            NonNull::new(libc::dlsym(handle.as_ptr(), concat!(stringify!($symbol), "\0").as_ptr().cast()))
                        }) else {
                            close();
                            return None;
                        };
                        let $symbol = std::mem::transmute::<Ptr, $ty>($symbol.as_ptr());
                    )+
                    Some(Self { $($symbol),+ })
                }
            }
        }
    }
}

type GObject = glib::gobject_ffi::GObject;
api!(WpApi, ["libwireplumber-0.5.so.0"], {
    wp_init: unsafe extern "C" fn(c_int),
    wp_core_new: unsafe extern "C" fn(*mut glib::ffi::GMainContext, Ptr, Ptr) -> *mut GObject,
    wp_core_connect: unsafe extern "C" fn(*mut GObject) -> c_int,
    wp_core_disconnect: unsafe extern "C" fn(*mut GObject),
    wp_core_load_component: unsafe extern "C" fn(*mut GObject, *const c_char, *const c_char, Ptr,
        *const c_char, *mut GCancellable, GAsyncReadyCallback, Ptr),
    wp_core_load_component_finish: unsafe extern "C" fn(*mut GObject, *mut GAsyncResult, *mut *mut glib::ffi::GError) -> c_int,
    wp_plugin_find: unsafe extern "C" fn(*mut GObject, *const c_char) -> *mut GObject,
});

thread_local! {
    static WP: Option<WpApi> = WpApi::load().inspect(|api| unsafe {
        (api.wp_init)(3); // Initialize PipeWire and dynamic SPA types.
    });
    static PULSE: Option<PulseApi> = PulseApi::load();
}

struct Plugins {
    nodes: glib::Object,
    mixer: glib::Object,
}

#[derive(Clone, Copy)]
pub struct Device {
    id: u32,
    volume: f64,
    muted: bool,
    source: bool,
}

impl Device {
    pub fn reading(self) -> Reading {
        Reading {
            kind: if self.source {
                Kind::Microphone
            } else {
                Kind::Volume
            },
            value: (self.volume * 100.).round_ties_even() as u32,
            muted: self.muted,
        }
    }

    fn adjusted(mut self, command: Command) -> Self {
        match command {
            Command::Up => self.volume = (self.volume + 0.05).min(1.),
            Command::Down => self.volume = (self.volume - 0.05).max(0.),
            Command::Mute | Command::Mic => self.muted = !self.muted,
            _ => unreachable!(),
        }
        self
    }
}

impl Plugins {
    fn device(&self, source: bool) -> Option<Device> {
        let class = if source { "Audio/Source" } else { "Audio/Sink" };
        let id = self
            .nodes
            .emit_by_name::<u32>("get-default-node", &[&class]);
        if id == 0 || id == u32::MAX {
            return None;
        }
        let value = self
            .mixer
            .emit_by_name::<Option<glib::Variant>>("get-volume", &[&id])?;
        let dict = glib::VariantDict::new(Some(&value));
        Some(Device {
            id,
            source,
            volume: dict.lookup("volume").ok()??,
            muted: dict.lookup("mute").ok()??,
        })
    }

    fn volume(&self) -> Volume {
        let reading = self.device(false)?.reading();
        Some((reading.value, reading.muted))
    }

    fn change(&self, command: Command, device: Device) -> Option<Device> {
        let target = device.adjusted(command);
        let props = glib::VariantDict::new(None);
        if matches!(command, Command::Mute | Command::Mic) {
            props.insert("mute", target.muted);
        } else {
            props.insert("volume", target.volume);
        }
        self.mixer
            .emit_by_name::<bool>("set-volume", &[&device.id, &props.end()])
            .then_some(target)
    }
}

struct WirePlumber {
    core: glib::Object,
    plugins: Rc<RefCell<Option<Plugins>>>,
    open: glib::JoinHandle<()>,
    deadline: Instant,
    failed: Rc<Cell<bool>>,
}

impl WirePlumber {
    fn start(wake: Wake) -> Option<Self> {
        let core: glib::Object = WP.with(|api| unsafe {
            let api = api.as_ref()?;
            let core = (api.wp_core_new)(null_mut(), null_mut(), null_mut());
            let core: glib::Object = (!core.is_null()).then(|| from_glib_full(core))?;
            ((api.wp_core_connect)(core.as_ptr()) != 0).then_some(core)
        })?;
        let plugins = Rc::new(RefCell::new(None));
        let failed = Rc::new(Cell::new(false));
        core.connect_local("disconnected", false, {
            let (failed, wake) = (failed.clone(), wake.clone());
            move |_| {
                failed.set(true);
                wake();
                None
            }
        });
        let open = glib::MainContext::default().spawn_local({
            let (core, plugins, failed) = (core.clone(), plugins.clone(), failed.clone());
            async move {
                *plugins.borrow_mut() = load_plugins(&core, &wake).await;
                if plugins.borrow().is_none() {
                    failed.set(true);
                }
                wake();
            }
        });
        Some(Self {
            core,
            plugins,
            open,
            deadline: Instant::now() + Duration::from_secs(3),
            failed,
        })
    }

    fn failed(&self, now: Instant) -> bool {
        self.failed.get() || (self.plugins.borrow().is_none() && now >= self.deadline)
    }
}

impl Drop for WirePlumber {
    fn drop(&mut self) {
        self.open.abort();
        WP.with(|api| unsafe {
            (api.as_ref().unwrap().wp_core_disconnect)(self.core.as_ptr());
        });
    }
}

async fn load_plugins(core: &glib::Object, wake: &Wake) -> Option<Plugins> {
    let nodes = load_plugin(
        core,
        c"libwireplumber-module-default-nodes-api",
        c"default-nodes-api",
    )
    .await?;
    let mixer = load_plugin(core, c"libwireplumber-module-mixer-api", c"mixer-api").await?;
    unsafe {
        glib::gobject_ffi::g_object_set(
            mixer.as_ptr(),
            c"scale".as_ptr(),
            1 as c_int,
            null::<c_char>(),
        );
    }
    for plugin in [&nodes, &mixer] {
        let wake = wake.clone();
        plugin.connect_local("changed", false, move |_| {
            wake();
            None
        });
    }
    Some(Plugins { nodes, mixer })
}

async fn load_plugin(
    core: &glib::Object,
    module: &'static CStr,
    plugin: &'static CStr,
) -> Option<glib::Object> {
    // GLib takes the callback data until completion, even if the future is cancelled.
    unsafe extern "C" fn loaded(source: *mut GObject, res: *mut GAsyncResult, data: Ptr) {
        let sender = unsafe { Box::from_raw(data.cast::<gio::GioFutureResult<bool>>()) };
        let ok = WP.with(|api| unsafe {
            (api.as_ref().unwrap().wp_core_load_component_finish)(source, res, null_mut()) != 0
        });
        sender.resolve(ok);
    }
    let ok = gio::GioFuture::new(
        core,
        move |core, cancel, sender: gio::GioFutureResult<bool>| {
            WP.with(|api| unsafe {
                (api.as_ref().unwrap().wp_core_load_component)(
                    core.as_ptr(),
                    module.as_ptr(),
                    c"module".as_ptr(),
                    null_mut(),
                    null(),
                    cancel.as_ptr(),
                    Some(loaded),
                    Box::into_raw(Box::new(sender)).cast(),
                );
            });
        },
    )
    .await;
    if !ok {
        return None;
    }
    WP.with(|api| unsafe {
        let ptr = (api.as_ref().unwrap().wp_plugin_find)(core.as_ptr(), plugin.as_ptr());
        (!ptr.is_null()).then(|| from_glib_full(ptr))
    })
}

type PulseNotify = Option<unsafe extern "C" fn(Ptr, Ptr)>;
type PulseSubscribe = Option<unsafe extern "C" fn(Ptr, c_int, u32, Ptr)>;
type PulseSuccess = Option<unsafe extern "C" fn(Ptr, c_int, Ptr)>;
type PulseSink = Option<unsafe extern "C" fn(Ptr, *const SinkInfo, c_int, Ptr)>;

api!(PulseApi, ["libpulse.so.0", "libpulse-mainloop-glib.so.0"], {
    pa_glib_mainloop_new: unsafe extern "C" fn(*mut glib::ffi::GMainContext) -> Ptr,
    pa_glib_mainloop_free: unsafe extern "C" fn(Ptr),
    pa_glib_mainloop_get_api: unsafe extern "C" fn(Ptr) -> Ptr,
    pa_context_new: unsafe extern "C" fn(Ptr, *const c_char) -> Ptr,
    pa_context_unref: unsafe extern "C" fn(Ptr),
    pa_context_connect: unsafe extern "C" fn(Ptr, *const c_char, c_int, Ptr) -> c_int,
    pa_context_disconnect: unsafe extern "C" fn(Ptr),
    pa_context_get_state: unsafe extern "C" fn(Ptr) -> c_int,
    pa_context_set_state_callback: unsafe extern "C" fn(Ptr, PulseNotify, Ptr),
    pa_context_set_subscribe_callback: unsafe extern "C" fn(Ptr, PulseSubscribe, Ptr),
    pa_context_subscribe: unsafe extern "C" fn(Ptr, c_int, PulseSuccess, Ptr) -> Ptr,
    pa_context_get_sink_info_by_name: unsafe extern "C" fn(Ptr, *const c_char, PulseSink, Ptr) -> Ptr,
    pa_context_get_source_info_by_name: unsafe extern "C" fn(Ptr, *const c_char, PulseSink, Ptr) -> Ptr,
    pa_context_set_sink_volume_by_index: unsafe extern "C" fn(Ptr, u32, *const ChannelVolume, PulseSuccess, Ptr) -> Ptr,
    pa_context_set_sink_mute_by_index: unsafe extern "C" fn(Ptr, u32, c_int, PulseSuccess, Ptr) -> Ptr,
    pa_context_set_source_mute_by_index: unsafe extern "C" fn(Ptr, u32, c_int, PulseSuccess, Ptr) -> Ptr,
    pa_operation_unref: unsafe extern "C" fn(Ptr),
});

// The stable libpulse pa_sink_info prefix, through the last field we read.
#[repr(C)]
struct SampleSpec {
    format: c_int,
    rate: u32,
    channels: u8,
}
#[repr(C)]
struct ChannelMap {
    channels: u8,
    positions: [c_int; 32],
}
#[repr(C)]
#[derive(Clone, Copy)]
struct ChannelVolume {
    channels: u8,
    values: [u32; 32],
}
#[repr(C)]
struct SinkInfo {
    name: *const c_char,
    index: u32,
    description: *const c_char,
    sample_spec: SampleSpec,
    channel_map: ChannelMap,
    owner_module: u32,
    volume: ChannelVolume,
    mute: c_int,
}

struct PulseState {
    wake: Wake,
    dirty: Cell<bool>,
    pending: Cell<bool>,
    volume: Cell<Volume>,
    received: Cell<bool>,
    request: Cell<Option<Command>>,
    response: Cell<Option<Reading>>,
    complete: Cell<bool>,
}

struct Pulse {
    context: NonNull<c_void>,
    mainloop: NonNull<c_void>,
    shared: Box<PulseState>,
    deadline: Instant,
    last_query: Cell<Option<Instant>>,
}

impl Pulse {
    fn start(wake: Wake) -> Option<Self> {
        PULSE.with(|api| unsafe {
            let api = api.as_ref()?;
            let mainloop = NonNull::new((api.pa_glib_mainloop_new)(null_mut()))?;
            let context = (api.pa_context_new)(
                (api.pa_glib_mainloop_get_api)(mainloop.as_ptr()),
                c"zdwmd".as_ptr(),
            );
            let Some(context) = NonNull::new(context) else {
                (api.pa_glib_mainloop_free)(mainloop.as_ptr());
                return None;
            };
            let pulse = Self {
                context,
                mainloop,
                shared: Box::new(PulseState {
                    wake,
                    dirty: Cell::new(true),
                    pending: Cell::new(false),
                    volume: Cell::new(None),
                    received: Cell::new(false),
                    request: Cell::new(None),
                    response: Cell::new(None),
                    complete: Cell::new(true),
                }),
                deadline: Instant::now() + Duration::from_secs(3),
                last_query: Cell::new(None),
            };
            let data = pulse.data();
            (api.pa_context_set_state_callback)(context.as_ptr(), Some(pulse_state), data);
            (api.pa_context_set_subscribe_callback)(context.as_ptr(), Some(pulse_event), data);
            // Never autospawn an audio server.
            ((api.pa_context_connect)(context.as_ptr(), null(), 1, null_mut()) == 0)
                .then_some(pulse)
        })
    }

    // Queue a fresh default lookup on this same context. Pulse orders the
    // lookup after previous writes, even when two keys arrive in one frame.
    fn request(&self, command: Command) -> bool {
        PULSE.with(|api| unsafe {
            let api = api.as_ref().unwrap();
            if (api.pa_context_get_state)(self.context.as_ptr()) != 4 {
                return false;
            }
            let op = if command == Command::Mic {
                (api.pa_context_get_source_info_by_name)(
                    self.context.as_ptr(),
                    c"@DEFAULT_SOURCE@".as_ptr(),
                    Some(pulse_control),
                    self.data(),
                )
            } else {
                (api.pa_context_get_sink_info_by_name)(
                    self.context.as_ptr(),
                    c"@DEFAULT_SINK@".as_ptr(),
                    Some(pulse_control),
                    self.data(),
                )
            };
            if op.is_null() {
                return false;
            }
            self.shared.request.set(Some(command));
            self.shared.complete.set(false);
            self.shared.response.set(None);
            (api.pa_operation_unref)(op);
            true
        })
    }

    fn data(&self) -> Ptr {
        (&*self.shared as *const PulseState).cast_mut().cast()
    }

    fn status(&self, now: Instant) -> (bool, Volume) {
        PULSE.with(|api| unsafe {
            let api = api.as_ref().unwrap();
            let context = self.context.as_ptr();
            match (api.pa_context_get_state)(context) {
                4 => {
                    let interval = if self.shared.volume.get().is_some() {
                        30
                    } else {
                        3
                    };
                    let elapsed = self.last_query.get().map(|last| now.duration_since(last));
                    if self.shared.pending.get() {
                        return (
                            elapsed.is_some_and(|time| time >= Duration::from_secs(3)),
                            self.shared.volume.get(),
                        );
                    }
                    if self.shared.dirty.replace(false)
                        || elapsed.is_none_or(|time| time >= Duration::from_secs(interval))
                    {
                        self.last_query.set(Some(now));
                        self.shared.pending.set(true);
                        self.shared.received.set(false);
                        let op = (api.pa_context_get_sink_info_by_name)(
                            context,
                            c"@DEFAULT_SINK@".as_ptr(),
                            Some(pulse_sink),
                            self.data(),
                        );
                        if op.is_null() {
                            self.shared.pending.set(false);
                            self.shared.volume.set(None);
                        } else {
                            (api.pa_operation_unref)(op);
                        }
                    }
                    (false, self.shared.volume.get())
                }
                5 | 6 => (true, None),
                _ => (now >= self.deadline, None),
            }
        })
    }
}

impl Drop for Pulse {
    fn drop(&mut self) {
        PULSE.with(|api| unsafe {
            let api = api.as_ref().unwrap();
            let context = self.context.as_ptr();
            (api.pa_context_set_state_callback)(context, None, null_mut());
            (api.pa_context_set_subscribe_callback)(context, None, null_mut());
            (api.pa_context_disconnect)(context);
            (api.pa_context_unref)(context);
            (api.pa_glib_mainloop_free)(self.mainloop.as_ptr());
        });
    }
}

unsafe extern "C" fn pulse_state(context: Ptr, data: Ptr) {
    let shared = unsafe { &*data.cast::<PulseState>() };
    PULSE.with(|api| unsafe {
        let api = api.as_ref().unwrap();
        if (api.pa_context_get_state)(context) == 4 {
            let op = (api.pa_context_subscribe)(context, 1 | 128 | 512, None, null_mut()); // Sink, server, card
            if !op.is_null() {
                (api.pa_operation_unref)(op);
            }
        }
    });
    (shared.wake)();
}

unsafe extern "C" fn pulse_event(_: Ptr, _: c_int, _: u32, data: Ptr) {
    let shared = unsafe { &*data.cast::<PulseState>() };
    shared.dirty.set(true);
    (shared.wake)();
}

unsafe extern "C" fn pulse_sink(_: Ptr, value: *const SinkInfo, end: c_int, data: Ptr) {
    let shared = unsafe { &*data.cast::<PulseState>() };
    if end != 0 {
        if !shared.received.get() {
            shared.volume.set(None);
        }
        shared.pending.set(false);
        (shared.wake)();
    } else if let Some(value) = unsafe { value.as_ref() } {
        let count = usize::from(value.volume.channels).min(value.volume.values.len());
        if count > 0 {
            let sum: f64 = value.volume.values[..count]
                .iter()
                .map(|n| (f64::from(*n) * 100.0 / 65536.0).round())
                .sum();
            shared.volume.set(Some((
                (sum / count as f64).round_ties_even() as u32,
                value.mute != 0,
            )));
            shared.received.set(true);
        }
    }
}

unsafe extern "C" fn pulse_done(_: Ptr, success: c_int, data: Ptr) {
    let shared = unsafe { &*data.cast::<PulseState>() };
    if success == 0 {
        shared.response.set(None);
    }
    shared.complete.set(true);
    shared.dirty.set(true);
    (shared.wake)();
}

// pa_source_info and pa_sink_info have the same prefix up to and including mute.
unsafe extern "C" fn pulse_control(ctx: Ptr, value: *const SinkInfo, end: c_int, data: Ptr) {
    let shared = unsafe { &*data.cast::<PulseState>() };
    let Some(command) = shared.request.take() else {
        return;
    };
    let Some(value) = (unsafe { value.as_ref() }).filter(|_| end == 0) else {
        shared.complete.set(true);
        return;
    };
    let mut volume = value.volume;
    let count = usize::from(volume.channels);
    if !(1..=32).contains(&count) {
        shared.complete.set(true);
        return;
    }
    let channels = &mut volume.values[..count];
    let toggle = matches!(command, Command::Mic | Command::Mute);
    let muted = (value.mute != 0) ^ toggle;
    if !toggle {
        for v in channels.iter_mut() {
            *v = if command == Command::Up {
                v.saturating_add(3277).min(65536)
            } else {
                v.saturating_sub(3277)
            };
        }
    }
    let sum: f64 = channels
        .iter()
        .map(|v| (*v as f64 * 100. / 65536.).round())
        .sum();
    shared.response.set(Some(Reading {
        kind: if command == Command::Mic {
            Kind::Microphone
        } else {
            Kind::Volume
        },
        value: (sum / count as f64).round_ties_even() as u32,
        muted,
    }));
    PULSE.with(|api| unsafe {
        let api = api.as_ref().unwrap();
        let op = match command {
            Command::Mic => (api.pa_context_set_source_mute_by_index)(
                ctx,
                value.index,
                muted.into(),
                Some(pulse_done),
                data,
            ),
            Command::Mute => (api.pa_context_set_sink_mute_by_index)(
                ctx,
                value.index,
                muted.into(),
                Some(pulse_done),
                data,
            ),
            _ => (api.pa_context_set_sink_volume_by_index)(
                ctx,
                value.index,
                &volume,
                Some(pulse_done),
                data,
            ),
        };
        if op.is_null() {
            pulse_done(ctx, 0, data);
        } else {
            (api.pa_operation_unref)(op);
        }
    });
}

pub enum Change {
    WirePlumber(Device),
    Pulse,
    Unavailable,
    Failed,
}

#[derive(Default)]
pub struct Monitor {
    wp: Option<WirePlumber>,
    pulse: Option<Pulse>,
    wp_retry: Option<Instant>,
    pulse_retry: Option<Instant>,
}

impl Monitor {
    pub fn change(&mut self, command: Command) -> Change {
        if let Some(wp) = self.wp.as_ref().filter(|wp| !wp.failed.get()) {
            let plugins = wp.plugins.borrow();
            if let Some(plugins) = plugins.as_ref()
                && let Some(device) = plugins.device(command == Command::Mic)
            {
                return plugins
                    .change(command, device)
                    .map_or(Change::Failed, Change::WirePlumber);
            }
        }
        if self
            .pulse
            .as_ref()
            .is_some_and(|pulse| pulse.request(command))
        {
            Change::Pulse
        } else {
            Change::Unavailable
        }
    }

    pub fn readback(&self, target: Device) -> Option<Reading> {
        Some(
            self.wp
                .as_ref()?
                .plugins
                .borrow()
                .as_ref()?
                .device(target.source)?
                .reading(),
        )
    }

    pub fn confirmed(&self, target: Device) -> bool {
        let current = self
            .wp
            .as_ref()
            .and_then(|wp| wp.plugins.borrow().as_ref()?.device(target.source));
        current.is_none_or(|now| {
            now.id != target.id
                || (now.muted == target.muted && (now.volume - target.volume).abs() < 0.0001)
        })
    }

    pub fn pulse_result(&self) -> Option<Option<Reading>> {
        let Some(pulse) = self.pulse.as_ref() else {
            return Some(None);
        };
        pulse
            .shared
            .complete
            .get()
            .then(|| pulse.shared.response.take())
    }

    pub fn cancel_pulse(&mut self) {
        // Disconnect before another request can reuse the callback data.
        self.pulse = None;
        self.pulse_retry = None;
    }

    pub fn sample(&mut self, wake: &Wake) -> Volume {
        let now = Instant::now();
        if self.wp.as_ref().is_some_and(|wp| wp.failed(now)) {
            self.wp = None;
            self.wp_retry = Some(now + Duration::from_secs(3));
        }
        if self.wp.is_none() && self.wp_retry.is_none_or(|retry| now >= retry) {
            self.wp = WirePlumber::start(wake.clone());
            self.wp_retry = Some(now + Duration::from_secs(5));
        }
        if let Some(value) = self
            .wp
            .as_ref()
            .and_then(|wp| wp.plugins.borrow().as_ref()?.volume())
        {
            if self.pulse.as_ref().is_some_and(|pulse| {
                pulse.shared.complete.get() && pulse.shared.response.get().is_none()
            }) {
                self.pulse = None;
            }
            self.pulse_retry = None;
            return Some(value);
        }
        if self.pulse.is_none()
            && self
                .wp
                .as_ref()
                .is_some_and(|wp| wp.plugins.borrow().is_none())
        {
            return None;
        }
        if self.pulse.is_none() && self.pulse_retry.is_none_or(|retry| now >= retry) {
            self.pulse = Pulse::start(wake.clone());
            self.pulse_retry = Some(now + Duration::from_secs(5));
        }
        let (failed, value) = self
            .pulse
            .as_ref()
            .map(|pulse| pulse.status(now))
            .unwrap_or_default();
        if failed {
            self.pulse = None;
            self.pulse_retry = Some(now + Duration::from_secs(3));
        }
        value
    }
}

pub fn label(volume: Volume, icons: bool) -> String {
    let (color, icon, text) = match volume {
        None => (8, "󰖁", "—".into()),
        Some((_, true)) => (8, "󰖁", "Muted".into()),
        Some((n, false)) => (
            0,
            if n < 34 {
                "󰕿"
            } else if n < 67 {
                "󰖀"
            } else {
                "󰕾"
            },
            format!("{n}%"),
        ),
    };
    format!("{color}{} {text}", if icons { icon } else { "Vol" })
}

#[cfg(test)]
mod controls_tests {
    use super::*;
    #[test]
    fn steps_limits_and_toggles() {
        let mut d = Device {
            id: 1,
            source: false,
            volume: 0.42,
            muted: false,
        };
        for _ in 0..8 {
            d = d.adjusted(Command::Up);
        }
        assert_eq!(d.reading().value, 82);
        for _ in 0..8 {
            d = d.adjusted(Command::Up);
        }
        assert_eq!(d.reading().value, 100);
        for _ in 0..30 {
            d = d.adjusted(Command::Down);
        }
        assert_eq!(d.reading().value, 0);
        assert!(d.adjusted(Command::Mute).muted);
        assert!(!d.adjusted(Command::Mute).adjusted(Command::Mute).muted);
    }
}
