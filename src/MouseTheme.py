"""Look and feel of the desktop app (colours, fonts, buttons). Appearance only: nothing in
here changes what the program does."""
from PySide6.QtGui import QColor, QFont, QPalette

BG = "#0b0b14"
CARD = "#13131f"
CARD_HI = "#1a1a2a"
BORDER = "#26263a"
TEXT = "#f4f4fa"
MUTED = "#9a9ab2"
VIOLET = "#8b5cf6"
CYAN = "#22d3ee"

STYLESHEET = f"""
* {{ font-family: "Segoe UI Variable", "Segoe UI", "Inter", sans-serif; font-size: 10pt; }}
QWidget {{ background-color: {BG}; color: {TEXT}; }}
QDialog {{ background-color: {BG}; }}
QLabel {{ background: transparent; }}

QLabel#title {{ font-size: 17pt; font-weight: 700; letter-spacing: -0.5px; }}
QLabel#subtitle {{ color: {MUTED}; font-size: 9pt; }}

QLabel#chip {{
    background-color: {CARD_HI}; border: 1px solid {BORDER}; border-radius: 14px;
    padding: 6px 16px; color: {CYAN}; font-weight: 600;
}}

QLabel#video {{
    background-color: #07070d; border: 1px solid {BORDER}; border-radius: 18px;
    color: {MUTED}; padding: 6px;
}}

QLabel#status {{
    background-color: {CARD}; border: 1px solid {BORDER}; border-radius: 14px;
    padding: 12px 16px; color: {TEXT};
}}

QLabel#caption {{ color: {MUTED}; font-size: 9pt; }}
QLabel#value {{ color: {TEXT}; font-weight: 700; min-width: 20px; }}

QPushButton {{
    background-color: {CARD_HI}; border: 1px solid {BORDER}; border-radius: 12px;
    padding: 10px 20px; font-weight: 600; color: {TEXT};
}}
QPushButton:hover {{ background-color: #23233a; border-color: #3a3a58; }}
QPushButton:pressed {{ background-color: #1a1a2c; }}
QPushButton:focus {{ border-color: {VIOLET}; }}
QPushButton:disabled {{ color: #5a5a72; }}
QPushButton#primary {{
    border: none; color: #0a0a12;
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #a78bfa, stop:1 {CYAN});
}}
QPushButton#primary:hover {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #b9a3fc, stop:1 #5be0f2);
}}
QPushButton#primary:pressed {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #8f72e8, stop:1 #1bb6d0);
}}

QSlider::groove:horizontal {{ height: 6px; border-radius: 3px; background: {BORDER}; }}
QSlider::sub-page:horizontal {{
    border-radius: 3px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {VIOLET}, stop:1 {CYAN});
}}
QSlider::handle:horizontal {{
    width: 18px; height: 18px; margin: -7px 0; border-radius: 9px;
    background: #ffffff; border: 3px solid {VIOLET};
}}
QSlider::handle:horizontal:hover {{ border-color: {CYAN}; }}

QLineEdit, QComboBox {{
    background-color: {CARD}; border: 1px solid {BORDER}; border-radius: 10px;
    padding: 8px 12px; selection-background-color: {VIOLET};
}}
QLineEdit:focus, QComboBox:focus {{ border-color: {VIOLET}; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox QAbstractItemView {{
    background-color: {CARD}; border: 1px solid {BORDER}; border-radius: 8px;
    selection-background-color: {VIOLET}; outline: none; padding: 4px;
}}

QCheckBox {{ spacing: 10px; padding: 4px 0; }}
QCheckBox::indicator {{
    width: 18px; height: 18px; border-radius: 6px; border: 1px solid #3a3a58; background: {CARD};
}}
QCheckBox::indicator:hover {{ border-color: {VIOLET}; }}
QCheckBox::indicator:checked {{
    border: none;
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {VIOLET}, stop:1 {CYAN});
}}

QMenu {{
    background-color: {CARD}; border: 1px solid {BORDER}; border-radius: 12px; padding: 6px;
}}
QMenu::item {{ padding: 8px 22px; border-radius: 8px; }}
QMenu::item:selected {{ background-color: #2a2a44; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 6px 10px; }}

QToolTip {{
    background-color: {CARD_HI}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px 10px;
}}
QMessageBox {{ background-color: {BG}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: #33334c; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
"""


def apply_theme(app):
    """Dark, modern look for the whole app."""
    app.setStyle("Fusion")                    # a clean base that the stylesheet builds on
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(BG))
    pal.setColor(QPalette.WindowText, QColor(TEXT))
    pal.setColor(QPalette.Base, QColor(CARD))
    pal.setColor(QPalette.AlternateBase, QColor(CARD_HI))
    pal.setColor(QPalette.Text, QColor(TEXT))
    pal.setColor(QPalette.Button, QColor(CARD_HI))
    pal.setColor(QPalette.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.Highlight, QColor(VIOLET))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ToolTipBase, QColor(CARD_HI))
    pal.setColor(QPalette.ToolTipText, QColor(TEXT))
    app.setPalette(pal)
    app.setStyleSheet(STYLESHEET)
