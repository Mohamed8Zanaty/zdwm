"""Default-device audio shared by the bar, mixer, shortcuts and OSD."""

import os
import re
import select
import shutil
import subprocess as sp
import sys
import time


def run(*args):
    try:
        result = sp.run(
            args,
            env=dict(os.environ, LC_ALL="C", LANGUAGE="C"),
            capture_output=True,
            timeout=2,
            text=True,
            errors="replace",
        )
        if not result.returncode:
            return result.stdout.strip()
    except (OSError, sp.TimeoutExpired):
        pass
    return None


def volume(source=False):
    from decimal import ROUND_HALF_UP, Decimal

    device = "SOURCE" if source else "SINK"
    raw = run("wpctl", "get-volume", f"@DEFAULT_AUDIO_{device}@") or ""
    match = re.fullmatch(r"Volume:\s*(\d+(?:[.,]\d+)?)\s*(\[MUTED\])?", raw)
    if match:
        percent = Decimal(match[1].replace(",", ".")) * 100
        return int(percent.to_integral_value(rounding=ROUND_HALF_UP)), bool(match[2])
    name = f"@DEFAULT_{device}@"
    raw = run("pactl", f"get-{device.lower()}-volume", name) or ""
    channels = re.findall(r"/\s*(\d+)%", raw)
    if channels:
        mute = run("pactl", f"get-{device.lower()}-mute", name)
        if mute in ("Mute: yes", "Mute: no"):
            return round(sum(map(int, channels)) / len(channels)), mute.endswith("yes")
    return None


def label(state, icons=True):
    if state is None:
        return "8" + ("󰖁 " if icons else "") + "—"
    n, muted = state
    icon = "󰖁" if muted else "󰕿" if n < 34 else "󰖀" if n < 67 else "󰕾"
    return ("8" if muted else "0") + (icon + " " if icons else "") + ("Muted" if muted else f"{n}%")


def change(kind, value, source=False):
    device = "SOURCE" if source else "SINK"
    args = ["wpctl", "set-" + kind, f"@DEFAULT_AUDIO_{device}@", value]
    if value.endswith("+"):
        args.extend(["-l", "1.0"])
    if run(*args) is not None:
        return
    if value.endswith(("+", "-")):
        value = value[-1] + value[:-1]
    if run("pactl", f"set-{device.lower()}-{kind}", f"@DEFAULT_{device}@", value) is None:
        raise RuntimeError("Audio unavailable. Check wpctl status and pactl info.")


class Monitor:
    """Coalesce bursts and reread the default sink, including after hotplug."""

    def __init__(self):
        self.children = []
        self.retry = self.refresh = 0
        self.state = None
        self.native = False

    def close(self):
        for child in self.children:
            child.terminate()
            child.wait()
            child.stdout.close()
        self.children.clear()

    def subscribe(self):
        self.native = not (shutil.which("pactl") and run("pactl", "info"))
        # The default sink lives in WirePlumber metadata. pw-mon alone
        # sees node volume changes but misses a switch between existing sinks.
        commands = (
            [["pw-mon", "-N", "-o"], ["pw-metadata", "-n", "default", "-m"]]
            if self.native
            else [["pactl", "subscribe"]]
        )
        for cmd in commands:
            if not shutil.which(cmd[0]):
                continue
            if self.native and shutil.which("stdbuf"):
                cmd = ["stdbuf", "-oL", *cmd]
            self.children.append(
                sp.Popen(
                    cmd,
                    stdout=sp.PIPE,
                    stderr=sp.DEVNULL,
                    env=dict(os.environ, LC_ALL="C", LANGUAGE="C"),
                )
            )

    def events(self, seconds, enabled):
        end = time.monotonic() + seconds
        if not enabled:
            self.close()
            self.retry = self.refresh = 0
            time.sleep(seconds)
            return
        while (now := time.monotonic()) < end:
            if not self.children and now >= self.retry:
                self.retry = now + 5
                self.subscribe()
                self.refresh = 0
            if now >= self.refresh:
                self.state = volume()
                self.refresh = now + (30 if self.children and self.state else 3)
                yield self.state
            delay = max(0, min(end, self.refresh) - time.monotonic())
            if not self.children:
                time.sleep(delay)
                continue
            readable = select.select([child.stdout for child in self.children], [], [], delay)[0]
            if not readable:
                continue
            data = os.read(readable[0].fileno(), 65536)
            if not data:
                self.close()
                self.refresh = 0
                self.retry = time.monotonic() + 3
            elif (
                re.search(rb"Props|default.audio.sink|Audio/Sink|channelVolumes", data)
                if self.native
                else re.search(rb"on (sink|server|card) ", data)
            ):
                self.refresh = min(self.refresh, time.monotonic() + 0.04)


if __name__ == "__main__":
    try:
        change(
            *{
                "vol-up": ("volume", "5%+"),
                "vol-down": ("volume", "5%-"),
                "mute": ("mute", "toggle"),
                "mic": ("mute", "toggle", True),
            }[sys.argv[1]]
        )
    except (RuntimeError, KeyError, IndexError) as e:
        sys.exit(str(e))
