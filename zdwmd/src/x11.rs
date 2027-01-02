//! The X11 publisher and per-screen backend ownership.
use libc::{c_char, c_int, c_long, c_uint, c_ulong, c_void};
use std::{ffi::CString, ptr::NonNull};

type Display = c_void;
type Window = c_ulong;
type Atom = c_ulong;

#[link(name = "X11")]
unsafe extern "C" {
    fn XOpenDisplay(name: *const c_char) -> *mut Display;
    fn XCloseDisplay(display: *mut Display) -> c_int;
    fn XDefaultRootWindow(display: *mut Display) -> Window;
    fn XCreateSimpleWindow(
        display: *mut Display,
        parent: Window,
        x: c_int,
        y: c_int,
        width: c_uint,
        height: c_uint,
        border: c_uint,
        pixel: c_ulong,
        bg: c_ulong,
    ) -> Window;
    fn XInternAtom(display: *mut Display, name: *const c_char, only: c_int) -> Atom;
    fn XGrabServer(display: *mut Display) -> c_int;
    fn XUngrabServer(display: *mut Display) -> c_int;
    fn XGetSelectionOwner(display: *mut Display, selection: Atom) -> Window;
    fn XSetSelectionOwner(
        display: *mut Display,
        selection: Atom,
        owner: Window,
        time: c_ulong,
    ) -> c_int;
    fn XStoreName(display: *mut Display, window: Window, name: *const c_char) -> c_int;
    fn XSelectInput(display: *mut Display, window: Window, mask: c_long) -> c_int;
    fn XConnectionNumber(display: *mut Display) -> c_int;
    fn XPending(display: *mut Display) -> c_int;
    fn XNextEvent(display: *mut Display, event: *mut Event) -> c_int;
    fn XFlush(display: *mut Display) -> c_int;
    fn XkbLockGroup(display: *mut Display, device: c_uint, group: c_uint) -> c_int;
    fn XkbGetState(display: *mut Display, device: c_uint, state: *mut Keyboard) -> c_int;
    fn XkbQueryExtension(
        display: *mut Display,
        opcode: *mut c_int,
        event: *mut c_int,
        error: *mut c_int,
        major: *mut c_int,
        minor: *mut c_int,
    ) -> c_int;
    fn XkbSelectEventDetails(
        display: *mut Display,
        device: c_uint,
        kind: c_uint,
        bits: c_ulong,
        values: c_ulong,
    ) -> c_int;
}

#[repr(C)]
struct PropertyEvent {
    kind: c_int,
    serial: c_ulong,
    send_event: c_int,
    display: *mut Display,
    window: Window,
    atom: Atom,
    time: c_ulong,
    state: c_int,
}

#[repr(C)]
union Event {
    kind: c_int,
    property: std::mem::ManuallyDrop<PropertyEvent>,
    pad: [c_long; 24],
}

#[repr(C)]
#[derive(Default)]
struct Keyboard {
    group: u8,
    locked_group: u8,
    base_group: u16,
    latched_group: u16,
    modifiers: [u8; 9],
    buttons: u16,
}

pub struct X11 {
    display: NonNull<Display>,
    root: Window,
    reload: Atom,
    xkb_event: c_int,
    previous: String,
    osd: Option<crate::osd::Osd>,
}

pub enum OpenError {
    NoDisplay,
    AlreadyRunning,
}

impl X11 {
    pub fn open() -> Result<Self, OpenError> {
        // The server grab makes the selection check and acquisition atomic,
        // including against the legacy Python backend.
        unsafe {
            let display =
                NonNull::new(XOpenDisplay(std::ptr::null())).ok_or(OpenError::NoDisplay)?;
            let d = display.as_ptr();
            let root = XDefaultRootWindow(d);
            let name = CString::new(format!("_ZDWM_STATUS_BACKEND_{root}")).unwrap();
            let selection = XInternAtom(d, name.as_ptr(), 0);
            let owner = XCreateSimpleWindow(d, root, 0, 0, 1, 1, 0, 0, 0);
            XGrabServer(d);
            let free = XGetSelectionOwner(d, selection) == 0;
            if free {
                XSetSelectionOwner(d, selection, owner, 0);
            }
            XUngrabServer(d);
            XFlush(d);
            if !free {
                XCloseDisplay(d);
                return Err(OpenError::AlreadyRunning);
            }
            let reload = XInternAtom(d, c"_ZDWM_RELOAD".as_ptr(), 0);
            XSelectInput(d, root, 1 << 22); // PropertyChangeMask
            let (mut opcode, mut event, mut error, mut major, mut minor) = (0, 0, 0, 1, 0);
            let xkb_event = if XkbQueryExtension(
                d,
                &mut opcode,
                &mut event,
                &mut error,
                &mut major,
                &mut minor,
            ) != 0
            {
                XkbSelectEventDetails(d, 256, 2, 1 << 4, 1 << 4); // Core keyboard, state, group.
                event
            } else {
                -1
            };
            Ok(Self {
                display,
                root,
                reload,
                xkb_event,
                previous: String::new(),
                osd: None,
            })
        }
    }

