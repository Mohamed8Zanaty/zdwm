"""Small, keyboard-accessible Qt widgets and the Control Center palette."""

from PySide6.QtCore import QObject, QRectF, QRunnable, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QImageReader,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .render import palette, wall

PATHS = {
    "Overview": "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
    "Appearance": "M12 3C6 3 2 7 2 12s4 9 9 9h1c3 0 3-3 2-4-2-3 3-3 4-3 6 0 4-11-6-11zM7 11h.3M10 7.5h.3M15 8h.3",
    "Windows": "M3 4h18v16H3zM12 4v16M12 12h9",
    "Bar & workspaces": "M3 4h18v16H3zM3 9h18M6 6.5h2",
    "Keyboard": "M2 5h20v14H2zM6 9h.2M10 9h.2M14 9h.2M18 9h.2M6 12h.2M10 12h.2M14 12h.2M18 12h.2M8 15h8",
    "Applications": "M4 4h6v6H4zM4 14h6v6H4zM14 14h6v6h-6zM17 3v8M13 7h8",
    "Startup": "M5 18A9 9 0 1 1 19 18M12 12l5-5M9 18h6M11 21h2",
    "Display": "M3 4h18v13H3zM12 17v4M8 21h8",
    "Sound": "M3 9h4l5-5v16l-5-5H3zM16 9q3 3 0 6M19 6q6 6 0 12",
    "Connections": "M2 8q10-9 20 0M5 12q7-6 14 0M8 16q4-3 8 0M12 20h.1",
    "Notifications": "M5 16h14l-1-3V9a6 6 0 0 0-12 0v4zM10 20q2 2 4 0",
    "PDF Reader": "M5 3h9l5 5v13H5zM14 3v5h5M8 12h8M8 16h5",
    "File Picker": "M3 5h18v14H3zM3 9h18M8 9v10M11 14l2 2 5-5",
    "File Manager": "M3 6h7l2 2h9v11H3zM3 10h18",
    "Terminal": "M3 4h18v16H3zM6 9l3 3-3 3M12 15h5",
    "Power": "M12 2v9M7 5a9 9 0 1 0 10 0",
    "System": "M5 5h14v14H5zM9 9h6v6H9zM9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M19 9h3M2 15h3M19 15h3",
    "Profiles": "M4 5h16v16H4zM8 2h8M8 10h8M8 15h5",
}


def icon(name, color):
    path = PATHS[name]
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="36" height="36"><path d="{path}" fill="none" stroke="{color}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/></svg>'
    pix = QPixmap()
    pix.loadFromData(svg.encode(), "SVG")
    return QIcon(pix)


def label(text, role="", wrap=False):
    w = QLabel(str(text))
    w.setTextFormat(Qt.PlainText)
    w.setWordWrap(wrap)
    w.setObjectName(role)
    if wrap:
        w.setMinimumWidth(10)
    return w


def box(horizontal=False, margin=0, gap=10, role=""):
    w = QFrame()
    w.setObjectName(role)
    layout = (QHBoxLayout if horizontal else QVBoxLayout)(w)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(gap)
    return w


def add(parent, *children):
    for child in children:
        if child is None:
            parent.layout().addStretch()
        else:
            parent.layout().addWidget(child)
    return parent


def button(text, fn, role=""):
    w = QPushButton(text)
    w.setObjectName(role)
    w.clicked.connect(lambda checked=False: fn())
    w.setCursor(Qt.PointingHandCursor)
    return w


def combo(items, value=None):
    w = QComboBox()
    w.addItems(items)
    if value is not None:
        w.setCurrentText(value)
    return w


def pixmap(path, width=700):
    reader = QImageReader(str(path))
    size = reader.size()
    if size.isValid():
        reader.setScaledSize(size.scaled(width, 500, Qt.KeepAspectRatio))
    return QPixmap.fromImage(reader.read())


