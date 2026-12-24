"""Windows restore points: list, create, delete, restore. Qt-free.

Uses Windows PowerShell 5.1 cmdlets (Get-ComputerRestorePoint, Checkpoint-Computer,
Restore-Computer, Enable-ComputerRestore) and srclient.dll SRRemoveRestorePoint.
All of them need administrator rights.
"""
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass

from .paths import IS_WIN, demo_mode, data_dir, system_tool

SR_KEY = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\SystemRestore"
TYPES = {0: "App installed", 1: "App uninstalled", 7: "Windows Update", 10: "Driver installed",
         12: "Settings changed", 13: "Cancelled"}


@dataclass
class RestorePoint:
    seq: int
    description: str
    kind: int
    created: float       # timestamp

    @property
    def kind_label(self):
        return TYPES.get(self.kind, f"Type {self.kind}")

    @property
    def by_zerospace(self):
        return self.description.lower().startswith("zerospace")


def ps_quote(text):
    """Text as a PowerShell string that is never read as code. App names come from
    the registry, where any program can write them. PowerShell also accepts
    typographic quotes as string ends, so those become plain ones first."""
    text = re.sub("[\u2018\u2019\u201a\u201b]", "'", str(text))
    return "'" + text.replace("'", "''") + "'"


def _ps(script, timeout=180):
    r = subprocess.run([system_tool("powershell.exe"), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-Command", script], capture_output=True, text=True, timeout=timeout,
                       creationflags=0x08000000, encoding="utf-8", errors="replace")
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def _first_line(s):
    return next((x.strip() for x in (s or "").splitlines() if x.strip()), "")


# ---------------------------------------------------------------- demo store
def _demo_file():
    return data_dir() / "demo-restore-points.json"


def _demo_load():
    f = _demo_file()
    if not f.exists():
        now = time.time()
        pts = [
            {"seq": 41, "description": "Windows Update", "kind": 7, "created": now - 20 * 86400},
            {"seq": 42, "description": "Installed NVIDIA Graphics Driver", "kind": 10, "created": now - 12 * 86400},
            {"seq": 43, "description": "ZeroSpace: before uninstalling CCleaner", "kind": 1, "created": now - 3 * 86400},
            {"seq": 44, "description": "Scheduled checkpoint", "kind": 12, "created": now - 86400},
        ]
        f.write_text(json.dumps(pts))
    return json.loads(f.read_text())


def _demo_save(pts):
    _demo_file().write_text(json.dumps(pts))


# ---------------------------------------------------------------- API
def list_points():
    """Returns (points newest first, error message or "")."""
    if demo_mode():
        pts = [RestorePoint(**p) for p in _demo_load()]
        return sorted(pts, key=lambda p: -p.created), ""
    if not IS_WIN:
        return [], "Restore points exist only on Windows."
    script = ("$ErrorActionPreference='Stop'; "
              "$p = @(Get-ComputerRestorePoint | ForEach-Object { [pscustomobject]@{ seq=[int]$_.SequenceNumber; "
              "description=[string]$_.Description; kind=[int]$_.RestorePointType; "
              "created=([DateTimeOffset]$_.ConvertToDateTime($_.CreationTime)).ToUnixTimeSeconds() } }); "
              "ConvertTo-Json -InputObject $p -Compress")
    try:
        code, out, err = _ps(script, 60)
    except Exception as ex:
        return [], str(ex)
    if code != 0:
        return [], _first_line(err) or "Could not read restore points."
    if not out:
        return [], ""
    data = json.loads(out)
    if isinstance(data, dict):
        data = [data]
    pts = [RestorePoint(int(d["seq"]), d.get("description") or "", int(d.get("kind") or 0), float(d["created"]))
           for d in data]
    return sorted(pts, key=lambda p: -p.created), ""


def allow_many_per_day(enable=True):
    """Windows skips a new restore point if one exists from the last 24 h.
    SystemRestorePointCreationFrequency=0 (minutes) removes that limit."""
    if demo_mode() or not IS_WIN:
        return True
    import winreg
    try:
        k = winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, SR_KEY, 0,
                               winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY)
        with k:
            if enable:
                winreg.SetValueEx(k, "SystemRestorePointCreationFrequency", 0, winreg.REG_DWORD, 0)
            else:
                try:
                    winreg.DeleteValue(k, "SystemRestorePointCreationFrequency")
                except OSError:
                    pass
        return True
    except OSError:
        return False


def create(description, kind="MODIFY_SETTINGS", allow_multiple=True, log=print):
    description = " ".join(description.split())[:200]
    if demo_mode():
        pts = _demo_load()
        pts.append({"seq": max([p["seq"] for p in pts] + [0]) + 1, "description": description,
                    "kind": 1 if "UNINSTALL" in kind else 12, "created": time.time()})
        _demo_save(pts)
        time.sleep(0.6)
        log(f"Restore point created: {description}")
        return True
    if not IS_WIN:
        return False
    if allow_multiple:
        allow_many_per_day(True)
    before = {p.seq for p in list_points()[0]}
    try:
        code, out, err = _ps(f'Checkpoint-Computer -Description {ps_quote(description)} -RestorePointType {kind} '
                             f'-ErrorAction Stop -WarningAction Continue 3>&1', 240)
    except Exception as ex:
        log(f"Restore point failed: {ex}")
        return False
    if code != 0:
        msg = _first_line(err) or _first_line(out)
        if "disabled" in msg.lower() or "0x80042306" in msg or "service" in msg.lower():
            msg += " System Protection is probably off for C:. Turn it on in the Restore points tab."
        log("Restore point failed: " + msg)
        return False
    after = {p.seq for p in list_points()[0]}
    if after - before:
        log(f"Restore point created: {description}")
        return True
    log("Windows skipped the restore point (one was made in the last 24 h). "
        "Turn on 'Allow more than one per day' in the Restore points tab.")
    return True


def delete(seq):
    if demo_mode():
        _demo_save([p for p in _demo_load() if p["seq"] != seq])
        return ""
    if not IS_WIN:
        return "Windows only"
    import ctypes
    from ctypes import wintypes
    try:
        fn = ctypes.windll.srclient.SRRemoveRestorePoint
        fn.argtypes = [wintypes.DWORD]
        fn.restype = wintypes.DWORD
        r = fn(int(seq))
    except Exception as ex:
        return str(ex)
    return "" if r == 0 else f"Windows error {r}"


def restore(seq):
    """Starts a system restore. Windows restarts right away. Returns error text or ''."""
    if demo_mode():
        return "Demo mode: a real PC would restart now and roll back."
    try:
        code, out, err = _ps(f"Restore-Computer -RestorePoint {int(seq)} -Confirm:$false -ErrorAction Stop", 120)
    except Exception as ex:
        return str(ex)
    return "" if code == 0 else (_first_line(err) or "Restore failed.")


def enable_protection(drive=None):
    if demo_mode():
        return ""
    drive = drive or (os.environ.get("SystemDrive", "C:") + "\\")
    try:
        code, out, err = _ps(f'Enable-ComputerRestore -Drive "{drive}" -ErrorAction Stop', 120)
    except Exception as ex:
        return str(ex)
    if code != 0:
        return _first_line(err) or "Could not turn on System Protection."
    # give it some space: 8% of the drive
    _ps(f'vssadmin resize shadowstorage /for={drive.rstrip(chr(92))} /on={drive.rstrip(chr(92))} /maxsize=8%', 60)
    return ""


def open_windows_ui():
    if IS_WIN and not demo_mode():
        subprocess.Popen([system_tool("rstrui.exe")], creationflags=0x08000000)
