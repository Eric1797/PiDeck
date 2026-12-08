"""HDMI-CEC TV control through one long-lived cec-client process (power state in, commands out)."""

import os
import subprocess
import threading
import time

from .config import load_cfg


# Old libcec build in /opt/libcec-old: the system one has no Raspberry Pi adapter.
CEC = "/opt/libcec-old/cec-client"

# This Sony answers every CEC remote key (user control 0x44) with Feature Abort "Refused",
# from any device type, so only power and input switching are offered.
KEYS = ("on", "off", "pi")

CEC_LOCK = threading.Lock()
cec_proc = None
TV = {"state": None, "since": 0.0, "seen": 0.0}  # "seen": last time the adapter answered; # last known TV power state: "on", "off", or None while unknown


def tv_set(state):
    if state != TV["state"]:
        TV.update(state=state, since=time.time())


def cec_reader(proc):
    """Read cec-client's output (this also keeps its pipe from filling up) and learn the TV's power state."""
    for line in proc.stdout:
        if "power status:" in line:
            TV["seen"] = time.time()
            v = line.split("power status:", 1)[1].strip()
            if v in ("on", "standby"):
                tv_set("on" if v == "on" else "off")


def cec_send(*lines):
    """One long-lived cec-client; opening the adapter takes seconds, so never per command."""
    global cec_proc
    with CEC_LOCK:
        try:
            # the minute poll keeps "seen" fresh; a cec-client that stops answering for 150 s is wedged: replace it
            if cec_proc is not None and cec_proc.poll() is None and time.time() - TV["seen"] > 150:
                cec_proc.kill()
                cec_proc.wait(3)
            if cec_proc is None or cec_proc.poll() is not None:
                TV["seen"] = time.time()
                cec_proc = subprocess.Popen(
                    [CEC, "-d", "1"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=1,
                    stderr=subprocess.DEVNULL, text=True,
                    env={**os.environ, "LD_LIBRARY_PATH": "/opt/libcec-old/lib"})
                threading.Thread(target=cec_reader, args=(cec_proc,), daemon=True).start()
                time.sleep(5)  # shortcut: fixed wait for adapter open, upgrade to reading its "ready" line
            cec_proc.stdin.write("\n".join(lines) + "\n")
            cec_proc.stdin.flush()
            return True
        except OSError:
            cec_proc = None
            return False


def cec_kill():
    """Drop the current cec-client; the next cec_send starts a fresh one."""
    with CEC_LOCK:
        if cec_proc is not None and cec_proc.poll() is None:
            cec_proc.kill()
            cec_proc.wait(3)


def cec_running():
    return cec_proc is not None and cec_proc.poll() is None


def tv_poll():
    """Ask the TV for its power state every minute, so we notice when someone uses the TV's own remote."""
    while True:
        time.sleep(60)
        sb = load_cfg()["standby"]
        if cec_running() or (sb["enabled"] and sb["with_tv"]):
            cec_send("pow 0")  # starts the adapter if the "TV is off" rule needs an answer and nothing has used CEC yet
