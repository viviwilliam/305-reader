from functools import lru_cache

from PySide6.QtCore import Qt, QSize, QRectF
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap, QKeySequence, QShortcut
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QPushButton, QFrame, QHBoxLayout, QSizePolicy, QLabel, QWidget

ACCENT = '#146452'
INK = '#203731'
MUTED = '#657571'
PAPER = '#ffffff'

ICONS = {
    'palette':'<path d="M12 3a9 9 0 1 0 0 18c2 0 2.5-1.4 1.5-2.9-1-1.8-.2-3.6 2-3.6h2.1C23 14.5 21.7 3 12 3Z"/><path stroke-width="2.7" d="M7 12h.1M9 8h.1M14 7.5h.1M17 10.5h.1"/>',
    'mini':'<rect x="2.5" y="4" width="19" height="16" rx="2"/><rect x="11" y="11" width="8" height="6.5" rx="1" fill="currentColor" stroke="none"/>',
    'restore':'<rect x="3" y="7" width="14" height="13" rx="1.5"/><path d="M7 7V4Q7 3 9 3H19Q21 3 21 5V15Q21 16 20 16H17"/>',
    'pin':'<path d="M7 3H17M9 3L8 11L5 14V15H19V14L16 11L15 3M12 15V22"/>',
    'grip':'<path stroke-width="2.8" d="M5 9h.1M12 9h.1M19 9h.1M5 15h.1M12 15h.1M19 15h.1"/>',
    'book': '<path d="M12 7Q8 4 2 5V19Q8 18 12 21Q16 18 22 19V5Q16 4 12 7V21"/>',
    'logo': '<rect stroke="none" fill="#146452" width="24" height="24" rx="6"/><path fill="#fff9e8" stroke="none" d="M4 5 Q9 5 11.3 7.4V19Q9 17 4 17ZM20 5 Q15 5 12.7 7.4V19Q15 17 20 17Z"/><path fill="#f1ae50" stroke="none" d="M15 4H18V12L16.5 10.4 15 12Z"/>',
    'search':'<circle cx="10.5" cy="10.5" r="6.9"/><path d="m16 16 5 5"/>',
    'plus':'<path d="M12 4V20M4 12H20"/>',
    'more':'<path stroke-width="3.2" d="M5 12h.1M12 12h.1M19 12h.1"/>',
    'shelf':'<path d="M4 5V20M9 4V20M14 6L19 20M2 20H22"/>',
    'folder':'<path d="M3 18V5Q3 4 5 4H9L12 7H20Q21 7 21 9V10H6L3 19H19L22 10H19"/>',
    'sort':'<path d="M3 6H14M3 12H11M3 18H8M18 5V20L14 16M18 20L22 16"/>',
    'star':'<path d="M12 3L14.8 9L21.4 9.8L16.6 14.4L17.7 21L12 17.8L6.3 21L7.4 14.4L2.6 9.8L9.2 9Z"/>',
    'bookmark':'<path d="M5 21V5Q5 3 7 3H17Q19 3 19 5V21L12 16Z"/>',
    'marked':'<path fill="#146452" d="M5 21V5Q5 3 7 3H17Q19 3 19 5V21L12 16Z"/>',
    'grid':'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    'list':'<path d="M4 6h1M4 12h1M4 18h1M9 6H21M9 12H21M9 18H21"/>',
    'left':'<path d="M15 5L8 12L15 19"/>',
    'back':'<path d="M10 5L3 12L10 19M4 12H21"/>',
    'right':'<path d="M9 5L16 12L9 19"/>',
    'down':'<path d="M5 9L12 16L19 9"/>',
    'minus':'<path d="M5 12H19"/>',
    'maximize':'<path d="M4 9V4H9M15 4H20V9M4 15V20H9M15 20H20V15"/>',
    'fit':'<rect x="5" y="2.6" width="14" height="18.8" rx="2"/><path d="M9 7H15M9 11H15"/>',
    'wide':'<path d="M3 5V19M21 5V19M6 12H18M9 9L6 12L9 15M15 9L18 12L15 15"/>',
    'enhance':'<path d="M10 4Q11 12 18 13Q11 14 10 22Q9 14 2 13Q9 12 10 4ZM18 2V8M15 5H21"/>',
    'close':'<path d="M6 6L18 18M6 18L18 6"/>',
    'rotate':'<path d="M20 9A8 8 0 1 0 20 16M20 3V9H14"/>',
    'font':'<path d="M2 18L8 5L14 18M4 14H12M15 18L18.5 10L22 18M16 16H21"/>',
}

