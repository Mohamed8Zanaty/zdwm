//! Read-only status queries and the existing AutoPower policy's D-Bus operations.
use gio::{DBusCallFlags, DBusConnection, DBusSignalFlags, SignalSubscription};
use glib::variant::{ObjectPath, ToVariant, Variant};
use std::{collections::HashMap, path::Path, rc::Rc};

const PROPS: &str = "org.freedesktop.DBus.Properties";
const DBUS: &str = "org.freedesktop.DBus";
const BUS_PATH: &str = "/org/freedesktop/DBus";
const OBJECTS: &str = "org.freedesktop.DBus.ObjectManager";
const NM: &str = "org.freedesktop.NetworkManager";
const NM_PATH: &str = "/org/freedesktop/NetworkManager";
const WIRELESS: &str = "org.freedesktop.NetworkManager.Device.Wireless";
const ACCESS_POINT: &str = "org.freedesktop.NetworkManager.AccessPoint";
const NOTIFY: &str = "org.freedesktop.Notifications";
const NOTIFY_PATH: &str = "/org/freedesktop/Notifications";
const DUNST: &str = "org.dunstproject.cmd0";
const PLAYER: &str = "org.mpris.MediaPlayer2.Player";
const MPRIS: &str = "org.mpris.MediaPlayer2.";
const MPRIS_PATH: &str = "/org/mpris/MediaPlayer2";
type Properties = HashMap<String, Variant>;
type Interfaces = HashMap<String, Properties>;

#[derive(Debug, Clone, Copy)]
pub enum Indicator {
    Wifi,
    Bluetooth,
    Music,
    Bell,
}

pub struct Bus {
    pub connection: DBusConnection,
    _subscriptions: Vec<SignalSubscription>,
}

impl Bus {
    pub fn new(
        connection: DBusConnection,
        system: bool,
        dirty: impl Fn(Indicator) + 'static,
    ) -> Self {
        connection.set_exit_on_close(false);
        let dirty = Rc::new(dirty);
        let owner = dirty.clone();
        let props = dirty.clone();
        let mut subscriptions = Vec::new();
        subscriptions.push(connection.subscribe_to_signal(
            Some(DBUS),
            Some(DBUS),
            Some("NameOwnerChanged"),
            Some(BUS_PATH),
            None,
            DBusSignalFlags::NONE,
            move |signal| {
                let name = signal.parameters.child_value(0);
                match name.str() {
                    Some(NM) if system => owner(Indicator::Wifi),
                    Some("org.bluez") if system => owner(Indicator::Bluetooth),
                    Some(NOTIFY) if !system => owner(Indicator::Bell),
                    Some(name) if !system && name.starts_with(MPRIS) => owner(Indicator::Music),
                    _ => (),
                }
            },
        ));
        if system {
            subscriptions.push(connection.subscribe_to_signal(
                Some(NM),
                Some(PROPS),
                Some("PropertiesChanged"),
                None,
                None,
                DBusSignalFlags::NONE,
                move |signal| {
                    let interface = signal.parameters.child_value(0);
                    let changes = signal.parameters.child_value(1);
                    let changed = glib::VariantDict::new(Some(&changes));
                    if matches!(interface.str(), Some(WIRELESS))
                        && changed.contains("ActiveAccessPoint")
                        || matches!(interface.str(), Some(ACCESS_POINT)) && changed.contains("Ssid")
                    {
                        props(Indicator::Wifi);
                    }
                },
            ));
            let devices = dirty.clone();
            subscriptions.push(connection.subscribe_to_signal(
                Some(NM),
                Some(NM),
                None,
                Some(NM_PATH),
                None,
                DBusSignalFlags::NONE,
                move |signal| {
                    if matches!(signal.signal_name, "DeviceAdded" | "DeviceRemoved") {
                        devices(Indicator::Wifi);
                    }
                },
            ));
            let bluez = dirty.clone();
            subscriptions.push(connection.subscribe_to_signal(
                Some("org.bluez"),
                Some(PROPS),
                Some("PropertiesChanged"),
                None,
                None,
                DBusSignalFlags::NONE,
                move |signal| {
                    let changes = signal.parameters.child_value(1);
                    let changed = glib::VariantDict::new(Some(&changes));
                    if changed.contains("Connected") || changed.contains("Powered") {
                        bluez(Indicator::Bluetooth);
                    }
                },
            ));
            subscriptions.push(connection.subscribe_to_signal(
                Some("org.bluez"),
                Some(OBJECTS),
                None,
                None,
                None,
                DBusSignalFlags::NONE,
                move |_| dirty(Indicator::Bluetooth),
            ));
        } else {
            subscriptions.push(connection.subscribe_to_signal(
                Some(NOTIFY),
                Some(PROPS),
                Some("PropertiesChanged"),
                Some(NOTIFY_PATH),
                Some(DUNST),
                DBusSignalFlags::NONE,
                move |_| dirty(Indicator::Bell),
            ));
            subscriptions.push(connection.subscribe_to_signal(
                None,
                Some(PROPS),
                Some("PropertiesChanged"),
                Some(MPRIS_PATH),
                Some(PLAYER),
                DBusSignalFlags::NONE,
                move |signal| {
                    let changes = signal.parameters.child_value(1);
                    let changed = glib::VariantDict::new(Some(&changes));
                    if changed.contains("PlaybackStatus") {
                        props(Indicator::Music);
                    }
                },
            ));
        }
        Self {
            connection,
            _subscriptions: subscriptions,
        }
    }
}

