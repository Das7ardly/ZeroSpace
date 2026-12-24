# PyInstaller spec: onedir, windowed. Run from the project root.
import os
ROOT = os.path.abspath(".")
HELPER = os.path.join(ROOT, "native", "target", "release", "zs-mft.exe")      # fast scan; the app works without it
EXCL_MOD = ["PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtPdf",
            "PySide6.QtSql", "PySide6.QtSvg", "PySide6.QtSvgWidgets", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets",
            "PySide6.QtMultimedia", "PySide6.QtWebEngineCore", "PySide6.QtDBus", "PySide6.QtConcurrent",
            "PySide6.QtTest", "PySide6.QtXml", "PySide6.QtPrintSupport", "PySide6.QtHelp", "PySide6.QtDesigner",
            "PySide6.QtUiTools", "PySide6.QtCharts", "PySide6.QtDataVisualization",
            "tkinter", "unittest", "pydoc", "test", "lib2to3", "xmlrpc", "pydoc_data", "distutils", "setuptools", "pip"]
DROP = ("opengl32sw", "qt6pdf", "qt6quick", "qt6qml", "qt6network", "qt6opengl", "qt6svg", "qt6virtualkeyboard",
        "qt6dbus", "qt6sql", "qt6multimedia", "qt6printsupport", "d3dcompiler", "icu")
DROP_DIRS = ("translations", "/tls/", "\\tls\\", "networkinformation", "generic", "imageformats\\qsvg", "imageformats/qsvg",
             "iconengines", "imageformats\\qpdf", "imageformats/qpdf")

a = Analysis([os.path.join(ROOT, "main.py")], pathex=[ROOT],
             datas=[(os.path.join(ROOT, "assets", "zerospace.ico"), "assets"),
                    (os.path.join(ROOT, "assets", "zerospace.png"), "assets")],
             binaries=[(HELPER, ".")] if os.path.exists(HELPER) else [],
             hiddenimports=[], excludes=EXCL_MOD, noarchive=False)

def keep(entry):
    dest = entry[0].lower().replace("\\", "/")
    name = os.path.basename(dest)
    if name.startswith(DROP):
        return False
    return not any(d.replace("\\", "/") in dest for d in DROP_DIRS)

a.binaries = [b for b in a.binaries if keep(b)]
a.datas = [d for d in a.datas if keep(d)]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ZeroSpace", console=False,
          icon=os.path.join(ROOT, "assets", "zerospace.ico"),
          version=os.path.join(ROOT, "packaging", "version_info.txt"), upx=False,
          uac_admin=True)      # like Revo: always runs as administrator (one UAC prompt at start)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="ZeroSpace")