class Switch(QCheckBox):
    def __init__(self, value, p):
        super().__init__()
        self.p = p
        self.setChecked(value)
        self.setFixedSize(46, 28)
        self.setCursor(Qt.PointingHandCursor)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.42)
        painter.setPen(QColor(self.p["primary"]) if self.hasFocus() else Qt.NoPen)
        painter.setBrush(QColor(self.p["primary" if self.isChecked() else "border"]))
        painter.drawRoundedRect(2, 3, 42, 22, 11, 11)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(self.p["on_accent" if self.isChecked() else "text"]))
        painter.drawEllipse(25 if self.isChecked() else 5, 6, 16, 16)


class Scene(QWidget):
    def __init__(self, c, height=156):
        super().__init__()
        self.c = c
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.image = pixmap(wall(c), 1150)

    def paintEvent(self, event):
        p = palette(self.c)
        q = QPainter(self)
        q.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()), 13, 13)
        q.setClipPath(shape)
        q.fillRect(self.rect(), QColor(p["background"]))
        if not self.image.isNull():
            pix = self.image.scaled(
                self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
            )
            q.drawPixmap(
                (self.width() - pix.width()) // 2, (self.height() - pix.height()) // 2, pix
            )
        q.setPen(Qt.NoPen)
        q.setBrush(QColor(p["surface"]))
        q.drawRoundedRect(16, self.height() - 49, 196, 34, 10, 10)
        for i, name in enumerate(["primary", "secondary", "info"]):
            q.setBrush(QColor(p[name]))
            q.drawEllipse(28 + 13 * i, self.height() - 36, 9, 9)
        q.setPen(QColor(p["text"]))
        q.setFont(QFont("Noto Sans", 10, QFont.DemiBold))
        q.drawText(73, self.height() - 26, self.c["theme"].replace("-", " ").title())


class Diagram(QWidget):
    def __init__(self, c, bar=False):
        super().__init__()
        self.c = c
        self.bar = bar
        self.setFixedHeight(66 if bar else 132)

    def paintEvent(self, event):
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        p = palette(self.c)
        c = self.c
        w = self.width()

        def rect(x, y, a, b, color, r=6):
            q.setPen(Qt.NoPen)
            q.setBrush(QColor(color))
            q.drawRoundedRect(int(x), int(y), max(1, int(a)), max(1, int(b)), r, r)

        if self.bar:
            h = c["bar_height"]
            y = (66 - h) // 2
            rect(0, y, w, h, c["bar_color"] or p["background"])
            x = 6
            for i, s in enumerate(c["labels"].split()):
                if c["hide_empty"] and i not in (0, 1, 3) and str(i + 1) not in c["pinned"]:
                    continue
                if i == 1:
                    if c["indicator"] == "Underline":
                        rect(x + 6, y + h - 4, 20, 2, p["primary"])
                    else:
                        rect(
                            x,
                            y + 3,
                            34,
                            h - 6,
                            p["selection"],
                            13 if c["indicator"] == "Pill" else 7,
                        )
                q.setPen(
                    QColor(
                        (c["active_color"] or p["primary"])
                        if i == 1
                        else c["bar_text"] or p["text"]
                    )
                )
                q.drawText(x, y, 34, h, Qt.AlignCenter, s)
                x += 37
            q.setPen(QColor(c["bar_text"] or p["text"]))
            q.drawText(
                x + 5,
                y,
                w - x - 20,
                h,
                Qt.AlignRight | Qt.AlignVCenter,
                "   ".join(c["modules"][-5:]) if c["show_bar"] else "Bar hidden",
            )
        else:
            for i, name in enumerate(["Tile", "Floating", "Monocle"]):
                a = (w - 24) / 3
                x = i * (a + 12)
                active = c["layout"] == name
                color = p["primary" if active else "disabled"]
                rect(x, 0, a, 100, p["elevated"])
                g = min(20, c["outer_gap"] * 0.4 + 5)
                left = (a - 2 * g) * c["master_percent"] / 100
                d = min(14, c["inner_gap"] * 0.5)
                if not i:
                    rect(x + g, g, left - d / 2, 100 - 2 * g, color)
                    for y in (g, 50 + d / 2):
                        rect(
                            x + g + left + d / 2,
                            y,
                            a - 2 * g - left - d / 2,
                            50 - g - d / 2,
                            p["muted"],
                        )
                elif i == 1:
                    rect(x + 12, 12, a * 0.54, 55, p["muted"])
                    rect(x + a * 0.32, 31, a * 0.58, 57, color)
                else:
                    rect(x + g, g, a - 2 * g, 100 - 2 * g, color)
                q.setPen(QColor(color))
                q.drawText(int(x), 103, int(a), 25, Qt.AlignCenter, name)


