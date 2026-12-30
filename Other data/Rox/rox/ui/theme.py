from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

ACCENT = "#8B7CFF"
BG = "#090B10"
PANEL = "#10131A"
PANEL_2 = "#171B24"
PANEL_3 = "#1C212C"
BORDER = "#292F3B"
TEXT = "#F5F7FB"
MUTED = "#9299AA"
SUCCESS = "#4DD4A5"
DANGER = "#F07178"


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(
        f"""
        QWidget {{ color:{TEXT}; font-family:"Segoe UI"; }}
        QMainWindow, QDialog {{ background:{BG}; }}
        QFrame {{ outline: none; }}
        QLineEdit, QTextEdit, QPlainTextEdit, QListWidget {{
            background:{PANEL};
            color:{TEXT};
            border:1px solid {BORDER};
            border-radius:10px;
            padding:9px 11px;
            selection-background-color:{ACCENT};
            selection-color:white;
        }}
        QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QListWidget:focus {{
            border:1px solid {ACCENT};
        }}
        QPushButton {{
            background:{PANEL_2};
            color:{TEXT};
            border:1px solid {BORDER};
            border-radius:8px;
            padding:8px 13px;
            min-height:20px;
        }}
        QPushButton:hover {{ background:{PANEL_3}; border-color:#3B4352; }}
        QPushButton:pressed {{ background:#242A37; }}
        QPushButton:disabled {{ color:#626A79; background:{PANEL}; }}
        QListWidget::item {{ padding:8px 10px; border-radius:7px; }}
        QListWidget::item:hover {{ background:{PANEL_2}; }}
        QListWidget::item:selected {{ background:{ACCENT}22; color:{TEXT}; border:1px solid {ACCENT}55; }}
        QScrollBar:vertical {{ background:transparent; width:9px; margin:4px; }}
        QScrollBar::handle:vertical {{ background:#343B49; border-radius:4px; min-height:30px; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ height:0; }}
        QSplitter::handle {{ background:{BORDER}; }}
        """
    )


def pill_style(color: str = ACCENT) -> str:
    return (
        f"color:{color}; background:{color}18; border:1px solid {color}45; "
        "border-radius:8px; padding:4px 8px;"
    )


def card_style() -> str:
    return f"background:{PANEL}; border:1px solid {BORDER}; border-radius:12px;"
