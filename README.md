# Ollama Monitor

A lightweight always-on-top Windows desktop widget for monitoring a remote Ollama model server. Displays GPU stats, loaded models, VRAM usage, and server health in real time. No installer. Stdlib only.

![Python](https://img.shields.io/badge/python-3.10%2B-blue) ![Platform](https://img.shields.io/badge/platform-Windows-lightgrey) ![License](https://img.shields.io/badge/license-MIT-green)

## Features

- **Multi-GPU support** — displays all GPUs (tested: RTX 4070 + dual RTX 3090)
- **Live VRAM bars** per GPU with utilization and temperature
- **Loaded model tracking** — shows active models, size, and which processor they're on
- **Resizable window** — drag to any size you want
- **Dark gold UI** — high contrast, always-on-top, easy to glance at while working
- **SSH-based GPU polling** — no agent required on the server, just `nvidia-smi`
- Polls every 5 seconds. Zero external dependencies.

## Setup

See [SETUP.md](SETUP.md) for full instructions.

**Quick start:**
1. Install Python 3.10+ (check "Add to PATH")
2. Edit the `CONFIG` block at the top of `monitor.py` with your server IP and SSH user
3. Set up passwordless SSH key auth to your Ollama server
4. Run `launch.bat` or create a desktop shortcut to it

## Config

```python
HOST          = '192.168.0.5'   # Ollama server IP
PORT          = 11434            # Ollama port
SSH_USER      = 'jbmodel'        # SSH user on the server
POLL_INTERVAL = 5                # seconds between polls
```

## Requirements

- Python 3.10+ for Windows
- SSH access to the Ollama server (passwordless recommended)
- `nvidia-smi` available on the server

---

*Hail Libertas. Hail Reaper.*