class Done(QObject):
    finished = Signal(object, object)


class Work(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.done = Done()

    def run(self):
        try:
            result = self.fn()
        except Exception as e:
            self.done.finished.emit(None, str(e))
        else:
            self.done.finished.emit(result, None)


def style(c):
    p = palette(c)
    return (
        """
QWidget { color:%(text)s; background: transparent; }
QWidget#main,QDialog,QMenu,QMessageBox,QColorDialog,QInputDialog,QComboBox QAbstractItemView { background:%(background)s; }
QFrame#side,QFrame#card,QFrame#footer,QToolTip { background:%(surface)s; }
QFrame#card { border-radius:13px; border:1px solid %(border)s; }
QFrame#footer { border-top:1px solid %(border)s; }
QLabel#title { font-size:25px; font-weight:700; }
QLabel#brand { font-size:21px; font-weight:800; }
QLabel#muted { color:%(muted)s; font-size:12px; }
QLabel#heading { font-size:15px; font-weight:650; }
QLabel#value { font-size:16px; font-weight:600; }
QLabel#status { color:%(primary)s; font-size:12px; }
QPushButton,QComboBox,QLineEdit,QSpinBox,QKeySequenceEdit,QPlainTextEdit,QListWidget,QTableWidget { background:%(elevated)s; border:1px solid transparent; border-radius:8px; padding:6px 11px; min-height:19px; selection-background-color:%(selection)s; selection-color:%(text)s; }
QPushButton { font-weight:550; }
QPushButton:hover,QComboBox:hover {background:%(hover)s; border-color:%(border)s;}
QPushButton:pressed { background:%(selection)s; }
QPushButton:focus,QLineEdit:focus,QListWidget:focus,QComboBox:focus,QSpinBox:focus,QTableWidget:focus { border-color:%(primary)s; }
QPushButton#apply { background:%(primary)s; color:%(on_accent)s; padding:6px 22px; }
QPushButton#apply:hover { border-color:%(text)s; }
QPushButton:disabled,QPushButton#apply:disabled,QComboBox:disabled,QSpinBox:disabled,QLineEdit:disabled { color:%(disabled)s; background:%(surface)s; }
QPushButton#theme { text-align:left; padding:8px; }
QPushButton#chosen { text-align:left; background:%(selection)s; color:%(primary)s; border:1px solid %(primary)s; padding:8px; }
QListWidget#nav { background:transparent; padding:0; }
QListWidget::item,QTableWidget::item { padding:5px; border-radius:6px; }
QListWidget#nav::item { padding:6px 9px; margin:1px; }
QListWidget::item:hover,QTableWidget::item:hover {background:%(hover)s;}
QListWidget::item:selected,QTableWidget::item:selected { color:%(primary)s; background:%(selection)s; }
QHeaderView::section,QTableCornerButton::section {background:%(surface)s; border:none; padding:6px; color:%(muted)s;}
QScrollArea,QScrollBar { background:transparent; border:0; }
QScrollBar:vertical { width:9px; }
QScrollBar::handle:vertical { background:%(border)s; border-radius:4px; min-height:28px; }
QScrollBar::add-line,QScrollBar::sub-line { height:0; width:0; }
QSlider::groove:horizontal { height:5px; border-radius:2px; background:%(border)s; }
QSlider::sub-page:horizontal { background:%(primary)s; border-radius:2px; }
QSlider::handle:horizontal { margin:-5px 0; width:15px; border-radius:7px; background:%(primary)s; }
QToolTip { border:1px solid %(border)s; color:%(text)s; padding:5px; }
"""
        % p
    )