    pub fn fd(&self) -> c_int {
        unsafe { XConnectionNumber(self.display.as_ptr()) }
    }

    pub fn keyboard(&self) -> &'static str {
        let mut state = Keyboard::default();
        if unsafe { XkbGetState(self.display.as_ptr(), 256, &mut state) } != 0 {
            "?"
        } else if state.group % 2 == 0 {
            "EN"
        } else {
            "AR"
        }
    }

    pub fn toggle_keyboard(&self) {
        let group = match self.keyboard() {
            "AR" => 0,
            "EN" => 1,
            _ => return,
        };
        unsafe {
            XkbLockGroup(self.display.as_ptr(), 256, group);
            XFlush(self.display.as_ptr());
        }
    }

    pub fn osd_frame(
        &mut self,
        reading: Option<crate::osd::Reading>,
        cfg: &crate::Settings,
        changed: bool,
    ) -> Option<std::time::Duration> {
        if let Some(reading) = reading {
            if self.osd.is_none() {
                self.osd = unsafe { crate::osd::Osd::new(self.display.as_ptr()) };
            }
            self.osd.as_mut()?.show(reading);
        }
        self.osd.as_mut()?.frame(cfg, changed)
    }

    pub fn events(&self) -> (bool, bool, bool) {
        let (mut reload, mut keyboard, mut lost) = (false, false, false);
        let d = self.display.as_ptr();
        unsafe {
            while XPending(d) > 0 {
                let mut event = Event { pad: [0; 24] };
                XNextEvent(d, &mut event);
                match event.kind {
                    28 => reload |= event.property.atom == self.reload,
                    29 => lost = true, // SelectionClear
                    kind if kind == self.xkb_event => keyboard = true,
                    _ => (),
                }
            }
        }
        (reload, keyboard, lost)
    }

    pub fn publish(&mut self, fields: &[String]) {
        let text = format!("ZB1|{}", fields.join("|"));
        if text != self.previous {
            let value = CString::new(text.as_str()).expect("status fields exclude NUL");
            unsafe {
                // XStoreName writes WM_NAME with type STRING, just like xsetroot.
                XStoreName(self.display.as_ptr(), self.root, value.as_ptr());
                XFlush(self.display.as_ptr());
            }
            self.previous = text;
        }
    }
}

impl Drop for X11 {
    fn drop(&mut self) {
        self.osd.take();
        unsafe {
            XCloseDisplay(self.display.as_ptr());
        }
    }
}

#[link(name = "fontconfig")]
unsafe extern "C" {
    fn FcNameParse(name: *const u8) -> *mut c_void;
    fn FcPatternDestroy(pattern: *mut c_void);
    fn FcObjectSetCreate() -> *mut c_void;
    fn FcObjectSetAdd(set: *mut c_void, name: *const c_char) -> c_int;
    fn FcObjectSetDestroy(set: *mut c_void);
    fn FcFontList(config: *mut c_void, pattern: *mut c_void, set: *mut c_void) -> *mut FontSet;
    fn FcFontSetDestroy(set: *mut FontSet);
}

#[repr(C)]
struct FontSet {
    count: c_int,
    capacity: c_int,
    fonts: *mut *mut c_void,
}

pub fn has_font(query: &std::ffi::CStr) -> bool {
    unsafe {
        let pattern = FcNameParse(query.as_ptr().cast());
        let objects = FcObjectSetCreate();
        let found = if pattern.is_null() || objects.is_null() {
            false
        } else {
            FcObjectSetAdd(objects, c"family".as_ptr());
            let fonts = FcFontList(std::ptr::null_mut(), pattern, objects);
            !fonts.is_null() && {
                let found = (*fonts).count > 0;
                FcFontSetDestroy(fonts);
                found
            }
        };
        if !objects.is_null() {
            FcObjectSetDestroy(objects);
        }
        if !pattern.is_null() {
            FcPatternDestroy(pattern);
        }
        found
    }
}
