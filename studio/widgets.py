"""Shared Qt design system for ReadPlate."""

from pathlib import Path

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPen
from PyQt5.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProxyStyle,
    QPushButton,
    QStyle,
    QVBoxLayout,
    QWidget,
)

FONT_DIR = Path(__file__).with_name("fonts")


class _InstrumentStyle(QProxyStyle):
    """Keep Fusion's native controls with high-contrast check marks on the dark panel."""

    def drawPrimitive(self, element, option, painter, widget=None):
        if element != QStyle.PE_IndicatorCheckBox:
            return super().drawPrimitive(element, option, painter, widget)
        enabled = option.state & QStyle.State_Enabled
        checked = option.state & (QStyle.State_On | QStyle.State_NoChange)
        focus = option.state & (QStyle.State_HasFocus | QStyle.State_MouseOver)
        accent = QColor("#c2fb50" if enabled else "#697073")
        border = QColor("#768183" if enabled else "#3a4042")
        ink = QColor("#101214")
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(option.rect).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(accent if checked or focus else border)
        painter.setBrush(accent if checked else ink)
        painter.drawRoundedRect(rect, 2, 2)
        if checked:
            painter.setPen(QPen(ink, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.translate(rect.center())
            if option.state & QStyle.State_NoChange:
                painter.drawLine(-3, 0, 3, 0)
            else:
                painter.drawPolyline(QPointF(-3.5, 0), QPointF(-1, 2.5), QPointF(3.5, -2.7))
        painter.restore()


def install_theme(app):
    """Load the bundled faces after Qt starts and set native control and dialog colors."""
    if not app.property("readplateFontsLoaded"):
        app.setStyle(_InstrumentStyle("Fusion"))
        for name in ("BarlowSemiCondensed-SemiBold", "IBMPlexSans-Regular", "IBMPlexMono-Regular"):
            QFontDatabase.addApplicationFont(str(FONT_DIR / f"{name}.ttf"))
        app.setProperty("readplateFontsLoaded", True)
    font = QFont("IBM Plex Sans")
    font.setPixelSize(13)
    app.setFont(font)
    palette = QPalette()
    for role, color in (
        (QPalette.Window, "#1a1d20"),
        (QPalette.Base, "#101214"),
        (QPalette.AlternateBase, "#24282b"),
        (QPalette.Button, "#24282b"),
        (QPalette.ToolTipBase, "#24282b"),
        (QPalette.ToolTipText, "#f1f4f2"),
        (QPalette.WindowText, "#f1f4f2"),
        (QPalette.ButtonText, "#f1f4f2"),
        (QPalette.Text, "#f1f4f2"),
        (QPalette.PlaceholderText, "#96a1a1"),
        (QPalette.Highlight, "#c2fb50"),
        (QPalette.HighlightedText, "#101214"),
        (QPalette.Link, "#c2fb50"),
        (QPalette.LinkVisited, "#bfdda1"),
    ):
        palette.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        palette.setColor(QPalette.Disabled, role, QColor("#899294"))
    app.setPalette(palette)


STYLE = """
QWidget {font-family:"IBM Plex Sans";font-size:13px;color:#f1f4f2;
    selection-background-color:#c2fb50;selection-color:#101214}
QWidget#shell,QWidget#stage {background:#101214}
QDialog,QWidget#bar,QWidget#rail,QWidget#form {background:#1a1d20}
QWidget#bar {border-bottom:1px solid #3a4042}
QWidget#rail {border-right:1px solid #3a4042}
QWidget#foot {background:#171a1c;border-top:1px solid #3a4042}
QFrame#rule {background:#3a4042;border:0;max-height:1px}
QToolTip {color:#f1f4f2;background:#24282b;border:1px solid #687174;padding:5px}

QLabel#brand,QLabel#headline,QLabel#section,QPushButton#nav,QPushButton#accent,QTabBar {
    font-family:"Barlow Semi Condensed"}
QLabel#brand {font-size:25px}
QLabel#headline {font-size:24px}
QLabel#section {font-size:16px}
QLabel#hint {color:#acb4b5}
QLabel#status,QLabel#count,QLabel#readout,QLineEdit#numeric,QLineEdit#coordinate,
QSpinBox,QLineEdit#cigar {font-family:"IBM Plex Mono"}
QLabel#status {font-size:12px;color:#c2fb50}
QLabel#count {font-size:14px;color:#c2fb50}
QLabel#readout {font-size:12px;color:#d9e3df;background:#1a1d20;
    border-left:2px solid #c2fb50;padding:5px 8px}
QLabel#alert {color:#ffb267}
QLabel#paper {color:#acb4b5;background:#15181a;border:1px solid #3a4042}

QLineEdit,QSpinBox,QComboBox,QListWidget,QTextBrowser,QPlainTextEdit,QTextEdit {
    border:1px solid #484f51;background:#101214;border-radius:3px;padding:5px 8px}
QLineEdit,QComboBox,QSpinBox {min-height:19px}
QLineEdit#numeric,QLineEdit#coordinate {color:#dcff90;font-size:14px}
QComboBox {background:#24282b;padding-right:20px}
QComboBox QAbstractItemView {background:#24282b;border:1px solid #515a5c;padding:3px}
QLineEdit:hover,QComboBox:hover,QSpinBox:hover {border-color:#798486}
QLineEdit:focus,QComboBox:focus,QSpinBox:focus,QListWidget:focus,QTextEdit:focus,
QPlainTextEdit:focus {border-color:#c2fb50}
QLineEdit:disabled,QLineEdit#numeric:disabled,QLineEdit#coordinate:disabled,
QComboBox:disabled,QSpinBox:disabled {background:#1c1f21;color:#899294;border-color:#343a3c}
QCheckBox {spacing:8px;min-height:23px}
QCheckBox::indicator {width:15px;height:15px}
QCheckBox:hover,QCheckBox:focus {color:#c2fb50}
QCheckBox:disabled {color:#899294}

QPushButton {background:#24282b;border:1px solid #484f51;padding:5px 11px;
    border-radius:3px;min-height:19px}
QPushButton:hover {background:#303639;border-color:#778083}
QPushButton:pressed {background:#101214}
QPushButton:checked {background:#283122;color:#c2fb50;border-color:#a1cb4e}
QPushButton:focus {border-color:#c2fb50}
QPushButton#browse {font-family:"IBM Plex Mono";font-size:15px;padding:4px 0}
QPushButton#accent {background:#c2fb50;border-color:#c2fb50;color:#101214;
    font-size:17px;padding:7px 15px}
QPushButton#accent:hover {background:#d2ff7a;border-color:#d2ff7a}
QPushButton#accent:pressed {background:#aade41;border-color:#aade41}
QPushButton#accent:focus {border-color:#f1f4f2}
QPushButton#subtle {background:transparent;color:#c8d0d0;border-color:transparent;padding:3px 6px}
QPushButton#subtle:hover {color:#f1f4f2;background:#303639}
QPushButton#subtle:focus {border-color:#c2fb50}
QPushButton:disabled,QPushButton#accent:disabled,QPushButton#subtle:disabled {
    color:#899294;background:#202326;border-color:#343a3c}

QTabWidget::pane {border:0;border-top:1px solid #3a4042;background:#1a1d20}
QTabBar {font-size:15px}
QTabBar::tab,QPushButton#nav {background:#1a1d20;border:0;border-radius:0;
    border-bottom:2px solid transparent;color:#acb4b5}
QTabBar::tab {min-width:99px;padding:8px 12px}
QPushButton#nav {font-size:17px;padding:8px 20px}
QTabBar::tab:hover,QPushButton#nav:hover {color:#f1f4f2;background:#24282b}
QTabBar::tab:selected,QPushButton#nav:checked {border-bottom-color:#c2fb50;
    color:#c2fb50;background:#24282b}
QPushButton#nav:focus {border-bottom-color:#e8efdf}

QListWidget::item {padding:6px 4px;border-bottom:1px solid #303537}
QListWidget::item:hover {background:#24282b}
QListWidget::item:selected {color:#c2fb50;background:#283122}
QScrollArea {border:0;background:#1a1d20}
QScrollBar {background:#141719;border:0}
QScrollBar:vertical {width:10px}
QScrollBar:horizontal {height:10px}
QScrollBar::handle {background:#586164;border-radius:2px}
QScrollBar::handle:vertical {min-height:35px;margin:2px}
QScrollBar::handle:horizontal {min-width:35px;margin:2px}
QScrollBar::handle:hover {background:#899294}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal {width:0}
QScrollBar::add-page,QScrollBar::sub-page {background:transparent}
"""


def label(text="", name="", wrap=False):
    obj = QLabel(text)
    obj.setObjectName(name)
    obj.setTextFormat(Qt.PlainText)
    obj.setWordWrap(wrap)
    return obj


def button(text, fn, name=""):
    obj = QPushButton(text)
    obj.setObjectName(name)
    obj.clicked.connect(fn)
    obj.setCursor(Qt.PointingHandCursor)
    return obj


def box(parent, vertical=False, padding=0, gap=8):
    layout = QVBoxLayout(parent) if vertical else QHBoxLayout(parent)
    layout.setContentsMargins(padding, padding, padding, padding)
    layout.setSpacing(gap)
    return layout


def row(*items):
    layout = box(None)
    for obj in items:
        if isinstance(obj, int):
            layout.addStretch(obj)
        else:
            layout.addWidget(obj)
    return layout


def pane(name):
    obj = QWidget()
    obj.setObjectName(name)
    return obj


def rule():
    obj = QFrame()
    obj.setObjectName("rule")
    obj.setFixedHeight(1)
    return obj


def logo():
    return QIcon(str(Path(__file__).with_name("brand.svg")))
