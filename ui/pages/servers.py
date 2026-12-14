"""Servers: the Discord servers and channels the sniper watches.

List rows: on/off switch, name, channel count + last activity, click-to-copy ID, Edit / Delete on hover.
Toolbar: Add server (primary), Add from link (paste a discord.com/channels/... link), Check access, Export/Import.
The edit dialog lists each channel with its access status and last activity.
"""
import re

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QInputDialog, QListWidget, QListWidgetItem, QMessageBox,
                             QSizePolicy, QVBoxLayout, QWidget)

from ui import theme as T
from ui.components import Banner, Button, Card, EmptyState, Label, ListRow, StatusDot, TextField

CHANNEL_LINK = re.compile(r"discord(?:app)?\.com/channels/(\d{15,21})/(\d{15,21})")
DISCORD_ID = re.compile(r"^\d{15,21}$")


def parse_channel_link(text):
    """(server_id, channel_id) from a discord.com/channels/<server>/<channel>[/<message>] link, else None."""
    m = CHANNEL_LINK.search(text or "")
    return (m.group(1), m.group(2)) if m else None


def relative_time(seconds_ago):
    if seconds_ago is None:
        return "no messages seen yet"
    s = int(seconds_ago)
    if s < 60:
        return "active just now"
    if s < 3600:
        return f"active {s // 60} min ago"
    if s < 86400:
        return f"active {s // 3600} h ago"
    return f"active {s // 86400} d ago"