CSS = """
QWidget { color:#243833; font-family:"Microsoft YaHei UI"; font-size:14px; }
QMainWindow, QDialog, QWidget#base { background:#fff; }
QFrame#bar { background:#ffffff; border-bottom:1px solid #e1e6e2; }
QLabel { background:transparent; }
QPushButton { border:0; border-radius:6px; padding:0 9px; background:transparent; }
QPushButton:hover { background:#e8eeea; }
QPushButton:pressed { background:#d8e5df; }
QPushButton:checked { color:#105745; background:#dfeee7; font-weight:600; }
QPushButton:disabled { color:#acb4b0; }
QPushButton#primary { background:#146452; color:#fff; font-weight:600; padding:0 14px; }
QPushButton#primary:hover { background:#0f5345; }
QPushButton#square { padding:0px; }
QPushButton#chip { color:#566762; border-radius:14px; padding:0 13px; }
QPushButton#chip:checked { color:#105745; background:#dfede6; }
QPushButton#outline { background:#fff; border:1px solid #d8dfda; }
QPushButton#outline:hover { background:#eff5f2; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { background:#fff; border:1px solid #dce3de; border-radius:6px; padding:4px 8px; selection-background-color:#146452; }
QLineEdit:focus, QComboBox:focus { border:1px solid #449781; }
QLineEdit#librarySearch { background:#f6f8f7; padding-left:7px; }
QListWidget, QComboBox QAbstractItemView { background:white; border:1px solid #dce3de; padding:4px; border-radius:6px; outline:0; }
QListWidget::item, QComboBox QAbstractItemView::item { padding:7px; border-radius:4px; }
QListWidget::item:selected, QComboBox QAbstractItemView::item:selected { background:#dfeee7; color:#124f41; }
QListWidget::item:hover { background:#eff4f2; }
QMenu { background:white; border:1px solid #dce3de; padding:5px; }
QMenu::item { padding:7px 22px 7px 18px; border-radius:4px; }
QMenu::item:selected { background:#e5f0ea; }
QMenu::separator { height:1px; background:#e1e7e1; margin:4px; }
QScrollBar:vertical { background:transparent; width:10px; margin:0; }
QScrollBar::handle:vertical { background:#c3cec9; min-height:32px; border-radius:4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical { background:none; }
QSlider::groove:horizontal { height:4px; border-radius:2px; background:#d9e2dd; }
QSlider::handle:horizontal { width:12px; height:12px; border-radius:6px; margin:-4px 0; background:#146452; }
QSlider::sub-page:horizontal { background:#4a947f; border-radius:2px; }
QToolTip { background:#263d37; color:#fff; padding:5px; border:none; }
QTabBar::tab { background:#e7ece8; border:0; padding:6px 12px; min-width:80px; max-width:210px; }
QTabBar::tab:selected { background:white; color:#146452; }
"""


@lru_cache(None)
def icon(name, color=INK):
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" '
           'fill="none" stroke="'+color+'" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
           +ICONS[name]+'</svg>')
    renderer = QSvgRenderer(svg.encode())
    out = QIcon()
    for sz in ([16, 24, 32, 48, 64, 128, 256] if name=='logo' else [16,18,20,22,24,32,36,40,44,48]):
        pm = QPixmap(sz, sz)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        renderer.render(p)
        p.end()
        out.addPixmap(pm)
    return out


def font(size, weight=400, family='Microsoft YaHei UI'):
    f = QFont(family)
    f.setPixelSize(size)
    f.setWeight(QFont.Weight(weight))
    return f


def label(value='', size=14, bold=False, color=INK):
    w = QLabel(value)
    w.setTextFormat(Qt.PlainText)
    w.setStyleSheet(f'font-size:{size}px;font-weight:{600 if bold else 400};color:{color};')
    return w


def button(title='', symbol='', tip='', fn=None, style='', height=34):
    b = QPushButton(title)
    b.setAutoDefault(False)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    b.setFixedHeight(height)
    if not title:
        b.setFixedWidth(height)
        style = style or 'square'
    if symbol:
        b.setIcon(icon(symbol, 'white' if style == 'primary' else INK))
        b.setIconSize(QSize(18,18))
    if style:
        b.setObjectName(style)
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    if fn:
        b.clicked.connect(lambda checked=False: fn())
    return b


def row(height=None, margins=(0,0,0,0), gap=4, bar=False):
    w = QFrame()
    if bar:
        w.setObjectName('bar')
    if height:
        w.setFixedHeight(height)
    l = QHBoxLayout(w)
    l.setContentsMargins(*margins)
    l.setSpacing(gap)
    return w, l


def shortcut(parent, keys, fn):
    s = QShortcut(QKeySequence(keys), parent)
    s.setContext(Qt.WidgetWithChildrenShortcut)
    s.activated.connect(fn)
    return s


def menu_at(menu, widget):
    menu.exec(widget.mapToGlobal(widget.rect().bottomLeft()))
