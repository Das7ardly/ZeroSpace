"""0.4.6: Steam games and other apps whose files are gone (only the list entry is left)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.pop("ZEROSPACE_DEMO", None)
from zerospace import winapps as W                       # noqa: E402
from zerospace.winapps import App                        # noqa: E402
from zerospace.ui.workers import merge                   # noqa: E402
from zerospace.leftovers import Leftover                 # noqa: E402

W.demo_mode = lambda: False
steam = '"C:\\Program Files (x86)\\Steam\\steam.exe" steam://uninstall/730'
assert W.steam_app_id(App(key=r"HKLM32\X\Uninstall\Steam App 730", name="CS2", uninstall=steam)) == "730"
assert W.steam_app_id(App(key=r"HKLM\X\Uninstall\Steam App 12210", name="GTA IV")) == "12210"
assert W.steam_app_id(App(key=r"HKLM\X\Uninstall\Spotify", name="Spotify", uninstall='"C:\\x\\unins000.exe"')) == ""

base = tempfile.mkdtemp(prefix="zs046-")
lib1, lib2 = os.path.join(base, "Steam"), os.path.join(base, "SteamLibrary")
for lib in (lib1, lib2):
    os.makedirs(os.path.join(lib, "steamapps", "common"))
man = os.path.join(lib2, "steamapps", "appmanifest_730.acf")
open(man, "w").write('"AppState" { "appid" "730" }')
W.steam_libraries = lambda: ([lib1, lib2], [])
assert W.steam_game_installed("730") is True
os.remove(man)
assert W.steam_game_installed("730") is False, "no manifest in any library: not installed"
game = os.path.join(lib2, "steamapps", "common", "Counter-Strike Global Offensive")
os.makedirs(game)
open(os.path.join(game, "cs2.exe"), "w").write("x")
assert W.steam_game_installed("730", game) is None, "files still there: let the normal flow decide"
W.steam_libraries = lambda: ([lib1], [r"Z:\SteamLibrary"])
assert W.steam_game_installed("730") is None, "a disconnected library drive could hold it"
W.steam_libraries = lambda: ([], [])
assert W.steam_game_installed("730") is None, "Steam not found: can't tell"

W.steam_libraries = lambda: ([lib1, lib2], [])
gta = App(key=r"HKLM32\X\Uninstall\Steam App 12210", name="Grand Theft Auto IV",
          uninstall='"C:\\Program Files (x86)\\Steam\\steam.exe" steam://uninstall/12210')
assert "Steam no longer" in W.entry_status(gta)
cs = App(key=r"HKLM32\X\Uninstall\Steam App 730", name="CS2", uninstall=steam, location=game)
assert W.entry_status(cs) == "", "game files present: a real uninstall"
gone = App(key=r"HKLM\X\Uninstall\OldTool_is1", name="Old Tool",
           uninstall='"C:\\Program Files\\Old Tool\\unins000.exe"')
assert "uninstaller" in W.entry_status(gone)
here = App(key=r"HKLM\X\Uninstall\Here", name="Here", uninstall='"C:\\Program Files\\Here\\unins000.exe"',
           location=game)
assert W.entry_status(here) == "", "program folder still there"
assert W.entry_status(App(key="k", name="driver", uninstall="rundll32.exe x.dll,Uninstall")) == ""
msi = App(key="k", name="msi", uninstall="MsiExec.exe /X{11111111-2222-3333-4444-555555555555}")
W._msi_known = lambda code: True
assert W.entry_status(msi) == "", "Windows Installer knows it: installed"
W._msi_known = lambda code: False
assert "Windows Installer no longer" in W.entry_status(msi)
assert W.installer_type(gta) == "steam" and not W.can_be_silent(gta)

# the same Apps & features entry seen as HKLM32\... and HKLM\SOFTWARE\WOW6432Node\... is one item
a = [Leftover("registry", r"HKLM32\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 12210", "x", "safe")]
b = [Leftover("registry", r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 12210", "y", "safe")]
assert len(merge(a, b)) == 1
print("0.4.6 checks passed")
