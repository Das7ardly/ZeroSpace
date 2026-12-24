"""Run: python -m tests.test_winsafe   Guards that stop ZeroSpace from removing parts of Windows.
Every case here is a real key or folder removed by mistake on 13.10.2026 ("Leftovers of Spark Desktop")."""
import os
from zerospace import winsafe as W, leftovers as L

FAKE = {   # what the registry says, for the checks that read it
    (r"hklm\system\currentcontrolset\services\dispbrokerdesktopsvc", "ImagePath"):
        r"%SystemRoot%\system32\svchost.exe -k LocalService -p",
    (r"hklm\system\currentcontrolset\services\sparkupdater", "ImagePath"):
        r'"C:\Program Files\Spark\SparkUpdater.exe"',
    (r"hklm\system\currentcontrolset\services\eventlog\application\desktop window manager", "EventMessageFile"):
        r"%SystemRoot%\system32\dwm.exe",
    (r"hklm\software\classes\clsid\{f874310e-b6b7-47dc-bc84-b9e6b38f5903}\inprocserver32", ""):
        r"%SystemRoot%\system32\shell32.dll",
    (r"hklm\software\classes\clsid\{11111111-2222-3333-4444-555555555555}\inprocserver32", ""):
        r"C:\Program Files\Spark\shellext.dll",
    (r"hkcu\software\classes\sparkmail\shell\open\command", ""): r'"C:\Program Files\Spark\Spark.exe" "%1"',
}
W._reg_read = lambda k, v="": FAKE.get((k.lower(), v))

refused = [
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\HomeFolderDesktop",
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Desktop\NameSpace",
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\MyComputer\NameSpace\{d3162b92-9365-467a-956b-92703aca08af}",
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\FolderDescriptions\{f42ee2d3-909f-4907-8871-4c22fc0bf756}",
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\HideDesktopIcons",
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\VirtualDesktops",
    r"HKCU\Software\Microsoft\Internet Explorer\Desktop",
    r"HKLM\SOFTWARE\Microsoft\PolicyManager\default\RemoteDesktopServices",
    r"HKLM\SYSTEM\CurrentControlSet\Services\DispBrokerDesktopSvc",
    r"HKLM\SYSTEM\CurrentControlSet\Services\EventLog\Application\Desktop Window Manager",
    r"HKLM\SOFTWARE\Classes\CLSID\{f874310e-b6b7-47dc-bc84-b9e6b38f5903}",
    r"HKCU\Software\Classes\CLSID\{157A7F8D-CE70-4664-951F-D4867A941582}",
    r"HKLM\SOFTWARE\Classes\Directory", r"HKCU\Software\Classes\.txt",
    r"HKLM\SOFTWARE\Policies\Microsoft\Windows", r"HKCU\Software\Microsoft", r"HKLM\SYSTEM\Setup",
    r"HKLM32\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Desktop",
]
for k in refused:
    assert W.reg_key_refusal(k), f"must refuse {k}"

allowed = [
    r"HKCU\Software\Readdle\Spark", r"HKLM\SOFTWARE\WOW6432Node\Readdle",
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{SPARK-GUID}",
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\App Paths\Spark.exe",
    r"HKLM\SYSTEM\CurrentControlSet\Services\SparkUpdater",
    r"HKLM\SOFTWARE\Classes\CLSID\{11111111-2222-3333-4444-555555555555}",
    r"HKCU\Software\Classes\SparkMail",
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Installer\UserData\S-1-5-18\Products\ABC123",
]
for k in allowed:
    assert not W.reg_key_refusal(k), f"should allow {k}: {W.reg_key_refusal(k)}"

