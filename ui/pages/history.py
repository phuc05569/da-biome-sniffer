"""History: every snipe (last 1000) with search, filters, a stats line, right-click actions, CSV export,
and a detail panel with the join timeline (detected -> posted -> left game -> link received -> joined).

Data comes from the controller (main window) as plain dicts; this module never imports main.py.
"""
from datetime import datetime, timedelta

from PyQt6.QtCore import QSize, Qt, QTimer
from PyQt6.QtGui import QAction, QColor
from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QMenu, QProxyStyle, QStyle,
                             QStyledItemDelegate, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ui import theme as T
from ui.components import Button, Card, EmptyState, Label, TextField, dot_icon

COLUMNS = ("Time", "Biome", "Keyword", "Poster", "Result")  # vote and duplicate are in the detail panel
STAGES = (("detected", "Detected"), ("posted", "Posted to Discord"), ("left", "Left the old game"),
          ("received", "Roblox got the link"), ("joined", "Join request sent"))


def filter_items(items, text="", biome="All biomes", result="All results", period="All time", now=None):
    """The rows a search/filter combination shows (pure: tested on its own)."""
    text = text.strip().lower()
    now = now or datetime.now().astimezone()
    out = []
    for i in items:
        if text and text not in (i.get("keyword") or "").lower() and text not in (i.get("poster") or "").lower():
            continue
        if biome != "All biomes" and i.get("biome") != biome:
            continue
        if result == "Joined" and i.get("joined") is not True:
            continue
        if result == "Failed" and i.get("joined") is not False:
            continue
        when = i["detected_at"].astimezone()
        if period == "Today" and when.date() != now.date():
            continue
        if period == "Last 7 days" and when < now - timedelta(days=7):
            continue
        out.append(i)
    return out


def stats_line(items):
    if not items:
        return ""
    joined = [i for i in items if i.get("joined") is True]
    tried = [i for i in items if i.get("joined") in (True, False)]
    times = [i["join_seconds"] for i in joined if i.get("join_seconds")]
    from ui.components import plural
    parts = [plural(len(items), "snipe")]
    if tried:
        parts.append(f"{round(100 * len(joined) / len(tried))}% joined")
    if times:
        parts.append(f"average join request {sum(times) / len(times):.1f} s")
        parts.append(f"best {min(times):.1f} s")
    fallbacks = sum(1 for i in items if i.get("fallback"))
    parts.append(f"{fallbacks} fallback restart{'s' if fallbacks != 1 else ''}")
    return " · ".join(parts)


def biome_check_text(check):
    """The detail line's part for the biome Roblox showed after the join: " · in game: STARFALL (true)"."""
    if not check:
        return ""  # snipes from before the check, or not joined
    if not check.get("biome"):
        return " · in game: no biome line from Roblox"
    return f" · in game: {check['biome']} ({check.get('verdict') or 'unknown'})"


class RowDelegate(QStyledItemDelegate):
    """Draws the whole-row selection itself: Qt's Windows 11 style otherwise puts an accent bar in every cell."""

    def paint(self, painter, option, index):
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        option.state &= ~(QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_HasFocus)
        if selected:
            painter.fillRect(option.rect, QColor(*T.colors()["accent"], 40))
        super().paint(painter, option, index)


class NoRowPanelStyle(QProxyStyle):
    """Qt's Windows 11 style paints an accent bar in the row panel of every selected cell; the delegate draws rows."""

    def drawPrimitive(self, element, option, painter, widget=None):
        if element == QStyle.PrimitiveElement.PE_PanelItemViewRow:
            return
        super().drawPrimitive(element, option, painter, widget)