async fn call(
    bus: &DBusConnection,
    name: &str,
    path: &str,
    interface: &str,
    method: &str,
    args: Option<&Variant>,
    timeout: i32,
    flags: DBusCallFlags,
) -> Result<Variant, glib::Error> {
    bus.call_future(
        Some(name),
        path,
        interface,
        method,
        args,
        None,
        flags,
        timeout,
    )
    .await
}

async fn query(
    bus: &DBusConnection,
    name: &str,
    path: &str,
    interface: &str,
    method: &str,
    args: Option<&Variant>,
) -> Option<Variant> {
    call(
        bus,
        name,
        path,
        interface,
        method,
        args,
        600,
        DBusCallFlags::NO_AUTO_START,
    )
    .await
    .ok()
}

async fn prop(
    bus: &DBusConnection,
    name: &str,
    path: &str,
    interface: &str,
    key: &str,
) -> Option<Variant> {
    query(
        bus,
        name,
        path,
        PROPS,
        "Get",
        Some(&(interface, key).to_variant()),
    )
    .await?
    .try_child_value(0)?
    .as_variant()
}

fn ssid(bytes: &[u8]) -> String {
    let name = String::from_utf8_lossy(bytes);
    let mut printable = name.chars().filter(|&c| {
        c != '|'
            && (c == ' '
                || unsafe {
                    use glib::ffi::*;
                    g_unichar_isprint(c as u32) != 0
                        && !matches!(
                            g_unichar_type(c as u32),
                            G_UNICODE_SPACE_SEPARATOR
                                | G_UNICODE_LINE_SEPARATOR
                                | G_UNICODE_PARAGRAPH_SEPARATOR
                                | G_UNICODE_PRIVATE_USE
                                | G_UNICODE_FORMAT
                                | G_UNICODE_UNASSIGNED
                        )
                })
    });
    let mut text: String = printable.by_ref().take(12).collect();
    if printable.next().is_some() {
        text.push('…');
    }
    text
}

async fn wifi(bus: &DBusConnection) -> Option<String> {
    let (devices,) = query(bus, NM, NM_PATH, NM, "GetDevices", None)
        .await?
        .get::<(Vec<ObjectPath>,)>()?;
    for device in devices {
        let ap = prop(bus, NM, &device, WIRELESS, "ActiveAccessPoint")
            .await
            .and_then(|value| value.get::<ObjectPath>());
        if let Some(ap) = ap.filter(|path| path.as_str() != "/") {
            let bytes: Vec<u8> = prop(bus, NM, &ap, ACCESS_POINT, "Ssid").await?.get()?;
            let name = ssid(&bytes);
            if !name.is_empty() {
                return Some(format!("3 {name}"));
            }
        }
    }
    None
}

