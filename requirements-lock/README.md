# Offline Wheel Installation Guide

This repository is designed to run with **zero internet access at runtime**.
On an air-gapped or restricted corporate machine, stage wheels once on an
approved networked workstation and transfer the `wheels/` folder via your
approved internal channel.

## 1. Python Version Check

Supported: **Python 3.12 – 3.13** (tested on **Python 3.13.14**; `numpy==2.5.4` requires Python `>= 3.12`).

```powershell
python --version
```

## 2. Stage Wheels (On a Networked Machine)

Match the target OS, CPU architecture, and Python minor version (e.g., Windows
x64, Python 3.13):

```powershell
python -m pip download -r requirements-lock/requirements-full.lock.txt -d requirements-lock/wheels
```

> Note: `requirements-lock/wheels/` is excluded from Git by `.gitignore` so
> large platform-specific binary wheels are not committed to source control.

## 3. Install Offline (On the Target Machine)

Create a fresh virtual environment and install strictly from local wheels:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --no-index --find-links requirements-lock/wheels -r requirements-lock/requirements-full.lock.txt
```

If you only need direct dependencies and your target mirrors PyPI internally:

```powershell
python -m pip install -r requirements.txt
```

## 4. Verify the Vendored Model File

Verify `models/hand_landmarker.task` against `models/SHA256SUMS.txt`:

Windows (PowerShell):

```powershell
Get-FileHash models\hand_landmarker.task -Algorithm SHA256
Get-Content models\SHA256SUMS.txt
```

macOS / Linux:

```bash
sha256sum -c models/SHA256SUMS.txt
```

## 5. Offline Pre-Flight Check

Run without launching the GUI to confirm Python version, local model presence,
and core imports:

```powershell
python main.py --check-only
```