class ServerRow(ListRow):
    toggled = pyqtSignal(str, bool)
    edit = pyqtSignal(str)
    delete = pyqtSignal(str)
    copy = pyqtSignal(str)

    def __init__(self, server, summary, switch):
        super().__init__()
        self.server_id = server["id"]
        row = QHBoxLayout(self)
        row.setContentsMargins(T.SPACE["m"], T.SPACE["m"], T.SPACE["m"], T.SPACE["m"])
        row.setSpacing(T.SPACE["l"])
        switch.setChecked(server.get("enabled", True))
        switch.toggled.connect(lambda on: self.toggled.emit(self.server_id, on))
        row.addWidget(switch)
        text = QVBoxLayout()
        text.setSpacing(T.SPACE["xs"])
        text.addWidget(Label(server.get("name") or "Unnamed server", "emphasis", weight=T.WEIGHT_STRONG))
        self.summary = Label(summary[0], "caption", "secondary")
        text.addWidget(self.summary)
        row.addLayout(text, 1)
        if summary[1]:
            self.status = StatusDot(summary[1][0], summary[1][1])
            row.addWidget(self.status)
        self.id_btn = Button(f"ID {server['id']}", "subtle")
        self.id_btn.setToolTip("Click to copy the server ID")
        self.id_btn.setProperty("muted", True)
        self.id_btn.restyle()
        self.id_btn.clicked.connect(lambda: self.copy.emit(self.server_id))
        row.addWidget(self.id_btn)
        self.edit_btn = Button("Edit", "secondary")
        self.edit_btn.clicked.connect(lambda: self.edit.emit(self.server_id))
        self.del_btn = Button("Delete", "destructive")
        self.del_btn.clicked.connect(lambda: self.delete.emit(self.server_id))
        for b in (self.edit_btn, self.del_btn):
            policy = b.sizePolicy()
            policy.setRetainSizeWhenHidden(True)  # rows don't shift when the buttons appear
            b.setSizePolicy(policy)
            row.addWidget(b)
        self._hover(False)

    def _hover(self, on):
        # Edit/Delete show on hover; with the keyboard, Tab onto the row's ID button and they stay reachable.
        for b in (self.edit_btn, self.del_btn):
            b.setVisible(on or b.hasFocus() or self.id_btn.hasFocus())

    def enterEvent(self, event):
        self._hover(True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover(False)
        super().leaveEvent(event)


class ServerDialog(QDialog):
    """Edit a server: name and channels (with access status and last activity)."""

    def __init__(self, parent, controller, server):
        super().__init__(parent)
        self.c = controller
        self.server = {"id": server["id"], "name": server.get("name", ""), "enabled": server.get("enabled", True),
                       "channels": [dict(ch) for ch in server.get("channels", [])]}
        self.setWindowTitle("Edit server")
        self.setMinimumWidth(T.px(560))
        col = QVBoxLayout(self)
        col.setContentsMargins(T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN)
        col.setSpacing(T.SPACE["m"])
        col.addWidget(Label("Server name", "body"))
        self.name = TextField("Name")
        self.name.setText(self.server["name"])
        col.addWidget(self.name)
        col.addWidget(Label(f"Server ID {self.server['id']}", "caption", "secondary"))
        col.addSpacing(T.SPACE["s"])
        col.addWidget(Label("Channels", "emphasis", weight=T.WEIGHT_STRONG))
        self.list = QVBoxLayout()
        self.list.setSpacing(T.SPACE["xs"])
        col.addLayout(self.list)
        add = QHBoxLayout()
        self.ch_name = TextField("Channel name")
        self.ch_id = TextField("Channel ID or link")
        add_btn = Button("Add channel", "secondary")
        add_btn.clicked.connect(self._add_channel)
        add.addWidget(self.ch_name)
        add.addWidget(self.ch_id, 1)
        add.addWidget(add_btn)
        col.addLayout(add)
        self.error = Label("", "caption")
        col.addWidget(self.error)
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = Button("Cancel", "secondary")
        cancel.clicked.connect(self.reject)
        save = Button("Save", "primary")
        save.clicked.connect(self._save)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        col.addLayout(buttons)
        self._render()

    def _render(self):
        while self.list.count():
            item = self.list.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        if not self.server["channels"]:
            self.list.addWidget(Label("No channels yet. The sniper only reads channels listed here.", "caption", "secondary"))
        for ch in self.server["channels"]:
            row = QWidget()
            r = QHBoxLayout(row)
            r.setContentsMargins(0, 0, 0, 0)
            r.addWidget(Label(f"#{ch.get('name') or 'channel'}", "body"), 1)
            r.addWidget(Label(ch["id"], "caption", "secondary"))
            status = self.c.channel_status(self.server["id"], ch["id"])
            if status:
                r.addWidget(StatusDot(status[0], status[1]))
            r.addWidget(Label(relative_time(self.c.channel_activity_age(ch["id"])), "caption", "secondary"))
            remove = Button("Remove", "subtle")
            remove.clicked.connect(lambda _, cid=ch["id"]: self._remove(cid))
            r.addWidget(remove)
            self.list.addWidget(row)

    def _remove(self, cid):
        self.server["channels"] = [c for c in self.server["channels"] if c["id"] != cid]
        self._render()

    def _add_channel(self):
        raw = self.ch_id.text().strip()
        link = parse_channel_link(raw)
        if link:
            server_id, cid = link
            if server_id != self.server["id"]:
                self.error.setText("That link is for a different server. Use Add from link on the Servers page.")
                return
        else:
            cid = raw
        if not DISCORD_ID.match(cid):
            self.error.setText("A channel ID is a long number (15-21 digits), or paste the channel's link.")
            return
        if any(c["id"] == cid for c in self.server["channels"]):
            self.error.setText("That channel is already listed.")
            return
        name = self.ch_name.text().strip() or self.c.channel_name(cid) or "channel"
        self.server["channels"].append({"name": name, "id": cid})
        self.ch_name.clear()
        self.ch_id.clear()
        self.error.setText("")
        self._render()

    def _save(self):
        self.server["name"] = self.name.text().strip() or self.server["name"] or "Server"
        self.c.server_save(self.server)
        self.accept()


class ServersPage(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.c = controller
        self.access = {}  # (server_id, channel_id) -> (label, level), filled by Check access
        col = QVBoxLayout(self)
        col.setContentsMargins(T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN)
        col.setSpacing(T.SPACE["m"])
        head = QHBoxLayout()
        head.addWidget(Label("Servers", "title"), 1)
        export_btn = Button("Export", "subtle")
        export_btn.clicked.connect(self.c.export_servers)
        import_btn = Button("Import", "subtle")
        import_btn.clicked.connect(lambda: (self.c.import_servers(), self.refresh()))
        self.check_btn = Button("Check access", "secondary")
        self.check_btn.clicked.connect(self.check_access)
        link_btn = Button("Add from link", "secondary")
        link_btn.clicked.connect(self.add_from_link)
        add_btn = Button("Add server", "primary")
        add_btn.clicked.connect(self.add_server)
        for b in (export_btn, import_btn, self.check_btn, link_btn, add_btn):
            head.addWidget(b)
        col.addLayout(head)
        intro = Label("The sniper reads only the channels listed here, with your Discord login. Changes apply "
                      "right away, even while sniping.", "caption", "secondary").set_on_art()
        intro.setWordWrap(True)
        col.addWidget(intro)
        self.banner_slot = QVBoxLayout()
        col.addLayout(self.banner_slot)
        self.list = QListWidget()
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # sized to fit every row
        self.list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)  # its card never grows past the rows
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list_card = Card((T.SPACE["xs"], T.SPACE["xs"], T.SPACE["xs"], T.SPACE["xs"]))
        self.list_card.body.addWidget(self.list)
        col.addWidget(self.list_card)
        col.addStretch()
        self.empty = EmptyState("No servers yet. Add the Discord server whose channels you want to snipe from.", "Add server")
        self.empty.action.connect(self.add_server)
        col.addWidget(self.empty)
        self.setProperty("_ds", True)
        self.restyle()
        self.refresh()

    def _summary(self, server):
        channels = server.get("channels", [])
        ages = [self.c.channel_activity_age(ch["id"]) for ch in channels]
        ages = [a for a in ages if a is not None]
        text = f"{len(channels)} channel{'s' if len(channels) != 1 else ''} · {relative_time(min(ages) if ages else None)}"
        problems = [self.access.get((server["id"], ch["id"])) for ch in channels]
        problems = [p for p in problems if p and p[1] == "error"]
        status = None
        if any((server["id"], ch["id"]) in self.access for ch in channels):
            status = (f"{len(problems)} problem{'s' if len(problems) != 1 else ''}", "error") if problems else ("Access OK", "success")
        return text, status

    def refresh(self):
        servers = self.c.servers_list()
        self.list.clear()
        for server in servers:
            row = ServerRow(server, self._summary(server), self.c.new_switch())
            row.first = self.list.count() == 0
            row.toggled.connect(self.c.server_set_enabled)
            row.edit.connect(self.edit_server)
            row.delete.connect(self.delete_server)
            row.copy.connect(lambda sid: self.c.copy_text(sid))
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, max(row.sizeHint().height(), T.px(68))))
            self.list.addItem(item)
            self.list.setItemWidget(item, row)
        self.list.setFixedHeight(sum(self.list.item(i).sizeHint().height() for i in range(self.list.count())))  # all rows, no scrolling
        self.list_card.setVisible(bool(servers))
        self.empty.setVisible(not servers)

    def _banner(self, text, kind):
        while self.banner_slot.count():
            item = self.banner_slot.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if text:
            self.banner_slot.addWidget(Banner(text, kind, dismissible=True))

    # ---------- actions ----------
    def add_server(self):
        name, ok = QInputDialog.getText(self, "Add server", "Server name:")
        if not ok or not name.strip():
            return
        sid, ok = QInputDialog.getText(self, "Add server", "Server ID (right-click the server in Discord → Copy Server ID):")
        sid = (sid or "").strip()
        if not ok:
            return
        if not DISCORD_ID.match(sid):
            QMessageBox.warning(self, "Add server", "A server ID is a long number (15-21 digits).")
            return
        if any(s["id"] == sid for s in self.c.servers_list()):
            QMessageBox.information(self, "Add server", "That server is already in the list.")
            return
        self.c.server_add(name.strip(), sid)
        self.refresh()
        self.edit_server(sid)  # straight on to its channels

    def add_from_link(self):
        text, ok = QInputDialog.getText(self, "Add from link", "Paste a Discord channel link (discord.com/channels/…):")
        if not ok:
            return
        link = parse_channel_link(text)
        if not link:
            QMessageBox.warning(self, "Add from link", "That isn't a Discord channel link. In Discord, right-click the "
                                "channel → Copy Link, then paste it here.")
            return
        result = self.c.server_add_channel_from_link(*link)
        self._banner(result, "info")
        self.refresh()

    def edit_server(self, server_id):
        server = next((s for s in self.c.servers_list() if s["id"] == server_id), None)
        if server and ServerDialog(self, self.c, server).exec():
            self.refresh()

    def delete_server(self, server_id):
        server = next((s for s in self.c.servers_list() if s["id"] == server_id), None)
        if server is None:
            return
        if QMessageBox.question(self, "Delete server", f"Stop watching “{server.get('name')}” and remove it with its "
                                f"{len(server.get('channels', []))} channel(s)?") == QMessageBox.StandardButton.Yes:
            self.c.server_remove(server_id)
            self.refresh()

    def check_access(self):
        result = self.c.check_channel_access()
        if result is None:
            self._banner("Start sniping first: the check uses your Discord login to see which channels it can read.", "warning")
            return
        self.access = result
        problems = sum(1 for v in result.values() if v[1] == "error")
        from ui.components import plural
        self._banner(f"Checked {plural(len(result), 'channel')}: " + ("all readable." if not problems else
                     f"{problems} can't be read — open Edit on the marked server to see which."),
                     "success" if not problems else "error")
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()  # last-activity times

    def restyle(self):
        c = T.colors()
        T.style(self.list, f"QListWidget {{ background: transparent; border: none; outline: none; }}"
                           f"QListWidget::item {{ padding: 0; margin: 0; border: none;"
                           f" }}"
                           f"QListWidget::item:hover {{ background: {T.rgb(c['hover'])}; border-radius: {T.RADIUS_PANEL}px; }}")
