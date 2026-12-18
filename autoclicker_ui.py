"""
Argus: два режима.

  Multi-Target  - несколько точек на экране (мышь) и/или клавиши, у каждой свой интервал
  Single Click  - один клик в закреплённой точке с заданным интервалом

Координаты задаются вручную или выбираются кнопкой Pick (затем кликните нужное место на экране).
Клики по нескольким точкам выполняются по очереди, каждый за миллисекунды:
курсор один, поэтому физически в одну и ту же миллисекунду кликнуть в разные места нельзя.

Установка:  pip install PySide6 pynput
Запуск:     python autoclicker_ui.py
Старт/стоп: F6 (работает из любого окна)
"""

import json
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import (Qt, QObject, QPoint, QPointF, QRectF, QRegularExpression, QTimer,
                            Signal)
from PySide6.QtGui import (QAction, QBrush, QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QRegularExpressionValidator)
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMenu, QPushButton, QScrollArea, QSizePolicy, QSlider, QStackedWidget, QVBoxLayout, QWidget,
)
from pynput import keyboard, mouse

if getattr(sys, "frozen", False):
    # собранный exe: логотип внутри, настройки сохраняем рядом с exe
    RES_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    DATA_DIR = Path(sys.executable).resolve().parent
else:
    RES_DIR = DATA_DIR = Path(__file__).resolve().parent
LOGO_PATH = RES_DIR / "logo.png"
SETTINGS_PATH = DATA_DIR / "settings.json"

MARGIN = 14
WIN_W = 640 + 2 * MARGIN
DEFAULT_H = 540
MIN_H = 430
MAX_H = 1100
KEY_HOLD = 0.03
HOTKEY = keyboard.Key.f6
BLUR = False           # системное размытие Windows (даёт прямоугольный квадрат), пока выключено

MOUSE_BUTTONS = [
    ("btn_left", mouse.Button.left),
    ("btn_right", mouse.Button.right),
    ("btn_middle", mouse.Button.middle),
]

# Физические скан-коды (набор 1, US). Не зависят от раскладки и Caps Lock.
LETTER_SCANS = {
    "a": 0x1E, "b": 0x30, "c": 0x2E, "d": 0x20, "e": 0x12, "f": 0x21, "g": 0x22,
    "h": 0x23, "i": 0x17, "j": 0x24, "k": 0x25, "l": 0x26, "m": 0x32, "n": 0x31,
    "o": 0x18, "p": 0x19, "q": 0x10, "r": 0x13, "s": 0x1F, "t": 0x14, "u": 0x16,
    "v": 0x2F, "w": 0x11, "x": 0x2D, "y": 0x15, "z": 0x2C,
}
DIGIT_SCANS = {"1": 0x02, "2": 0x03, "3": 0x04, "4": 0x05, "5": 0x06,
               "6": 0x07, "7": 0x08, "8": 0x09, "9": 0x0A, "0": 0x0B}
SCAN_NAMES = {scan: name for name, scan in {**LETTER_SCANS, **DIGIT_SCANS}.items()}

SPECIAL = {
    int(Qt.Key.Key_Space): ("space", 0x39, False),
    int(Qt.Key.Key_Return): ("enter", 0x1C, False),
    int(Qt.Key.Key_Enter): ("enter", 0x1C, False),
    int(Qt.Key.Key_Tab): ("tab", 0x0F, False),
    int(Qt.Key.Key_Escape): ("esc", 0x01, False),
    int(Qt.Key.Key_Backspace): ("backspace", 0x0E, False),
    int(Qt.Key.Key_Shift): ("shift", 0x2A, False),
    int(Qt.Key.Key_Control): ("ctrl", 0x1D, False),
    int(Qt.Key.Key_Alt): ("alt", 0x38, False),
    int(Qt.Key.Key_Up): ("up", 0x48, True),
    int(Qt.Key.Key_Down): ("down", 0x50, True),
    int(Qt.Key.Key_Left): ("left", 0x4B, True),
    int(Qt.Key.Key_Right): ("right", 0x4D, True),
    int(Qt.Key.Key_Insert): ("insert", 0x52, True),
    int(Qt.Key.Key_Delete): ("delete", 0x53, True),
    int(Qt.Key.Key_Home): ("home", 0x47, True),
    int(Qt.Key.Key_End): ("end", 0x4F, True),
    int(Qt.Key.Key_PageUp): ("pageup", 0x49, True),
    int(Qt.Key.Key_PageDown): ("pagedown", 0x51, True),
    int(Qt.Key.Key_F11): ("f11", 0x57, False),
    int(Qt.Key.Key_F12): ("f12", 0x58, False),
}
for _i in range(1, 11):
    SPECIAL[int(Qt.Key.Key_F1) + _i - 1] = (f"f{_i}", 0x3A + _i, False)

