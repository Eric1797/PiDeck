"""Low-power sleep (display signal off, slow CPU, LEDs off) and waking up again; TV remote commands."""

import glob
import json
import os
import re
import subprocess
import sys
import time

from .cec import TV, cec_kill, cec_send, tv_set
from .config import BASE, CTRL, night_active, write_json


def remote(key):
    if key in ("on", "pi"):
        wake(1800)  # the TV is wanted, so leave standby: HDMI must be on to talk to it and show anything
    tv_set("off" if key == "off" else "on")
    if key == "on":
        return cec_send("on 0", "as")
    if key == "off":
        return cec_send("standby 0")
    return cec_send("as")  # "pi": make the Pi the active HDMI source


# A Pi 2B has no suspend mode and no clock to wake itself, so this is a light sleep: display signal off, slowest CPU
# clock, LEDs off, background jobs paused. The web page and the TV schedule keep working.
SB = {"on": False, "why": None}

SB_SAVED = BASE + "/standby_saved.json"  # what to restore on wake; survives a service restart while asleep
SYS_GOV = "/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"


def sysr(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def sysw(path, val):
    try:
        with open(path, "w") as f:
            f.write(val)
    except OSError:
        pass


def hdmi(on):
    try:
        subprocess.run(["vcgencmd", "display_power", "1" if on else "0"], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


def standby_enter(hdmi_off, why=None):
    if why == "time" and TV["state"] != "off":
        # Cutting the HDMI signal alone leaves the TV on ("no signal"), so tell it to power down first and give
        # the command time to go out before the signal disappears.
        # cec-client can be dead or wedged by night, so confirm the TV answers "standby" and retry on a fresh process.
        for i in range(3):
            if i:
                cec_kill()
            cec_send("standby 0")
            time.sleep(3)
            cec_send("pow 0")
            for _ in range(8):
                if TV["state"] == "off":
                    break
                time.sleep(1)
            if TV["state"] == "off":
                break
        else:
            print("standby: TV did not confirm off", file=sys.stderr, flush=True)
        SB["tv_by_us"] = True
    saved = {"gov": sysr(SYS_GOV), "leds": {}}
    for led in glob.glob("/sys/class/leds/*"):
        m = re.search(r"\[(.+?)\]", sysr(led + "/trigger") or "")
        if m:
            saved["leds"][led] = m.group(1)
            sysw(led + "/trigger", "none")
            sysw(led + "/brightness", "0")
    write_json(SB_SAVED, saved)
    sysw(SYS_GOV, "powersave")
    if hdmi_off:
        hdmi(False)
    SB["on"] = True


def standby_exit():
    hdmi(True)
    try:
        with open(SB_SAVED) as f:
            saved = json.load(f)
        os.remove(SB_SAVED)
    except (OSError, ValueError):
        saved = {"gov": "schedutil", "leds": {}}
    sysw(SYS_GOV, saved.get("gov") or "schedutil")
    for led, trig in saved["leds"].items():
        sysw(led + "/trigger", trig)
    SB["on"] = False
    if SB.pop("tv_by_us", False):  # we switched the TV off for the night: bring it back
        tv_set("on")
        cec_send("on 0", "as")


def standby_why(cfg, now):
    """'time' (inside the sleep window), 'tv' (the TV has been off for 2 minutes) or None (stay awake)."""
    sb = cfg["standby"]
    if not sb["enabled"] or time.time() < CTRL["wake_until"]:  # "enabled" is the master switch
        return None
    if sb["by_time"] and night_active(now, {**sb, "enabled": True}):  # same from / to shape as night dimming
        return "time"
    # not when we turned the TV off ourselves for the night, or the sleep would never end with the window
    if sb["with_tv"] and TV["state"] == "off" and not SB.get("tv_by_us") and time.time() - TV["since"] > 120:
        return "tv"
    return None


def wake(secs):
    """Stay awake for `secs` seconds, whatever the schedule says."""
    CTRL["wake_until"] = time.time() + secs
    if SB["on"]:
        hdmi(True)  # at once; the main loop restores the rest within a few seconds
