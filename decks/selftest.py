"""Self-checks and the --preview mode that renders every screen to PNG files."""

import datetime as dt
import time
from types import SimpleNamespace

from PIL import Image, ImageDraw

from . import gfx
from .aircraft import PL
from .basemap import MAPW, load_basemap, map_view, merc
from .board import render, render_photo
from .cast import CAST, cast_active, cast_text, wrap_text
from .cec import TV, cec_reader, tv_set
from .config import CTRL, DEFAULTS, apply_patch, merge, night_active, set_checked
from .framebuffer import mix
from .frames import DECK_DRAW, FULL
from .gfx import BG, draw_icon, fit, font, kind_of, tconv
from .network import HOST_RE, NET
from .photos import DECK_ORDER, build_slots, scene_at
from .standby import standby_why
from .tasks import order
from .tvschedule import scheduled_state
from .weather import WX


def selftest():
    f = font(24)
    assert fit("hi", f, 100) == "hi"
    long = fit("x" * 200, f, 100)
    assert long.endswith("…") and f.getlength(long) <= 100 * gfx.S
    assert order([{"done": True, "date": "a"}, {"done": False, "date": "b"}])[0]["done"] is False
    dk = lambda **ev: {**DEFAULTS, "decks": {i: {"show": i in ev, "every": ev.get(i, 0), "secs": 10} for i in DECK_ORDER}}
    seq = lambda cfg, ph: [s for s, _ in build_slots(cfg, ph)]
    ph = [("a", 10), ("b", 10), ("c", 10)]
    assert seq(dk(board=2), ph) == ["a", "b", "board", "c"]  # a deck after every 2 photos
    assert seq(dk(weather=0), ph) == ["a", "b", "c", "weather"]  # once per round
    assert seq(dk(planes=5), ph) == ["a", "b", "c", "planes"]  # N larger than the photo count still shows
    assert seq(dk(board=1, weather=1), ph[:2]) == ["a", "board", "weather", "b", "board", "weather"]
    assert seq({**dk(board=1, weather=1), "mode": "board"}, ph) == ["board", "weather"]
    assert seq(dk(), []) == ["board"]  # nothing selected falls back to the task board
    assert seq({**dk(board=1), "mode": "photos"}, ph) == ["a", "b", "c"]
    cfg = dk(board=2)
    assert scene_at(cfg, ph, 25) == ("board", 20, 30) and scene_at(cfg, ph, 45)[0] == "a"  # bounds drive next/prev
    assert scene_at({**cfg, "mode": "photos"}, [("a", 5), ("b", 20)], 4)[0] == "a"
    sh = {**cfg, "shuffle": True}
    assert {scene_at(sh, ph, t)[0] for t in (0, 10, 20, 30)} >= {"a", "b", "c"}  # every photo once per round
    tv = {**DEFAULTS["tv"]}
    at = lambda h, m: dt.datetime(2026, 11, 30, h, m)
    assert (scheduled_state(at(12, 0), tv), scheduled_state(at(23, 30), tv), scheduled_state(at(6, 0), tv)) == ("on", "off", "off")
    assert scheduled_state(at(12, 0), {**tv, "days": []}) is None
    n = {"enabled": True, "from": "22:00", "to": "06:00", "level": 35}
    assert (night_active(at(23, 0), n), night_active(at(5, 0), n), night_active(at(12, 0), n),
            night_active(at(23, 0), {**n, "enabled": False})) == (True, True, False, False)
    a, b = Image.new("RGB", (10, 10), (0, 0, 0)), Image.new("RGB", (10, 10), (255, 255, 255))
    for kind in ("fade", "fade_black", "slide", "wipe"):
        assert mix(a, b, 0.0, kind, a).getpixel((5, 5)) == (0, 0, 0) and mix(a, b, 0.99, kind, a).getpixel((5, 5))[0] > 200, kind
    assert [kind_of(c) for c in (0, 2, 3, 45, 61, 75, 95, 999)] == ["clear", "partly", "cloud", "fog", "rain", "snow", "storm", "cloud"]
    assert (tconv(31.4, DEFAULTS), tconv(0, {"weather": {"units": "f"}})) == (31, 32)
    assert wrap_text("aa bb cc dd", f, 1e9) == ["aa bb cc dd"] and wrap_text("", f, 100) == [] and len(wrap_text("aa bb", f, 1)) == 2
    for bad in (("", "#0a84ff", 10), ("x", "#123456", 10), ("x" * 201, "#0a84ff", 10), ("x", "#0a84ff", 2)):
        try:
            cast_text(*bad)
            raise SystemExit("accepted bad cast " + str(bad))
        except ValueError:
            pass
    sbc = lambda **o: {"standby": {"enabled": True, "by_time": True, "from": "22:00", "to": "06:00", "with_tv": False, "hdmi_off": True, **o}}
    night, noon = dt.datetime(2026, 11, 30, 23, 0), dt.datetime(2026, 11, 30, 12, 0)
    assert standby_why(sbc(), night) == "time" and standby_why(sbc(), noon) is None
    assert standby_why(sbc(enabled=False), night) is None and standby_why(sbc(by_time=False), night) is None  # master switch
    tv_set("off")
    TV["since"] = time.time() - 200
    assert standby_why(sbc(with_tv=True), noon) == "tv" and standby_why(sbc(with_tv=False), noon) is None
    assert standby_why(sbc(with_tv=True, enabled=False), noon) is None  # nothing happens until it is switched on
    TV["since"] = time.time() - 10  # the TV only just went off: not yet
    assert standby_why(sbc(with_tv=True), noon) is None
    TV["since"] = time.time() - 200
    CTRL["wake_until"] = time.time() + 60  # a manual wake beats every rule
    assert standby_why(sbc(with_tv=True), night) is None
    CTRL["wake_until"] = 0.0
    TV.update(state=None, since=0.0, seen=0.0, at=0.0)
    cec_reader(SimpleNamespace(stdout=["power status: unknown\n"]))
    assert TV["state"] is None and TV["seen"] == 0.0  # no answer is not life: a wedged cec-client gets replaced
    cec_reader(SimpleNamespace(stdout=["power status: on\n", "power status: unknown\n"]))
    assert TV["state"] == "on" and TV["at"] > 0
    cec_reader(SimpleNamespace(stdout=["power status: in transition from on to standby\n"]))
    assert TV["state"] == "off"
    TV.update(state=None, since=0.0, seen=0.0, at=0.0, raw=None)
    cast_text("hi", "#0a84ff", 5)
    assert cast_active()
    CAST["until"] = 0.0
    assert not cast_active() and map_view(16 / 9)[2] > map_view(1)[2] and merc(47.75, 29.4)[0] > merc(45, 29.4)[0]
    cfg = merge(DEFAULTS, {})
    apply_patch(cfg, {"decks": {"weather": {"show": False, "every": 3}}, "planes": {"radius": 60}})
    assert cfg["decks"]["weather"] == {"show": False, "every": 3, "secs": 15} and cfg["planes"]["radius"] == 60
    for bad in ({"decks": {"weather": {"every": 99}}}, {"decks": {"nope": {"show": True}}}, {"decks": 1}, {"planes": {"radius": 5}}):
        try:
            apply_patch(merge(DEFAULTS, {}), bad)
            raise SystemExit("accepted bad patch " + str(bad))
        except (ValueError, KeyError):
            pass
    assert HOST_RE.fullmatch("10.0.0.1") and HOST_RE.fullmatch("my-nas.local") and not HOST_RE.fullmatch("-oProxy=x")
    assert not HOST_RE.fullmatch("a b") and not HOST_RE.fullmatch("a;b")
    d = merge(DEFAULTS, {})
    for k, v in (("mode", "x"), ("photo_secs", True), ("accent", "red"), ("nope", 1), ("tv", 1), ("transition_ms", 5),
                 ("lat", 91), ("lat", True), ("units", "k"), ("city", "")):
        try:
            set_checked(d, k, v)
            raise SystemExit("accepted bad " + k)
        except ValueError:
            pass