class HistoryPage(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.c = controller
        self.items, self.shown = [], []
        self._version = None
        col = QVBoxLayout(self)
        col.setContentsMargins(T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN)
        col.setSpacing(T.SPACE["m"])
        head = QHBoxLayout()
        head.addWidget(Label("History", "title"), 1)
        self.export_btn = Button("Export CSV", "secondary")
        self.export_btn.clicked.connect(lambda: self.c.export_history_csv(self.items, self.shown))
        self.clear_btn = Button("Clear history", "subtle")
        self.clear_btn.clicked.connect(lambda: (self.c.clear_history(), self.refresh(force=True)))
        head.addWidget(self.export_btn)
        head.addWidget(self.clear_btn)
        col.addLayout(head)

        filters = QHBoxLayout()
        filters.setSpacing(T.SPACE["s"])
        self.search = TextField("Search keyword or poster")
        self.search.setMaximumWidth(T.px(280))
        self.biome = QComboBox()
        self.result = QComboBox()
        self.result.addItems(["All results", "Joined", "Failed"])
        self.period = QComboBox()
        self.period.addItems(["All time", "Today", "Last 7 days"])
        for w in (self.search, self.biome, self.result, self.period):
            filters.addWidget(w)
        filters.addStretch()
        col.addLayout(filters)
        self.search.textChanged.connect(lambda _: self._apply())
        for combo in (self.biome, self.result, self.period):
            combo.currentTextChanged.connect(lambda _: self._apply())
        self.stats = Label("", "body", "secondary")
        col.addWidget(self.stats)

        body = QHBoxLayout()
        body.setSpacing(T.SPACE["xl"])
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setIconSize(QSize(T.px(14), T.px(14)))  # biome lights the same size as on Home
        # glide by pixels, slow and smooth, like Logs (it jumped 3 rows a notch)
        self.table.setVerticalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        self.table.setProperty("smooth_step", 60)
        self.table.setProperty("smooth_ms", 380)
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setItemDelegate(RowDelegate(self.table))
        self._row_style = NoRowPanelStyle(self.table.style())  # kept alive with the page
        self.table.setStyle(self._row_style)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for column in (0, 1, 4):  # time, biome and result fit their text; keyword and poster share the rest
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        header.setHighlightSections(False)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.table.itemSelectionChanged.connect(self._show_detail)
        self.table.cellDoubleClicked.connect(lambda r, _: self._open(r))
        self.table_card = Card((T.SPACE["s"], T.SPACE["xs"], T.SPACE["s"], T.SPACE["s"]))
        self.table_card.body.addWidget(self.table)
        body.addWidget(self.table_card, 1)

        self.detail = Card((T.SPACE["l"], T.SPACE["l"], T.SPACE["l"], T.SPACE["l"]))
        self.detail.setFixedWidth(T.px(264))
        d = self.detail.body
        d.setSpacing(T.SPACE["xs"])
        self.d_title = Label("", "subtitle")
        self.d_sub = Label("", "caption", "secondary")
        self.d_sub.setWordWrap(True)
        d.addWidget(self.d_title)
        d.addWidget(self.d_sub)
        d.addSpacing(T.SPACE["l"])
        d.addWidget(Label("Join timeline", "emphasis", weight=T.WEIGHT_STRONG))
        self.stage_rows = {}
        for key, name in STAGES:
            row = QHBoxLayout()
            label = Label(name, "body", "secondary")
            value = Label("—", "body")
            value.setAlignment(Qt.AlignmentFlag.AlignRight)
            row.addWidget(label, 1)
            row.addWidget(value)
            d.addLayout(row)
            self.stage_rows[key] = (label, value)
        self.d_note = Label("", "caption", "secondary")
        self.d_note.setWordWrap(True)
        d.addSpacing(T.SPACE["s"])
        d.addWidget(self.d_note)
        d.addSpacing(T.SPACE["l"])
        actions = QHBoxLayout()
        self.rejoin_btn = Button("Rejoin", "secondary")
        self.rejoin_btn.clicked.connect(lambda: self._rejoin(self.table.currentRow()))
        self.open_btn = Button("Open message", "subtle")
        self.open_btn.clicked.connect(lambda: self._open(self.table.currentRow()))
        actions.addWidget(self.rejoin_btn)
        actions.addWidget(self.open_btn)
        actions.addStretch()
        d.addLayout(actions)
        d.addStretch()
        body.addWidget(self.detail)
        col.addLayout(body, 1)
        self.empty = EmptyState("No snipes yet. Snipes appear here the moment the sniper catches one.")
        col.addWidget(self.empty)

        self.timer = QTimer(self)  # only while visible
        self.timer.timeout.connect(self.refresh)
        self.setProperty("_ds", True)
        self.restyle()
        self.refresh(force=True)

    # ---------- data ----------
    def refresh(self, force=False):
        version = self.c.history_version()
        if not force and version == self._version:
            return
        self._version = version
        self.items = self.c.history_items()
        biomes = sorted({i["biome"] for i in self.items if i.get("biome")})
        current = self.biome.currentText() or "All biomes"
        self.biome.blockSignals(True)
        self.biome.clear()
        self.biome.addItems(["All biomes"] + biomes)
        self.biome.setCurrentText(current if current in ["All biomes"] + biomes else "All biomes")
        self.biome.blockSignals(False)
        self._apply()

    def _apply(self):
        selected = self._selected_id()
        self.shown = filter_items(self.items, self.search.text(), self.biome.currentText() or "All biomes",
                                  self.result.currentText(), self.period.currentText())
        self.stats.setText(stats_line(self.shown))
        # Filling is quick only with updates/signals paused and the auto-fit columns measured once at the end:
        # fitted columns re-measure every row after each cell (1,000 snipes took two minutes).
        header = self.table.horizontalHeader()
        fitted = [col for col in range(header.count()) if header.sectionResizeMode(col) == QHeaderView.ResizeMode.ResizeToContents]
        for col in fitted:
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
        self.table.setUpdatesEnabled(False)
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.shown))
        c = T.colors()
        today = datetime.now().astimezone().date()
        icons = {}
        for row, i in enumerate(self.shown):
            result = (f"Join request {i['join_seconds']:.1f} s" if i.get("join_seconds") else "Joined") if i.get("joined") is True \
                else "Not joined" if i.get("joined") is False else "—"
            when = i["detected_at"].astimezone()
            stamp = when.strftime("%H:%M") if when.date() == today else when.strftime("%b %d")
            values = (stamp, i.get("biome") or "?", i.get("keyword") or "—",
                      i.get("poster") or "—", result)
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, i["message_id"])
                item.setToolTip(when.strftime("%b %d, %H:%M:%S") if column == 0 else value)  # full date on the time
                if column == 1:
                    if value not in icons:
                        icons[value] = dot_icon(T.biome_color(value))
                    item.setIcon(icons[value])
                if column == 4 and i.get("joined") in (True, False):
                    item.setForeground(QColor(*(c["success"] if i.get("joined") else c["error"])))
                self.table.setItem(row, column, item)
        for col in fitted:
            self.table.resizeColumnToContents(col)
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.table.blockSignals(False)
        self.table.setUpdatesEnabled(True)
        has_any = bool(self.items)
        self.table_card.setVisible(has_any)
        self.detail.setVisible(has_any)
        self.empty.setVisible(not has_any)
        self.export_btn.setEnabled(has_any)
        ids = [i["message_id"] for i in self.shown]
        if ids:
            self.table.selectRow(ids.index(selected) if selected in ids else 0)
        # always: re-selecting the row already selected emits nothing, yet that row's snipe may be new or updated
        self._show_detail()

    def _selected_id(self):
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _row_info(self, row):
        return self.shown[row] if 0 <= row < len(self.shown) else None

    def _show_detail(self):
        info = self._row_info(self.table.currentRow())
        if info is None:
            self.d_title.setText("")
            self.d_sub.setText("Select a snipe to see its join timeline.")
            for _, value in self.stage_rows.values():
                value.setText("—")
            self.rejoin_btn.setEnabled(False)
            self.open_btn.setEnabled(False)
            self.d_note.setText("")
            return
        self.d_title.setText(info.get("biome") or "?")
        self.d_sub.setText(f"{info['detected_at'].astimezone().strftime('%b %d, %H:%M:%S')}"
                           + (f" · {info['poster']}" if info.get("poster") else "")
                           + (f" · vote: {info['vote']}" if info.get("vote") else "")
                           + (" · duplicate link" if info.get("duplicate") else "")
                           + (f" · server {info['server_id'][:8]}" if info.get("server_id") else "")
                           + (" · poster deleted the message" if info.get("deleted") else "")
                           + biome_check_text(info.get("biome_check")))
        # snipes saved by 4.19.0 before the fix can hold "received -0.04" (Roblox's clock lag): shown as 0.00
        timeline = {k: max(0.0, v) if k in ("left", "received", "joined") else v
                    for k, v in (info.get("timeline") or {}).items()}
        timeline["detected"] = 0.0
        names = dict(STAGES)
        # in the order they happened (leaving can finish before the Discord post): each step's gap is then positive
        seen = sorted((k for k, _ in STAGES if timeline.get(k) is not None), key=lambda k: timeline[k])
        order = seen + [k for k, _ in STAGES if k not in seen]
        previous = 0.0
        for (label, value), key in zip(self.stage_rows.values(), order):
            label.setText(names[key])
            t = timeline.get(key)
            if t is None:
                value.setText("\u2014")
            else:
                step = f"  (+{t - previous:.2f})" if key != "detected" else ""
                value.setText(f"{t:.2f} s{step}")
                previous = t
        notes = []
        if info.get("fallback"):
            notes.append("Roblox was restarted (the fast join couldn't use the open Roblox).")
        if not info.get("timeline"):
            notes.append("No timeline for this snipe (older than the redesign, or not joined).")
        self.d_note.setText(" ".join(notes))
        self.rejoin_btn.setEnabled(bool(info.get("join_uri")))
        self.rejoin_btn.setToolTip("" if info.get("join_uri") else "This snipe was saved before links were kept, so it can't be rejoined.")
        self.open_btn.setEnabled(bool(info.get("jump_url")))

    # ---------- actions ----------
    def _open(self, row):
        info = self._row_info(row)
        if info and info.get("jump_url"):
            self.c.open_url(info["jump_url"])

    def _rejoin(self, row):
        info = self._row_info(row)
        if info and info.get("join_uri"):
            self.c.rejoin(info["message_id"])

    def _menu(self, pos):
        row = self.table.rowAt(pos.y())
        info = self._row_info(row)
        if info is None:
            return
        self.table.selectRow(row)
        menu = QMenu(self)
        open_a = QAction("Open message", menu)
        open_a.setEnabled(bool(info.get("jump_url")))
        open_a.triggered.connect(lambda: self._open(row))
        copy_a = QAction("Copy server link", menu)
        copy_a.setEnabled(bool(info.get("join_url")))
        copy_a.triggered.connect(lambda: self.c.copy_text(info.get("join_url") or ""))
        rejoin_a = QAction("Rejoin", menu)
        rejoin_a.setEnabled(bool(info.get("join_uri")))
        rejoin_a.triggered.connect(lambda: self._rejoin(row))
        for a in (open_a, copy_a, rejoin_a):
            menu.addAction(a)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self.timer.start(1000)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()

    def restyle(self):
        c = T.colors()
        field = (f"background: {T.rgb(c['layer_alt'])}; color: {T.rgb(c['text'])}; border: 1px solid {T.rgb(c['border'])};"
                 f" border-radius: {T.RADIUS_CONTROL}px; padding: 0 {T.px(10)}px; min-height: {T.px(T.CONTROL_HEIGHT) - 2}px;"
                 f" font-family: '{T.font_family(14)}'; font-size: {T.px(14)}px;")
        T.style(self, f"QComboBox {{ {field} }} QComboBox::drop-down {{ border: none; width: {T.px(24)}px; }}")
        T.style(self.table, f"QTableWidget {{ background: transparent; color: {T.rgb(c['text'])}; border: none;"
                            f" font-family: '{T.font_family(14)}'; font-size: {T.px(14)}px; outline: none; }}"
                            f"QTableWidget::item {{ padding: 0 {T.px(8)}px; border-bottom: 1px solid {T.rgb(c['border'])}; }}"
                            f"QTableWidget::item:selected {{ background: {T.rgb(c['accent'], 40)}; color: {T.rgb(c['text'])};"
                            f" border: none; border-bottom: 1px solid {T.rgb(c['border'])}; }}"
                            f"QTableWidget::item:focus {{ border: none; outline: none; }}"
                            f"QHeaderView::section {{ background: transparent; color: {T.rgb(c['text_secondary'])}; border: none;"
                            f" border-bottom: 1px solid {T.rgb(c['border_strong'])}; padding: {T.px(6)}px {T.px(8)}px;"
                            f" font-family: '{T.font_family(12)}'; font-size: {T.px(12)}px; font-weight: 600; text-align: left; }}")
        self.table.verticalHeader().setDefaultSectionSize(T.px(T.ROW_HEIGHT))
