"""Settings: a short section list on the left (like Windows Settings), one section shown at a time."""
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QListWidget, QListWidgetItem, QScrollArea, QStackedWidget,
                             QVBoxLayout, QWidget)

from ui import theme as T
from ui.components import Card, Label, SettingRow, TextField


class Section(QWidget):
    """One settings section: a title, then rows. Scrolls on its own when taller than the window."""

    def __init__(self, title, scroll=True):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        self.layout_ = QVBoxLayout(body)
        self.layout_.setContentsMargins(T.PAGE_MARGIN, T.PAGE_MARGIN, T.PAGE_MARGIN + T.SPACE["l"], T.PAGE_MARGIN)  # room for the scrollbar
        self.layout_.setSpacing(0)
        self.title = Label(title, "title", weight=T.WEIGHT_BOLD)
        self.layout_.addWidget(self.title)
        self.layout_.addSpacing(T.SPACE["l"])
        if scroll:
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QFrame.Shape.NoFrame)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            area.setWidget(body)
            area.setStyleSheet("QScrollArea { background: transparent; border: none; }")
            body.setStyleSheet("background: transparent;")
            outer.addWidget(area)
            self._stretch = True
            bar = area.verticalScrollBar()

            def keep_edge(*_):  # the scrollbar takes its width out of the right margin: cards line up across sections
                m = self.layout_.contentsMargins()
                right = T.PAGE_MARGIN + T.SPACE["l"] - (bar.width() if bar.maximum() > 0 else 0)
                if m.right() != right:
                    self.layout_.setContentsMargins(m.left(), m.top(), max(T.PAGE_MARGIN, right), m.bottom())
            bar.rangeChanged.connect(keep_edge)
        else:
            outer.addWidget(body)
            self._stretch = False
        self._ended = False
        self._card, self._last_row, self._cards = None, None, 0

    def _group(self):
        """Rows go on a card; consecutive rows share it (hairlines between them), a heading starts a new one."""
        if self._card is None:
            if self._cards:
                self.layout_.addSpacing(T.SPACE["m"])
            self._card = Card((T.SPACE["l"], 0, T.SPACE["l"], 0))
            self.layout_.addWidget(self._card)
            self._last_row = None
            self._cards += 1
        return self._card

    def _end_group(self):
        self._card, self._last_row = None, None

    def row(self, title, description="", control=None):
        card = self._group()
        if self._last_row is not None:
            self._last_row.divider = True
            self._last_row.update()
        row = SettingRow(title, description, control)
        row.divider = False
        card.body.addWidget(row)
        self._last_row = row
        return row

    def block(self, title, description, widget):
        """A wide control under its title, on its own card (theme previews, colour circles, wallpapers)."""
        self._end_group()
        card = self._group()
        row = SettingRow(title, description, None)
        row.divider = False
        row.layout().setContentsMargins(0, T.SPACE["m"], 0, T.SPACE["s"])
        card.body.addWidget(row)
        card.body.addWidget(widget)
        card.body.addSpacing(T.SPACE["l"])
        self._end_group()
        return row

    def under(self, widget):
        """A wide control on the same card, right under the last row (e.g. the wallpaper pictures)."""
        card = self._group()
        if self._last_row is not None:
            self._last_row.divider = False
        card.body.addWidget(widget)
        card.body.addSpacing(T.SPACE["l"])
        self._end_group()
        return widget

    def heading(self, text):
        self._end_group()
        if self.layout_.count() > 2:  # not right under the section title: that gap is already there
            self.layout_.addSpacing(T.SPACE["xl"])
        label = Label(text, "caption", "secondary", weight=T.WEIGHT_STRONG).set_on_art()
        self.layout_.addWidget(label)
        self.layout_.addSpacing(T.SPACE["s"])
        self._cards = 0  # the first card under a heading needs no extra gap
        return label

    def widget(self, widget, stretch=0):
        self._end_group()
        self.layout_.addWidget(widget, stretch)
        return widget

    def finish(self):
        if self._stretch and not self._ended:
            self.layout_.addStretch()
            self._ended = True


