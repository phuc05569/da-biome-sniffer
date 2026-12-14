"""Accounts: the current Roblox account, saved accounts (drag to reorder, optional notes, Switch), and the
Roblox windows that are open right now with their account (only when Roblox's own log says so; else Unknown).
"""
import threading
import time

from PyQt6.QtCore import QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QInputDialog, QLabel, QListWidget,
                             QListWidgetItem, QSizePolicy, QVBoxLayout, QWidget)

from ui import theme as T
from ui.components import Banner, Button, Card, EmptyState, Label, ListRow, StatusDot, icon_font

STATE_LEVEL = {"In game": "success", "Home screen": "success", "Loading": "warning", "Starting": "warning", "Unknown": "idle"}


def avatar(path, size=32, name=""):
    """Round Roblox headshot; without one, a round placeholder with the name's first letter."""
    label = QLabel()
    label.setFixedSize(size, size)
    pix = QPixmap(path) if path else QPixmap()
    if pix.isNull():
        c = T.colors()
        placeholder = QPixmap(size, size)
        placeholder.fill(Qt.GlobalColor.transparent)
        p = QPainter(placeholder)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*c["accent"], 60))
        p.drawEllipse(0, 0, size, size)
        p.setPen(QColor(*c["text"]))
        p.setFont(T.qfont("emphasis" if size < 40 else "subtitle", T.WEIGHT_STRONG))
        p.drawText(placeholder.rect(), Qt.AlignmentFlag.AlignCenter, (name or "?")[:1].upper())
        p.end()
        label.setPixmap(placeholder)
    else:
        rounded = QPixmap(size, size)
        rounded.fill(Qt.GlobalColor.transparent)
        p = QPainter(rounded)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addEllipse(0, 0, size, size)
        p.setClipPath(clip)
        p.drawPixmap(0, 0, pix.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                      Qt.TransformationMode.SmoothTransformation))
        p.end()
        label.setPixmap(rounded)
    return label


class AccountRow(ListRow):
    def __init__(self, page, account, is_current):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(T.SPACE["s"], T.SPACE["m"], T.SPACE["m"], T.SPACE["m"])
        row.setSpacing(T.SPACE["m"])
        handle = QLabel("\uE76F")  # drag handle (Fluent "gripper" icon)
        handle.setFont(icon_font(T.px(16)))
        T.style(handle, f"color: {T.rgb(T.colors()['text_secondary'])}; background: transparent;")
        handle.setToolTip("Drag to reorder")
        handle.setCursor(Qt.CursorShape.OpenHandCursor)
        row.addWidget(handle)
        row.addWidget(avatar(account.get("headshot_path"), 36, account.get("display_name") or account["username"]))
        text = QVBoxLayout()
        text.setSpacing(T.SPACE["xs"])
        display = account.get("display_name") or account["username"]
        name = f"{display} (@{account['username']})" if display != account["username"] else account["username"]
        text.addWidget(Label(name, "emphasis", weight=T.WEIGHT_STRONG))
        sub = f"ID {account['user_id']}" + (f" · {account['note']}" if account.get("note") else "")
        text.addWidget(Label(sub, "caption", "secondary"))
        row.addLayout(text, 1)
        if is_current:
            row.addWidget(StatusDot("Current", "success"))
        note_btn = Button("Note", "subtle")
        note_btn.clicked.connect(lambda: page.edit_note(account))
        row.addWidget(note_btn)
        switch_btn = Button("Switch", "secondary")
        switch_btn.setEnabled(not is_current)
        switch_btn.clicked.connect(lambda: page.c.account_switch(account["user_id"]))
        row.addWidget(switch_btn)
        remove_btn = Button("Remove", "destructive")
        remove_btn.setEnabled(not is_current)
        remove_btn.setToolTip("" if not is_current else "You can't remove the account Roblox is using")
        remove_btn.clicked.connect(lambda: (page.c.account_remove(account["user_id"]), page.refresh()))
        row.addWidget(remove_btn)


