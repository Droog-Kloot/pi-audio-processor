# Pi Audio Processor

A Raspberry Pi based real-time audio processor using CamillaDSP and a browser-based control panel.

## Features
- Stereo or mono processing
- Input and output gain
- 10-band parametric graphic EQ with calculated frequency response
- Butterworth low-pass filter, 12–96 dB/oct
- Compressor and sample clipping limiter (not true peak or look-ahead)
- Independent effect bypass
- Live peak meters
- Persistent settings and named presets
- Automatic startup using systemd

## Tested setup
Raspberry Pi 4, Raspberry Pi OS / Debian 13 (64-bit), CamillaDSP 4.1.3.
The current test configuration uses ALSA Loopback for capture and the onboard headphone output for playback. Physical ADC/DAC HAT support is pending.

## Setup
Install CamillaDSP 4.1.3 for Linux aarch64 from the [upstream releases](https://github.com/HEnquist/camilladsp/releases) into /usr/local/bin/camilladsp.

```sh
sudo apt install git python3-venv alsa-utils
git clone https://github.com/Droog-Kloot/pi-audio-processor.git
cd pi-audio-processor
python3 -m venv .venv
.venv/bin/pip install flask websocket-client pyyaml
sudo modprobe snd-aloop
camilladsp -c config/processor-test.yml
bash install-services.sh
```

Open http://audio-dsp.local:8080 (replace the hostname if needed).
For a test signal:
```sh
speaker-test -D hw:Loopback,0,0 -c 2 -r 48000 -F S32_LE -t sine -f 440
```

Keep playback volume low when testing.

## Management
```sh
systemctl status pi-audio-dsp pi-audio-web
sudo systemctl restart pi-audio-dsp pi-audio-web
journalctl -u pi-audio-dsp -f
```

Local settings are stored in state/active.yml and presets in state/presets/. Back these up before reinstalling.

## Security and development status
The web interface has no authentication and uses Flask's development server. Use only on a trusted local network; do not expose port 8080 to the internet. The current hardware-independent test setup has been tested by the project owner. Fresh installation and physical ADC/DAC integration still require validation.

## Credits
This independent, AI-assisted (vibe-coded) project uses CamillaDSP by Henrik Enquist. It is not affiliated with or endorsed by the CamillaDSP author or project.
