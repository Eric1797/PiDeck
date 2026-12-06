#!/bin/sh
# castpi install: YouTube cast receiver (DIAL) that plays H.264 only, HW-decoded, to /dev/fb0.
# Run on the Pi as root from this folder: sh install.sh
set -e
DIR=/opt/castpi
NODE_VER=v22.12.0
apt-get install -y --no-install-recommends gstreamer1.0-tools gstreamer1.0-plugins-base \
  gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-libav gstreamer1.0-alsa gstreamer1.0-x \
  python3-gi gir1.2-gstreamer-1.0 python3-pil fonts-roboto ffmpeg python3-venv xz-utils curl
mkdir -p $DIR
cp receiver.mjs engine.py jsc-server.cjs package.json $DIR/
cp castpi.service /etc/systemd/system/
# Debian's node 18 is too old for yt-dlp's YouTube JS challenge solver; use the official armv7l build.
if [ ! -x $DIR/node/bin/node ]; then
  curl -fsSL https://nodejs.org/dist/$NODE_VER/node-$NODE_VER-linux-armv7l.tar.xz | tar -xJ -C $DIR
  mv $DIR/node-$NODE_VER-linux-armv7l $DIR/node
fi
[ -x $DIR/venv/bin/yt-dlp ] || python3 -m venv $DIR/venv
$DIR/venv/bin/pip install -q -U "yt-dlp[default]"
cd $DIR && PATH=$DIR/node/bin:$PATH npm install --omit=dev --no-audit --no-fund
systemctl daemon-reload
systemctl enable castpi && systemctl restart castpi
