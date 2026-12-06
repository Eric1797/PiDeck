# PiDeck

[![Raspberry Pi 2B](https://img.shields.io/badge/Raspberry%20Pi-2B-C51A4A?logo=raspberrypi&logoColor=white)](https://www.raspberrypi.com/products/raspberry-pi-2-model-b/)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![Node.js 22](https://img.shields.io/badge/Node.js-22-5FA04E?logo=nodedotjs&logoColor=white)](https://nodejs.org)
[![GStreamer](https://img.shields.io/badge/GStreamer-H.264%20HW%20decode-6C3483)](https://gstreamer.freedesktop.org)
[![OS](https://img.shields.io/badge/OS-DietPi%20%7C%20Raspberry%20Pi%20OS-555)](https://dietpi.com)
[![LAN only](https://img.shields.io/badge/network-LAN%20only-orange)](#security)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Last commit](https://img.shields.io/github/last-commit/Eric1797/PiDeck)](https://github.com/Eric1797/PiDeck/commits/main)

PiDeck turns an old Raspberry Pi 2B and any HDMI TV into an always-on smart display. It shows a photo slideshow with
a task board, a week of weather, the devices on your network and live aircraft overhead in between, and it shows up
in the YouTube app's Cast menu so you can throw videos at the TV like you would with a Chromecast.

Everything is controlled from a browser on your phone or computer. It can also turn the TV on and off over HDMI-CEC,
put the Pi into a low-power sleep, sync tasks with Google Tasks, and flash a message or picture on the TV on demand.

The display is one small Python program that draws straight to the Linux framebuffer with Pillow. There is no
browser running on the Pi, which is why it boots to a picture in about 19 seconds and idles under 1% CPU on a
900 MHz Pi 2B with no heatsink.

> [!WARNING]
> **Use this on a home network only.** The web UI, the HTTP API and the cast receiver have no login and no
> encryption, so anyone who can reach the Pi can control it, change its settings, delete photos or restart it. Do
> not port forward it, give it a public IP or put it behind a tunnel, and don't run it on public, school or office
> Wi-Fi. It is not safe on a network that the internet or strangers can reach.

| Raspberry Pi 2 Model B | Raspberry Pi 4 Model B | Raspberry Pi Zero 2 W |
| :---: | :---: | :---: |
| ![Raspberry Pi 2 Model B](docs/images/pi2b.jpg) | ![Raspberry Pi 4 Model B](docs/images/pi4b.jpg) | ![Raspberry Pi Zero 2 W](docs/images/pizero2w.jpg) |
| Built and tuned for this one | Should work, not tested | Should work, not tested |

<sub>Board photos from Wikimedia Commons under CC BY-SA 4.0, credits at the bottom.</sub>

| Task board | Weather | Aircraft |
| :---: | :---: | :---: |
| ![board](docs/images/board.png) | ![weather](docs/images/weather.png) | ![planes](docs/images/planes.png) |

| Network | Message on the TV | Photo with clock and weather |
| :---: | :---: | :---: |
| ![network](docs/images/network.png) | ![cast](docs/images/cast.png) | ![photo](docs/images/photo.png) |

<sub>These are rendered from sample data with `python3 taskboard.py --preview`, not photos of a real TV.</sub>

## Contents

[Features](#features) · [What you need](#what-you-need) · [Install](#install) · [First run](#first-run) ·
[Web UI](#the-web-ui) · [Settings](#settings-reference) · [Google Tasks](#google-tasks-sync) ·
[HDMI-CEC](#hdmi-cec-tv-control) · [Standby](#standby) · [HTTP API](#http-api) · [Code layout](#how-the-code-is-organised) ·
[Developing](#developing-and-deploying-changes) · [Security](#security) · [Performance](#performance-notes) ·
[Troubleshooting](#troubleshooting) · [Credits](#credits)

## Features

The slideshow holds up to 60 photos. Each one can be included or left out and given its own time on screen.
Photos can fit or fill the screen with blurred or black bars, and you can set brightness and shuffle. Between
screens you get a fade, fade through black, slide, wipe, a random pick or a hard cut, from 0.1 to 3 seconds with
optional easing. The slideshow follows the clock rather than counting frames, so a busy Pi drops frames but never
falls behind. Photos can carry a clock (any corner, 50 to 200% size, 12 or 24 hour, optional date) and a small
weather chip.

Four "decks" are mixed in between the photos. Each can be turned on or off, shown after every N photos or once
per round, and kept on screen as long as you like.

| Deck | What it shows |
| --- | --- |
| Task board | Today, tomorrow and the week ahead. Overdue items in red, finished ones struck through. |
| Weather | Seven days (three back, today, three ahead) with temperature range, rain and sunshine hours over a dark map. Open-Meteo data, any city, °C or °F. |
| Network | Internet, gateway and every device you track, each with a live up and down strip. |
| Aircraft | Live aircraft within 25 to 250 nautical miles, on the same dark map, from adsb.lol. |

You can also put something on the TV for 3 to 600 seconds and then go back to the slideshow: your own text on a
coloured background, a random fact, or a picture you upload. Night mode dims the picture between two times.

**YouTube casting.** The TV appears in the YouTube app's Cast menu. Videos play full screen using the Pi's hardware
H.264 decoder, with play, pause, seek and volume from your phone. This is BerryCast, which runs as its own service
and is documented in [berrycast/README.md](berrycast/README.md). If you only want casting, without the smart display,
use the standalone [BerryCast](https://github.com/Eric1797/BerryCast) repo.

**TV and power.** HDMI-CEC turns the TV on, puts it in standby, or switches it to the Pi's input, and the Pi checks
the TV's power state every minute. The TV can follow an on and off schedule for chosen weekdays, come on when the Pi
boots and go to standby when it shuts down. The Pi itself can drop into a low-power sleep at set hours or while the
TV is off, and you can restart or shut it down from the web UI.

**Control.** The web UI is a dark, phone-friendly page with tabs for Home, Tasks, Screen, Analytics, Photos, TV and
System. The Home tab shows a picture of the TV with whatever is on it right now. From there you can skip, go back,
hold the current screen, or jump to any deck or photo. Google Tasks sync goes through a small Apps Script that you
own, so there's no Google Cloud project or OAuth setup.

## What you need

A Raspberry Pi 2 Model B with a decent 5 V supply and an SD card. A Pi 3 or 4 should work too, but everything here
was tuned on the 2B. For the OS, use DietPi or Raspberry Pi OS Lite based on Debian 12 "Bookworm", 32-bit. Mine
runs DietPi with the root filesystem on a USB drive and the SD card only used to boot, but a plain SD install works
the same.

You also need an HDMI TV (CEC control needs one that answers CEC), a network connection (Ethernet is better) and SSH
access. The display needs Python 3.11 or newer with Pillow and nothing else. The install script handles it.

## Install

### Quick: the install script

Flash the OS, boot the Pi on your network and SSH in. Then copy this folder over and run the installer:

```sh
scp -r PiDeck root@<pi-ip>:/root/
ssh root@<pi-ip>
cd /root/PiDeck
sh pi/install.sh        # default time zone is Asia/Kuwait; for another: TZ_NAME=Europe/London sh pi/install.sh
reboot
```

When it comes back up, open `http://<pi-ip>/` in a browser. The installer backs up every system file it touches
with a `.decks.bak` copy first.

> [!NOTE]
> The script was put together from the manual steps below, which were done by hand on a working Pi. Its pieces
> were tested separately but it hasn't been run start to finish on a freshly flashed card, so read it before you
> run it.

### Step by step

This is what the script does, if you'd rather do it yourself.

1. Install packages: `apt-get install python3-pil fonts-roboto fonts-dejavu-core fonts-material-design-icons-iconfont iputils-ping curl libp8-platform2 libraspberrypi0`
2. Copy `taskboard.py`, the `decks/` folder and `ui.html` to `/opt/taskboard/`.
3. Get a CEC tool that works. The libcec in current Raspberry Pi OS and DietPi no longer supports the Pi's own
   HDMI-CEC, but version `6.0.2-2+rpt2` still does. The script downloads `cec-utils` and `libcec6` at that version
   from `archive.raspberrypi.com`, unpacks them with `dpkg-deb -x` into `/opt/libcec-old/` without touching the
   system libcec, and the app runs `cec-client` with `LD_LIBRARY_PATH=/opt/libcec-old/lib`.
4. Copy `pi/taskboard.service` to `/etc/systemd/system/` and `pi/tv` to `/usr/local/bin/tv`, then
   `systemctl enable taskboard`. The `tv on|off|shutdown` helper talks to the app's API, and the service uses it
   on stop to put the TV in standby.
5. Set the time zone with `timedatectl set-timezone <Area/City>`. The clock, schedule and standby hours all use it.
6. Adjust the boot settings so the picture shows up sooner and no text lands on it. In `config.txt` set
   `hdmi_force_hotplug=1`, `boot_delay=0`, `framebuffer_depth=32`, `framebuffer_ignore_alpha=1` and
   `dtoverlay=vc4-kms-v3d,noaudio`. In `cmdline.txt` remove `console=serial0,115200` and make sure it has
   `console=tty1 logo.nologo quiet loglevel=3 consoleblank=0 vt.global_cursor_default=0`. On DietPi, set these in
   `dietpi.txt`: `AUTO_SETUP_BOOT_WAIT_FOR_NETWORK=0`, `AUTO_SETUP_SWAPFILE_SIZE=0`, `CONFIG_SERIAL_CONSOLE_ENABLE=0`,
   `CONFIG_CHECK_DIETPI_UPDATES=0`, `CONFIG_CHECK_APT_UPDATES=0` and `CONFIG_NTP_MODE=3` (that last one keeps time
   sync running after boot, which the TV schedule needs).
7. Trim services: mask `serial-getty@ttyAMA0` and disable `dpkg-db-backup.timer` and `systemd-pstore`. Keep `cron`
   (it saves the clock hourly), `systemd-timesyncd`, `networking` and your SSH server.

Reboot and open `http://<pi-ip>/`.

## First run

Start in the **Photos** tab and add some pictures. They get resized to 1920×1080 and thumbnailed, up to 8 MB per
upload. Then go to **Screen** and pick a mode: *Photos only*, *Photos + decks* or *Decks only*, and set up the decks,
transitions, clock and weather city. Add tasks in **Tasks** (or connect Google Tasks), try the buttons and set a
schedule in **TV**, and add the devices you want to watch in **Analytics** (or hit scan).

Settings are saved to `/opt/taskboard/config.json` and take effect on the next frame. Nothing needs a restart.

## The web UI

| Tab | What's in it |
| --- | --- |
| Home | The TV picture with the live screen, a hold and release button, quick buttons to show Tasks, Weather, Network or Aircraft, and the Cast panel (text, random fact or picture for N seconds). A banner with a Wake button appears while the Pi is asleep. |
| Tasks | Add tasks with Today, Tomorrow and Next week shortcuts, tick them off, delete, clear completed. The Google Tasks card lives here. |
| Screen | Slideshow mode and timing, transitions, photo fit and background, clock, weather, accent colour, when and how long each deck shows, night mode, reset to defaults. |
| Analytics | Live previews of each deck, the device list with a scan button, the nearest aircraft and the weather week. |
| Photos | A grid. Tap a photo to include or exclude it, set its seconds, show it now, use it as the web UI background, or delete it. |
| TV | On, off and Show Pi, the schedule, on at boot, off at shutdown and the Standby card. |
| System | Uptime, CPU temperature, free memory, power supply health, screen size, CEC status, and restart and shut down buttons. |

## Settings reference

Settings live in `/opt/taskboard/config.json`, and only values that differ from the defaults get written. The server
validates every value and rejects bad ones with HTTP 400. Defaults and rules are in `decks/config.py`.

| Key | Values | Meaning |
| --- | --- | --- |
| `mode` | `board`, `alternate`, `photos` | Decks only, photos with decks mixed in, or photos only |
| `photo_secs` | 3 to 600 | Default seconds per photo |
| `shuffle` | true/false | Random photo order |
| `decks.<name>.show` | true/false | `name` is `board`, `weather`, `network` or `planes` |
| `decks.<name>.every` | 0 to 20 | Show after every N photos, 0 means once per round |
| `decks.<name>.secs` | 5 to 300 | Seconds on screen |
| `planes.radius` | 25 to 250 | Aircraft range in nautical miles |
| `transition` | `none`, `fade`, `fade_black`, `slide`, `wipe`, `random` | Between screens |
| `transition_ms` | 100 to 3000 | Transition length |
| `ease` | true/false | Smooth start and stop |
| `photo_fit`, `photo_bg` | `fit`/`fill`, `blur`/`black` | How photos fill the screen |
| `photo_brightness` | 50 to 150 | Percent |
| `photo_clock`, `clock_pos`, `clock_size`, `clock_date`, `clock24` | | Clock over photos: on, corner (`bl br tl tr`), 50 to 200%, date, 24 hour |
| `show_done` | true/false | Show completed tasks on the board |
| `accent` | `#rrggbb` | Highlight colour |
| `ui_bg` | photo file name or empty | Photo behind the web UI |
| `night.enabled/from/to/level` | | Dim to `level` (5 to 100%) between `from` and `to` (HH:MM) |
| `weather.enabled/city/lat/lon/units/on_photos` | | Place, `c` or `f`, weather chip on photos |
| `tv.schedule/on/off/days` | | TV on and off times; `days` runs 0 (Monday) to 6 |
| `tv.on_at_boot`, `tv.off_at_shutdown` | true/false | TV on when the Pi starts, standby when it shuts down |
| `standby.enabled/by_time/from/to/with_tv/hdmi_off` | | See [Standby](#standby) |

The other files in `/opt/taskboard/` are `tasks.json`, `photos/` with `thumbs/`, `photos.json` (per-photo
settings), `devices.json` (watched devices), `weather.json` and `basemap.png` (caches), `cast.jpg`, `google.json`
(the secret key) and `standby_saved.json` (only while asleep).

## Google Tasks sync

Google blocks the simple "sign in on a device" flows for new apps, so PiDeck talks to a Google Apps Script web app
that you own. It runs as you inside your Google account and the Pi talks to it with a secret key, so no Google Cloud
project is needed. Google Tasks becomes the source of truth, which means Gemini, the Google Tasks app and the web UI
all edit the same list.

1. Go to <https://script.google.com> and create a new project.
2. Click **+** next to **Services**, pick **Tasks API** and add it.
3. Replace the code with [`integrations/google_tasks.gs`](integrations/google_tasks.gs) and set `KEY` to a long
   random string, for example 32 hex characters. Keep it secret.
4. Go to **Deploy → New deployment → Web app**, set *Execute as* to **Me** and *Who has access* to **Anyone**, and
   authorize it. Google will warn that the app is unverified since it's your own script; continue. Copy the web app
   URL ending in `/exec`.
5. On the Pi, save the key where only root can read it:

   ```sh
   echo '{"key":"THE-SAME-KEY-AS-IN-THE-SCRIPT"}' > /opt/taskboard/google.json && chmod 600 /opt/taskboard/google.json
   ```
6. In the web UI open **Tasks → Google Tasks**, paste the URL and press **Connect**. Any unfinished local tasks get
   uploaded once, and from then on the board mirrors Google.

The Pi checks Google every 60 seconds (except in standby) and whenever you press **Sync now**. Changes you make in
the web UI show on the board right away and get sent to Google in the background, which takes about 4 seconds per
call. If one fails, the next check puts Google's version back. Only your default list ("My Tasks") is used, and tasks
without a due date show under Today. Anyone with both the URL and the key can read and edit your tasks, so don't
share the URL.

## HDMI-CEC TV control

The app keeps one `cec-client` process running for good, because opening the adapter takes several seconds. The TV's
power state comes from the replies to a `pow 0` query every minute. If the adapter stops answering for 150 seconds,
the process is replaced automatically.

On, off (standby) and Show Pi are supported. The Sony I built this with answers every remote-key command with
*Feature Abort*, so the on-screen remote buttons were dropped. Other TVs might accept more, and `decks/cec.py` is
where you'd add them.

If the TV ignores everything, check that CEC is on in the TV's menu (Sony calls it *Bravia Sync* or *Control for
HDMI*, others say Anynet+, Simplink or EasyLink) and that the Pi is on an HDMI input that supports CEC.

## Standby

The Pi 2B can't suspend and has no clock to wake itself up, so standby is a light sleep rather than a power off.
Turn it on with **TV → Allow standby**. While asleep the Pi can switch off the HDMI signal, shows nothing, drops the
CPU to `powersave` at 600 MHz, turns off both board LEDs and pauses the weather, network and aircraft updates. The
web UI, the TV schedule and CEC keep working.

It goes to sleep during the hours set by `standby.from` and `standby.to` (midnight to 6 am by default), and/or when
the TV has been off for more than 2 minutes. It wakes at the end of those hours, about a minute after the TV comes on,
when you press **Wake** (which holds it awake for 30 minutes), or when you press On or Show Pi.

Don't expect big savings. Mine idled at about 40 °C either way. For a real deep sleep you need extra hardware, like a
smart plug on a timer.

## HTTP API

Everything the web UI does is a plain JSON call you can script. Replace `<pi>` with the Pi's address. There's no
login (see [Security](#security)), but every `POST` must carry the header `X-Decks: 1` or it gets a 403.

| Method and path | Body or query | Purpose |
| --- | --- | --- |
| `GET /` | | The web UI |
| `GET /api/status` | | Temperature, uptime, memory, power health, current scene, standby, TV state, CEC, Google sync, screen size |
| `GET /api/config`, `POST /api/config` | partial settings, e.g. `{"transition":"slide"}` | Read or change settings (validated and merged) |
| `POST /api/config_reset` | | Back to defaults, keeping tasks, photos and devices |
| `GET /api/tasks` | | Task list |
| `POST /api/add`, `/api/toggle`, `/api/delete`, `/api/clear` | `{"text","date"}`, `{"id"}`, `{"id"}`, `{}` | Task changes, also pushed to Google when connected |
| `GET /api/photos` | | Photos with their settings |
| `POST /api/photo` | raw image bytes, up to 8 MB | Upload a photo |
| `POST /api/photo_meta`, `/api/photo_delete` | `{"name","hide","secs"}`, `{"name"}` | Per-photo settings, delete |
| `POST /api/control` | `{"action":"next"\|"prev"\|"pause"\|"resume"\|"show","name"}` | Skip, pause, jump to a deck or photo |
| `GET /deck/<board\|weather\|network\|planes>.jpg` | | A deck as a 16:9 JPEG, cached 10 s |
| `GET /preview.jpg` | | What the TV is showing now |
| `GET /photos/<file>`, `/thumbs/<file>` | | Photo and thumbnail |
| `POST /api/cast` | `{"kind":"text","text","bg","secs"}` or `{"kind":"random","secs"}` | Show a message or a random fact |
| `POST /api/cast_image?secs=N` | raw image bytes | Show a picture |
| `POST /api/cast_stop` | | End the cast now |
| `POST /api/remote` | `{"key":"on"\|"off"\|"pi"}` | TV on, standby, or switch to the Pi |
| `POST /api/wake` | `{"mins":1..240}` | Leave standby and stay awake |
| `POST /api/power` | `{"action":"reboot"\|"poweroff"}` | Restart or shut down the Pi |
| `GET /api/weather`, `/api/geocode?q=`, `POST /api/weather_refresh` | | Weather data, city search, refresh |
| `GET /api/net`, `POST /api/net_add`, `/api/net_del`, `/api/net_discover` | `{"name","host"}`, `{"id"}`, `{}` | Network devices |
| `GET /api/planes` | | Aircraft nearby |
| `POST /api/g_url`, `/api/g_off`, `/api/g_sync` | `{"url"}`, `{}`, `{}` | Google Tasks connect, disconnect, sync now |
| `POST /api/shutdown` | | Localhost only, used by the service on stop |

For example:

```sh
curl -X POST -H 'X-Decks: 1' http://<pi>/api/cast -d '{"kind":"text","text":"Dinner is ready","bg":"#30d158","secs":30}'
```

## How the code is organised

```
taskboard.py      launcher: python3 taskboard.py [--preview out.png]
ui.html           the whole web UI in one file (HTML, CSS, plain JS)
decks/            the display program, as a package
berrycast/        BerryCast, the YouTube cast receiver (its own README)
integrations/     google_tasks.gs, the Apps Script you deploy
pi/               taskboard.service, the tv helper, install.sh
docs/images/      pictures used in this README
```

Inside `decks/`, each module only imports from the ones above it in this table, so there are no import cycles.

| Module | Job |
| --- | --- |
| `config` | Paths, shared runtime state (locks, `PREVIEW`, `CTRL`), default settings, validation, reading and writing `config.json` |
| `gfx` | Design size, colours, the global scale `S`, fonts, text fitting, weather icons |
| `tasks` | `tasks.json` and task ordering |
| `photos` | Photo library, per-photo settings, the slideshow timeline (`scene_at`) |
| `weather`, `network`, `aircraft`, `basemap` | Data fetchers with their own background loops: Open-Meteo, ping and discovery, adsb.lol, Esri map tiles |
| `board`, `screens`, `cast`, `framebuffer` | Drawing the task board and photo scenes, the weather, network and aircraft decks and the frosted panel, the cast screen, and writing to `/dev/fb0` with transitions |
| `frames` | `compose()`, which turns a scene name into a finished frame for both the TV and the web previews |
| `cec` | The long-running `cec-client`, TV power state, health check |
| `standby` | Sleep and wake, plus `remote()` for TV commands (which also wake the Pi) |
| `tvschedule` | TV schedule, TV on at startup, shutdown detection |
| `gsync` | Google Tasks sync through Apps Script |
| `web` | HTTP server, API and status report |
| `app` | `main()`, which starts the threads and runs the display loop |
| `selftest` | Assertions and `--preview` rendering |
| `cli` | Argument handling |

It all runs as one process with a few threads. The main thread is the display loop in `app.main()`: it asks
`photos.scene_at()` what should be on screen now, `frames.compose()` draws it, and `framebuffer` writes it to
`/dev/fb0` and animates the transition. The web server, TV scheduler, CEC poll, the weather, network, aircraft and
map loops and Google sync each get their own thread. Settings reach the display loop through `config.json` and a
small `CTRL` dictionary for skip and pause, so nothing restarts when you change a setting.

A few things worth knowing before you change anything. Pillow draws on a canvas `S` times the design size, and `S`
is a module global in `gfx` set at the start of each render, so only one render can run at a time (`RENDER_LOCK`)
and other modules read it as `gfx.S`. The slideshow is stateless: `scene_at(cfg, photos, timestamp)` works out what
should be showing from the clock alone, so restarts, skips and setting changes can't knock it out of step.
Full-screen decks (weather, aircraft, cast) use the TV's own aspect ratio up to 16:9, while the board stays 3:2 and
gets letterboxed. The framebuffer is assumed to be 32-bit BGRA, which is what `framebuffer_depth=32` gives you.

## Developing and deploying changes

You don't need a Pi or a TV to work on the display. Any computer with Python 3.11+ and Pillow can run the self-checks
and render every screen to PNG:

```sh
python3 taskboard.py --preview out.png
```

To deploy to the Pi and restart:

```sh
scp -r taskboard.py decks ui.html root@<pi-ip>:/opt/taskboard/
ssh root@<pi-ip> systemctl restart taskboard
ssh root@<pi-ip> journalctl -u taskboard -f
```

`TB_DIR` (data folder, default `/opt/taskboard`) and `TB_FB` (framebuffer, default `/dev/fb0`) let you run a copy
somewhere else. To add a setting, add it to `DEFAULTS` and `CHECKS` in `decks/config.py` and put a control with
`data-k="your.key"` in `ui.html`. Controls with `data-k` are wired to settings automatically.

## Security

PiDeck assumes a trusted home network. The web UI and API have no login, so anyone on your network can use them,
including restart and shut down. If other people share your network, put the Pi on its own VLAN or add a login in
`decks/web.py` first. It only speaks plain HTTP, so never expose port 80 (or the cast receiver's port 8099) to the
internet.

Every `POST` needs the `X-Decks: 1` header, which stops other websites from sending commands through your browser.
Responses carry `nosniff`, `X-Frame-Options: DENY`, `no-referrer` and a strict Content-Security-Policy. JSON bodies
are capped at 1 MB, uploads at 8 MB, and connections that stall get dropped after 20 seconds.

The service runs as root because raw ping, `/dev/fb0`, `vcgencmd` and CEC need it. `google.json` holds the Apps
Script key with mode 600, and the Apps Script URL plus that key should be treated like a password. Change the Pi's
default passwords, use SSH keys, and turn off password SSH once your key works (`DROPBEAR_EXTRA_ARGS="-s"` in
`/etc/default/dropbear` for Dropbear, `PasswordAuthentication no` for OpenSSH).

## Performance notes

Measured on a Pi 2B (900 MHz, 1 GB, no heatsink) driving a 1360×768 TV.

| | |
| --- | --- |
| Boot to slideshow | about 19 s (6 s kernel, 13 s user space, mostly the USB drive and DietPi's own startup) |
| Idle | about 0.6% CPU, 54 to 66 MB of memory, 40 to 43 °C |
| Weather deck draw time | 0.4 s, down from 2.3 s |
| Web page | 57 KB, 16 KB gzipped |

The app starts about 9 seconds into boot and doesn't wait for the network. Supersampling (draw at 2× and shrink) is
only used for small canvases like the web previews, since on the TV it costs four times the work for very little
gain. Fades use `Image.composite` with a mask, which is about 40% faster than `Image.blend` on this CPU. The display
has no GPU path: Pillow draws on the CPU and writes to the framebuffer, so there's nothing to hardware accelerate
without rewriting the display on DRM or OpenGL ES. I haven't tried overclocking since there's no heatsink.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Black screen | `systemctl status taskboard` and `journalctl -u taskboard -n 50`. Is `hdmi_force_hotplug=1` set? Does `cat /sys/class/graphics/fb0/virtual_size` print a size? |
| Text or stray pixels over the picture | The app puts the console in graphics mode and repaints every 10 s. Check that `cmdline.txt` has `console=tty1 quiet loglevel=3` and no `console=serial0`. |
| Wrong time or schedule | Run `timedatectl` and set the zone. On DietPi make sure `CONFIG_NTP_MODE=3` so `systemd-timesyncd` keeps running. |
| TV buttons do nothing | Is CEC on in the TV menu? `LD_LIBRARY_PATH=/opt/libcec-old/lib /opt/libcec-old/cec-client -l` should say `Found devices: 1`. The System tab shows whether the CEC process is running. |
| TV shows as off when it's on | The state refreshes every minute. Wait a minute or press On. |
| Google sync error | Open the Apps Script URL with `?key=<your key>&a=list` in a browser, it should return JSON. A new deployment gives you a new URL. |
| "Waiting for weather data" | The Pi needs internet. Try `curl https://api.open-meteo.com` from the Pi. |
| Aircraft deck empty | adsb.lol needs internet, and quiet hours really do have few planes. |
| Under-voltage warning in System | Use a better 5 V supply and cable. |

## Credits

Weather and city search come from [Open-Meteo](https://open-meteo.com) (free, no key, only latitude and longitude
are sent), and aircraft from the [adsb.lol](https://adsb.lol) community feed. The map uses Esri's "World Dark Gray
Base" tiles (© Esri, © OpenStreetMap contributors); check Esri's terms before using it commercially or at scale. The
tiles are fetched once and cached as one image.

Icons are Google Material Icons (Apache 2.0) from the system font package, and the fonts are Roboto and DejaVu.
HDMI-CEC uses [libcec](https://github.com/Pulse-Eight/libcec) by Pulse-Eight, drawing uses
[Pillow](https://python-pillow.org), and YouTube casting is built on
[yt-cast-receiver](https://github.com/patrickkfkan/yt-cast-receiver), [yt-dlp](https://github.com/yt-dlp/yt-dlp)
and [GStreamer](https://gstreamer.freedesktop.org).

The board photos are from Wikimedia Commons under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/),
resized: [Raspberry Pi 2 Model B](https://commons.wikimedia.org/wiki/File:Raspberry_Pi_2_Model_B_v1.1_top_new_(bg_cut_out).jpg)
by Multicherry, and [Raspberry Pi 4 Model B](https://commons.wikimedia.org/wiki/File:Raspberry_Pi_4_Model_B_-_Top.jpg)
and [Raspberry Pi Zero 2 W](https://commons.wikimedia.org/wiki/File:Raspberry_Pi_Zero_2_W.jpg) by Laserlicht. They
keep their own license. The MIT license below covers the code only.

## License

MIT, see [LICENSE](LICENSE).
