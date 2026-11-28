# Pi Audio Processor

Development status: pre-alpha, AI-assisted (vibecoded) independent project. Not affiliated with CamillaDSP or HiFiBerry.

## Target
Raspberry Pi 4, Raspberry Pi OS Lite 64-bit, ALSA full-duplex ADC/DAC HAT (not yet selected), CamillaDSP and local browser control.

## Planned features
- 10-band EQ
- Stereo/mono mixer (0.5 L + 0.5 R)
- Compressor, limiter, input/output gain
- High-pass and low-pass filters
- Live meters, presets, bypass, persistent settings
- systemd startup and installation script

## Initial settings
48 kHz, 256 samples per chunk, mono, input gain -6 dB, output gain 0 dB, compressor threshold -18 dBFS, ratio 4:1, attack 10 ms, release 150 ms, limiter ceiling -1 dBFS, low-pass 10 kHz.

## Validation
Audio device configuration, actual latency, limiter behavior and hardware stability must be verified before a release. This document is a specification, not an implemented application.
