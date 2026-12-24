import os
import shutil
import string
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QPushButton, QCheckBox, QFrame,
                               QScrollArea, QMessageBox)

from .. import fmt, winapps, quickwins, quarantine
from ..leftovers import Leftover
from ..paths import IS_WIN, demo_mode
from .theme import C
from .widgets import Card, label, hbox, StackBar, ElidedLabel, LegendRow, breakable
from .workers import FuncWorker

HALF_YEAR = 183 * 86400


class DriveCard(Card):
    def __init__(self, name, path, used, total, on_scan):
        super().__init__(margins=(16, 12, 16, 12), spacing=6)
        free = total - used
        self.path = path
        b = QPushButton("Scan")
        b.clicked.connect(lambda: on_scan(path))
        head = QWidget()
        hl = QVBoxLayout(head)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(0)
        nm = ElidedLabel(name, "H2", cap=200)
        hl.addWidget(nm)
        free_lbl = ElidedLabel(f"{fmt.size(free)} free of {fmt.size(total)}", "Muted", cap=220)
        hl.addWidget(free_lbl)
        self.lay.addWidget(hbox(head, 8, b))
        self.bar = StackBar(10)
        frac = used / total if total else 0
        col = C["bad"] if frac > 0.9 else C["warn"] if frac > 0.8 else C["blue"]
        self.bar.set_parts([(used, col, f"Used {fmt.size(used)}")], total)
        self.lay.addWidget(self.bar)
        self.legend = LegendRow()
        self.legend.set_text(f"{frac * 100:.0f}% used · scan to see what's inside")
        self.lay.addWidget(self.legend)

    def set_breakdown(self, cats, total):
        parts = sorted(cats.items(), key=lambda kv: -kv[1])
        self.bar.set_parts([(v, fmt.CAT_COLOR[k], f"{fmt.CATEGORIES[k][0]} {fmt.size(v)}") for k, v in parts], total)
        self.legend.set_items([(fmt.CAT_COLOR[k], f"{fmt.CATEGORIES[k][0]} {fmt.size(v)}") for k, v in parts if v > 0])