async fn bluetooth(bus: &DBusConnection) -> Option<String> {
    let (objects,) = query(bus, "org.bluez", "/", OBJECTS, "GetManagedObjects", None)
        .await?
        .get::<(HashMap<ObjectPath, Interfaces>,)>()?;
    let has = |interface, key| {
        objects.values().any(|ifs| {
            ifs.get(interface)
                .and_then(|props| props.get(key))
                .and_then(Variant::get::<bool>)
                == Some(true)
        })
    };
    if has("org.bluez.Device1", "Connected") {
        Some("4 •".into())
    } else if has("org.bluez.Adapter1", "Powered") {
        Some("4".into())
    } else {
        None
    }
}

async fn bell(bus: &DBusConnection) -> Option<String> {
    let props = query(
        bus,
        NOTIFY,
        NOTIFY_PATH,
        PROPS,
        "GetAll",
        Some(&(DUNST,).to_variant()),
    )
    .await
    .and_then(|value| value.get::<(Properties,)>())
    .map(|(props,)| props)
    .unwrap_or_default();
    let quiet: bool = match props.get("paused").and_then(Variant::get) {
        Some(quiet) => quiet,
        None => prop(bus, NOTIFY, NOTIFY_PATH, DUNST, "paused")
            .await?
            .get()?,
    };
    let key = if quiet {
        "waitingLength"
    } else {
        "historyLength"
    };
    let count = match props.get(key) {
        Some(count) => Some(count.clone()),
        None => prop(bus, NOTIFY, NOTIFY_PATH, DUNST, key).await,
    };
    let n = count
        .and_then(|v| v.get::<u32>().map(u64::from).or_else(|| v.get::<u64>()))
        .unwrap_or(0);
    let mut block = String::from(if quiet {
        "5"
    } else if n > 0 {
        "0"
    } else {
        "8"
    });
    if n >= 100 {
        block.push_str(" 99+");
    } else if n > 0 {
        block.push_str(&format!(" {n}"));
    }
    Some(block)
}

async fn players(bus: &DBusConnection) -> Option<Vec<String>> {
    const PLAYERCTLD: &str = "org.mpris.MediaPlayer2.playerctld";
    let (mut names,) = query(bus, DBUS, BUS_PATH, DBUS, "ListNames", None)
        .await?
        .get::<(Vec<String>,)>()?;
    names.retain(|name| name.starts_with(MPRIS));
    // Match playerctl's order, including its optional recent-player service.
    if names.iter().any(|name| name == PLAYERCTLD) {
        names.retain(|name| name != PLAYERCTLD);
        if let Some(order) = prop(
            bus,
            PLAYERCTLD,
            MPRIS_PATH,
            "com.github.altdesktop.playerctld",
            "PlayerNames",
        )
        .await
        .and_then(|v| v.get::<Vec<String>>())
        {
            names.sort_by_key(|name| {
                order
                    .iter()
                    .position(|entry| entry == name)
                    .unwrap_or(usize::MAX)
            });
            return Some(names);
        }
    }
    names.sort_unstable();
    Some(names)
}

async fn selected(bus: &DBusConnection, state: &Path) -> Option<(String, String)> {
    let pin = crate::system::read(state.join("music-player"));
    let mut first = None;
    let mut playing = None;
    for name in players(bus).await? {
        let Some(status) = prop(bus, &name, MPRIS_PATH, PLAYER, "PlaybackStatus")
            .await
            .and_then(|value| value.get::<String>())
        else {
            continue;
        };
        if name.strip_prefix(MPRIS) == Some(&pin) {
            return Some((name, status));
        }
        if status == "Playing" {
            playing.get_or_insert((name, status));
        } else {
            first.get_or_insert((name, status));
        }
    }
    playing.or(first)
}

async fn music(bus: &DBusConnection, state: &Path) -> Option<String> {
    let (_, status) = selected(bus, state).await?;
    Some(
        match status.as_str() {
            "Playing" => "0",
            "Paused" => "5",
            _ => "8",
        }
        .into(),
    )
}

pub async fn playback(
    bus: &DBusConnection,
    state: &Path,
    action: crate::ipc::Playback,
    panel: bool,
) -> Option<()> {
    use crate::ipc::Playback::*;
    let name = if panel {
        selected(bus, state).await?.0
    } else {
        players(bus).await?.into_iter().next()?
    };
    let method = match action {
        Toggle => "PlayPause",
        Play => "Play",
        Pause => "Pause",
        Stop => "Stop",
        Next => "Next",
        Previous => "Previous",
        Back | Forward => "Seek",
    };
    let args = match action {
        Back => Some((-10_000_000i64,).to_variant()),
        Forward => Some((10_000_000i64,).to_variant()),
        _ => None,
    };
    query(bus, &name, MPRIS_PATH, PLAYER, method, args.as_ref()).await?;
    Some(())
}

