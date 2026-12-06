# BerryCast

[![Raspberry Pi 2B](https://img.shields.io/badge/Raspberry%20Pi-2B-C51A4A?logo=raspberrypi&logoColor=white)](https://www.raspberrypi.com/products/raspberry-pi-2-model-b/)
[![YouTube](https://img.shields.io/badge/YouTube-cast%20target-FF0000?logo=youtube&logoColor=white)](#use)
[![H.264](https://img.shields.io/badge/H.264-hardware%20only-6C3483)](#playback)
[![720p30](https://img.shields.io/badge/max-720p30-blue)](#limitations)
[![Node.js 22](https://img.shields.io/badge/Node.js-22-5FA04E?logo=nodedotjs&logoColor=white)](https://nodejs.org)
[![yt-dlp](https://img.shields.io/badge/yt--dlp-latest-red)](https://github.com/yt-dlp/yt-dlp)
[![LAN only](https://img.shields.io/badge/network-LAN%20only-orange)](#security)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

BerryCast turns a Raspberry Pi 2B and any HDMI TV into a YouTube cast target, a bit like a Chromecast that only does
YouTube. When nothing is playing the TV shows a black screen with a cast icon. Anyone on your network can open the
YouTube app, tap Cast, pick the Pi, and the video plays full screen, decoded by the Pi's hardware H.264 decoder.

![BerryCast idle screen](docs/idle.png)

> [!TIP]
> Want more than casting? [PiDeck](https://github.com/Eric1797/PiDeck) is the full version. It adds a smart display
> with a photo slideshow, task board, weather, network status, live aircraft, HDMI-CEC TV control and a web UI, and
> it includes BerryCast in its `berrycast/` folder.

On the Pi it's installed as `castpi`, so the files live in `/opt/castpi` and the service is `castpi.service`.

> [!WARNING]
> **Local networks only.** Anyone on the same network can find the receiver and cast to it. There's no pairing and
> no password. Never expose it to the internet, and don't run it on Wi-Fi you don't trust.

## What it does

When you press Cast, the TV shows a YouTube splash with a spinner right away, and the video is usually playing
about 6 seconds later. Dragging the timeline or tapping the 10 second skip lands in 1.5 to 2.5 seconds. Your phone
works as the remote for play, pause, seek, volume (which changes the actual HDMI audio level), mute and stop, and a
small volume bar shows in the top right corner for a couple of seconds whenever you change it.

Video is H.264 only and the VideoCore GPU does all the decoding. VP9 and AV1 are never even requested, so the CPU
never has to decode video in software. If a video has no H.264 version it gets rejected and the TV goes back to the
idle screen. Quality is capped at 720p and 30 fps, which is what the Pi 2B can decode and scale smoothly.

If YouTube's servers redirect, time out or drop the stream partway through, the receiver reconnects and picks up
where it was instead of quitting. If PiDeck's slideshow is installed on the same Pi, BerryCast uses it instead of
the idle screen: the slideshow freezes while a video is on screen, comes back afterwards, and shows a small cast icon
in the corner whenever the receiver is ready.

Playback is light on the chip. It spreads across all four cores at roughly 15 to 30% each and the Pi sat around
43 °C in testing. When nothing is playing it uses a few percent of one core.

## Requirements

You need a Raspberry Pi 2B on DietPi or Raspberry Pi OS (Debian 12 "bookworm", 32-bit armv7l) using the legacy
framebuffer at `/dev/fb0`, so no KMS desktop on the HDMI output. The `bcm2835-codec` V4L2 driver provides the hardware
decoder and scaler and is already in the stock kernel. The Pi needs internet access, your phone has to be on the same
LAN, and the install takes about 300 MB for Node.js, yt-dlp and the GStreamer plugins.

## Install

Copy this folder to the Pi and run the installer as root from inside it:

```sh
git clone https://github.com/Eric1797/BerryCast.git
cd BerryCast
sh install.sh
```

It installs GStreamer (the base, good, bad, libav, alsa and x plugins), PyGObject, Pillow, the Roboto font, ffmpeg
and python3-venv.
It downloads the official Node.js 22 build for armv7l into `/opt/castpi/node`, because Debian's Node 18 is too old
for YouTube's signature solver. It creates a Python venv at `/opt/castpi/venv` with `yt-dlp[default]` (which brings
the `yt-dlp-ejs` solver), installs the `yt-cast-receiver` npm package, copies everything to `/opt/castpi`, and
enables and starts `castpi.service`.

### HDMI audio

The HDMI audio driver has to be loaded, and there's a catch on the Pi 2B: the firmware reads `config.txt` from the
SD card's first partition (`/dev/mmcblk0p1`). If your root filesystem is on USB, `/boot/firmware` might be a
different partition that the firmware never looks at. Mount the SD boot partition and edit the files there:

```sh
mkdir -p /mnt/sdboot && mount /dev/mmcblk0p1 /mnt/sdboot
```

Add these two lines to `/mnt/sdboot/config.txt`:

```
dtparam=audio=on
hdmi_drive=2
```

And add this to the end of the single line in `/mnt/sdboot/cmdline.txt`:

```
snd_bcm2835.enable_hdmi=1 snd_bcm2835.enable_headphones=0
```

DietPi also blacklists the audio driver, so remove the blacklist and load the module at boot:

```sh
mv /etc/modprobe.d/dietpi-disable_rpi_audio.conf /root/   # keeps a copy
echo snd_bcm2835 > /etc/modules-load.d/castpi-audio.conf
reboot
```

After the reboot `cat /proc/asound/cards` should list an HDMI card. Without it, videos still play but silently.

### Keeping the console off the screen

On a Pi that runs only BerryCast, the Linux console shares the screen with it. To stop a blinking cursor or boot
messages drawing over the idle screen, add `quiet loglevel=3 consoleblank=0 vt.global_cursor_default=0` to
`cmdline.txt` (on the SD card's boot partition, see above). PiDeck's installer already does this.

### Changing things

The name in the cast menu is `device.name` in `receiver.mjs` (`Pi TV (castpi)` by default). The quality cap is `FMT`
in `engine.py` (`height<=720` and `fps<=30`). After editing, copy the file to `/opt/castpi/` and run
`systemctl restart castpi`.

## Use

Open the YouTube app on a phone or tablet on the same Wi-Fi, tap the Cast icon, pick **Pi TV (castpi)** and play
something. The TV shows the splash and then the video, and from there your phone controls it like a Chromecast.
Disconnect to send the TV back to the idle screen.

After a boot or restart the receiver needs about 10 seconds to warm up, because it downloads YouTube's player script
and compiles the signature solver once. It's ready when `/run/castpi.ready` exists, which is also when PiDeck's
slideshow shows its cast icon.

## Service commands

```sh
systemctl status castpi             # is it running?
journalctl -u castpi -f             # live log with lookups, timings and errors
systemctl restart castpi            # after changing files in /opt/castpi
systemctl disable --now castpi      # turn it off
/opt/castpi/venv/bin/pip install -U "yt-dlp[default]" && systemctl restart castpi   # update yt-dlp when YouTube breaks it
```

Every cast logs its timings, which looks like this:

```
[engine] play NrF4mkTmuTU
[engine] NrF4mkTmuTU: avc1.4D401F 640p, audio mp4a.40.2, lookup 2.8s
[engine] prerolled in 1.8s
[engine] playing at 0s, 2.1s after launch
[engine] seek 300s
[engine] frames shown 158, dropped 0
[engine] playing at 299s, 1.6s after launch
```

## How it works

```
 phone (YouTube app)
      |  DIAL discovery + YouTube "Lounge" remote protocol
      v
 receiver.mjs   Node 22 + yt-cast-receiver, speaks the cast protocol
      |  JSON lines over stdin/stdout
      v
 engine.py      system python3 + GStreamer
      |--  yt-dlp (kept warm) + jsc-server.cjs   finds the H.264 and AAC stream URLs
      |--  local HTTP proxy on 127.0.0.1:8098    fetches from googlevideo.com
      `--  GStreamer pipeline                    to /dev/fb0 and HDMI audio
```

| File | Job |
| --- | --- |
| `receiver.mjs` | The cast protocol side, using the `yt-cast-receiver` npm package. Passes play, pause, seek, volume and stop to the engine as JSON and reports position and state back to the phone. |
| `engine.py` | Video lookup, the local proxy, the GStreamer pipeline, the splash and spinner, the volume bar, the idle screen, and pausing PiDeck's slideshow when it is installed. |
| `jsc-server.cjs` | A long-running Node process that solves YouTube's signature and "n" challenges for yt-dlp. |
| `castpi.service` | The systemd unit. It deletes `/run/castpi.ready` when the service stops. |
| `install.sh` | The installer. |
| `package.json` | npm dependencies. |

### Finding the stream

yt-dlp asks YouTube for the video's formats and picks the best H.264 (`avc1`) video at or under 720p and 30 fps,
plus AAC (`mp4a`) audio. If there's no H.264 version the cast is rejected. This takes about 3 seconds, and three
things keep it that quick.

First, yt-dlp lives inside the engine process the whole time, so Python and yt-dlp only load once. Second, yt-dlp
would normally start a fresh Node process for every video and recompile YouTube's 2 MB player script, which takes
about 25 seconds on a Pi 2B. `jsc-server.cjs` keeps the compiled player in memory so each challenge takes
milliseconds, and the preprocessed player is cached on disk so warm-up after a restart is under 10 seconds instead of
30. The solver runs under Node's permission model with read-only access to its own files and no network. Third, the
receiver never shows subtitles, so it strips the caption tracks before yt-dlp builds its subtitle list. Building that
list was eating about 4 seconds of every lookup.

### The proxy

All the video traffic goes through a small HTTP proxy inside the engine at `127.0.0.1:8098/v` and `/a`. It's there
because googlevideo.com stalls the open-ended `Range: bytes=N-` requests that media players send, so the proxy turns
everything into 2 MB bounded range requests, which come at full speed. It reuses HTTPS connections, since a TLS
handshake costs about a second on this CPU. It follows googlevideo's mid-video 302 redirects and retries timeouts and
dropped connections from the same byte. An unhandled redirect is what used to kill videos halfway through.

The proxy also reads the first 64 KB of each file once and keeps the total size, the `ftyp` and `moov` header boxes,
and the `sidx` fragment index. That index lists the time and byte offset of every fragment, roughly every 5 seconds,
and each fragment starts on a keyframe.

### Playback

```
souphttpsrc ! qtdemux ! h264parse ! queue ! v4l2h264dec ! v4l2convert ! textoverlay ! fbdevsink
souphttpsrc ! qtdemux ! aacparse  ! queue ! avdec_aac ! volume ! alsasink
```

There's no software video decoder anywhere in the pipeline. The VideoCore decodes the H.264 (`v4l2h264dec`) and its
ISP scales it to the screen (`v4l2convert`). The only software decoding is the AAC audio, which is cheap.

Each `queue` starts its own thread, so download and demux, decoding, scaling and the framebuffer copy all run side by
side on different cores. That spreads the load so no single core runs hot. The Pi 2B's Cortex-A7 doesn't have
hyper-threading, so four cores means four hardware threads and that's what gets used.

To get a smooth start, the pipeline fills up while paused, waits another 0.3 seconds for the queues to build, and
only then starts the clock. The sinks run 0.8 seconds behind for some slack, and the ALSA buffer is 500 ms, which is
what stopped the HDMI audio from crackling. Volume uses the GStreamer `volume` element with a squared curve so each
step sounds about the same. The volume bar is a `textoverlay` that just passes frames through until you change the
volume.

### Seeking

YouTube's MP4 files are fragmented, and `qtdemux` can't seek in them over HTTP. So a seek builds a new pipeline
instead. The engine looks up the fragment that starts closest to where you want to go, and the proxy serves a
"virtual file" made of the header from memory followed by the real file from that fragment onward
(`/v?from=<offset>`). `qtdemux` plays it from the start, but it reads the real timestamps from the fragment headers,
so the position on your phone stays correct. Audio fragments are about 10 seconds long against 5 for video, so the
audio starts from the fragment just before the video's and the audio sink's `ts-offset` lines the two up.

Because seeks land on the nearest keyframe, they can be up to about 2.5 seconds off from where you tapped. In
exchange there's no waiting for frames to be decoded and thrown away. Files without a fragment index fall back to
`ffmpeg -ss ... -c copy`, which only remuxes and takes about 5 seconds.

### When things go wrong

If a stream ends or errors before the video is over, the engine restarts at the current position, up to three
times a minute, before giving up and going back to the idle screen. A pipeline that hasn't shown its first frame after
12 seconds gets restarted the same way. Every cast also gets a sequence number, so a slow lookup from an earlier cast
can never replace a newer one.

### Idle screen, and sharing the screen with PiDeck

On its own, BerryCast draws the black idle screen straight to `/dev/fb0` at startup and again whenever a video ends,
is stopped or is rejected. If `taskboard.service` (PiDeck's slideshow) exists, it leaves the screen to the slideshow
instead. Both draw to `/dev/fb0`, so when a cast starts, the engine freezes the slideshow with
`systemctl kill -s SIGSTOP taskboard`, writes the splash straight to the framebuffer and animates the spinner from a
thread. When the video ends, is stopped or gets rejected, `SIGCONT` brings the slideshow back. It deliberately
doesn't use `systemctl stop`, because the slideshow's stop action turns the TV off. While `/run/castpi.ready` exists,
the slideshow's `decks/app.py` draws the cast icon using `cast_badge()` from `decks/cast.py`.

## Performance

Measured on a Pi 2B.

| | |
| --- | --- |
| Warm-up after boot or restart | 5 to 10 s |
| Tap Cast to splash | instant |
| Lookup | 2.8 to 3.2 s |
| Tap Cast to video playing | about 6 s |
| Seek or 10 s skip to playing | 1.4 to 2.4 s |
| Dropped frames on start and seeks | 0 |
| CPU while playing | 15 to 30% per core, all 4 cores |
| CPU while idle | about 4% of one core |
| SoC temperature while playing | about 43 °C, no throttling |

## Troubleshooting

| Problem | What to check |
| --- | --- |
| Not in the cast menu | Phone and Pi on the same network and subnet, `systemctl status castpi`, and port 8099 not blocked. |
| Splash, then back to the idle screen | Look at `journalctl -u castpi`. `REJECTED ... Requested format is not available` means there's no H.264 version. Other lookup errors usually mean yt-dlp needs an update. |
| No sound | `cat /proc/asound/cards` has to list HDMI (see [HDMI audio](#hdmi-audio)). The engine logs its `audio sink` when it starts. |
| Video stops partway | Look for `proxy ... retry` and `resuming there` in the log. Lots of them means the network is too slow or YouTube is refusing requests. |
| First cast after boot is slow | That's warm-up, about 10 seconds. With PiDeck, wait for the cast icon on the slideshow. |

## Security

The receiver has no pairing, password or encryption. Anything on the LAN can discover it on port 8099 and cast to
it, and the engine's proxy only listens on `127.0.0.1`. Keep it on a home network you trust and never forward its
ports to the internet.

## Limitations

It only does YouTube, through the YouTube app's own cast. Netflix, Chrome tab casting and other apps use Google's
Cast protocol, which needs Google certification. It's H.264 only and up to 720p30, so videos YouTube only offers in
VP9 or AV1 are rejected on purpose. Seeks snap to the nearest keyframe fragment, up to about 2.5 seconds from where
you tapped, and there are no subtitles.