class OverviewPage(QWidget):
    scan_requested = Signal(str)
    open_node = Signal(object)
    show_unused = Signal()

    def __init__(self, main):
        super().__init__()
        self.main = main
        self.wins = []
        self.drive_cards = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 14)
        lay.setSpacing(12)
        self.sub = ElidedLabel("Measuring…", "Muted", cap=600)
        title = QWidget()
        tl = QVBoxLayout(title)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(2)
        tl.addWidget(label("Overview", "H1"))
        tl.addWidget(self.sub)
        rb = QPushButton("Measure again")
        rb.clicked.connect(self.main.measure_wins)
        lay.addWidget(hbox(title, None, rb))

        self.drives = QGridLayout()
        self.drives.setSpacing(12)
        lay.addLayout(self.drives)
        self._fill_drives()

        cols = QHBoxLayout()
        cols.setSpacing(12)
        # quick wins
        qc = Card(margins=(16, 14, 16, 14))
        qc.lay.addWidget(label("Quick wins", "H2"))
        qc.lay.addWidget(label("Measured on this PC. Double-click a row to open the folder.", "Muted"))
        self.qw_box = QVBoxLayout()
        self.qw_box.setSpacing(0)
        w = QWidget()
        w.setLayout(self.qw_box)
        sc = QScrollArea()
        sc.setWidget(w)
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setStyleSheet('QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }')
        qc.lay.addWidget(sc, 1)
        self.qw_total = label("0 B", "Big")
        self.b_clean = QPushButton("Clean selected")
        self.b_clean.setObjectName("Primary")
        self.b_clean.setEnabled(False)
        self.b_clean.clicked.connect(self._clean)
        sel = QWidget()
        sl = QVBoxLayout(sel)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        sl.addWidget(label("Selected", "Muted"))
        sl.addWidget(self.qw_total)
        self.qw_status = label("", "Muted", wrap=True)
        self.qw_status.setMaximumWidth(380)
        self.qw_status.setMinimumWidth(120)
        self.qw_status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.cleaner = None
        qc.lay.addWidget(hbox(sel, None, self.qw_status, 8, self.b_clean))
        cols.addWidget(qc, 5)

        right = QVBoxLayout()
        right.setSpacing(12)
        self.big = Card(margins=(16, 14, 16, 14))
        self.big.lay.addWidget(label("Biggest folders", "H2"))
        self.big_hint = ElidedLabel("Scan a drive to see where the space went.", "Muted", mode=Qt.ElideMiddle)
        self.big.lay.addWidget(self.big_hint)
        self.big_rows = QVBoxLayout()
        self.big_rows.setSpacing(2)
        self.big.lay.addLayout(self.big_rows)
        self.big.lay.addStretch(1)
        right.addWidget(self.big, 3)
        self.appc = Card(margins=(16, 14, 16, 14))
        self.appc.lay.addWidget(label("Apps you don't use", "H2"))
        self.app_line = label("Reading installed apps…", "Muted", wrap=True)
        self.app_line.setTextFormat(Qt.RichText)
        self.appc.lay.addWidget(self.app_line)
        self.b_unused = QPushButton("Review")
        self.b_unused.clicked.connect(self.show_unused.emit)
        self.b_unused.setVisible(False)
        self.appc.lay.addWidget(hbox(None, self.b_unused))
        self.appc.lay.addStretch(1)
        right.addWidget(self.appc, 2)
        cols.addLayout(right, 4)
        lay.addLayout(cols, 1)

    def _fill_drives(self):
        items = []
        if demo_mode():
            from .. import demo
            r = demo.build()
            items.append(("Demo drive (X:)", r, int(289e9), int(476e9)))
        if IS_WIN:
            for d in string.ascii_uppercase:
                p = f"{d}:\\"
                if os.path.exists(p):
                    try:
                        u = shutil.disk_usage(p)
                    except OSError:
                        continue
                    items.append((f"Drive {d}:", p, u.used, u.total))
        elif not demo_mode():
            u = shutil.disk_usage("/")
            items.append(("/", "/", u.used, u.total))
        per_row = 4 if len(items) <= 4 else 3       # more drives wrap to a second row
        for i, (n, p, used, total) in enumerate(items):
            c = DriveCard(n, p, used, total, self.scan_requested.emit)
            self.drive_cards[p] = c
            self.drives.addWidget(c, i // per_row, i % per_row)

    # ---------------------------------------------------------------- quick wins
    def set_wins(self, wins):
        self.wins = wins
        while self.qw_box.count():
            it = self.qw_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for w in wins:
            row = QFrame()
            row.setStyleSheet(f"QFrame#qw{{border-bottom:1px solid {C['border']};}}")
            row.setObjectName("qw")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(2, 8, 4, 8)
            cb = QCheckBox()
            cb.setChecked(w.action == "clean" and w.default and w.size > 0)
            cb.setEnabled(w.action == "clean" and w.size > 0)
            cb.toggled.connect(self._total)
            cb.win = w
            if w.action != "clean":
                cb.setVisible(False)
                sp = QWidget()
                sp.setFixedWidth(cb.sizeHint().width())
            sw = label("■")
            sw.setStyleSheet(f"color:{w.color};font-size:14pt")
            txt = QWidget()
            tl = QVBoxLayout(txt)
            tl.setContentsMargins(0, 0, 0, 0)
            tl.setSpacing(0)
            tl.addWidget(label(w.title))
            tl.addWidget(label(w.desc + (f" · {fmt.count(w.count)} files" if w.count > 1 and w.key != "recycle" else ""),
                               "Muted", wrap=True))
            sz = label(fmt.size(w.size))
            sz.setStyleSheet("font-weight:600")
            sz.setFixedWidth(72)
            sz.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            rl.addWidget(cb if w.action == "clean" else sp)
            rl.addWidget(sw)
            rl.addWidget(txt, 1)
            if w.action == "windows":
                b = QPushButton("Disk Cleanup")
                b.setToolTip("Opens Windows' own Disk Cleanup. ZeroSpace never deletes inside the Windows folder.")
                b.clicked.connect(self._disk_cleanup)
                rl.addWidget(b)
            elif w.action == "hiber":
                b = QPushButton("Turn off…")
                b.clicked.connect(lambda _=False, w=w: self._hibernation(w))
                rl.addWidget(b)
            rl.addWidget(sz)
            row.mouseDoubleClickEvent = lambda e, w=w: w.paths and winapps.open_in_explorer(w.paths[0], select=False)
            self.qw_box.addWidget(row)
        self.qw_box.addStretch(1)
        self._total()
        tot = sum(w.size for w in wins)
        self.sub.setText(f"{fmt.size(tot)} can be freed · measured "
                         f"{time.strftime('%H:%M')}")

    def _total(self):
        t = 0
        for i in range(self.qw_box.count()):
            wdg = self.qw_box.itemAt(i).widget()
            if wdg:
                cb = wdg.findChild(QCheckBox)
                if cb and cb.isChecked():
                    t += cb.win.size
        self.qw_total.setText(fmt.size(t))
        self.b_clean.setEnabled(t > 0 and not (self.cleaner and self.cleaner.isRunning()))

    def _say(self, text):
        self.qw_status.setText(breakable(text))

    def _selected_wins(self):
        out = []
        for i in range(self.qw_box.count()):
            wdg = self.qw_box.itemAt(i).widget()
            if wdg:
                cb = wdg.findChild(QCheckBox)
                if cb and cb.isChecked() and cb.win.action == "clean":
                    out.append(cb.win)
        return out

    # ---------------------------------------------------------------- cleaning
    WHAT = {
        "recycle": "emptied for good",
        "temp": "deleted for good. Files an app still uses stay",
        "dumps": "deleted for good",
        "browser": "deleted for good. A browser that is open is skipped; sites load a bit slower once",
    }

    def _clean(self):
        wins = self._selected_wins()
        if not wins:
            return
        inst = next((w for w in wins if w.key == "installers"), None)
        lines = []
        for w in wins:
            what = ("moved to quarantine (undo 30 days) or deleted, you choose below" if w.key == "installers"
                    else self.WHAT.get(w.key, "deleted for good"))
            lines.append(f"• {w.title} ({fmt.size(w.size)}): {what}.")
        text = f"Clean {len(wins)} item(s), {fmt.size(sum(w.size for w in wins))}?\n\n" + "\n".join(lines)
        text += "\n\nZeroSpace deletes only inside these temp, cache and Downloads folders, and never inside Windows."
        if inst:
            text += ("\n\nCheck the old installers first if you keep any on purpose: double-click the row "
                     "to open Downloads.")
        box = QMessageBox(QMessageBox.Question, "Clean selected", text, QMessageBox.Cancel, self)
        go = box.addButton("Clean (installers to quarantine)" if inst else "Clean", QMessageBox.AcceptRole)
        hard = box.addButton("Clean, delete installers for good", QMessageBox.DestructiveRole) if inst else None
        box.setDefaultButton(go)
        box.exec()
        c = box.clickedButton()
        if c is not go and (hard is None or c is not hard):
            return
        permanent = c is hard
        if permanent and QMessageBox.question(
                self, "Delete for good", f"Delete {fmt.count(inst.count)} old installers, {fmt.size(inst.size)}, "
                "permanently? They can't be put back.") != QMessageBox.Yes:
            return
        sizes = {w.key: w.size for w in wins}
        keys = [w.key for w in wins if w.key != "installers"]
        titles = {w.key: w.title for w in wins}

        def job(progress):
            from ..paths import demo_mode
            res = quickwins.clean(keys + (["installers"] if inst and demo_mode() else []), sizes, progress)
            if inst and not demo_mode():
                progress("Old installers…")
                items = [Leftover("userfile", p, "Installer older than 30 days in Downloads", "likely", s, True)
                         for _, p, s in quickwins.files_for("installers")]
                quarantine.remove(items, "Old installers in Downloads", permanent=permanent)
                ok = [lo for lo in items if lo.result in ("In quarantine", "Deleted")]
                kept = [lo for lo in items if lo not in ok and lo.result != "Already gone."]
                res["installers"] = {"freed": sum(lo.size for lo in ok), "count": len(ok), "kept": len(kept),
                                     "note": (kept[0].result if kept else ""), "quarantine": not permanent}
            recs = [{"kind": "clean", "path": titles[k], "size": r["freed"], "done": True, "deleted": True,
                     "note": "deleted for good" + (f" · {r['note']}" if r.get("note") else "")}
                    for k, r in res.items() if k != "installers" or demo_mode()]
            if recs:
                quarantine.record("Quick wins: " + ", ".join(r["path"] for r in recs), recs)
            return res

        self.b_clean.setEnabled(False)
        self.b_clean.setText("Cleaning…")
        self.cleaner = FuncWorker(job, with_progress=True, parent=self)
        self.cleaner.progress.connect(self._say)
        self.cleaner.done.connect(lambda res: self._cleaned(res, titles))
        self.cleaner.critical = True
        self.cleaner.start()

    def _cleaned(self, res, titles):
        self.b_clean.setText("Clean selected")
        if isinstance(res, Exception):
            self._say(f"Error: {res}")
            self._total()
            return
        freed = sum(r["freed"] for r in res.values())
        notes = [f"{titles.get(k, k)}: {r['note']}" for k, r in res.items() if r.get("note")]
        msg = f"Freed {fmt.size(freed)}."
        if res.get("installers", {}).get("quarantine"):
            msg = (f"Freed {fmt.size(freed - res['installers']['freed'])}, "
                   f"{fmt.size(res['installers']['freed'])} of installers moved to quarantine (undo in History).")
        self._say(msg)
        if notes:
            self.qw_status.setToolTip("\n".join(notes))
            QMessageBox.information(self, "Clean selected", msg + "\n\n" + "\n".join(notes))
        self.main.history_page.load()
        self.main.measure_wins()

    def _disk_cleanup(self):
        why = quickwins.open_disk_cleanup()
        if why:
            self._say(why)
            return
        self._say("Disk Cleanup opened. Tick Windows Update Cleanup, Temporary files and the system "
                               "error dump files, then click Measure again here.")

    def _hibernation(self, w):
        text = (f"Turn off Hibernate and Fast Startup? Windows deletes hiberfil.sys and frees {fmt.size(w.size)}.\n\n"
                "• Hibernate disappears from the power menu.\n"
                "• Fast Startup turns off, so a cold start can take a few seconds longer. Restart and Sleep "
                "are not affected.\n\n"
                "Undo at any time: History & undo → Put back (or 'powercfg /h on'). Windows asks for "
                "administrator rights.")
        if QMessageBox.question(self, "Hibernation file", text) != QMessageBox.Yes:
            return

        def job():
            ok, msg = quickwins.set_hibernation(False)
            if ok:
                quarantine.record("Hibernation turned off", [{
                    "kind": "hibernate", "path": "Hibernate and Fast Startup (powercfg /h off)", "size": w.size,
                    "done": True, "stored": "powercfg", "note": "turned off · Put back turns it on again"}])
            return ok, msg

        self._say("Turning off hibernation…")
        self.hib = FuncWorker(job, parent=self)
        self.hib.done.connect(self._hib_done)
        self.hib.critical = True
        self.hib.start()

    def _hib_done(self, res):
        if isinstance(res, Exception) or not res[0]:
            self._say(f"Hibernation was not changed: {res if isinstance(res, Exception) else res[1]}")
            return
        self._say("Hibernation is off. Undo in History & undo.")
        self.main.history_page.load()
        self.main.measure_wins()

    # ---------------------------------------------------------------- after a scan
    def scanned(self, res):
        root = res.root
        card = None
        for p, c in self.drive_cards.items():
            if os.path.normcase(os.path.normpath(p)) == os.path.normcase(os.path.normpath(root.path())):
                card = c
        if card:
            card.set_breakdown(root.cats, max(root.size, 1))
        while self.big_rows.count():
            it = self.big_rows.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        flat = []

        def walk(n, d):
            for c in n.children or []:
                if not c.is_dir or d == 2 or not c.children:
                    flat.append(c)
                else:
                    walk(c, d + 1)
        walk(root, 1)
        flat.sort(key=lambda n: -n.size)
        top = flat[:7]
        self.big_hint.setText(f"In {root.path()}, two levels deep. Click to open in the map.")
        mx = top[0].size if top else 1
        for n in top:
            rel = os.path.relpath(n.path(), root.path())
            b = QPushButton()
            b.setStyleSheet("QPushButton{text-align:left;border:none;background:transparent;padding:4px 2px;}"
                            f"QPushButton:hover{{background:{C['surface2']};}}")
            bl = QHBoxLayout(b)
            bl.setContentsMargins(4, 0, 4, 0)
            nm = ElidedLabel(rel, mode=Qt.ElideLeft, cap=230)
            nm.setMinimumWidth(90)
            nm.setMaximumWidth(230)
            bar = StackBar(6)
            bar.set_parts([(n.size, fmt.CAT_COLOR[n.main_cat()], "")], mx)
            sz = label(fmt.size(n.size), "Muted")
            sz.setFixedWidth(70)
            sz.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            bl.addWidget(nm)
            bl.addWidget(bar, 1)
            bl.addWidget(sz)
            b.setFixedHeight(28)
            b.clicked.connect(lambda _=False, n=n: self.open_node.emit(n))
            self.big_rows.addWidget(b)

    def apps_ready(self, apps):
        now = time.time()
        known = [a for a in apps if a.last_used]
        unused = [a for a in known if now - a.last_used > HALF_YEAR]
        if not known:
            self.app_line.setText("Windows keeps the last-run time of programs in a place only administrators can "
                                  "read. Restart ZeroSpace as administrator to see which apps you never use.")
            self.b_unused.setVisible(False)
            return
        size = sum(max(a.best_size, 0) for a in unused)
        names = ", ".join(a.name for a in sorted(unused, key=lambda a: -a.best_size)[:4])
        self.app_line.setText(f"<b style='color:{C['text']}'>{len(unused)} apps not opened in 6+ months take "
                              f"{fmt.size(size)}</b><br>{names}{'…' if len(unused) > 4 else ''}")
        self.b_unused.setVisible(bool(unused))
