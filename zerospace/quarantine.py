"""Remove leftovers safely: everything goes to a quarantine folder first and
can be put back from History for 30 days. Qt-free.

folders/files  moved into the quarantine (rename when on the same drive)
registry keys  exported to a .reg file with reg.exe, then deleted
startup values saved to JSON, then deleted
tasks          XML saved, then schtasks /Delete
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
import uuid

from .paths import IS_WIN, demo_mode, data_dir, system_tool, write_text_atomic
from . import winsafe

KEEP_DAYS = 30
_index_lock = threading.RLock()        # removals, cleaning and undo run in their own threads
NO_WINDOW = 0x08000000


def qdir():
    d = data_dir() / "quarantine"
    d.mkdir(exist_ok=True)
    return d


def _index_path():
    return qdir() / "index.json"


def load_index():
    with _index_lock:
        try:
            return json.loads(_index_path().read_text(encoding="utf-8"))
        except OSError:
            return []
        except ValueError:
            # it says where every quarantined item belongs: keep it, never write over it
            os.replace(_index_path(), qdir() / f"index.damaged-{int(time.time())}.json")
            return []


def _save_index(items):
    with _index_lock:
        write_text_atomic(_index_path(), json.dumps(items, indent=1, ensure_ascii=False))


def _store_batch(batch):
    """Add a batch to History, or update it when it is already there."""
    with _index_lock:
        idx = [b for b in load_index() if b["id"] != batch["id"]]
        _save_index([batch] + idx)


def _new_batch(title, permanent):
    bid = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    bdir = os.path.join(str(qdir()), bid)
    os.makedirs(bdir, exist_ok=True)
    return {"id": bid, "title": title, "time": time.time(), "dir": bdir, "items": [], "permanent": permanent,
            "size": 0, "count": 0, "restored": False}


# ---------------------------------------------------------------- safety
def _protected_dirs():
    env = os.environ
    home = env.get("USERPROFILE") or os.path.expanduser("~")
    sysroot = env.get("SystemRoot", r"C:\Windows")
    dirs = [home, os.path.dirname(home), sysroot, env.get("ProgramFiles", ""), env.get("ProgramFiles(x86)", ""),
            env.get("ProgramW6432", ""), env.get("ProgramData", ""), env.get("APPDATA", ""),
            env.get("LOCALAPPDATA", ""), os.path.join(home, "AppData"), os.path.join(home, "AppData", "LocalLow"),
            os.path.join(env.get("LOCALAPPDATA", ""), "Programs") if env.get("LOCALAPPDATA") else "",
            os.path.join(env.get("ProgramFiles", ""), "Common Files") if env.get("ProgramFiles") else "",
            os.path.join(env.get("ProgramFiles(x86)", ""), "Common Files") if env.get("ProgramFiles(x86)") else "",
            str(data_dir())]
    for sub in ("Documents", "Desktop", "Downloads", "Pictures", "Videos", "Music", "OneDrive"):
        dirs.append(os.path.join(home, sub))
    if demo_mode():
        from . import demo
        e = demo.env()
        dirs += list(e.values()) + [demo.root(), os.path.join(e["USERPROFILE"], "Documents")]
    return {os.path.normcase(os.path.normpath(d)) for d in dirs if d}


def protected_reason(path):
    """Why this folder must never be removed, or ''."""
    p = os.path.normcase(os.path.normpath(path))
    if len(p) <= 3 or p.count(os.sep) < 1 or p in ("/",):
        return "drive root"
    prot = _protected_dirs()
    if p in prot:
        return "system or user folder"
    from .leftovers import SHARED_PUBLISHERS, norm
    if os.path.dirname(p) in prot and norm(os.path.basename(p)) in {norm(x) for x in SHARED_PUBLISHERS}:
        return "shared by many apps"
    sysroot = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows"))
    if IS_WIN and (p == sysroot or p.startswith(sysroot + os.sep)):
        return "inside Windows"
    q = os.path.normcase(str(qdir()))
    if p == q or p.startswith(q + os.sep):
        return "quarantine itself"
    return ""


REG_PROTECTED = {
    r"hkcu\software", r"hklm\software", r"hklm\software\wow6432node", r"hkcu\software\microsoft",
    r"hklm\software\microsoft", r"hklm\software\wow6432node\microsoft", r"hkcu\software\classes",
    r"hklm\software\classes", r"hkcu\software\policies", r"hklm\software\policies",
    r"hklm\software\microsoft\windows\currentversion\uninstall",
    r"hklm\software\wow6432node\microsoft\windows\currentversion\uninstall",
    r"hkcu\software\microsoft\windows\currentversion\uninstall",
    r"hkcu\software\microsoft\windows", r"hklm\software\microsoft\windows",
    r"hklm\software\microsoft\windows nt", r"hklm\system",
}


def reg_cli_path(path):
    """Our key names -> what reg.exe understands (64-bit view)."""
    tag, _, rest = path.partition("\\")
    t = tag.upper()
    if t == "HKLM32":
        rest = re.sub(r"(?i)^software\\", r"SOFTWARE\\WOW6432Node\\", rest)
        t = "HKLM"
    t = {"HKEY_LOCAL_MACHINE": "HKLM", "HKEY_CURRENT_USER": "HKCU"}.get(t, t)
    return f"{t}\\{rest}"


def reg_protected_reason(path):
    p = reg_cli_path(path).lower().rstrip("\\")
    if p in REG_PROTECTED or p.count("\\") < 2:
        return "top-level registry key"
    return winsafe.reg_key_refusal(reg_cli_path(path))


# ---------------------------------------------------------------- moving files
def _move_tree(src, dst, errors):
    """Move src into dst. Fast rename when possible, else file by file so files
    that are in use stay behind (reported in errors)."""
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.rename(src, dst)
        return
    except OSError:
        pass
    if os.path.isfile(src):
        try:
            shutil.move(src, dst)
        except OSError as ex:
            errors.append(f"{src}: {ex.strerror or ex}")
        return
    for dirpath, dirs, files in os.walk(src, topdown=True):
        rel = os.path.relpath(dirpath, src)
        target = os.path.join(dst, rel) if rel != "." else dst
        os.makedirs(target, exist_ok=True)
        for f in files:
            s = os.path.join(dirpath, f)
            try:
                shutil.move(s, os.path.join(target, f))
            except OSError as ex:
                errors.append(f"{s}: {ex.strerror or ex}")
    for dirpath, dirs, files in os.walk(src, topdown=False):
        try:
            os.rmdir(dirpath)
        except OSError:
            pass
    if not errors and os.path.exists(src):
        errors.append(f"{src}: some folders in it could not be moved")


def _run(cmd):
    if demo_mode():
        return 0, ""
    cmd = [system_tool(cmd[0] + ".exe")] + cmd[1:]
    r = subprocess.run(cmd, capture_output=True, text=True, creationflags=NO_WINDOW if IS_WIN else 0,
                       encoding="utf-8", errors="replace")
    return r.returncode, (r.stderr or r.stdout or "").strip()


def _folder_size(p):
    total = 0
    for dirpath, dirs, files in os.walk(p, onerror=lambda e: None):
        for f in files:
            try:
                total += os.lstat(os.path.join(dirpath, f)).st_size
            except OSError:
                pass
    return total


QUARANTINE_RESERVE = 2 * 1000 ** 3     # keep this much free on the quarantine drive


def _space_refusal(lo, bdir):
    """Moving to the quarantine across drives copies the data: refuse when the
    quarantine drive would run out of space."""
    if os.path.splitdrive(os.path.abspath(lo.path))[0].lower() == os.path.splitdrive(os.path.abspath(bdir))[0].lower():
        return ""            # same drive: a rename, takes no space
    need = lo.size or (_folder_size(lo.path) if os.path.isdir(lo.path) else os.path.getsize(lo.path))
    try:
        free = shutil.disk_usage(bdir).free
    except OSError:
        return ""
    if need > free - QUARANTINE_RESERVE:
        from .fmt import size as fs
        drv = os.path.splitdrive(os.path.abspath(bdir))[0] or "the quarantine drive"
        return (f"Not moved: the quarantine is on {drv} with {fs(max(free, 0))} free, this item is {fs(need)}. "
                "Use Delete for good for it.")
    return ""


# ---------------------------------------------------------------- remove one
def _delete_tree(path, errors):
    """Delete for good. Read-only files are made writable first; files in use stay."""
    def retry(func, p, exc):
        if func not in (os.unlink, os.remove, os.rmdir):      # listing or opening failed: a retry deletes nothing
            errors.append(f"{p}: {getattr(exc, 'strerror', None) or exc}")
            return
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError as ex:
            errors.append(f"{p}: {ex.strerror or ex}")
    if os.path.isdir(path) and not os.path.islink(path):
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=retry)
        else:
            shutil.rmtree(path, onerror=lambda f, p, ei: retry(f, p, ei[1]))
    else:
        try:
            os.remove(path)
        except OSError:
            retry(os.remove, path, None)
    if not errors and os.path.lexists(path):
        errors.append(f"{path}: still there")


def _remove_item(lo, bdir, i, permanent=False, installed=()):
    """Returns (record dict for restore, error text or '')."""
    rec = {"kind": lo.kind, "path": lo.path, "size": lo.size, "reason": lo.reason, "owner": lo.owner}
    if lo.kind in ("folder", "file", "userfile"):
        if lo.kind == "userfile":
            why = winsafe.user_file_refusal(lo.path) if not demo_mode() else protected_reason(lo.path)
        else:
            why = protected_reason(lo.path) or (winsafe.path_refusal(lo.path) if not demo_mode() else "")
        why = why or winsafe.installed_refusal(lo.path, installed)
        if why:
            return rec, f"Refused: {why}."
        if not os.path.exists(lo.path):
            return rec, "Already gone."
        errors = []
        if permanent:
            _delete_tree(lo.path, errors)
            rec["deleted"] = True
            if errors and os.path.lexists(lo.path):
                rec["size"] = max(lo.size - _folder_size(lo.path), 0)       # only what was really freed
                return rec, f"{len(errors)} file(s) are in use or need administrator rights and were kept."
            return rec, ""
        dst = os.path.join(bdir, f"{i:03d}", os.path.basename(lo.path.rstrip("\\/")) or "item")
        why = _space_refusal(lo, bdir)
        if why:
            return rec, why
        _move_tree(lo.path, dst, errors)
        rec["stored"] = dst
        if errors:
            rec["partial"] = len(errors)
            rec["size"] = max(lo.size - _folder_size(lo.path), 0)
            moved = os.path.exists(dst)
            msg = f"{len(errors)} file(s) are in use or need administrator rights and were kept."
            if not moved:
                return rec, "Could not move: " + errors[0].split(": ", 1)[-1]
            return rec, msg
        return rec, ""

    if lo.kind in ("registry", "uninstall"):
        why = reg_protected_reason(lo.path)
        if why:
            return rec, f"Refused: {why}."
        key = reg_cli_path(lo.path)
        regfile = os.path.join(bdir, f"{i:03d}.reg")
        rec["stored"] = regfile
        rec["key"] = key
        if demo_mode():
            open(regfile, "w").write(f"Windows Registry Editor Version 5.00\n\n[{key}]\n")
            return rec, ""
        code, out = _run(["reg", "export", key, regfile, "/y", "/reg:64"])
        if code != 0:
            return rec, "Backup failed, key kept: " + (out or "key not found")
        code, out = _run(["reg", "delete", key, "/f", "/reg:64"])
        if code != 0:
            # reg.exe deletes subkeys one by one and can stop halfway: put the backup
            # straight back so a key is never left half deleted.
            _run(["reg", "import", regfile, "/reg:64"])
            return rec, ("Needs administrator rights, key kept." if "denied" in out.lower()
                         else "Delete failed, key kept: " + out)
        return rec, ""

    if lo.kind == "regvalue":
        d = lo.data or {}
        key = reg_cli_path(d["key"])
        rec["data"] = {"key": key, "name": d.get("name", "")}
        why = winsafe.reg_value_refusal(key, d.get("name", ""))
        if why:
            return rec, f"Refused: {why}."
        if demo_mode():
            rec["stored"] = "demo"
            return rec, ""
        import base64
        import winreg
        tag, _, sub = key.partition("\\")
        hive = winreg.HKEY_CURRENT_USER if tag == "HKCU" else winreg.HKEY_LOCAL_MACHINE
        try:
            with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
                val, typ = winreg.QueryValueEx(k, d.get("name", ""))
                if isinstance(val, bytes):
                    store = {"b64": base64.b64encode(val).decode()}
                else:
                    store = {"v": val}
                rec["data"].update(type=typ, **store)
                rec["stored"] = "inline"
                winreg.DeleteValue(k, d.get("name", ""))
        except PermissionError:
            return rec, "Needs administrator rights."
        except FileNotFoundError:
            return rec, "Already gone."
        except OSError as ex:
            return rec, f"Could not remove: {ex}"
        return rec, ""

    if lo.kind == "service":
        d = lo.data or {}
        name = d.get("service", "")
        regfile = os.path.join(bdir, f"{i:03d}-service.reg")
        rec["data"] = d
        why = winsafe.service_refusal(name) if not demo_mode() else ""
        if why:
            return rec, f"Refused: {why}."
        rec["stored"] = regfile
        rec["key"] = reg_cli_path(d.get("key", ""))
        if demo_mode():
            open(regfile, "w").write("demo")
            return rec, ""
        code, out = _run(["reg", "export", rec["key"], regfile, "/y", "/reg:64"])
        if code != 0:
            return rec, "Backup failed, service kept: " + (out or "not found")
        _run(["sc", "stop", name])
        code, out = _run(["sc", "delete", name])
        if code != 0 and "1072" not in out:          # 1072 = already marked for deletion
            return rec, ("Needs administrator rights." if "denied" in out.lower() or "FAILED 5" in out
                         else "Could not delete service: " + out)
        return rec, ""

    if lo.kind == "startup":
        d = lo.data or {}
        rec["data"] = d
        why = winsafe.startup_refusal(d) if not demo_mode() else ""
        if why:
            return rec, f"Refused: {why}."
        if "file" in d:
            dst = os.path.join(bdir, f"{i:03d}", os.path.basename(d["file"]))
            errors = []
            _move_tree(d["file"], dst, errors)
            rec["stored"] = dst
            return rec, errors[0] if errors else ""
        if demo_mode():
            return rec, ""
        import winreg
        hive = winreg.HKEY_CURRENT_USER if d.get("hive") == "HKCU" else winreg.HKEY_LOCAL_MACHINE
        try:
            with winreg.OpenKey(hive, d["key"], 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
                winreg.DeleteValue(k, d["name"])
        except PermissionError:
            return rec, "Needs administrator rights."
        except OSError as ex:
            return rec, f"Could not remove: {ex}"
        return rec, ""

    if lo.kind == "task":
        d = lo.data or {}
        xml_copy = os.path.join(bdir, f"{i:03d}-task.xml")
        try:
            if d.get("xml") and os.path.exists(d["xml"]):
                shutil.copyfile(d["xml"], xml_copy)
                rec["stored"] = xml_copy
        except OSError:
            pass
        rec["data"] = d
        why = winsafe.task_refusal(d.get("task", lo.path))
        if why:
            return rec, f"Refused: {why}."
        code, out = _run(["schtasks", "/Delete", "/TN", d.get("task", lo.path), "/F"])
        if code != 0:
            return rec, ("Needs administrator rights." if "denied" in out.lower() else out or "Delete failed.")
        return rec, ""
    return rec, f"Unknown item type {lo.kind}"


def remove(items, title, progress=None, permanent=False, restore_point=False, log=None):
    """Remove leftovers. permanent=False moves files to the quarantine (undo for
    30 days); permanent=True deletes files for good. Registry items are always
    backed up to .reg/JSON first, so they can still be put back.
    restore_point=True makes a Windows restore point first when registry items
    are in the batch (needs admin). Sets lo.result on each item.
    Returns the batch record (also saved in the History index)."""
    log = log or (lambda m: None)
    batch = _new_batch(title, permanent)
    bdir, records = batch["dir"], batch["items"]
    last_save = time.monotonic()
    reg_kinds = ("registry", "regvalue", "service")
    too_many = winsafe.batch_refusal(sum(1 for lo in items if lo.kind in reg_kinds))
    installed = []
    if not demo_mode() and any(lo.kind in ("folder", "file", "userfile") for lo in items):
        from . import winapps
        try:   # fresh list, so an app uninstalled a minute ago no longer counts
            installed = [a.folder for a in winapps.list_apps(include_system=True) if a.folder]
        except Exception:
            installed = []
    if restore_point and not too_many and any(lo.kind in reg_kinds + ("uninstall", "task") for lo in items):
        from . import restorepoints, winapps
        from .settings import SETTINGS
        if winapps.is_admin() or demo_mode():
            if progress:
                progress(0, len(items), "Creating restore point…")
            restorepoints.create(f"ZeroSpace: before removing {title}"[:200], "MODIFY_SETTINGS",
                                 SETTINGS.allow_many_restore_points, log)
    for i, lo in enumerate(items):
        if progress:
            progress(i, len(items), lo.path)
        if too_many and lo.kind in reg_kinds:
            lo.result = "Refused: " + too_many
            records.append({"kind": lo.kind, "path": lo.path, "size": 0, "error": lo.result, "done": False})
            continue
        try:
            rec, err = _remove_item(lo, bdir, i, permanent, installed)
        except Exception as ex:          # never crash halfway through a batch
            rec, err = {"kind": lo.kind, "path": lo.path, "size": lo.size}, f"Error: {ex}"
        rec["error"] = err
        rec["done"] = not err or err.endswith("were kept.") or err == "Already gone."
        lo.result = err or ("Deleted" if rec.get("deleted") else "In quarantine")
        records.append(rec)
        _count(batch)
        # save as it goes: after a crash or power cut, History still knows what was moved
        if time.monotonic() - last_save > 1.0:
            _store_batch(batch)
            last_save = time.monotonic()
    _store_batch(batch)
    return batch


def _count(batch):
    done = [r for r in batch["items"] if r["done"] and (r.get("stored") or r.get("deleted"))]
    batch["size"] = sum(r.get("size") or 0 for r in done)
    batch["count"] = len(done)


def record(title, records, permanent=True):
    """Add a History entry for work done outside remove() (Quick wins cleaning,
    hibernation). records: dicts with kind, path, size and done/deleted/stored."""
    batch = _new_batch(title, permanent)
    done = [r for r in records if r.get("done")]
    batch.update(items=records, size=sum(r.get("size") or 0 for r in done), count=len(done))
    _store_batch(batch)
    return batch


# ---------------------------------------------------------------- restore / purge
def restore(batch_id):
    """Put everything from a batch back. Returns list of error strings."""
    batch = next((b for b in load_index() if b["id"] == batch_id), None)
    if not batch:
        return ["Not found in History."]
    errors = []
    for rec in batch["items"]:
        if not rec.get("done") or not rec.get("stored") or rec.get("back"):
            continue
        kind = rec["kind"]
        try:
            if kind in ("folder", "file", "userfile") or (kind == "startup" and "file" in (rec.get("data") or {})):
                target = rec["data"]["file"] if kind == "startup" else rec["path"]
                if os.path.exists(target) and kind != "folder":
                    errors.append(f"{target}: exists already, kept the current one")
                    continue
                if os.path.exists(target):            # folder recreated by the app: merge
                    errs = []
                    for dirpath, dirs, files in os.walk(rec["stored"]):
                        rel = os.path.relpath(dirpath, rec["stored"])
                        t = os.path.join(target, rel) if rel != "." else target
                        os.makedirs(t, exist_ok=True)
                        for f in files:
                            if not os.path.exists(os.path.join(t, f)):
                                try:
                                    shutil.move(os.path.join(dirpath, f), os.path.join(t, f))
                                except OSError as ex:
                                    errs.append(str(ex))
                    errors += errs
                else:
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    shutil.move(rec["stored"], target)
            elif kind == "regvalue":
                d = rec["data"]
                if not demo_mode():
                    import base64
                    import winreg
                    tag, _, sub = d["key"].partition("\\")
                    hive = winreg.HKEY_CURRENT_USER if tag == "HKCU" else winreg.HKEY_LOCAL_MACHINE
                    val = base64.b64decode(d["b64"]) if "b64" in d else d.get("v")
                    with winreg.CreateKeyEx(hive, sub, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
                        winreg.SetValueEx(k, d["name"], 0, d["type"], val)
            elif kind in ("registry", "uninstall", "service"):
                code, out = _run(["reg", "import", rec["stored"], "/reg:64"])
                if code != 0:
                    errors.append(f"{rec['path']}: {out or 'import failed'}")
                    continue
            elif kind == "startup":
                d = rec["data"]
                if not demo_mode():
                    import winreg
                    hive = winreg.HKEY_CURRENT_USER if d.get("hive") == "HKCU" else winreg.HKEY_LOCAL_MACHINE
                    with winreg.CreateKeyEx(hive, d["key"], 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
                        winreg.SetValueEx(k, d["name"], 0, winreg.REG_SZ, d["value"])
            elif kind == "hibernate":
                from .quickwins import set_hibernation
                ok, msg = set_hibernation(True)
                if not ok:
                    errors.append(f"Hibernation: {msg}")
                    continue
            elif kind == "task":
                d = rec.get("data") or {}
                code, out = _run(["schtasks", "/Create", "/TN", d.get("task", rec["path"]), "/XML", rec["stored"], "/F"])
                if code != 0:
                    errors.append(f"{rec['path']}: {out or 'could not recreate task'}")
                    continue
            rec["back"] = True
        except Exception as ex:
            errors.append(f"{rec['path']}: {ex}")
    batch["restored"] = all(r.get("back") or not r.get("done") or not r.get("stored") for r in batch["items"])
    with _index_lock:           # History may have changed while files were moving back
        _save_index([batch if b["id"] == batch_id else b for b in load_index()])
    if batch["restored"]:
        shutil.rmtree(batch["dir"], ignore_errors=True)
    return errors


def can_undo(batch):
    """True while something in this batch can still be put back."""
    return not batch.get("restored") and any(r.get("done") and r.get("stored") and not r.get("back")
                                             for r in batch["items"])


def _purge_where(match):
    """Delete the stored files of matching batches and drop them from History. A
    batch whose files can't all be deleted stays listed. Returns how many stayed."""
    gone, stuck = set(), 0
    for b in [b for b in load_index() if match(b)]:
        errors = []
        if os.path.isdir(b["dir"]):
            _delete_tree(b["dir"], errors)
        if errors:
            stuck += 1
        else:
            gone.add(b["id"])
    if gone:
        with _index_lock:
            _save_index([b for b in load_index() if b["id"] not in gone])
    return stuck


def purge(batch_id):
    return _purge_where(lambda b: b["id"] == batch_id)


def purge_all():
    return _purge_where(lambda b: True)


def purge_old(days=KEEP_DAYS):
    cutoff = time.time() - days * 86400
    return _purge_where(lambda b: b["time"] < cutoff)


def total_size():
    return sum(_folder_size(b["dir"]) for b in load_index() if not b.get("restored") and os.path.isdir(b["dir"]))