T = {
    "title": ("Argus", "Argus"),
    "nav_multi": ("Multi-Target", "Multi-Target"),
    "nav_single": ("Single Click", "Single Click"),
    "targets": ("ТОЧКИ И КЛАВИШИ", "TARGETS & KEYS"),
    "single_caption": ("ЗАКРЕПЛЁННЫЙ КЛИК", "PINNED CLICK"),
    "add_mouse": ("Точка мыши", "Mouse target"),
    "add_key": ("Клавиша", "Keyboard key"),
    "add_tip": ("Добавить", "Add"),
    "cap_target": ("ТОЧКА {n}", "TARGET {n}"),
    "cap_key": ("КЛАВИША {n}", "KEY {n}"),
    "cap_single": ("КЛИК", "CLICK"),
    "x_label": ("X", "X"),
    "y_label": ("Y", "Y"),
    "pick": ("⌖ Выбрать", "⌖ Pick"),
    "opacity_short": ("Прозрачность", "Opacity"),
    "pick_active": ("Кликните нужное место…", "Click the spot…"),
    "btn_left": ("Левая", "Left"),
    "btn_right": ("Правая", "Right"),
    "btn_middle": ("Средняя", "Middle"),
    "key_hint": ("нажмите клавишу", "press a key"),
    "mode_repeat": ("Повтор", "Repeat"),
    "mode_hold": ("Зажать", "Hold"),
    "every": ("каждые", "every"),
    "ms": ("мс", "ms"),
    "return_cursor": ("Вернуть курсор после клика", "Return cursor after click"),
    "ready": ("Готово", "Ready"),
    "running": ("Работает", "Running"),
    "held": ("Зажата", "Held"),
    "remove": ("Удалить", "Remove"),
    "hint_empty": ("Нажмите «+», чтобы добавить точку или клавишу",
                   "Press “+” to add a target or key"),
    "pill_ready": ("ГОТОВО", "READY"),
    "pill_running": ("РАБОТАЕТ", "RUNNING"),
    "idle_summary": ("Остановлено · F6 — старт/стоп", "Stopped · F6 — start/stop"),
    "running_summary": ("Работает: {n} · F6 — стоп", "Running: {n} · F6 — stop"),
    "err_pos": ("{name}: выберите точку (X и Y)", "{name}: pick a point (X and Y)"),
    "err_interval": ("{name}: интервал — целое число больше 0",
                     "{name}: interval must be a whole number above 0"),
    "err_key": ("{name}: нажмите клавишу в поле", "{name}: press a key in the field"),
    "err_none": ("Добавьте хотя бы одну точку или клавишу", "Add at least one target or key"),
    "start": ("СТАРТ (F6)", "START (F6)"),
    "stop": ("СТОП (F6)", "STOP (F6)"),
    "change_theme": ("Смена темы", "Change theme"),
    "pin": ("Поверх всех окон", "Always on top"),
    "opacity": ("Прозрачность окна", "Window opacity"),
    "minimize": ("Свернуть", "Minimize"),
    "close": ("Закрыть", "Close"),
}

THEMES = {
    "black": {
        "text": "#ffffff", "muted": "#c4c4cc", "idle": "rgba(255, 255, 255, 30)",
        "hover": "rgba(255, 255, 255, 70)", "border": "rgba(255, 255, 255, 50)",
        "side": "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(255,255,255,20), stop:1 rgba(255,255,255,6))",
        "card": "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(255,255,255,30), stop:1 rgba(255,255,255,9))",
        "input": "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(0,0,0,110), stop:1 rgba(0,0,0,70))",
        "accent": "#4c0519", "accent_hover": "#6b0a26", "accent_text": "#ffffff",
        "fg_accent": "#f43f5e",
    },
}

# ---------- посылка нажатий клавиатуры по скан-коду (Windows) ----------
if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    ULONG_PTR = ctypes.c_size_t
    INPUT_KEYBOARD = 1
    KEYEVENTF_EXTENDEDKEY = 0x0001
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_SCANCODE = 0x0008

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ULONG_PTR)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                    ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD),
                    ("wParamH", wintypes.WORD)]

    class _InputUnion(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _InputUnion)]


def send_scancode(scan: int, ext: bool, down: bool) -> None:
    flags = KEYEVENTF_SCANCODE
    if ext:
        flags |= KEYEVENTF_EXTENDEDKEY
    if not down:
        flags |= KEYEVENTF_KEYUP
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.u.ki = KEYBDINPUT(0, scan, flags, 0, 0)
    ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def key_from_event(ev):
    k = int(ev.key())
    if k in SPECIAL:
        return SPECIAL[k]
    scan = ev.nativeScanCode()
    if scan in SCAN_NAMES:
        return SCAN_NAMES[scan], scan, False
    return None


def enable_acrylic(hwnd: int, dark: bool) -> bool:
    """Включает системное размытие Windows (акрил) за окном. Только Windows."""
    if sys.platform != "win32" or not hwnd:
        return False
    import ctypes
    from ctypes import wintypes

    class ACCENT_POLICY(ctypes.Structure):
        _fields_ = [("AccentState", ctypes.c_int), ("AccentFlags", ctypes.c_int),
                    ("GradientColor", ctypes.c_uint), ("AnimationId", ctypes.c_int)]

    class WINCOMPATTRDATA(ctypes.Structure):
        _fields_ = [("Attribute", ctypes.c_int), ("Data", ctypes.c_void_p),
                    ("SizeOfData", ctypes.c_size_t)]

    accent = ACCENT_POLICY()
    accent.AccentState = 4              # ACRYLIC_BLURBEHIND: размытие фона
    accent.AccentFlags = 2              # использовать цвет как оттенок
    accent.GradientColor = 0x55161212 if dark else 0x66FFFFFF   # AABBGGRR
    data = WINCOMPATTRDATA(19, ctypes.cast(ctypes.pointer(accent), ctypes.c_void_p),
                           ctypes.sizeof(accent))
    try:
        return bool(ctypes.windll.user32.SetWindowCompositionAttribute(
            wintypes.HWND(hwnd), ctypes.byref(data)))
    except (AttributeError, OSError):
        return False


