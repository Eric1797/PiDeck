"""castpi engine: YouTube lookup (yt-dlp, kept warm) + GStreamer playback to /dev/fb0, driven by receiver.mjs.

stdin: one JSON command per line  {"cmd": "play", "id": "...", "pos": 0} | pause | resume | seek {pos} | volume {level, muted} | stop
stdout: one JSON event per line   {"ev": "playing"|"paused"|"ended"|"rejected"|"error"|"pos", ...}

Video is H.264 only, decoded by the VideoCore (v4l2h264dec) and scaled by its ISP (v4l2convert): no software
video decoder is in the pipeline, so other codecs cannot play. Audio is AAC (cheap software decode).
"""

import json
import os
import struct
import subprocess
import sys
import threading
import time
import http.client
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, "/opt/castpi/venv/lib/python3.11/site-packages")  # yt-dlp lives in the venv; gi in system python

import gi  # noqa: E402

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402
import yt_dlp  # noqa: E402
from yt_dlp.extractor.youtube.jsc._builtin.ejs import EJSBaseJCP  # noqa: E402

from yt_dlp.extractor.youtube.jsc._builtin.node import NodeJCP  # noqa: E402
from yt_dlp.extractor.youtube._video import YoutubeIE  # noqa: E402
import yt_dlp_ejs  # noqa: E402

# Cache YouTube's preprocessed player JS on disk: preprocessing it takes ~30 s on a Pi 2B.
EJSBaseJCP._ENABLE_PREPROCESSED_PLAYER_CACHE = True

# Send yt-dlp's JS challenges to one long-lived node (jsc-server.cjs) that keeps the compiled player,
# instead of a new node per video that re-compiles it (~25 s per lookup on a Pi 2B).
SOLVER_DIR = os.path.join(os.path.dirname(yt_dlp_ejs.__file__), "yt", "solver")
JSC = subprocess.Popen(
    ["/opt/castpi/node/bin/node", "--experimental-permission", "--no-warnings=ExperimentalWarning",
     f"--allow-fs-read={SOLVER_DIR}/*", "--allow-fs-read=/opt/castpi/jsc-server.cjs",
     "/opt/castpi/jsc-server.cjs", SOLVER_DIR],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)


def _jsc_request(self, player, preprocessed, requests):
    reqs = [{"type": r.type.value, "challenges": r.input.challenges} for r in requests]
    if preprocessed:
        return json.dumps({"type": "preprocessed", "preprocessed_player": player, "requests": reqs})
    return json.dumps({"type": "player", "player": player, "requests": reqs, "output_preprocessed": True})


def _jsc_run(self, request):
    JSC.stdin.write(request + "\n")  # json.dumps output has no raw newlines: one line per request
    JSC.stdin.flush()
    return JSC.stdout.readline()


EJSBaseJCP._construct_stdin = _jsc_request
NodeJCP._run_js_runtime = _jsc_run

_player_responses = YoutubeIE._extract_player_responses


def _no_captions(self, *args, **kwargs):
    """Drop caption tracks before yt-dlp builds its subtitle list: we never show subtitles, and building
    that list (thousands of URL rewrites) took ~4 s of a ~7 s lookup on a Pi 2B."""
    responses, player_url = _player_responses(self, *args, **kwargs)
    for r in responses:
        r.pop("captions", None)
    return responses, player_url


YoutubeIE._extract_player_responses = _no_captions

FMT = "bv[vcodec^=avc1][fps<=30][height<=720]+ba[acodec^=mp4a]/b[vcodec^=avc1][acodec^=mp4a][fps<=30][height<=720]"
YDL = yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noprogress": True, "format": FMT,
                       "js_runtimes": {"node": {}}, "extractor_args": {"youtube": {"skip": ["hls", "dash"]}}})
YDL_LOCK = threading.Lock()  # YoutubeDL is not thread-safe
FB = "/dev/fb0"
READY = "/run/castpi.ready"  # see decks/cast.py castpi_ready()