class SettingsPage(QWidget):
    def __init__(self):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        # left column: search box over the section list; the divider runs down the whole column
        self.left = QWidget()
        self.left.setObjectName("settingsLeft")
        self.left.setFixedWidth(T.px(180))
        column = QVBoxLayout(self.left)
        column.setContentsMargins(T.SPACE["s"], T.SPACE["m"], T.SPACE["s"], 0)
        column.setSpacing(T.SPACE["s"])
        self.search = TextField("Search settings")
        self.search.setToolTip("Type part of a setting's name or description")
        self.search.textChanged.connect(self._search)
        column.addWidget(self.search)
        self.no_match = Label("No setting matches.", "caption", "secondary")
        self.no_match.setWordWrap(True)
        self.no_match.hide()
        column.addWidget(self.no_match)
        self.nav = QListWidget()
        self.nav.setFrameShape(QFrame.Shape.NoFrame)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        column.addWidget(self.nav, 1)
        self.stack = QStackedWidget()
        row.addWidget(self.left)
        row.addWidget(self.stack, 1)
        self.sections = {}
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.setProperty("_ds", True)
        self.restyle()

    def add(self, name, section):
        if isinstance(section, Section):
            section.finish()
        self.sections[name] = section
        self.stack.addWidget(section)
        item = QListWidgetItem(name)
        item.setSizeHint(item.sizeHint().expandedTo(self.nav.sizeHint().__class__(0, T.px(T.CONTROL_HEIGHT + 4))))
        self.nav.addItem(item)
        if self.nav.count() == 1:
            self.nav.setCurrentRow(0)
        return section

    def _search(self, text):
        """Show only the sections with a matching setting (title or description) and jump to the first match."""
        query = text.strip().lower()
        first = None
        for index, (name, section) in enumerate(self.sections.items()):
            hits = []
            if query:
                for row in section.findChildren(SettingRow):
                    words = row.title.text() + " " + (row.description.text() if row.description else "")
                    if query in words.lower():
                        hits.append(row)
            match = not query or query in name.lower() or bool(hits)
            self.nav.setRowHidden(index, not match)
            if query and match and first is None:
                first = (index, hits[0] if hits else None)
        self.no_match.setVisible(bool(query) and first is None)
        if first is None:
            return
        self.nav.setCurrentRow(first[0])
        row = first[1]
        if row is not None:
            area = self.stack.currentWidget().findChild(QScrollArea)
            if area is not None:
                QTimer.singleShot(0, lambda: area.ensureWidgetVisible(row, 0, T.px(60)))
            row.flash()

    def show_section(self, name):
        names = list(self.sections)
        if name in names:
            self.nav.setCurrentRow(names.index(name))

    def current(self):
        item = self.nav.currentItem()
        return item.text() if item else ""

    def restyle(self):
        c = T.colors()
        field = (f"background: {T.rgb(c['layer_alt'])}; color: {T.rgb(c['text'])}; border: 1px solid {T.rgb(c['border'])};"
                 f" border-radius: {T.RADIUS_CONTROL}px; padding: 0 {T.px(10)}px; min-height: {T.px(T.CONTROL_HEIGHT) - 2}px;"
                 f" font-family: '{T.font_family(14)}'; font-size: {T.px(14)}px;")
        T.style(self, f"QComboBox, QTimeEdit {{ {field} }}"
                      f"QComboBox:hover, QTimeEdit:hover {{ border-color: {T.rgb(c['border_strong'])}; }}"
                      f"QComboBox::drop-down {{ border: none; width: {T.px(24)}px; }}"
                      f"QTimeEdit::up-button, QTimeEdit::down-button {{ width: 0; border: none; }}"
                      f"QSlider::groove:horizontal {{ height: 4px; background: {T.rgb(c['border_strong'])}; border-radius: 2px; }}"
                      f"QSlider::sub-page:horizontal {{ background: {T.rgb(c['accent'])}; border-radius: 2px; }}"
                      f"QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0; border-radius: 8px;"
                      f" background: {T.rgb(c['text'])}; border: 3px solid {T.rgb(c['accent'])}; }}")
        # border-radius 0: a straight divider (the old app-wide 12 px radius bent its top and bottom)
        T.style(self.left, f"QWidget#settingsLeft {{ background: transparent; border: none;"
                           f" border-right: 1px solid {T.rgb(c['border'])}; border-radius: 0; }}")
        T.style(self.nav, f"QListWidget {{ background: transparent; border: none;"
                          f" border-radius: 0;"
                          f" padding: {T.SPACE['m']}px {T.SPACE['s']}px; outline: none; }}"
                          f"QListWidget::item {{ color: {T.rgb(c['text_secondary'])}; padding: 0 {T.SPACE['m']}px; margin: 1px 0;"
                          f" border: none; border-radius: {T.RADIUS_PANEL - 2}px; font-family: '{T.font_family(14)}';"
                          f" font-size: {T.px(14)}px; font-weight: 500; }}"
                          f"QListWidget::item:hover {{ background: {T.rgb(c['hover'])}; color: {T.rgb(c['text'])}; }}"
                          f"QListWidget::item:selected {{ background: {T.rgb(c['pressed'])}; color: {T.rgb(c['text'])};"
                          f" border: none; }}")
