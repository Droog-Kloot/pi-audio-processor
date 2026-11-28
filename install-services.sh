#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
RUN_USER="$(id -un)"
if [ "$RUN_USER" = root ]; then echo "Run as your normal user, not root"; exit 1; fi
test -x "$ROOT/.venv/bin/python"
command -v camilladsp >/dev/null
sudo tee /etc/systemd/system/pi-audio-dsp.service >/dev/null <<EOF
[Unit]
Description=Pi Audio Processor DSP
After=sound.target
[Service]
Type=simple
User=$RUN_USER
SupplementaryGroups=audio
WorkingDirectory=$ROOT
ExecStart=/bin/bash "$ROOT/start-dsp.sh"
Restart=on-failure
RestartSec=3
[Install]
WantedBy=multi-user.target
EOF
sudo tee /etc/systemd/system/pi-audio-web.service >/dev/null <<EOF
[Unit]
Description=Pi Audio Processor Web Interface
After=network.target pi-audio-dsp.service
Wants=pi-audio-dsp.service
[Service]
Type=simple
User=$RUN_USER
WorkingDirectory=$ROOT
ExecStart="$ROOT/.venv/bin/python" "$ROOT/backend/server.py"
Restart=on-failure
RestartSec=3
[Install]
WantedBy=multi-user.target
EOF
echo snd-aloop | sudo tee /etc/modules-load.d/pi-audio-loopback.conf >/dev/null
sudo modprobe snd-aloop
sudo systemctl daemon-reload
sudo systemctl enable --now pi-audio-dsp.service pi-audio-web.service