# 0.4.5: the traces Revo finds (measured on the real PC 16.10.2026), and the Windows items next to them
FAKE.update({
    (r"hklm\software\classes\*\shellex\contextmenuhandlers\powerrenameext", ""): "{11111111-2222-3333-4444-555555555555}",
    (r"hklm\software\classes\*\shellex\contextmenuhandlers\sharing", ""): "{f874310e-b6b7-47dc-bc84-b9e6b38f5903}",
    (r"hklm\software\classes\directory\shell\vscode\command", ""): r'"C:\Program Files\Microsoft VS Code\Code.exe" "%V"',
    (r"hklm\software\classes\directory\shell\cmd\command", ""): r'cmd.exe /s /k pushd "%V"',
    (r"hkcu\software\classes\sparkdesktop.mailto\shell\open\command", ""): r'"C:\Users\K\AppData\Local\Programs\SparkDesktop\Spark Desktop.exe" "%1"',
    (r"hkcu\software\classes\powertoys.data\defaulticon", ""): r"C:\Program Files\PowerToys\PowerToys.exe,0",
})
new_allowed = [
    r"HKCU\Software\Microsoft\PowerToys",
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Start\TileProperties\W~{6D809377-6AF0-444B-8957-A3773F02200E}\Kingston_SSD_Manager",
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Start\TileProperties\W~com.readdle.SparkDesktop",
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\PushNotifications\Backup\Spark Desktop",
    r"HKLM\SOFTWARE\Classes\*\shellex\ContextMenuHandlers\PowerRenameExt",
    r"HKLM\SOFTWARE\Classes\Directory\shell\VSCode",
    r"HKCU\Software\Classes\SparkDesktop.mailto", r"HKCU\Software\Classes\PowerToys.Data",
    r"HKLM\SOFTWARE\Classes\Installer\Features\ABC123", r"HKLM\SOFTWARE\Classes\Installer\UpgradeCodes\DEF456",
]
for k in new_allowed:
    assert not W.reg_key_refusal(k), f"should allow {k}: {W.reg_key_refusal(k)}"
new_refused = [
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Start\TileProperties\W~{6D809377-6AF0-444B-8957-A3773F02200E}",
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Start\TileProperties",
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\PushNotifications\Backup",
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications\Microsoft.PowerToys.SparseApp_8wekyb3d8bbwe",
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\AppModel\StateRepository\Cache\PackageFamily\Index\PackageFamilyName\Microsoft.PowerToys.SparseApp_8wekyb3d8bbwe",
    r"HKCU\Software\Microsoft\Windows NT\CurrentVersion\HostActivityManager\CommitHistory\x",
    r"HKCU\Software\Microsoft\Office", r"HKCU\Software\Microsoft\Windows", r"HKLM\SOFTWARE\Microsoft\Edge",
    r"HKCU\Software\Microsoft\Internet Explorer", r"HKLM\SOFTWARE\Microsoft\Windows Defender",
    r"HKLM\SOFTWARE\Classes\*\shellex\ContextMenuHandlers\Sharing",
    r"HKLM\SOFTWARE\Classes\*\shellex\ContextMenuHandlers\NoDefault",
    r"HKLM\SOFTWARE\Classes\Directory\shell\cmd", r"HKLM\SOFTWARE\Classes\Directory\shell\find",
    r"HKCU\Software\Classes\mailto", r"HKCU\Software\Classes\NoEvidence.Progid",
    r"HKLM\SOFTWARE\Classes\*\shellex", r"HKLM\SOFTWARE\Classes\*\shellex\ContextMenuHandlers",
]
for k in new_refused:
    assert W.reg_key_refusal(k), f"must refuse {k}"