def fb_geometry():
    g = "/sys/class/graphics/fb0/"
    w, h = map(int, open(g + "virtual_size").read().strip().split(","))
    return w, h, int(open(g + "stride").read())


W, H, STRIDE = fb_geometry()


def font(size, bold=False, name=None):
    name = name or ("Roboto-Bold.ttf" if bold else "Roboto-Medium.ttf")
    for root, _, files in os.walk("/usr/share/fonts"):
        if name in files:
            return ImageFont.truetype(os.path.join(root, name), size)
    return ImageFont.load_default()


BG = "#0f0f0f"
SPIN = 56  # spinner box, px
SPIN_X, SPIN_Y = W // 2 - SPIN // 2, H // 2 + 95  # top-left of the spinner on screen


def make_splash():
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    # YouTube wordmark, light version for a dark background: red play button + "YouTube"
    word = font(74, name="RobotoCondensed-Bold.ttf")
    bw, bh, gap = 104, 73, 10
    tw = d.textlength("YouTube", font=word)
    x0, cy = (W - (bw + gap + tw)) // 2, H // 2 - 70
    d.rounded_rectangle((x0, cy - bh // 2, x0 + bw, cy + bh // 2), 18, fill="#ff0000")
    tx = x0 + bw // 2 - 12
    d.polygon([(tx, cy - 18), (tx, cy + 18), (tx + 30, cy)], fill="white")
    d.text((x0 + bw + gap, cy), "YouTube", font=word, fill="white", anchor="lm")
    d.text((W // 2, cy + 85), "Casting…", font=font(24, True), fill="white", anchor="mm")
    d.text((W // 2, cy + 118), "Loading video", font=font(18), fill="#aaaaaa", anchor="mm")
    return im.convert("RGBA").tobytes("raw", "BGRA", STRIDE, 1)


def make_spinner(frames=12):
    """Rotating arc on a dark disc (so it also reads on top of a paused video frame), as raw BGRA rows."""
    out = []
    for i in range(frames):
        im = Image.new("RGB", (SPIN, SPIN), BG)
        d = ImageDraw.Draw(im)
        d.ellipse((0, 0, SPIN - 1, SPIN - 1), fill="#222222")
        box = (8, 8, SPIN - 9, SPIN - 9)
        d.arc(box, 0, 360, fill="#444444", width=5)
        start = i * 360 // frames
        d.arc(box, start, start + 100, fill="#ff0033", width=5)
        out.append(im.convert("RGBA").tobytes("raw", "BGRA"))
    return out


def make_idle():
    """Standalone idle screen (no PiDeck slideshow installed): black, with a large cast icon."""
    im = Image.new("RGB", (W, H), "black")
    d = ImageDraw.Draw(im)
    s, u = 120, 5  # icon size px, on a 24-unit grid (same shape as PiDeck's cast badge)
    x0, y0 = (W - s) // 2, H // 2 - s + 10
    w = 2 * u
    d.rounded_rectangle((x0 + 2 * u, y0 + 4 * u, x0 + 22 * u, y0 + 20 * u), radius=2 * u, outline="white", width=w)
    d.rectangle((x0, y0 + 12 * u, x0 + 10 * u, y0 + s), fill="black")  # open the corner for the waves
    ox, oy = x0 + 2 * u, y0 + 20 * u
    for r in (5, 9):
        d.arc((ox - r * u, oy - r * u, ox + r * u, oy + r * u), 270, 360, fill="white", width=w)
    d.pieslice((ox - 2.5 * u, oy - 2.5 * u, ox + 2.5 * u, oy + 2.5 * u), 270, 360, fill="white")
    d.text((W // 2, H // 2 + 60), "Ready to cast", font=font(30, True), fill="white", anchor="mm")
    d.text((W // 2, H // 2 + 100), "Open YouTube on a phone on this network and tap Cast", font=font(18),
           fill="#888888", anchor="mm")
    return im.convert("RGBA").tobytes("raw", "BGRA", STRIDE, 1)


SPLASH = make_splash()
SPINNER = make_spinner()
IDLE = make_idle()


def show_splash():
    with open(FB, "r+b") as f:
        f.write(SPLASH)


class Spinner:
    """Animates the spinner box on /dev/fb0 from a thread until stopped (video started, rejected or stopped)."""

    def __init__(self):
        self.gen = 0

    def start(self):
        self.gen += 1
        threading.Thread(target=self._run, args=(self.gen,), daemon=True).start()

    def stop(self):
        self.gen += 1

    def _run(self, gen):
        row = SPIN * 4
        with open(FB, "r+b", buffering=0) as f:
            i = 0
            while gen == self.gen:
                frame = SPINNER[i % len(SPINNER)]
                for y in range(SPIN):
                    f.seek((SPIN_Y + y) * STRIDE + SPIN_X * 4)
                    f.write(frame[y * row:(y + 1) * row])
                i += 1
                time.sleep(0.08)


SPIN_ANIM = Spinner()


# PiDeck's slideshow (taskboard.service) shares the framebuffer: freeze it while casting, resume it after.
# Standalone BerryCast has no slideshow, so it shows its own idle screen instead.
HAS_BOARD = subprocess.run(["systemctl", "cat", "taskboard"], capture_output=True).returncode == 0


def board(sig):
    if HAS_BOARD:
        subprocess.run(["systemctl", "kill", "-s", sig, "taskboard"], check=False)
    elif sig == "SIGCONT":
        time.sleep(0.1)  # let a stopping spinner thread finish its last frame first
        with open(FB, "r+b") as f:
            f.write(IDLE)


def audio_sink():
    """HDMI ALSA card if there is one (needs dtparam=audio=on), otherwise discard audio but keep timing."""
    try:
        cards = open("/proc/asound/cards").read().splitlines()
    except OSError:
        cards = []
    for line in cards:
        if "HDMI" in line and "[" in line:
            # big ALSA buffer: the default 200 ms underruns on the Pi 2B's VideoCore audio (crackling)
            return f"alsasink device=hw:{line.split()[0]} buffer-time=500000 latency-time=50000"
    return "alsasink buffer-time=500000 latency-time=50000" if cards else "fakesink sync=true"


PROXY_PORT = 8098
PROXY_URLS = {}  # "/v", "/a" -> current googlevideo URL
CHUNK = 2 * 1024 * 1024
PROXY_POOL = {}  # host -> idle kept-alive HTTPSConnections
PROXY_LOCK = threading.Lock()


class PlayerGone(Exception):
    """The player closed its connection to the proxy (seek, stop)."""


class Proxy(BaseHTTPRequestHandler):
    """Local HTTP proxy for the player (souphttpsrc / ffmpeg) to googlevideo.
    googlevideo stalls open-ended ranges ("bytes=N-") for video streams, which is what players send, and
    especially after a seek; bounded 2 MB ranges come at full speed. So every request is served as a
    sequence of bounded range requests."""

    def log_message(self, *args):
        pass

    @staticmethod
    def _upstream(url, a, b):
        """Bounded range request on a pooled kept-alive HTTPS connection (a TLS handshake costs ~1 s on a
        Pi 2B). Follows redirects: googlevideo answers 302 to another server partway through a video.
        Returns (conn, response, final url); give conn back with _release once the response is fully read."""
        for attempt in range(5):
            u = urllib.parse.urlsplit(url)
            with PROXY_LOCK:
                idle = PROXY_POOL.setdefault(u.netloc, [])
                conn = idle.pop() if idle else http.client.HTTPSConnection(u.netloc, timeout=8)
            try:
                conn.request("GET", f"{u.path}?{u.query}",
                             headers={"Range": f"bytes={a}-{b}", "User-Agent": "Mozilla/5.0"})
                r = conn.getresponse()
                if r.status in (301, 302, 303, 307, 308) and r.getheader("Location"):
                    r.read()
                    Proxy._release(url, conn)
                    url = urllib.parse.urljoin(url, r.getheader("Location"))
                    continue
                if r.status not in (200, 206):
                    raise OSError(f"HTTP {r.status}")
                return conn, r, url
            except (http.client.HTTPException, OSError):
                conn.close()  # stale pooled connection or a network hiccup: retry on a fresh one
                if attempt == 4:
                    raise
                time.sleep(0.2 * attempt)
        raise OSError("too many redirects")

    @staticmethod
    def _release(url, conn):
        with PROXY_LOCK:
            PROXY_POOL.setdefault(urllib.parse.urlsplit(url).netloc, []).append(conn)

    def do_HEAD(self):
        self.do_GET(body=False)

    def do_GET(self, body=True):
        """/v or /a: the whole file. /v?from=N: a virtual file of the header (ftyp+moov) followed by the
        file from byte N (a fragment start, see media_index), so a seek is just a new HTTP stream that
        qtdemux plays from the start: no ffmpeg, no seeking inside the player."""
        path, _, query = self.path.partition("?")
        url = PROXY_URLS.get(path)
        skip = int(urllib.parse.parse_qs(query).get("from", ["0"])[0])
        try:
            idx = media_index(url) if url else None
        except Exception as e:  # noqa: BLE001
            log(f"proxy {self.path}: {e}")
            self.send_error(502)
            return
        if not idx or (skip and not idx.frags):
            self.send_error(404)
            return
        head = len(idx.head) if skip else 0
        total = idx.size - skip + head
        start, end = 0, total - 1
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes="):
            a, _, b = rng[6:].split(",")[0].partition("-")
            start = int(a) if a else max(0, total - int(b))
            end = min(int(b), total - 1) if a and b else end
        if start >= total:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{total}")
            self.end_headers()
            return
        self.send_response(206 if rng else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if rng:
            self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
        self.end_headers()
        if not body:
            return
        try:
            if start < len(idx.head):  # header from memory: no round trip to googlevideo
                self.wfile.write(idx.head[start:min(end + 1, len(idx.head))])
                start = len(idx.head)
            if start <= end:
                off = skip - head if skip else 0  # virtual byte -> file byte
                self._stream(url, start + off, end + off)
        except (OSError, PlayerGone):
            pass  # player closed the connection (seek or stop)

    def _stream(self, url, pos, end):
        """Copy file bytes pos..end from googlevideo as bounded range requests, retrying on network trouble."""
        conn, fails = None, 0
        while pos <= end:
            try:
                conn, r, url = self._upstream(url, pos, min(pos + CHUNK - 1, end))
                while data := r.read(64 * 1024):
                    try:
                        self.wfile.write(data)
                    except OSError:
                        conn.close()
                        raise PlayerGone from None
                    pos += len(data)
                    fails = 0
                self._release(url, conn)
                conn = None
            except (http.client.HTTPException, OSError) as e:
                if conn:
                    conn.close()
                    conn = None
                fails += 1
                log(f"proxy {self.path} at {pos}: {e} (retry {fails})")
                if fails > 6:
                    return
                time.sleep(0.5)


class Index:
    """What the proxy knows about one googlevideo file: size, header bytes, and fragment start times."""

    def __init__(self, size, head, frags):
        self.size, self.head, self.frags = size, head, frags  # frags: [(start seconds, byte offset)]

    def at(self, t):
        """Fragment (start, offset) nearest to t: YouTube fragments start on a keyframe, ~5 s apart."""
        return min(self.frags, key=lambda f: abs(f[0] - t))

    def before(self, t):
        return [f for f in self.frags if f[0] <= t + 0.05][-1]


INDEX = {}  # URL -> Index


def media_index(url):
    """Read the file's first 64 KB once: total size, ftyp+moov (served from memory) and the sidx fragment
    index. Files without a sidx (non-fragmented MP4) get no frags and are played whole."""
    if url not in INDEX:
        conn, r, final = Proxy._upstream(url, 0, 65535)
        data = r.read()
        Proxy._release(final, conn)
        size = int(r.headers["Content-Range"].rsplit("/", 1)[1])
        head, frags, i = b"", [], 0
        while i + 8 <= len(data):
            box, kind = struct.unpack(">I4s", data[i:i + 8])
            if box < 8:
                break
            if kind == b"moov":
                head = data[:i + box]
            elif kind == b"sidx" and head and i + box <= len(data):
                version, j = data[i + 8], i + 16
                timescale = struct.unpack(">I", data[j:j + 4])[0]
                fmt = ">II" if version == 0 else ">QQ"
                t, first = struct.unpack(fmt, data[j + 4:j + 4 + struct.calcsize(fmt)])
                j += 4 + struct.calcsize(fmt)
                count = struct.unpack(">H", data[j + 2:j + 4])[0]
                off, j = i + box + first, j + 4
                for _ in range(count):
                    ref, dur, _sap = struct.unpack(">III", data[j:j + 12])
                    frags.append((t / timescale, off))
                    off, t, j = off + (ref & 0x7FFFFFFF), t + dur, j + 12
                break
            i += box
        INDEX[url] = Index(size, head, frags)
    return INDEX[url]


def start_proxy():
    srv = ThreadingHTTPServer(("127.0.0.1", PROXY_PORT), Proxy)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()


def emit(**ev):
    sys.stdout.write(json.dumps(ev) + "\n")
    sys.stdout.flush()


def log(msg):
    print(f"[engine] {msg}", file=sys.stderr, flush=True)


def lookup(vid):
    with YDL_LOCK:
        info = YDL.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
    fmts = info.get("requested_formats") or [info]
    video = next(f for f in fmts if f.get("vcodec", "none") != "none")
    audio = next((f for f in fmts if f.get("vcodec") == "none"), None)
    if not video["vcodec"].startswith("avc1"):  # belt and braces: FMT already enforces this
        raise ValueError(f"codec {video['vcodec']}")
    return video, audio, info.get("duration") or 0


PREROLL_MS = 300  # download/decode head start between preroll and starting the clock (0 dropped frames in tests)
STALL_MS = 12000  # a pipeline that has not prerolled by then is restarted (see _watchdog)


class Engine:
    def __init__(self):
        self.pipe = None
        self.seq = 0
        self.loading = False
        self.dur = 0
        self.base = 0  # position the current ffmpeg started at
        self.media = None
        self.ffmpeg = None
        self.volume = (50, False)
        self.want_play = True  # False while the user has paused
        self.prerolled = False
        self.recoveries = []  # times of automatic restarts after a broken stream (see _recover)
        self.t0 = 0  # when the current pipeline was launched, for the timing log
        self.launch_pos = 0  # seconds into the video the current pipeline started at

    # --- commands (run on the GLib main loop) ---
    def play(self, vid, pos=0):
        self.seq += 1
        seq = self.seq
        self.teardown()
        self.loading = True
        board("SIGSTOP")
        show_splash()
        SPIN_ANIM.start()
        log(f"play {vid}")
        threading.Thread(target=self._lookup, args=(seq, vid, pos), daemon=True).start()

    def _lookup(self, seq, vid, pos):
        t = time.time()
        if seq != self.seq:
            return
        try:
            video, audio, dur = lookup(vid)
        except Exception as e:  # noqa: BLE001 - any lookup failure means we cannot play it
            GLib.idle_add(self._rejected, seq, vid, str(e).strip().splitlines()[-1][:200])
            return
        log(f"{vid}: {video['vcodec']} {video.get('height')}p, audio {audio and audio.get('acodec')}, "
            f"lookup {time.time() - t:.1f}s")
        # fragment indexes for fast seeks; both files at once (each is one round trip to googlevideo).
        # From the start the player does not need them yet: start now, the proxy fetches them alongside.
        jobs = [threading.Thread(target=self._index, args=(f["url"],), daemon=True) for f in (video, audio) if f]
        for j in jobs:
            j.start()
        for j in jobs if pos >= 1 else ():
            j.join()
        GLib.idle_add(self._start, seq, video, audio, dur, pos)

    @staticmethod
    def _index(url):
        try:
            media_index(url)
        except Exception as e:  # noqa: BLE001 - no index: play whole file / seek with ffmpeg
            log(f"index failed: {e}")

    def _rejected(self, seq, vid, why):
        if seq == self.seq:
            log(f"REJECTED {vid}: {why}")
            SPIN_ANIM.stop()
            self.loading = False
            board("SIGCONT")
            emit(ev="rejected", why=why)

    def _start(self, seq, video, audio, dur, pos):
        if seq != self.seq:
            return
        self.media, self.dur, self.loading, self.want_play = (video, audio), dur, False, True
        self._launch(pos)

    def _launch(self, pos):
        """Start a pipeline at pos seconds. qtdemux cannot seek YouTube's fragmented MP4 over HTTP, so a seek
        builds a new pipeline on the proxy's virtual stream that starts at the fragment (keyframe) nearest pos.
        Files without a fragment index fall back to ffmpeg, which only remuxes (-c copy) from pos."""
        video, audio = self.media
        # Each queue starts a thread, so download/demux, HW decode, HW scale and the framebuffer copy run on
        # separate cores instead of one thread waiting on the next (that made frames late and dropped).
        big = "queue max-size-time=4000000000 max-size-bytes=0 max-size-buffers=0"  # network cushion
        # textoverlay "osd" shows the volume bar; silent (pass-through, no cost) the rest of the time.
        vout = (f"h264parse ! {big} ! v4l2h264dec ! queue max-size-buffers=2 ! v4l2convert ! "
                f"video/x-raw,width={W},height={H} ! textoverlay name=osd silent=true font-desc=\"Sans Bold 10\" "
                "halignment=right valignment=top xpad=40 ypad=40 shaded-background=true ! "
                "queue max-size-buffers=2 ! fbdevsink name=vsink")
        aout = (f"aacparse ! {big} ! avdec_aac ! audioconvert ! audioresample ! volume name=vol ! "
                f"queue ! {audio_sink()} name=asink")
        # all YouTube traffic goes through the local proxy (see Proxy)
        PROXY_URLS["/v"] = video["url"]
        if audio:
            PROXY_URLS["/a"] = audio["url"]
        vurl, aurl = f"http://127.0.0.1:{PROXY_PORT}/v", f"http://127.0.0.1:{PROXY_PORT}/a"
        vidx, aidx = INDEX.get(video["url"]), audio and INDEX.get(audio["url"])
        base, a_shift, frags = 0, 0, bool(vidx and vidx.frags and aidx and aidx.frags)
        if frags:
            vt, voff = vidx.at(pos)
            at, aoff = aidx.before(vt)  # audio fragments are longer: start earlier, drop up to vt (ts-offset)
            vurl, aurl, a_shift = f"{vurl}?from={voff}", f"{aurl}?from={aoff}", at - vt
        if frags or pos < 1:
            # qtdemux timestamps from the fragment headers, so the position reads as seconds into the video
            pipe = Gst.parse_launch(f"souphttpsrc name=vsrc ! qtdemux name=v v. ! {vout} " + (
                f"souphttpsrc name=asrc ! qtdemux name=a a. ! {aout}" if audio else f"v. ! {aout}"))
            pipe.get_by_name("vsrc").set_property("location", vurl)
            if audio:
                pipe.get_by_name("asrc").set_property("location", aurl)
            pipe.get_by_name("asink").set_property("ts-offset", int(a_shift * Gst.SECOND))
        else:
            base = pos
            ss = ["-ss", f"{pos:.1f}"]
            cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", *ss, "-i", vurl]
            cmd += [*ss, "-i", aurl, "-map", "0:v:0", "-map", "1:a:0"] if audio else ["-map", "0:v:0", "-map", "0:a:0?"]
            self.ffmpeg = subprocess.Popen(cmd + ["-c", "copy", "-f", "mpegts", "pipe:1"], stdout=subprocess.PIPE)
            pipe = Gst.parse_launch(f"fdsrc name=src ! tsdemux name=d d. ! {vout} d. ! {aout}")
            pipe.get_by_name("src").set_property("fd", self.ffmpeg.stdout.fileno())
        bus = pipe.get_bus()
        bus.add_signal_watch()
        # only these: PyGObject fails to convert some other messages (OverflowError) on 32-bit ARM
        for kind in ("state-changed", "eos", "error", "async-done"):
            bus.connect(f"message::{kind}", self._on_message)
        pipe.set_property("latency", 800 * Gst.MSECOND)  # sinks play 0.8 s behind: slack for late frames/audio
        self.pipe, self.base, self.t0, self.launch_pos = pipe, base, time.time(), pos
        GLib.timeout_add(STALL_MS, self._watchdog, pipe)
        self.prerolled = False
        self._apply_volume()
        board("SIGSTOP")
        # Preroll paused, then let the queues fill before the clock starts (see _on_message): starting the clock
        # at the first frame made the first ~5 s choppy while download and decoder warmed up.
        pipe.set_state(Gst.State.PAUSED)

    def _go(self, pipe):
        if pipe is self.pipe and self.want_play:
            pipe.set_state(Gst.State.PLAYING)
        return False

    def pause(self):
        self.want_play = False
        if self.pipe:
            self.pipe.set_state(Gst.State.PAUSED)
            emit(ev="paused")

    def resume(self):
        self.want_play = True
        if self.pipe and self.prerolled:
            self.pipe.set_state(Gst.State.PLAYING)
            emit(ev="playing", dur=self.dur)

    def seek(self, pos):
        if self.pipe:
            log(f"seek {pos:.0f}s")
            self.teardown()
            self._launch(pos)
            if self.want_play:
                SPIN_ANIM.start()  # on top of the last frame until the new position plays

    def set_volume(self, level, muted):
        self.volume = (level, muted)
        self._apply_volume()
        self._show_osd(level, muted)

    def _show_osd(self, level, muted):
        osd = self.pipe and self.pipe.get_by_name("osd")
        if not osd:
            return
        filled = round(level / 5)  # 20 segments
        # Pango markup; no emoji font on the Pi, so plain text and a two-colour line
        line = "━"  # heavy horizontal line (no backslashes inside f-string braces on Python 3.11)
        bar = (f'<span foreground="#ff0033">{line * filled}</span>'
               f'<span foreground="#777777">{line * (20 - filled)}</span>')
        osd.set_property("text", "Volume  muted" if muted else f"Volume  {bar}  {level}")
        osd.set_property("silent", False)
        self.osd_gen = getattr(self, "osd_gen", 0) + 1
        gen, pipe = self.osd_gen, self.pipe
        GLib.timeout_add(2000, lambda: gen == self.osd_gen and pipe is self.pipe and osd.set_property("silent", True))

    def _apply_volume(self):
        vol = self.pipe and self.pipe.get_by_name("vol")
        if vol:
            level, muted = self.volume
            vol.set_property("volume", (level / 100) ** 2)  # squared: closer to how loudness is heard
            vol.set_property("mute", bool(muted))
            log(f"volume {level}{' muted' if muted else ''}")

    def stop(self):
        # Does not cancel a pending lookup: the receiver library sends stop right after play.
        self.teardown()
        if not self.loading:
            SPIN_ANIM.stop()
            board("SIGCONT")

    def teardown(self):
        if self.pipe:
            stats = self.pipe.get_by_name("vsink").get_property("stats")
            log(f"frames shown {stats.get_value('rendered')}, dropped {stats.get_value('dropped')}")
            self.pipe.set_state(Gst.State.NULL)
            self.pipe.get_bus().remove_signal_watch()
            self.pipe = None
            if self.ffmpeg:
                self.ffmpeg.kill()
                self.ffmpeg.wait()
                self.ffmpeg = None

    # --- GStreamer bus ---
    def _on_message(self, bus, msg):
        if not self.pipe or bus is not self.pipe.get_bus():
            return
        t = msg.type
        if t == Gst.MessageType.ASYNC_DONE and not self.prerolled:
            self.prerolled = True
            log(f"prerolled in {time.time() - self.t0:.1f}s")
            GLib.timeout_add(PREROLL_MS, self._go, self.pipe)
        elif t == Gst.MessageType.STATE_CHANGED and msg.src is self.pipe:
            old, new, _ = msg.parse_state_changed()
            if new == Gst.State.PLAYING and old != Gst.State.PLAYING:
                SPIN_ANIM.stop()
                log(f"playing at {self.position():.0f}s, {time.time() - self.t0:.1f}s after launch")
                emit(ev="playing", dur=self.dur)
        elif t == Gst.MessageType.EOS:
            if self._recover("stream ended early"):
                return
            log("ended")
            SPIN_ANIM.stop()
            self.teardown()
            board("SIGCONT")
            emit(ev="ended")
        elif t == Gst.MessageType.ERROR:
            err, dbg = msg.parse_error()
            log(f"gst error: {err.message} ({dbg and dbg[:200]})")
            if self._recover("stream error"):
                return
            SPIN_ANIM.stop()
            self.teardown()
            board("SIGCONT")
            emit(ev="error", why=err.message)

    def position(self):
        ok, pos = self.pipe.query_position(Gst.Format.TIME) if self.pipe else (False, 0)
        return self.base + pos / Gst.SECOND if ok and self.prerolled else self.launch_pos

    def _watchdog(self, pipe):
        if pipe is self.pipe and not self.prerolled and not self._recover("stalled before the first frame"):
            log("giving up")
            SPIN_ANIM.stop()
            self.teardown()
            board("SIGCONT")
            emit(ev="error", why="stalled")
        return False

    def _recover(self, why):
        """The stream broke before the end of the video (network trouble): restart at the current position
        instead of ending the cast. At most 3 times a minute, so a video that really cannot play still ends."""
        pos, now = self.position(), time.time()
        self.recoveries = [t for t in self.recoveries if now - t < 60]
        if not self.media or not self.dur or pos > self.dur - 10 or len(self.recoveries) >= 3:
            return False
        self.recoveries.append(now)
        log(f"{why} at {pos:.0f}s of {self.dur}s: resuming there")
        self.teardown()
        self._launch(pos)
        SPIN_ANIM.start()
        return True

    def tick(self):
        if self.pipe and self.prerolled:
            emit(ev="pos", pos=self.position(), dur=self.dur)
        return True


def main():
    Gst.init(None)
    start_proxy()
    eng = Engine()
    handlers = {"play": lambda c: eng.play(c["id"], c.get("pos", 0)), "pause": lambda c: eng.pause(),
                "resume": lambda c: eng.resume(), "seek": lambda c: eng.seek(c["pos"]), "stop": lambda c: eng.stop(),
                "volume": lambda c: eng.set_volume(c["level"], c.get("muted", False))}

    def handle(cmd):
        try:
            handlers[cmd["cmd"]](cmd)
        except Exception as e:  # noqa: BLE001 - one bad command must not kill the engine
            log(f"command {cmd} failed: {e}")
        return False

    def read_stdin():
        for line in sys.stdin:
            if line.strip():
                GLib.idle_add(handle, json.loads(line))
        GLib.idle_add(loop.quit)

    def warm():  # first lookup downloads and preprocesses the player JS (~30 s); do it before anyone casts
        t = time.time()
        try:
            lookup("ppQMhaWdQ4U")  # a video whose lookup needs the JS solver, so the player gets compiled now
            log(f"warm in {time.time() - t:.1f}s")
        except Exception as e:  # noqa: BLE001
            log(f"warm-up failed: {e}")
        open(READY, "w").close()  # ready for casts: the task board shows a cast icon while this file exists

    loop = GLib.MainLoop()
    board("SIGCONT")  # standalone: idle screen from the start
    threading.Thread(target=read_stdin, daemon=True).start()
    threading.Thread(target=warm, daemon=True).start()
    GLib.timeout_add(1000, eng.tick)
    log(f"ready, fb {W}x{H}, audio sink: {audio_sink()}")
    loop.run()
    eng.teardown()
    board("SIGCONT")
    if os.path.exists(READY):
        os.remove(READY)


if __name__ == "__main__":
    main()