def apply_round_region(win) -> None:
    """Обрезает окно по скруглённой панели: за углами не остаётся прямоугольника."""
    if sys.platform != "win32" or not BLUR:
        return
    import ctypes
    k = win.devicePixelRatioF()
    w, h = int(win.width() * k), int(win.height() * k)
    m = int(MARGIN * k)
    rgn = ctypes.windll.gdi32.CreateRoundRectRgn(m, m, w - m + 1, h - m + 1, int(36 * k), int(36 * k))
    ctypes.windll.user32.SetWindowRgn(int(win.winId()), rgn, True)


def load_settings() -> dict:
    try:
        return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_settings(cfg: dict) -> None:
    try:
        SETTINGS_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def load_logo(size: int) -> QPixmap:
    pix = QPixmap(str(LOGO_PATH))
    if pix.isNull():
        fallback = QPixmap(size, size)
        fallback.fill(Qt.transparent)
        p = QPainter(fallback)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor("#ff2d55")))
        p.drawEllipse(QPointF(size / 2, size / 2), size * 0.35, size * 0.35)
        p.end()
        return fallback
    return pix.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def qss(t: dict) -> str:
    return f"""
    QWidget {{ color: {t['text']}; font-family: 'Segoe UI'; font-size: 13px; }}
    QLabel {{ background: transparent; }}
    QScrollArea {{ background: transparent; border: none; }}
    QWidget#list {{ background: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: 6px; margin: 0; }}
    QScrollBar::handle:vertical {{ background: {t['border']}; border-radius: 3px; min-height: 24px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QFrame#side {{ background: {t['side']}; border: 1px solid {t['border']}; border-radius: 14px; }}
    QPushButton#nav {{
        background: transparent; border: none; color: {t['muted']};
        text-align: left; padding: 10px 12px; border-radius: 10px; font-weight: 600;
    }}
    QPushButton#nav:hover {{ color: {t['text']}; }}
    QPushButton#nav:checked {{ background: {t['idle']}; color: {t['text']}; }}
    QLabel#brand {{ color: {t['muted']}; font-size: 13px; font-weight: 600; letter-spacing: 1px; }}
    QLabel#cap {{ color: {t['muted']}; font-size: 11px; font-weight: 600; letter-spacing: 1px; }}
    QLabel#sub {{ color: {t['muted']}; font-size: 12px; }}
    QLabel#by {{ color: {t['muted']}; font-size: 10px; }}
    QLabel#status {{ color: {t['muted']}; font-size: 12px; font-weight: 600; }}
    QLabel#status[on="true"] {{ color: {t['fg_accent']}; }}
    QLabel#pill {{
        color: {t['muted']}; border: 1px solid {t['border']}; border-radius: 9px;
        padding: 2px 10px; font-size: 11px; font-weight: 700; letter-spacing: 1px;
    }}
    QLabel#pill[on="true"] {{ color: {t['fg_accent']}; border-color: {t['accent']}; }}
    QFrame#card {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 14px; }}
    QComboBox, QLineEdit {{
        background: {t['input']}; border: 1px solid {t['hover']}; border-radius: 8px;
        padding: 6px 8px; min-height: 18px;
    }}
    QComboBox:hover, QLineEdit:focus {{ border-color: {t['accent']}; }}
    QComboBox:disabled, QLineEdit:disabled {{ color: {t['muted']}; }}
    QComboBox::drop-down {{ border: none; width: 22px; }}
    QComboBox QAbstractItemView {{
        background: {t['card']}; border: 1px solid {t['border']};
        selection-background-color: {t['idle']}; selection-color: {t['text']}; outline: 0;
    }}
    QCheckBox {{ color: {t['muted']}; spacing: 8px; }}
    QCheckBox::indicator {{
        width: 14px; height: 14px; border: 1px solid {t['hover']};
        border-radius: 4px; background: {t['input']};
    }}
    QCheckBox::indicator:checked {{ background: {t['accent']}; border-color: {t['accent']}; }}
    QMenu {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 10px; padding: 6px; }}
    QMenu::item {{ padding: 8px 18px; border-radius: 6px; color: {t['text']}; }}
    QMenu::item:selected {{ background: {t['idle']}; }}
    QSlider::groove:horizontal {{ background: {t['border']}; height: 4px; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {t['fg_accent']}; height: 4px; border-radius: 2px; }}
    QSlider::handle:horizontal {{ background: {t['fg_accent']}; width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; }}
    QPushButton#plus {{
        background: {t['accent']}; color: {t['accent_text']}; border: none; border-radius: 8px;
        font-size: 18px; font-weight: 600; min-width: 26px; max-width: 26px;
        min-height: 26px; max-height: 26px; padding: 0;
    }}
    QPushButton#plus:hover {{ background: {t['accent_hover']}; }}
    QPushButton#primary {{
        background: {t['accent']}; color: {t['accent_text']}; border: none;
        border-radius: 10px; padding: 12px; font-weight: 700; letter-spacing: 1px;
    }}
    QPushButton#primary:hover {{ background: {t['accent_hover']}; }}
    QPushButton#icon {{ background: transparent; border: none; color: {t['muted']}; font-size: 16px; padding: 2px 8px; }}
    QPushButton#icon:hover {{ color: {t['text']}; }}
    QPushButton#pin {{ background: transparent; border: none; color: {t['muted']}; font-size: 13px; padding: 2px 6px; }}
    QPushButton#pin:hover {{ color: {t['text']}; }}
    QPushButton#pin[on="true"] {{ color: {t['accent']}; }}
    QPushButton#ghost {{
        background: transparent; border: 1px solid {t['border']}; border-radius: 8px;
        color: {t['muted']}; padding: 5px 12px; font-size: 12px;
    }}
    QPushButton#ghost:hover {{ color: {t['text']}; border-color: {t['hover']}; }}
    QPushButton#remove {{ background: transparent; border: none; color: {t['muted']}; font-size: 15px; padding: 0 4px; }}
    QPushButton#remove:hover {{ color: {t['accent']}; }}
    """


