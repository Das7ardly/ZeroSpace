"""Run: python -m tests.test_core   (no Qt needed)"""
import os
import tempfile

os.environ.setdefault("ZEROSPACE_DATA_DIR", tempfile.mkdtemp())
os.environ["ZEROSPACE_DEMO"] = "1"

from zerospace import scanner, treemap, leftovers as L, winapps, demo  # noqa: E402

root = demo.build()
res = scanner.scan(root)
assert res.root.size == sum(c.size for c in res.root.children), "sizes add up"
assert res.root.find(os.path.join(root, "Users", "Kikka", "Downloads")).size > 60e9
assert len(treemap.squarify([5, 3, 2, 1], 0, 0, 100, 50)) == 4

V = L.name_variants
assert "premierepro" in V("Adobe Premiere Pro 2025", "Adobe Inc.")
assert V("Go", "Google") == []                       # too short, never matches
assert "steam" in V("Steam", "Valve Corporation")
assert "mkvtoolnix" in V("MKVToolNix 88.0 (64-bit)", "Moritz Bunkus")
assert L.clean_publisher("Zoom Communications, Inc.") == "Zoom Communications"
assert winapps.split_command(r"C:\Program Files\X App\uninst.exe /S") == (r"C:\Program Files\X App\uninst.exe", "/S")
assert winapps.split_command('"C:\\a b\\u.exe" --uninstall') == ("C:\\a b\\u.exe", "--uninstall")
assert winapps.msi_fix("MsiExec.exe", "/I{1234}") == "/X{1234}"

apps = winapps.list_apps()
adobe = [a for a in apps if a.name.startswith("Adobe")][0]
found = L.scan(adobe, [a for a in apps if a is not adobe], winapps.startup_entries(), True)
docs = [f for f in found if "Documents" in f.path]
assert docs and all(f.confidence == L.REVIEW and not f.checked for f in docs), "Documents never pre-ticked"
assert not any(f.path.endswith(os.sep + "Adobe") for f in found), "shared publisher folder never offered"
print("all core checks passed")

# ---- quarantine: remove + put back
from zerospace import quarantine, orphans  # noqa: E402
from zerospace.leftovers import Leftover, SAFE  # noqa: E402

e = demo.env()
victim = os.path.join(e["APPDATA"], "ZsTestLeftover")
os.makedirs(os.path.join(victim, "sub"), exist_ok=True)
open(os.path.join(victim, "sub", "a.txt"), "w").write("hello")
items = [Leftover("folder", victim, "test", SAFE, 5, True),
         Leftover("folder", e["APPDATA"], "must refuse", SAFE, 0, True),
         Leftover("registry", r"HKCU\Software", "must refuse", SAFE, 0, True),
         Leftover("registry", r"HKCU\Software\ZsTest", "fake key", SAFE, 0, True)]
batch = quarantine.remove(items, "test batch")
assert not os.path.exists(victim), "folder moved"
assert items[0].result == "In quarantine"
assert items[1].result.startswith("Refused"), items[1].result
assert items[2].result.startswith("Refused"), items[2].result
assert quarantine.load_index()[0]["id"] == batch["id"]
errs = quarantine.restore(batch["id"])
assert not errs, errs
assert open(os.path.join(victim, "sub", "a.txt")).read() == "hello", "put back"
assert quarantine.protected_reason(os.path.join(e["LOCALAPPDATA"], "Microsoft")) == "shared by many apps"
assert quarantine.reg_cli_path(r"HKLM32\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\X") == \
    r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\X"
found = orphans.scan()
assert any(lo.kind == "uninstall" for lo in found)
assert not any("Spotify" in lo.path for lo in found), "installed app's data is not an orphan"
print("quarantine + orphan checks passed")

# ---- deep registry matching rules (no registry needed)
from zerospace.regdeep import Needles  # noqa: E402
from zerospace.winapps import App  # noqa: E402

ks = App(key="k", name="Kingston SSD Manager", publisher="Kingston Technology Company, Inc.",
         location=r"C:\Program Files (x86)\Kingston_SSD_Manager", exes=["KSM.exe", "KingstonSSDManager.exe"])
nd = Needles(ks, [])
assert "ssdmanager" in nd.variants
assert nd.key_name_hit("Kingston SSD Manager")
assert nd.key_name_hit("KingstonSSDManager_RASAPI32")
assert nd.key_name_hit("SSD Manager")
assert not nd.key_name_hit("Kingston")             # vendor alone is handled as publisher, not as the app
assert not nd.key_name_hit("SSD")
assert nd.data_hit(r'"C:\Program Files (x86)\Kingston_SSD_Manager\KSM.exe" --tray')
assert nd.data_hit(r"C:\Program Files (x86)\Kingston_SSD_Manager\KingstonSSDManager.exe.FriendlyAppName")
assert not nd.data_hit(r"C:\Program Files\Other\KSM2.exe")
assert "kingston" in nd.pub_words
print("deep registry rules passed")

os.environ["ProgramW6432"] = r"C:\Program Files"
ks2 = App(key="k", name="Kingston SSD Manager x64 1.5.5.3", publisher="@2021 Kingston Digital, Inc.",
          location=r"C:\Program Files\Kingston_SSD_Manager")
nd2 = Needles(ks2, [])
assert nd2.data_hit(r"{6D809377-6AF0-444B-8957-A3773F02200E}\Kingston_SSD_Manager\KSM_Gen15.exe"), "known folder GUID"
assert nd2.data_hit(r"C:\Program Files\Kingston_SSD_Manager\vc_redist.x64.exe.FriendlyAppName")
assert nd2.key_name_hit("SSD Manager") and "kingston" in nd2.pub_words
print("kingston real-world records matched")

ks3 = App(key="k", name="Kingston SSD Manager x64 1.5.5.3", publisher="@2021 Kingston Digital, Inc.",
          location=r"C:\Program Files\Kingston_SSD_Manager", exes=["KSM_Gen15.exe", "unins000.exe", "vc_redist.x64.exe"])
nd3 = Needles(ks3, [])
assert not nd3.data_hit(r"C:\ZKBioTime\unins000.exe"), "other app's uninstaller is not ours"
assert not nd3.key_name_hit("unins000.exe")
assert nd3.data_hit(r"{6D809377-6AF0-444B-8957-A3773F02200E}\Kingston_SSD_Manager\KSM_Gen15.exe")
assert not nd3.data_hit(r"D:\Other\KSM_Gen15.exe"), "same exe name in another folder"
print("false positives from the real PC fixed")
