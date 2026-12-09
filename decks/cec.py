"""HDMI-CEC TV control through one long-lived cec-client process (power state in, commands out)."""

import os
import subprocess
import sys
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
# "state": last known TV power, "on", "off" or None; "seen": last real answer from the TV (or a fresh cec-client's
# start), "at": last real answer only; "raw": last line cec-client printed, logged when it changes.
TV = {"state": None, "since": 0.0, "seen": 0.0, "at": 0.0, "raw": None}


def tv_set(state):
    if state != TV["state"]:
        TV.update(state=state, since=time.time())


def cec_reader(proc):
    """Read cec-client's output (this also keeps its pipe from filling up) and learn the TV's power state."""
    for line in proc.stdout:
        if "power status:" in line:
            v = line.split("power status:", 1)[1].strip()
            if v != TV["raw"]:
                TV["raw"] = v
                print("cec: TV power status:", v, file=sys.stderr, flush=True)
            # "unknown" means the TV did not answer: it must not count as life, or a broken cec-client is never replaced
            if v == "on" or v.endswith("to on"):
                tv_set("on")
            elif v == "standby" or v.endswith("to standby"):
                tv_set("off")
            else:
                continue
            TV["seen"] = TV["at"] = time.time()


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


def tv_ask(secs=8):
    """Ask the TV its power state now: "on", "off", or None if no answer comes within `secs`."""
    t = time.time()
    cec_send("pow 0")
    for _ in range(secs * 2):
        time.sleep(0.5)
        if TV["at"] > t:
            return TV["state"]
    return None


def tv_standby():
    """Switch the TV off and confirm it from the TV's own answer, retrying on a fresh cec-client.
    "ours" (we switched it off), "already" (it was off), or None (no confirmation)."""
    sent = False
    for i in range(3):
        if i:
            cec_kill()
        state = tv_ask()
        if state == "on":
            # become the active source first: a TV showing another input may ignore <Standby> from a device it isn't showing
            cec_send("as")
            time.sleep(1)
            cec_send("standby 0")
            sent = True
            time.sleep(3)
            state = tv_ask()
        if state == "off":
            return "ours" if sent else "already"
    print("cec: TV did not confirm standby", file=sys.stderr, flush=True)
    return None


def cec_running():
    return cec_proc is not None and cec_proc.poll() is None


def tv_poll():
    """Ask the TV for its power state every minute, so we notice when someone uses the TV's own remote."""
    while True:
        time.sleep(60)
        sb = load_cfg()["standby"]
        if cec_running() or (sb["enabled"] and sb["with_tv"]):
            cec_send("pow 0")  # starts the adapter if the "TV is off" rule needs an answer and nothing has used CEC yet