class Bridge(QObject):
    """Сигналы из фоновых потоков (F6 и выбор точки) в главный поток окна."""
    hotkey = Signal()
    picked = Signal(object)     # (строка, x, y)


class Panel(QFrame):
    """Стеклянная панель: тонкая подложка, световой блик сверху, светлый край."""

    LOOK = {
        True: {"base": (12, 12, 16, 95), "top": (255, 255, 255, 26), "bottom": (255, 255, 255, 4),
               "edge_top": (255, 255, 255, 120), "edge_bottom": (255, 255, 255, 25)},
        False: {"base": (255, 255, 255, 120), "top": (255, 255, 255, 210), "bottom": (255, 255, 255, 120),
                "edge_top": (255, 255, 255, 255), "edge_bottom": (15, 23, 42, 45)},
    }

    def __init__(self):
        super().__init__()
        self.look = self.LOOK[True]

    def set_mode(self, dark: bool):
        self.look = self.LOOK[dark]
        self.update()

    def paintEvent(self, event):
        c = self.look
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75)
        path = QPainterPath()
        path.addRoundedRect(rect, 18, 18)
        p.fillPath(path, QBrush(QColor(*c["base"])))
        fill = QLinearGradient(0, 0, 0, self.height())
        fill.setColorAt(0, QColor(*c["top"]))
        fill.setColorAt(1, QColor(*c["bottom"]))
        p.fillPath(path, QBrush(fill))
        edge = QLinearGradient(0, 0, 0, self.height())
        edge.setColorAt(0, QColor(*c["edge_top"]))
        edge.setColorAt(1, QColor(*c["edge_bottom"]))
        p.setPen(QPen(QBrush(edge), 1.5))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.end()


class ResizeGrip(QWidget):
    """Полоска внизу: тянуть только вверх/вниз, ширина фиксирована."""

    def __init__(self, win: "Window"):
        super().__init__()
        self.win = win
        self.setFixedHeight(12)
        self.setCursor(Qt.SizeVerCursor)
        self._start_y = None
        self._start_h = 0

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.win.theme()["muted"]))
        p.drawRoundedRect(QRectF(self.width() / 2 - 22, 4, 44, 4), 2, 2)
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._start_y = event.globalPosition().y()
            self._start_h = self.win.height()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._start_y is not None:
            dy = event.globalPosition().y() - self._start_y
            self.win.set_height(int(self._start_h + dy))
            event.accept()

    def mouseReleaseEvent(self, event):
        if self._start_y is not None:
            self._start_y = None
            self.win.save_height()
            event.accept()


class NoWheelCombo(QComboBox):
    """Колёсико над списком не меняет значение, а прокручивает страницу."""

    def wheelEvent(self, event):
        event.ignore()


class KeyCapture(QLineEdit):
    """Поле записи клавиши: печатать текст нельзя, записывается физическая клавиша."""

    def __init__(self):
        super().__init__()
        self.captured = None
        self.setReadOnly(True)
        self.setContextMenuPolicy(Qt.NoContextMenu)

    def keyPressEvent(self, event):
        res = key_from_event(event)
        if res is not None:
            self.captured = res
            name = res[0]
            self.setText(name.upper() if len(name) == 1 else name)
        event.accept()


def set_prop(widget, name: str, value: str):
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def icon_button(handler) -> QPushButton:
    b = QPushButton()
    b.setObjectName("icon")
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(handler)
    return b


def int_validator() -> QRegularExpressionValidator:
    return QRegularExpressionValidator(QRegularExpression(r"^\d{0,5}$"))


class PosField(QWidget):
    """X, Y и кнопка «Выбрать» (кликнуть нужное место на экране)."""

    def __init__(self, row: "ActionRow"):
        super().__init__()
        self.row = row
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.x_lbl = QLabel()
        self.x_edit = QLineEdit()
        self.x_edit.setFixedWidth(70)
        self.x_edit.setValidator(int_validator())
        self.y_lbl = QLabel()
        self.y_edit = QLineEdit()
        self.y_edit.setFixedWidth(70)
        self.y_edit.setValidator(int_validator())
        self.pick_btn = QPushButton()
        self.pick_btn.setObjectName("ghost")
        self.pick_btn.setCursor(Qt.PointingHandCursor)
        self.pick_btn.clicked.connect(lambda: self.row.win.start_pick(self.row))
        lay.addWidget(self.x_lbl)
        lay.addWidget(self.x_edit)
        lay.addWidget(self.y_lbl)
        lay.addWidget(self.y_edit)
        lay.addWidget(self.pick_btn)
        lay.addStretch(1)

    def retranslate(self):
        self.x_lbl.setText(self.row.win.tr("x_label"))
        self.y_lbl.setText(self.row.win.tr("y_label"))
        self.pick_btn.setText(self.row.win.tr("pick"))

    def get(self):
        """'free' - обе поля пусты (клик там, где курсор), (x, y) - точка, None - неполные данные."""
        xt, yt = self.x_edit.text().strip(), self.y_edit.text().strip()
        if not xt and not yt:
            return "free"
        if xt and yt:
            return int(xt), int(yt)
        return None

    def set(self, x: int, y: int):
        self.x_edit.setText(str(x))
        self.y_edit.setText(str(y))


