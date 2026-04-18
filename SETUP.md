# Ollama Monitor — Setup Guide

A lightweight desktop widget that polls a remote Ollama server and displays GPU stats, loaded models, and server health. No installer. No dependencies beyond Python itself.

---

## Prerequisites

### Python 3.10+ for Windows
- Download from https://www.python.org/downloads/
- During setup, **check "Add Python to PATH"** — the launcher needs it
- No third-party packages required; the widget uses stdlib only (tkinter, urllib, subprocess, threading)

### SSH Key Auth to the Ollama Server
- The widget SSHs into `usrname@192.168.X.XXX` to fetch GPU stats via `nvidia-smi`
- **Recommended:** Set up passwordless SSH key auth so the widget runs silently
  ```
  # On Windows (PowerShell):
  ssh-keygen -t ed25519 -C "ollama-monitor"
  # Then copy your public key to the server:
  ssh-copy-id usrname@192.168.X.XXX
  ```
- **If you skip this:** SSH will prompt for a password the first time a GPU poll runs. The prompt appears in a hidden subprocess — the GPU fields will show `N/A` until key auth is configured. HTTP metrics (version, models) still work without SSH.
- **First connection note:** The launcher uses `StrictHostKeyChecking=accept-new`. On the very first connection, SSH will auto-accept and store the server's host key. You will not be prompted to type "yes". Subsequent connections verify against the stored key.

### To retarget a different server
Edit the CONFIG block at the top of `monitor.py`:
```python
HOST     = '192.168.X.XXX'   # ← change to your server's IP
SSH_USER = 'usename'         # ← change to your SSH username
PORT     = 11434             # ← change if Ollama runs on a non-default port
```

---

## File Setup

You need exactly **two files** in the **same folder**:

```
C:\Users\YourName\OllamaMonitor\
    monitor.py
    launch.bat
```

Any folder works. They just have to be together — `launch.bat` finds `monitor.py` by its own location, not by the desktop shortcut's location.

---

## Creating the Desktop Shortcut

1. Open File Explorer and navigate to the folder containing both files
2. **Right-click** `launch.bat`
3. Select **Send To → Desktop (create shortcut)**
4. (Optional) Rename the shortcut on your desktop to "Ollama Monitor"

> **Why a shortcut instead of moving the file?**
> The `.bat` locates `monitor.py` relative to itself. If you move the `.bat` without `monitor.py`, it won't work. The shortcut keeps both files in their folder while giving you a desktop launch point.

---

## Launching

Double-click the desktop shortcut. The monitor window appears immediately (no terminal window).

- The widget is **always-on-top** by default
- It polls every 5 seconds
- Close the window normally to exit

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Python not found" popup | Install Python 3.10+ and check "Add to PATH" |
| GPU fields show `N/A` | Set up SSH key auth; verify `ssh usrname@192.168.X.XXX nvidia-smi` works from PowerShell |
| "monitor.py not found" popup | Both files must be in the same folder |
| Window doesn't appear | Check Task Manager for `pythonw.exe`; may be blocked by antivirus |
| Wrong server | Edit `HOST` / `SSH_USER` / `PORT` in `monitor.py` |