pub async fn toggle_quiet(bus: &DBusConnection) -> Option<()> {
    let paused: bool = prop(bus, NOTIFY, NOTIFY_PATH, DUNST, "paused")
        .await?
        .get()?;
    let args = (DUNST, "paused", (!paused).to_variant()).to_variant();
    query(bus, NOTIFY, NOTIFY_PATH, PROPS, "Set", Some(&args)).await?;
    Some(())
}

impl Indicator {
    pub fn fallback(self) -> &'static str {
        match self {
            Self::Wifi => "8 off",
            Self::Bluetooth => "8",
            Self::Music => "8",
            Self::Bell => "8 ?",
        }
    }

    pub async fn read(self, connection: Option<&DBusConnection>, state: &Path) -> String {
        let value = if let Some(connection) = connection {
            match self {
                Self::Wifi => wifi(connection).await,
                Self::Bluetooth => bluetooth(connection).await,
                Self::Music => music(connection, state).await,
                Self::Bell => bell(connection).await,
            }
        } else {
            None
        };
        value.unwrap_or_else(|| self.fallback().into())
    }
}

pub async fn notify(
    bus: Option<&DBusConnection>,
    title: &str,
    message: &str,
    critical: bool,
) -> bool {
    let Some(bus) = bus else { return false };
    let hints = HashMap::from([("urgency", (if critical { 2u8 } else { 1u8 }).to_variant())]);
    let message = glib::markup_escape_text(message);
    let args = (
        "Emerald",
        0u32,
        "",
        title,
        message.as_str(),
        Vec::<String>::new(),
        hints,
        -1i32,
    );
    call(
        bus,
        NOTIFY,
        NOTIFY_PATH,
        NOTIFY,
        "Notify",
        Some(&args.to_variant()),
        2000,
        DBusCallFlags::NONE,
    )
    .await
    .is_ok()
}

pub async fn active_profile(
    bus: Option<&DBusConnection>,
    name: &str,
    path: &str,
) -> Result<String, String> {
    let bus = bus.ok_or("System D-Bus unavailable")?;
    let value = call(
        bus,
        name,
        path,
        PROPS,
        "Get",
        Some(&(name, "ActiveProfile").to_variant()),
        3500,
        DBusCallFlags::NONE,
    )
    .await
    .map_err(|e| e.to_string())?;
    value
        .try_child_value(0)
        .and_then(|value| value.as_variant())
        .and_then(|v| v.get::<String>())
        .ok_or("Invalid power profile".into())
}

pub async fn power_profile(
    bus: Option<&DBusConnection>,
) -> Result<(&'static str, &'static str, String), String> {
    let new = (
        "org.freedesktop.UPower.PowerProfiles",
        "/org/freedesktop/UPower/PowerProfiles",
    );
    let old = ("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles");
    match active_profile(bus, new.0, new.1).await {
        Ok(active) => Ok((new.0, new.1, active)),
        Err(err) => active_profile(bus, old.0, old.1)
            .await
            .map(|active| (old.0, old.1, active))
            .map_err(|_| err),
    }
}

pub async fn set_profile(
    bus: Option<&DBusConnection>,
    name: &str,
    path: &str,
    target: &str,
) -> Result<(), String> {
    let bus = bus.ok_or("System D-Bus unavailable")?;
    call(
        bus,
        name,
        path,
        PROPS,
        "Set",
        Some(&(name, "ActiveProfile", target.to_variant()).to_variant()),
        3500,
        DBusCallFlags::NONE,
    )
    .await
    .map(|_| ())
    .map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ssid_is_printable_and_truncated_by_character() {
        assert_eq!(ssid("شبكة|\n test".as_bytes()), "شبكة test");
        assert_eq!(ssid("abcdefghijklم".as_bytes()), "abcdefghijkl…");
        assert_eq!(ssid("hello\u{00a0}world".as_bytes()), "helloworld");
    }
}