class AccountsPage(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.c = controller
        col = QVBoxLayout(self)
        col.setContentsMargins(T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN)
        col.setSpacing(T.SPACE["m"])
        head = QHBoxLayout()
        head.addWidget(Label("Accounts", "title"), 1)
        save = Button("Save current account", "primary")
        save.clicked.connect(lambda: (self.c.account_save_current(), QTimer.singleShot(1500, self.refresh)))
        head.addWidget(save)
        col.addLayout(head)

        current = QHBoxLayout()
        current.setSpacing(T.SPACE["m"])
        self.cur_avatar_slot = QHBoxLayout()
        current.addLayout(self.cur_avatar_slot)
        cur_text = QVBoxLayout()
        cur_text.setSpacing(2)
        cur_text.addWidget(Label("Roblox is logged in as", "caption", "secondary"))
        self.cur_name = Label("", "emphasis", weight=T.WEIGHT_STRONG)
        cur_text.addWidget(self.cur_name)
        current.addLayout(cur_text, 1)
        current_card = Card((T.SPACE["l"], T.SPACE["m"], T.SPACE["l"], T.SPACE["m"]))
        current_card.body.addLayout(current)
        col.addWidget(current_card)
        self.pending = Banner("Switched: the new account is used the next time Roblox starts (the next snipe restarts it).",
                              "info", "Cancel switch")
        self.pending.action.connect(lambda: (self.c.account_cancel_switch(), self.refresh()))
        col.addWidget(self.pending)

        col.addSpacing(T.SPACE["l"])
        col.addWidget(Label("Saved accounts", "subtitle"))
        intro = Label("Switching swaps Roblox Player's login on this PC. Works with Roblox from roblox.com, "
                      "not the Microsoft Store version.", "caption", "secondary").set_on_art()
        intro.setWordWrap(True)
        col.addWidget(intro)
        self.list = QListWidget()
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # sized to fit every row
        self.list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)  # its card never grows past the rows
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.model().rowsMoved.connect(lambda *_: QTimer.singleShot(0, self._order_changed))
        self.list_card = Card((T.SPACE["xs"], T.SPACE["xs"], T.SPACE["xs"], T.SPACE["xs"]))
        self.list_card.body.addWidget(self.list)
        col.addWidget(self.list_card)
        self.empty = EmptyState("No accounts saved yet. Log in to Roblox, then save it here to switch to it later.",
                                "Save current account")
        self.empty.action.connect(lambda: (self.c.account_save_current(), QTimer.singleShot(1500, self.refresh)))
        col.addWidget(self.empty)

        col.addSpacing(T.SPACE["l"])
        col.addWidget(Label("Open Roblox windows", "subtitle"))
        windows_card = Card((T.SPACE["l"], T.SPACE["m"], T.SPACE["l"], T.SPACE["m"]), T.SPACE["s"])
        self.windows = windows_card.body
        self.windows.addWidget(Label("Looking for open Roblox\u2026", "body", "secondary"))  # until the first answer
        col.addWidget(windows_card)
        col.addStretch()
        self.timer = QTimer(self)  # Roblox windows refresh only while this page is visible
        self.timer.timeout.connect(self.refresh_windows)
        self.setProperty("_ds", True)
        self.restyle()
        self.refresh()

    def refresh(self):
        accounts = self.c.accounts_list()
        current = self.c.current_account_id()
        cur = next((a for a in accounts if a["user_id"] == current), None)
        while self.cur_avatar_slot.count():
            item = self.cur_avatar_slot.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        cur_name = (f"{cur['username']}" if cur else self.c.current_account_name()) or "No Roblox account found"
        self.cur_avatar_slot.addWidget(avatar(cur.get("headshot_path") if cur else None, 44, cur_name))
        self.cur_name.setText(cur_name)
        self.pending.setVisible(self.c.account_switch_pending())
        self.list.clear()
        for account in accounts:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, account["user_id"])
            row = AccountRow(self, account, account["user_id"] == current)
            row.first = self.list.count() == 0
            item.setSizeHint(QSize(0, max(row.sizeHint().height(), T.px(64))))
            self.list.addItem(item)
            self.list.setItemWidget(item, row)
        self.list.setFixedHeight(sum(self.list.item(i).sizeHint().height() for i in range(self.list.count())))  # all rows, no scrolling
        self.list_card.setVisible(bool(accounts))
        self.empty.setVisible(not accounts)
        self.refresh_windows()

    def refresh_windows(self):
        """Reading which Roblox is open (and its account) can take a moment, so it's done off the UI thread."""
        # a lookup already running? (it expires: an answer lost while the window was still being built must not
        # block the list forever, which left "Open Roblox windows" empty)
        if not self.isVisible():
            return  # only while on screen: a lookup started during setup lost its answer and blocked the list for 5 s
        started = getattr(self, "_windows_busy", 0)
        if started and time.monotonic() - started < 5:
            return
        run_on_ui = getattr(self.c, "run_on_ui", None)
        if run_on_ui is None:
            self._show_windows(self.c.roblox_windows())
            return
        self._windows_busy = time.monotonic()

        def work():
            try:
                windows = self.c.roblox_windows()
            except Exception:
                windows = []
            run_on_ui(lambda: self._show_windows(windows))
        threading.Thread(target=work, daemon=True, name="RobloxWindows").start()

    def _show_windows(self, windows):
        self._windows_busy = 0
        picked = self.c.snipe_account() if hasattr(self.c, "snipe_account") else None
        if getattr(self, "_shown_windows", None) == (windows, picked):
            return  # nothing changed: no flicker, no relayout
        self._shown_windows = (windows, picked)
        while self.windows.count():
            item = self.windows.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not windows:
            self.windows.addWidget(Label("No Roblox open.", "body", "secondary"))
        several = len(windows) > 1
        if several:
            note = Label(f"{len(windows)} Roblox are open, so snipes join a little slower: the picked window restarts "
                         "into the server instead of joining instantly. One Roblox joins fastest.", "caption", "secondary")
            note.setWordWrap(True)
            self.windows.addWidget(note)
            sources = sorted({w.get("source") for w in windows} - {None})
            if len(sources) > 1:
                mixed = Label(f"These come from different Roblox ({' and '.join(sources)}). Open them all from one, "
                              "for example all from Bloxstrap or all from roblox.com: mixing them can make joins fail.",
                              "caption", "primary", weight=T.WEIGHT_STRONG)
                mixed.setWordWrap(True)
                self.windows.addWidget(mixed)
            self.windows.addSpacing(T.SPACE["xs"])
        open_ids = {w.get("user_id") for w in windows}
        # only accounts the app can log a new Roblox into: saved ones, or the one Roblox is logged in as
        usable = {a["user_id"] for a in self.c.accounts_list()} | {self.c.current_account_id()}
        slot_w = T.px(132)
        for n, w in enumerate(windows, 1):
            row = QWidget()
            r = QHBoxLayout(row)
            r.setContentsMargins(0, 0, 0, 0)
            number = Label(f"Roblox {n}", "body")
            number.setFixedWidth(T.px(64))  # names start at the same place on every row
            r.addWidget(number, 0)
            r.addSpacing(T.SPACE["m"])
            r.addWidget(Label(w["account"], "body", "primary" if w["account"] != "Unknown" else "secondary"), 0)
            if w.get("source"):
                r.addSpacing(T.SPACE["s"])
                r.addWidget(Label(w["source"], "caption", "secondary"), 0)
            r.addStretch(1)
            if several:
                if w.get("user_id") and w["user_id"] == picked:
                    slot = Label("Takes snipes", "caption", "primary", weight=T.WEIGHT_STRONG)
                    slot.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    slot.setToolTip("Snipes join with this window. Pick another window to change it.")
                elif w.get("user_id") in usable:
                    slot = Button("Snipe with this", "secondary")
                    slot.setToolTip("Snipes restart this window into the server; the other Roblox stay open")
                    slot.clicked.connect(lambda _=False, uid=w["user_id"]: (self.c.set_snipe_account(uid),
                                                                            self._refresh_now()))
                else:
                    slot = Label("Save it to pick", "caption", "secondary")
                    slot.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    slot.setToolTip("Save this account above (log into it, then Save current account) to let it "
                                    "take the snipes")
                slot.setFixedWidth(slot_w)
                r.addWidget(slot)
                r.addSpacing(T.SPACE["m"])
            row.setMinimumHeight(T.px(36) if several else 0)
            dot = StatusDot(w["state"], STATE_LEVEL.get(w["state"], "idle"))
            dot.setFixedWidth(max(T.px(130), dot.sizeHint().width()))  # same width on every row, so the lights line up
            r.addWidget(dot)
            self.windows.addWidget(row)
        if several and picked not in open_ids:
            self.windows.addSpacing(T.SPACE["xs"])
            hint = Label("No window picked: snipes use the account Roblox is logged in as.", "caption", "secondary")
            hint.setWordWrap(True)
            self.windows.addWidget(hint)

    def _refresh_now(self):
        self._shown_windows = None
        self._windows_busy = 0
        self.refresh_windows()

    def _order_changed(self):
        order = [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())]
        self.c.account_set_order(order)
        self.refresh()  # item widgets don't move with a drag in Qt: rebuild them in the new order

    def edit_note(self, account):
        text, ok = QInputDialog.getText(self, "Account note", f"Note for {account['username']} (e.g. main, alt for Rin):",
                                        text=account.get("note", ""))
        if ok:
            self.c.account_set_note(account["user_id"], text.strip())
            self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self.timer.start(2000)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()

    def restyle(self):
        c = T.colors()
        T.style(self.list, f"QListWidget {{ background: transparent; border: none; outline: none; }}"
                           f"QListWidget::item {{ padding: 0; margin: 0; border: none;"
                           f" }}"
                           f"QListWidget::item:hover {{ background: {T.rgb(c['hover'])}; border-radius: {T.RADIUS_PANEL}px; }}"
                           f"QListWidget::item:selected {{ background: {T.rgb(c['accent'], 30)}; }}")
