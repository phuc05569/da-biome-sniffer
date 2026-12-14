"""Settings -> Diagnostics: setup checklist (with fixes), performance readout, diagnostics report, backup/restore.
Data and actions come from the controller (main window)."""
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ui import theme as T
from ui.components import Button, Card, Label, StatusDot
from ui.pages.settings import Section


class DiagnosticsSection(Section):
    def __init__(self, controller):
        super().__init__("Diagnostics")
        self.c = controller
        self.heading("SETUP CHECKLIST")
        box = Card((T.SPACE["l"], T.SPACE["m"], T.SPACE["l"], T.SPACE["m"]), T.SPACE["s"])
        self.checks = QVBoxLayout()
        self.checks.setSpacing(T.SPACE["s"])
        box.body.addLayout(self.checks)
        recheck = Button("Check again", "secondary")
        recheck.clicked.connect(self.refresh_checklist)
        box.body.addSpacing(T.SPACE["xs"])
        box.body.addWidget(recheck, 0, Qt.AlignmentFlag.AlignLeft)
        self.widget(box)

        self.heading("PERFORMANCE")
        self.perf = Label("", "body", "secondary")
        self.perf.setWordWrap(True)
        perf_card = Card((T.SPACE["l"], T.SPACE["m"], T.SPACE["l"], T.SPACE["m"]))
        perf_card.body.addWidget(self.perf)
        self.widget(perf_card)

        self.heading("GET HELP")
        report = Button("Export bug report\u2026", "primary")
        report.clicked.connect(self.c.export_bug_report)
        self.row("Bug report", "One file to attach when something breaks: this app's details and your recent logs. "
                 "Your Discord token, logins, username and private-server links are removed.", report)
        copy = Button("Copy summary", "secondary")
        copy.clicked.connect(self.c.copy_diagnostics_report)
        folder = Button("Open logs folder", "secondary")
        folder.clicked.connect(self.c.open_logs_directory)
        more = QWidget()
        m = QHBoxLayout(more)
        m.setContentsMargins(0, 0, 0, 0)
        m.addWidget(copy)
        m.addWidget(folder)
        self.row("Quick summary", "Version, statuses and recent errors as text, to paste in a chat.", more)

        self.heading("BACKUP")
        export = Button("Back up…", "secondary")
        export.clicked.connect(self.c.backup_export)
        restore = Button("Restore…", "secondary")
        restore.clicked.connect(self.c.backup_restore)
        buttons = QWidget()
        b = QHBoxLayout(buttons)
        b.setContentsMargins(0, 0, 0, 0)
        b.addWidget(export)
        b.addWidget(restore)
        self.row("Backup", "Settings, keywords, servers, history and your account list in one file. "
                 "Your Discord token and Roblox logins are never included.", buttons)
        self.timer = QTimer(self)  # performance numbers only while this section is on screen
        self.timer.timeout.connect(self.refresh_perf)

    def refresh_checklist(self):
        while self.checks.count():
            item = self.checks.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for check in self.c.setup_checklist():
            row = QWidget()
            r = QHBoxLayout(row)
            r.setContentsMargins(0, 0, 0, 0)
            r.setSpacing(T.SPACE["m"])
            r.addWidget(StatusDot(check["name"], "success" if check["ok"] else check.get("level", "error")))
            r.addWidget(Label(check.get("detail", ""), "caption", "secondary"), 1)
            if not check["ok"] and check.get("fix"):
                fix = Button(check["fix_text"], "secondary")
                fix.clicked.connect(check["fix"])
                r.addWidget(fix)
            self.checks.addWidget(row)

    def refresh_perf(self):
        self.perf.setText(self.c.performance_summary())

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_checklist()
        self.refresh_perf()
        self.timer.start(2000)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()