for k, n in [(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Search\JumplistData", r"C:\Program Files\Kingston_SSD_Manager\KSM_Gen15.exe"),
             (r"HKCU\Software\Microsoft\Windows\CurrentVersion\ApplicationAssociationToasts", "SparkDesktop.mailto_mailto"),
             (r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\FeatureUsage\AppBadgeUpdated", "Spark Desktop"),
             (r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Shell Extensions\Approved", "{11111111-2222-3333-4444-555555555555}"),
             (r"HKCU\Software\Classes\.eml\OpenWithProgids", "SparkDesktop.eml")]:
    assert not W.reg_value_refusal(k, n), (k, n, W.reg_value_refusal(k, n))
for k, n in [(r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Shell Extensions\Approved", "{f874310e-b6b7-47dc-bc84-b9e6b38f5903}"),
             (r"HKCU\Software\Microsoft\Windows\CurrentVersion\UFH\SHC", "0"),
             (r"HKCU\Software\Microsoft\Windows\CurrentVersion\Applets\Regedit", "LastKey"),
             (r"HKCU\Software\Classes\.txt\OpenWithProgids", "txtfile"),
             (r"HKCU\Software\Classes\.jpg\OpenWithProgids", "AppX43hnxtbyyps62jhe9sqpdzxn1790zetc")]:
    assert W.reg_value_refusal(k, n), (k, n)

assert not W.reg_value_refusal(r"HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache", "x")
assert not W.reg_value_refusal(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run", "Spark")
assert W.reg_value_refusal(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "LaunchTo")
assert W.reg_value_refusal(r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager", "PendingFileRenameOperations")
assert W.service_refusal("DispBrokerDesktopSvc") and not W.service_refusal("SparkUpdater")
assert W.service_refusal("Foo", "") and W.service_refusal("Foo", r"C:\WINDOWS\System32\drivers\foo.sys")
assert W.task_refusal(r"\Microsoft\Windows\Defrag\ScheduledDefrag") and not W.task_refusal(r"\SparkUpdate")

env = {"USERPROFILE": r"C:\Users\Kikka", "ProgramData": r"C:\ProgramData", "APPDATA": r"C:\Users\Kikka\AppData\Roaming",
       "LOCALAPPDATA": r"C:\Users\Kikka\AppData\Local", "SystemRoot": r"C:\Windows", "PUBLIC": r"C:\Users\Public",
       "ProgramFiles": r"C:\Program Files"}
if os.sep == "\\":
    for p in [r"C:\ProgramData\Desktop", r"C:\Users\Kikka\Documents", r"C:\Users\Public\Desktop", r"C:\Windows\Temp",
              r"C:\Users\Kikka\AppData\Roaming\Microsoft\Windows\Recent\AutomaticDestinations", "C:\\",
              r"C:\Users\Kikka\AppData\Local\Microsoft\Edge", r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs"]:
        assert W.path_refusal(p, env), p
    for p in [r"C:\Users\Kikka\AppData\Local\SparkDesktop", r"C:\Program Files\Spark"]:
        assert not W.path_refusal(p, env), p

assert W.batch_refusal(343) and not W.batch_refusal(40)

# the matcher bug itself: uninstalled "Spark Desktop", publisher guessed as "Spark"
v = L.name_variants("Spark Desktop 3.20.5", "Spark")
assert "desktop" not in v and "sparkdesktop" in v, v
for app, pub in [("Microsoft Teams", "Microsoft"), ("Zoom Workplace", "Zoom"), ("Adobe Premiere Pro 2025", "Adobe Inc.")]:
    assert not set(L.name_variants(app, pub)) & L.COMMON_WORDS, app
# the toolkit never removes itself (its quarantine and backups live in the data folder)
if os.sep == "\\":
    own_env = dict(env)
    own = [r"C:\Users\Kikka\AppData\Local\ZeroSpace", r"C:\Users\Kikka\AppData\Local\ZeroSpace\quarantine\x",
           r"C:\Users\Kikka\AppData\Local\Programs\ZeroSpace", r"C:\Users\Kikka\AppData\Local\Programs",
           r"C:\Users\Kikka\AppData\Roaming\ZeroGuard"]
    ok = [r"C:\Users\Kikka\AppData\Local\Programs\Spark"]
else:
    own_env = {"LOCALAPPDATA": "/u/k/Local", "APPDATA": "/u/k/Roaming"}
    own = ["/u/k/Local/ZeroSpace", "/u/k/Local/ZeroSpace/quarantine/x", "/u/k/Local/Programs/ZeroSpace",
           "/u/k/Local/Programs", "/u/k/Roaming/ZeroGuard"]
    ok = ["/u/k/Local/Programs/Spark", "/u/k/Local/ZeroSpaceFake"]
for p in own:
    assert W.own_app_refusal(p, own_env), p
for p in ok:
    assert not W.own_app_refusal(p, own_env), p
demo_env = dict(own_env, ZEROSPACE_DEMO="1")
assert not W.own_app_refusal(os.path.join(own_env["LOCALAPPDATA"], "ZeroSpace", "demo-drive", "Steam"), demo_env)
assert W.own_app_refusal(os.path.join(own_env["LOCALAPPDATA"], "ZeroSpace", "quarantine"), demo_env)
# admin mode: other Windows accounts' profiles are never touched
if os.sep == "\\":
    for p in [r"C:\Users\Maria", r"C:\Users\Maria\Documents\cv.docx", r"C:\Users\Default\NTUSER.DAT",
              r"C:\Users\Maria\AppData\Local\Discord"]:
        assert W.path_refusal(p, env), p
    assert not W.path_refusal(r"C:\Users\Kikka\Videos\clip.mp4", env)
else:
    penv = {"USERPROFILE": "/home2/users/kikka"}
    for p in ["/home2/users/maria", "/home2/users/maria/docs/cv.docx", "/home2/users/default/x"]:
        assert W.path_refusal(p, penv) == "belongs to another Windows account", p
    assert not W.path_refusal("/home2/users/kikka/videos/clip.mp4", penv)
print("winsafe checks passed")
