from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QColor, QPalette, QPainter, QPixmap, QPen, QPainterPath

from ..paths import data_dir

C = {
    "bg": "#0e1012", "surface": "#15181b", "surface2": "#1b1f23", "surface3": "#23282d",
    "border": "#2a3036", "text": "#e7e9eb", "muted": "#8a929b", "dim": "#5d656e",
    "accent": "#49B265", "accent_hi": "#5fcb7b", "on_accent": "#0a1a0f",
    "ok": "#49B265", "warn": "#e3a33b", "bad": "#e5534b", "blue": "#5b8def", "teal": "#45b3be",
    "sel": "#1f3326",
}
CONF = {"safe": ("Safe", C["accent_hi"]), "likely": ("Likely", "#7fb0ff"), "review": ("Review", C["warn"])}


def _lum(hexc):
    c = QColor(hexc)
    vals = []
    for v in (c.redF(), c.greenF(), c.blueF()):
        vals.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


assert contrast(C["on_accent"], C["accent"]) >= 4.5, "accent text contrast"


def _make_check_images():
    d = data_dir() / "ui"
    d.mkdir(exist_ok=True)
    for name, kind in (("check.png", "check"), ("dash.png", "dash")):
        pm = QPixmap(32, 32)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(C["on_accent"]), 4.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        if kind == "check":
            path = QPainterPath(QPointF(8, 16.5))
            path.lineTo(13.5, 22)
            path.lineTo(24, 10)
            p.drawPath(path)
        else:
            p.drawLine(9, 16, 23, 16)
        p.end()
        pm.save(str(d / name))
    return (d / "check.png").as_posix(), (d / "dash.png").as_posix()


def apply(app):
    app.setStyle("Fusion")
    pal = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.Base, "surface"), (QPalette.AlternateBase, "surface2"),
                      (QPalette.Button, "surface2"), (QPalette.Text, "text"), (QPalette.WindowText, "text"),
                      (QPalette.ButtonText, "text"), (QPalette.ToolTipBase, "surface3"), (QPalette.ToolTipText, "text"),
                      (QPalette.Highlight, "sel"), (QPalette.HighlightedText, "text"), (QPalette.PlaceholderText, "dim")):
        pal.setColor(role, QColor(C[key]))
    app.setPalette(pal)
    check, dash = _make_check_images()
    app.setStyleSheet(QSS.format(check=check, dash=dash, **C))


QSS = """
QWidget {{ color: {text}; font-size: 10pt; }}
QMainWindow, QDialog {{ background: {bg}; }}
QToolTip {{ background: {surface3}; color: {text}; border: 1px solid {border}; padding: 5px 8px; }}
#Sidebar {{ background: {surface}; border-right: 1px solid {border}; }}
#NavBtn {{ text-align: left; padding: 9px 12px; border: none; border-radius: 7px; color: {muted}; background: transparent; }}
#NavBtn:hover {{ background: {surface2}; color: {text}; }}
#NavBtn:checked {{ background: #1a2e21; color: {accent_hi}; }}
#Card {{ background: {surface}; border: 1px solid {border}; border-radius: 10px; }}
#H1 {{ font-size: 17pt; font-weight: 600; }}
#H2 {{ font-size: 12pt; font-weight: 600; }}
#Muted {{ color: {muted}; }}
#Dim {{ color: {dim}; }}
#Big {{ font-size: 18pt; font-weight: 700; color: {accent_hi}; }}
#Banner {{ background: #2a2414; border: 1px solid #5d4520; border-radius: 8px; }}
#BatchBar {{ background: #16261b; border: 1px solid #2b5a39; border-radius: 9px; }}
QPushButton {{ background: {surface2}; border: 1px solid {border}; border-radius: 7px; padding: 6px 13px; }}
QPushButton:hover {{ background: {surface3}; }}
QPushButton:disabled {{ color: {dim}; background: {surface}; }}
QPushButton#Primary {{ background: {accent}; border-color: {accent}; color: {on_accent}; font-weight: 600; }}
QPushButton#Primary:hover {{ background: {accent_hi}; }}
QPushButton#Primary:disabled {{ background: #24402d; border-color: #24402d; color: #6f8f78; }}
QPushButton#Danger {{ color: #ff8a83; border-color: #5a2a28; }}
QPushButton#Chip {{ border-radius: 14px; padding: 4px 12px; color: {muted}; }}
QPushButton#Chip:checked {{ border-color: {accent}; color: {accent_hi}; background: #1a2e21; }}
QPushButton#Seg {{ border-radius: 0; padding: 5px 11px; color: {muted}; }}
QPushButton#Seg:checked {{ background: {surface3}; color: {text}; }}
QLineEdit, QComboBox, QPlainTextEdit {{ background: {surface2}; border: 1px solid {border}; border-radius: 7px; padding: 5px 9px; selection-background-color: {accent}; selection-color: {on_accent}; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {accent}; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{ background: {surface2}; border: 1px solid {border}; selection-background-color: {accent}; selection-color: {on_accent}; outline: 0; }}
QPlainTextEdit {{ font-family: Consolas, "DejaVu Sans Mono", monospace; font-size: 9pt; background: #0b0d0f; color: #9aa3ab; }}
QTreeView, QTableView, QTreeWidget {{ background: {surface}; border: none; alternate-background-color: {surface}; outline: 0; gridline-color: {surface2}; }}
QTreeView::item, QTableView::item {{ padding: 3px 4px; border-bottom: 1px solid #1b1f23; }}
QTreeView::item:hover, QTableView::item:hover {{ background: #181c20; }}
QTreeView::item:selected, QTableView::item:selected {{ background: {sel}; color: {text}; }}
QHeaderView::section {{ background: {surface}; color: {muted}; border: none; border-bottom: 1px solid {border}; padding: 6px 6px; font-size: 9pt; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: {border}; border-radius: 4px; min-height: 30px; min-width: 30px; }}
QScrollBar::handle:hover {{ background: #3a424a; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; width: 0; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator, QTreeView::indicator, QTableView::indicator {{ width: 15px; height: 15px; border: 1px solid #4a525a; border-radius: 4px; background: {surface2}; }}
QCheckBox::indicator:checked, QTreeView::indicator:checked, QTableView::indicator:checked {{ background: {accent}; border-color: {accent}; image: url({check}); }}
QCheckBox::indicator:indeterminate, QTreeView::indicator:indeterminate {{ background: {accent}; border-color: {accent}; image: url({dash}); }}
QCheckBox::indicator:disabled {{ background: {surface}; border-color: {border}; }}
QProgressBar {{ background: {surface3}; border: none; border-radius: 4px; height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 4px; }}
QSplitter::handle {{ background: {bg}; }}
QMenu {{ background: {surface2}; border: 1px solid {border}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 5px; }}
QMenu::item:selected {{ background: {accent}; color: {on_accent}; }}
QStatusBar {{ background: {surface}; border-top: 1px solid {border}; color: {muted}; }}
QStatusBar QLabel {{ color: {muted}; }}
"""