class ActionRow(QFrame):
    """Одна строка: точка мыши или клавиша, режим и интервал."""

    def __init__(self, kind: str, win: "Window", removable: bool, on_remove=None):
        super().__init__()
        self.kind = kind                       # "mouse" или "key"
        self.win = win
        self.on_remove = on_remove
        self.number = 1
        self.status_key = "ready"
        self.setObjectName("card")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(8)

        head = QHBoxLayout()
        self.cap = QLabel()
        self.cap.setObjectName("cap")
        self.status = QLabel()
        self.status.setObjectName("status")
        self.status.setProperty("on", "false")
        head.addWidget(self.cap)
        head.addStretch(1)
        head.addWidget(self.status)
        if removable:
            self.remove_btn = QPushButton("×")
            self.remove_btn.setObjectName("remove")
            self.remove_btn.setCursor(Qt.PointingHandCursor)
            self.remove_btn.clicked.connect(lambda: self.on_remove(self))
            head.addSpacing(6)
            head.addWidget(self.remove_btn)
        else:
            self.remove_btn = None
        lay.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(8)
        self.mode = NoWheelCombo()
        if kind == "mouse":
            self.pos = PosField(self)
            self.button = NoWheelCombo()
            body.addWidget(self.pos, 1)
            body.addWidget(self.button)
            self.key = None
        else:
            self.pos = None
            self.button = None
            self.key = KeyCapture()
            body.addWidget(self.key, 1)
        body.addWidget(self.mode)
        self.mode.currentIndexChanged.connect(self.refresh_enabled)
        lay.addLayout(body)

        # Интервал: для мыши всегда, для клавиши только в режиме «Повтор»
        self.interval_box = QWidget()
        ib = QHBoxLayout(self.interval_box)
        ib.setContentsMargins(0, 0, 0, 0)
        ib.setSpacing(8)
        self.every = QLabel()
        self.interval = QLineEdit("1000")
        self.interval.setFixedWidth(90)
        self.interval.setValidator(int_validator())
        self.ms = QLabel()
        ib.addWidget(self.every)
        ib.addWidget(self.interval)
        ib.addWidget(self.ms)
        ib.addStretch(1)
        lay.addWidget(self.interval_box)

        self.retranslate()
        self.refresh_enabled()

    def retranslate(self):
        t = self.win.tr
        if self.kind == "mouse":
            self.cap.setText(t("cap_single") if self.on_remove is None
                             else t("cap_target", n=self.number))
            self.pos.retranslate()
            combo_items = [(self.button, [t(k) for k, _ in MOUSE_BUTTONS]),
                           (self.mode, [t("mode_repeat"), t("mode_hold")])]
        else:
            self.cap.setText(t("cap_key", n=self.number))
            self.key.setPlaceholderText(t("key_hint"))
            combo_items = [(self.mode, [t("mode_repeat"), t("mode_hold")])]
        for combo, items in combo_items:
            idx = max(combo.currentIndex(), 0)
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(items)
            combo.setCurrentIndex(idx)
            combo.blockSignals(False)
        self.every.setText(t("every"))
        self.ms.setText(t("ms"))
        if self.remove_btn is not None:
            self.remove_btn.setToolTip(t("remove"))
        self.render_status()

    def set_number(self, n: int):
        self.number = n
        self.retranslate()

    def render_status(self):
        text = self.win.tr(self.status_key)
        on = self.status_key in ("running", "held")
        if self.status.text() != text:
            self.status.setText(text)
        flag = "true" if on else "false"
        if self.status.property("on") != flag:
            set_prop(self.status, "on", flag)

    def set_status(self, key: str):
        self.status_key = key
        self.render_status()

    def is_repeat(self) -> bool:
        return self.mode.currentIndex() == 0

    def refresh_enabled(self):
        self.interval_box.setVisible(self.is_repeat())
        self.apply_busy(self.win.running)

    def apply_busy(self, busy: bool):
        if self.pos is not None:
            self.pos.setEnabled(not busy)
            self.button.setEnabled(not busy)
        else:
            self.key.setEnabled(not busy)
        self.mode.setEnabled(not busy)
        self.interval.setEnabled(not busy)
        if self.remove_btn is not None:
            self.remove_btn.setEnabled(not busy)

    def config(self):
        """Возвращает (код ошибки, задание для потока)."""
        name = self.win.tr("cap_single") if self.kind == "mouse" and self.remove_btn is None \
            else self.win.tr("cap_target", n=self.number) if self.kind == "mouse" \
            else self.win.tr("cap_key", n=self.number)
        if self.kind == "mouse":
            xy = self.pos.get()
            if xy is None:
                return "err_pos", name
            if xy == "free":
                job = {"kind": "mouse", "x": None, "y": None,
                       "button": MOUSE_BUTTONS[self.button.currentIndex()][1]}
            else:
                job = {"kind": "mouse", "x": xy[0], "y": xy[1],
                       "button": MOUSE_BUTTONS[self.button.currentIndex()][1]}
        else:
            if self.key.captured is None:
                return "err_key", name
            kname, scan, ext = self.key.captured
            job = {"kind": "key", "scan": scan, "ext": ext, "hold": not self.is_repeat()}
        job["hold"] = not self.is_repeat()
        if self.is_repeat():
            text = self.interval.text()
            if not text.isdigit() or int(text) < 1:
                return "err_interval", name
            job["interval"] = int(text) / 1000
        return None, job