def sample():
    t = dt.date.today()
    day = lambda n: (t + dt.timedelta(days=n)).isoformat()
    mk = lambda n, text, done=False: {"id": text[:4], "text": text, "date": day(n), "done": done}
    return [mk(-1, "Pay electric bill"), mk(0, "Take out trash", True), mk(0, "Call dentist"),
            mk(0, "Buy milk and eggs"), mk(0, "Finish math homework chapter 4"), mk(1, "Gym 6pm"),
            mk(1, "Pick up package"), mk(1, "Laundry"), mk(3, "Dentist appointment 2:30")]


def preview(out):
    """Run the self-checks, then render every screen to out*.png (the checks and pictures need no TV)."""
    selftest()
    now = dt.datetime.now().replace(hour=10, minute=34)
    wx = {"temp": 31.4, "feels": 33.0, "code": 1, "day": 1, "wind": 14, "hum": 20,
          "days": [{"date": (now.date() + dt.timedelta(days=i - 3)).isoformat(), "code": c, "hi": 36 - i + (i % 3),
                    "lo": 23 - i // 2, "rain": rn, "sun": sn, "wind": 14 + i * 3}
                   for i, (c, rn, sn) in enumerate(((0, 0, 10.5), (1, 0, 9), (3, 0.4, 4), (61, 6.2, 1.5),
                                                    (3, 0, 5), (2, 0, 8), (0, 0, 10)))]}
    render(sample(), now, DEFAULTS, 1.0, wx).save(out)
    WX.update(data=wx, ts=time.time(), loc=(round(DEFAULTS["weather"]["lat"], 4), round(DEFAULTS["weather"]["lon"], 4)))
    NET.update(ts=time.time(), inet={"up": True, "ms": 24}, dns=True, gw={"ip": "10.0.0.1", "up": True, "ms": 1},
               devices=[{"id": str(i), "name": nm, "host": f"10.0.0.{10 + i}", "up": up_, "ms": 3 + i * 4 if up_ else None,
                         "hist": [(3 if (j + i) % 9 else None) if up_ else None for j in range(30)]}
                        for i, (nm, up_) in enumerate((("Living room TV", True), ("NAS", True), ("Printer", False), ("Pixel 8", True),
                                                       ("Smart plug", True), ("Laptop", True)))])
    PL.update(ts=time.time() - 12, err=None, ac=[
        {"call": "KAC123", "type": "B77W", "alt": 36000, "ground": False, "gs": 480, "track": 310, "lat": 29.6, "lon": 47.5, "dst": 24},
        {"call": "FDB7LE", "type": "B38M", "alt": 5275, "ground": False, "gs": 282, "track": 325, "lat": 29.33, "lon": 48.13, "dst": 8},
        {"call": "QTR28V", "type": "B788", "alt": 41000, "ground": False, "gs": 514, "track": 148, "lat": 28.5, "lon": 49.2, "dst": 84},
        {"call": "ABY805", "type": "A320", "alt": 18000, "ground": False, "gs": 400, "track": 40, "lat": 29.9, "lon": 46.9, "dst": 50},
        {"call": "TAXI1", "type": "A320", "alt": None, "ground": True, "gs": 8, "track": 0, "lat": 29.23, "lon": 47.97, "dst": 1}])
    try:
        load_basemap()  # real tiles when the Pi is online, otherwise the preview shows a plain grid
    except (OSError, ValueError):
        pass
    assert abs(merc(0, 0)[0] - MAPW / 2) < 1 and abs(merc(0, 0)[1] - MAPW / 2) < 1 and merc(47.75, 29.4)[1] < merc(47.75, 29.0)[1]
    CAST.update(kind="text", text="Done is better than perfect.", bg="#0a84ff", until=time.time() + 99)
    for deck, fn in DECK_DRAW.items():  # full-screen decks at the TV's real 1360x768
        fn(now, DEFAULTS, 1.6, (853.33, 480) if deck in FULL else None).save(out.replace(".png", f"_{deck}.png"))
    sheet = Image.new("RGB", (8 * 100, 2 * 100), BG)
    sd = ImageDraw.Draw(sheet)
    for i, kind in enumerate(("clear", "partly", "cloud", "fog", "rain", "snow", "storm", "cloud")):
        for row in (0, 1):
            draw_icon(sd, 1, 50 + i * 100, 50 + row * 100, 80, kind, 1 - row, BG)
    sheet.save(out.replace(".png", "_icons.png"))
    pic = Image.linear_gradient("L").resize((1200, 800)).rotate(90)
    pic = Image.merge("RGB", (pic, pic.point(lambda v: v // 2 + 40), pic.point(lambda v: 255 - v)))
    pic.save("/tmp/sample_photo.jpg")
    cfg = {**DEFAULTS, "clock_pos": "tr", "clock_date": True, "clock_size": 130, "photo_bg": "black",
           "weather": {**DEFAULTS["weather"], "on_photos": True}}
    render_photo("/tmp/sample_photo.jpg", 1360, 768, cfg, now, wx).save(out.replace(".png", "_photo.png"))
    print("ok")