class TargetPage(QWidget):
    """Страница: multi = список точек и клавиш, иначе один закреплённый клик."""

    def __init__(self, win: "Window", multi: bool):
        super().__init__()
        self.win = win
        self.multi = multi
        self.rows = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        head = QHBoxLayout()
        self.caption = QLabel()
        self.caption.setObjectName("cap")
        head.addWidget(self.caption)
        head.addStretch(1)
        self.return_chk = QCheckBox()
        head.addWidget(self.return_chk)
        head.addSpacing(10)
        if multi:
            self.add_btn = QPushButton("+")
            self.add_btn.setObjectName("plus")
            self.add_btn.setCursor(Qt.PointingHandCursor)
            self.add_btn.clicked.connect(self.show_add_menu)
            self.add_menu = QMenu(self)
            self.act_mouse = QAction(self.add_menu)
            self.act_key = QAction(self.add_menu)
            self.act_mouse.triggered.connect(lambda: self.add_row("mouse"))
            self.act_key.triggered.connect(lambda: self.add_row("key"))
            self.add_menu.addAction(self.act_mouse)
            self.add_menu.addAction(self.act_key)
            head.addWidget(self.add_btn)
        lay.addLayout(head)

        self.list_widget = QWidget()
        self.list_widget.setObjectName("list")
        self.list_lay = QVBoxLayout(self.list_widget)
        self.list_lay.setContentsMargins(0, 0, 6, 0)
        self.list_lay.setSpacing(10)
        self.hint = QLabel()
        self.hint.setObjectName("sub")
        self.hint.setAlignment(Qt.AlignCenter)
        self.list_lay.addWidget(self.hint)
        self.list_lay.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(self.list_widget)
        lay.addWidget(scroll, 1)

        if not multi:
            # одна закреплённая точка, без удаления и без выбора типа
            self.single_row = ActionRow("mouse", win, removable=False)
            self.rows.append(self.single_row)
            self.list_lay.insertWidget(0, self.single_row)
            self.hint.setVisible(False)
        self.retranslate()

    def retranslate(self):
        t = self.win.tr
        self.caption.setText(t("targets") if self.multi else t("single_caption"))
        self.return_chk.setText(t("return_cursor"))
        self.hint.setText(t("hint_empty"))
        if self.multi:
            self.add_btn.setToolTip(t("add_tip"))
            self.act_mouse.setText(t("add_mouse"))
            self.act_key.setText(t("add_key"))
        for i, row in enumerate(self.rows, 1):
            row.set_number(i)
        self.hint.setVisible(self.multi and not self.rows)

    def show_add_menu(self):
        if self.win.running:
            return
        self.add_menu.popup(self.add_btn.mapToGlobal(QPoint(0, self.add_btn.height())))

    def add_row(self, kind: str):
        if self.win.running:
            return
        row = ActionRow(kind, self.win, removable=True, on_remove=self.remove_row)
        self.rows.append(row)
        self.list_lay.insertWidget(self.list_lay.count() - 1, row)
        for i, r in enumerate(self.rows, 1):
            r.set_number(i)
        self.hint.setVisible(False)
        self.win.render_nav()

    def remove_row(self, row: ActionRow):
        if self.win.running:
            return
        self.rows.remove(row)
        self.list_lay.removeWidget(row)
        row.deleteLater()
        for i, r in enumerate(self.rows, 1):
            r.set_number(i)
        self.hint.setVisible(not self.rows)
        self.win.render_nav()


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.cfg = load_settings()
        self.lang = self.cfg.get("lang", "en")
        if self.lang not in ("ru", "en"):
            self.lang = "en"
        self.theme_name = "black"
        self.pinned = bool(self.cfg.get("on_top", False))

        self.mouse_ctl = mouse.Controller()
        self.cursor_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.running = False
        self.active_page = None
        self.held = []                 # зажатые клавиши (отпустим при стопе)
        self.picking = False
        self._drag = None
        self._summary = ("idle_summary", {})
        self._run_start = None
        self._elapsed = 0.0

        self.setWindowFlags(Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(WIN_W)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
        self.panel = Panel()
        outer.addWidget(self.panel)
        root = QVBoxLayout(self.panel)
        root.setContentsMargins(16, 12, 16, 0)
        root.setSpacing(10)

        # ---- верхняя строка: логотип, название, статус, прозрачность, закрепление, окно
        top = QHBoxLayout()
        self.logo = QLabel()
        self.logo.setPixmap(load_logo(28))
        self.brand = QLabel()
        self.brand.setObjectName("brand")
        self.pill = QLabel()
        self.pill.setObjectName("pill")
        top.addWidget(self.logo)
        top.addSpacing(8)
        top.addWidget(self.brand)
        top.addSpacing(12)
        top.addWidget(self.pill)
        top.addStretch(1)

        self.lang_btn = QPushButton()
        self.lang_btn.setObjectName("ghost")
        self.lang_btn.setCursor(Qt.PointingHandCursor)
        self.lang_btn.setFixedWidth(44)
        self.lang_btn.clicked.connect(self.toggle_lang)
        top.addWidget(self.lang_btn)
        self.pin_btn = QPushButton("📌")
        self.pin_btn.setObjectName("pin")
        self.pin_btn.setCursor(Qt.PointingHandCursor)
        self.pin_btn.clicked.connect(self.toggle_pin)
        self.min_btn = icon_button(self.showMinimized)
        self.min_btn.setText("–")
        self.close_btn = icon_button(self.quit_app)
        self.close_btn.setText("×")
        top.addWidget(self.pin_btn)
        top.addWidget(self.min_btn)
        top.addWidget(self.close_btn)
        root.addLayout(top)

        # ---- тело: левое меню и страницы
        body = QHBoxLayout()
        body.setSpacing(12)
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(150)
        side_lay = QVBoxLayout(side)
        side_lay.setContentsMargins(8, 10, 8, 10)
        side_lay.setSpacing(4)
        self.nav_multi = QPushButton()
        self.nav_single = QPushButton()
        for i, btn in enumerate((self.nav_multi, self.nav_single)):
            btn.setObjectName("nav")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, idx=i: self.show_page(idx))
            side_lay.addWidget(btn)
        side_lay.addStretch(1)
        self.by_label = QLabel("by aporiaxk")
        self.by_label.setObjectName("by")
        self.by_label.setAlignment(Qt.AlignCenter)
        side_lay.addWidget(self.by_label)
        side.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Maximum)
        body.addWidget(side, 0, Qt.AlignTop)

        self.stack = QStackedWidget()
        self.page_multi = TargetPage(self, multi=True)
        self.page_single = TargetPage(self, multi=False)
        self.stack.addWidget(self.page_multi)
        self.stack.addWidget(self.page_single)
        body.addWidget(self.stack, 1)

        # ---- итог, таймер и кнопка запуска
        status_row = QGridLayout()
        status_row.setColumnStretch(0, 1)
        status_row.setColumnStretch(1, 0)
        status_row.setColumnStretch(2, 1)
        self.summary = QLabel()
        self.summary.setObjectName("sub")
        self.summary.setAlignment(Qt.AlignCenter)
        status_row.addWidget(self.summary, 0, 1, Qt.AlignCenter)
        self.timer_label = QLabel("00:00:00")
        self.timer_label.setObjectName("sub")
        status_row.addWidget(self.timer_label, 0, 2, Qt.AlignRight)
        root.addLayout(status_row)

        self.tick = QTimer(self)
        self.tick.setInterval(1000)
        self.tick.timeout.connect(self._update_timer)

        self.start_btn = QPushButton()
        self.start_btn.setObjectName("primary")
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.clicked.connect(self.toggle)
        root.addWidget(self.start_btn)


        root.addLayout(body, 1)

        self.grip = ResizeGrip(self)
        root.addSpacing(4)
        root.addWidget(self.grip)

        # ---- сигналы и горячая клавиша F6
        self.bridge = Bridge()
        self.bridge.hotkey.connect(self.toggle)
        self.bridge.picked.connect(self._on_picked)
        self.listener = keyboard.Listener(on_press=self._on_key_press)
        self.listener.daemon = True
        self.listener.start()

        self.apply_theme()
        self.show_page(0)
        self.retranslate()
        self.set_height(int(self.cfg.get("height", DEFAULT_H)))
        self.apply_pin()

    # ---------- язык и тексты ----------

    def tr(self, key: str, **kw) -> str:
        ru, en = T[key]
        text = ru if self.lang == "ru" else en
        return text.format(**kw) if kw else text

    def toggle_lang(self):
        self.lang = "en" if self.lang == "ru" else "ru"
        self.cfg["lang"] = self.lang
        save_settings(self.cfg)
        self.retranslate()

    def retranslate(self):
        self.setWindowTitle(self.tr("title"))
        self.brand.setText(self.tr("title"))
        self.render_nav()
        self.pin_btn.setToolTip(self.tr("pin"))
        self.min_btn.setToolTip(self.tr("minimize"))
        self.close_btn.setToolTip(self.tr("close"))
        self.lang_btn.setText("RU" if self.lang == "ru" else "EN")
        self.lang_btn.setToolTip("Язык интерфейса" if self.lang == "ru" else "Interface language")
        self.page_multi.retranslate()
        self.page_single.retranslate()
        self.render_pill()
        self.render_summary()
        self.render_start()

    def render_nav(self):
        n = len(self.page_multi.rows)
        self.nav_multi.setText(f"{self.tr('nav_multi')}  ({n})")
        self.nav_single.setText(self.tr("nav_single"))

    def render_summary(self):
        key, kw = self._summary
        self.summary.setText(self.tr(key, **kw))

    def render_start(self):
        self.start_btn.setText(self.tr("stop") if self.running else self.tr("start"))

    def render_pill(self):
        self.pill.setText(self.tr("pill_running") if self.running else self.tr("pill_ready"))
        set_prop(self.pill, "on", "true" if self.running else "false")

    def flash(self, key: str, **kw):
        self._summary = (key, kw)
        self.render_summary()

    # ---------- оформление ----------

    def apply_glass(self):
        if self.isVisible() and BLUR:
            enable_acrylic(int(self.winId()), dark=True)
            apply_round_region(self)

    def showEvent(self, event):
        super().showEvent(event)
        self.apply_glass()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        apply_round_region(self)

    def theme(self) -> dict:
        return THEMES[self.theme_name]

    def apply_theme(self):
        t = self.theme()
        self.panel.set_mode(self.theme_name == "black")
        self.setStyleSheet(qss(t))
        self.grip.update()

    def show_page(self, idx: int):
        self.stack.setCurrentIndex(idx)
        self.nav_multi.setChecked(idx == 0)
        self.nav_single.setChecked(idx == 1)

    # ---------- прозрачность и закрепление ----------

    def toggle_pin(self):
        self.pinned = not self.pinned
        self.cfg["on_top"] = self.pinned
        save_settings(self.cfg)
        self.apply_pin()

    def apply_pin(self):
        flags = Qt.FramelessWindowHint
        if self.pinned:
            flags |= Qt.WindowStaysOnTopHint
        was_visible = self.isVisible()
        self.setWindowFlags(flags)
        if was_visible:
            self.show()     # смена флагов окна прячет его, показываем снова
        set_prop(self.pin_btn, "on", "true" if self.pinned else "false")

    # ---------- высота окна ----------

    def set_height(self, h: int):
        h = max(MIN_H, min(MAX_H, h))
        self.setMinimumHeight(MIN_H)
        self.setMaximumHeight(MAX_H)
        self.resize(WIN_W, h)

    def save_height(self):
        self.cfg["height"] = self.height()
        save_settings(self.cfg)

    # ---------- выбор точки кликом ----------

    def start_pick(self, row: ActionRow):
        if self.picking or self.running:
            return
        self.picking = True
        row.pos.pick_btn.setText(self.tr("pick_active"))

        def on_click(x, y, button, pressed):
            if pressed:
                self.bridge.picked.emit((row, int(x), int(y)))
                return False        # останавливаем слушатель после первого клика
            return True

        self.pick_listener = mouse.Listener(on_click=on_click)
        self.pick_listener.daemon = True
        self.pick_listener.start()

    def _on_picked(self, payload):
        row, x, y = payload
        row.pos.set(x, y)
        row.pos.pick_btn.setText(self.tr("pick"))
        self.picking = False

    # ---------- запуск и остановка ----------

    def _on_key_press(self, key):
        if key == HOTKEY:
            self.bridge.hotkey.emit()

    def toggle(self):
        if self.running:
            self.stop()
        else:
            self.start()

    def current_page(self) -> TargetPage:
        return self.page_multi if self.stack.currentIndex() == 0 else self.page_single

    def start(self):
        page = self.current_page()
        if not page.rows:
            self.flash("err_none")
            return
        jobs = []
        for i, row in enumerate(page.rows, 1):
            err, job = row.config()
            if err:
                self.flash(err, name=job)
                return
            jobs.append((row, job))

        self.active_page = page
        self.running = True
        self.stop_event.clear()
        return_cursor = page.return_chk.isChecked()
        for row in page.rows:
            row.apply_busy(True)
        for row, job in jobs:
            if job["hold"]:
                self._press(job)
                self.held.append(job)
                row.set_status("held")
            elif job["kind"] == "mouse":
                row.set_status("running")
                threading.Thread(target=self._mouse_worker, args=(job, return_cursor),
                                 daemon=True).start()
            else:
                row.set_status("running")
                threading.Thread(target=self._key_worker, args=(job,), daemon=True).start()

        self._elapsed = 0.0
        self._run_start = time.monotonic()
        self.tick.start()
        self._update_timer()
        self.render_pill()
        self.render_start()
        self.flash("running_summary", n=len(jobs))

    def stop(self):
        self.running = False
        self.stop_event.set()
        for job in self.held:
            self._release(job)
        self.held.clear()
        if self._run_start is not None:
            self._elapsed += time.monotonic() - self._run_start
            self._run_start = None
        self.tick.stop()
        self._update_timer()
        for page in (self.page_multi, self.page_single):
            for row in page.rows:
                row.set_status("ready")
                row.apply_busy(False)
        self.render_pill()
        self.render_start()
        self.flash("idle_summary")

    def _press(self, job: dict):
        """Зажать: мышь ставится в точку (если задана) и держится; курсор при этом остаётся там."""
        if job["kind"] == "mouse":
            with self.cursor_lock:
                if job["x"] is not None:
                    self.mouse_ctl.position = (job["x"], job["y"])
                self.mouse_ctl.press(job["button"])
        else:
            send_scancode(job["scan"], job["ext"], True)

    def _release(self, job: dict):
        if job["kind"] == "mouse":
            self.mouse_ctl.release(job["button"])
        else:
            send_scancode(job["scan"], job["ext"], False)

    def _mouse_worker(self, job: dict, return_cursor: bool):
        """Клик в закреплённой точке. Курсор один, поэтому клики по точкам идут по очереди."""
        while not self.stop_event.is_set():
            with self.cursor_lock:
                if self.stop_event.is_set():
                    break
                if job["x"] is None:
                    # свободный клик: там, где сейчас курсор
                    self.mouse_ctl.click(job["button"])
                else:
                    original = self.mouse_ctl.position if return_cursor else None
                    self.mouse_ctl.position = (job["x"], job["y"])
                    self.mouse_ctl.click(job["button"])
                    if original is not None:
                        self.mouse_ctl.position = original
            self.stop_event.wait(job["interval"])

    def _key_worker(self, job: dict):
        while not self.stop_event.is_set():
            send_scancode(job["scan"], job["ext"], True)
            time.sleep(KEY_HOLD)
            send_scancode(job["scan"], job["ext"], False)
            self.stop_event.wait(job["interval"])

    def _update_timer(self):
        total = self._elapsed
        if self._run_start is not None:
            total += time.monotonic() - self._run_start
        secs = int(total)
        h, rem = divmod(secs, 3600)
        m, sec = divmod(rem, 60)
        self.timer_label.setText(f"{h:02d}:{m:02d}:{sec:02d}")

    # ---------- окно ----------

    def closeEvent(self, event):
        self.quit_app()
        event.accept()

    def quit_app(self):
        self.stop()
        self.listener.stop()
        QApplication.quit()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag = None


def main():
    if sys.platform == "win32":
        # Отдельный идентификатор: панель задач показывает наш логотип, а не значок Python
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("aporiaxk.argusclicker")
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(QIcon(load_logo(256)))
    win = Window()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
