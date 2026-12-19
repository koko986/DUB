"""Primitive → semantic → component tokens for the native interface."""
from pathlib import Path
PALETTE = {'ink': '#101214', 'slate': '#191c20', 'slate_light': '#23272c',
           'line': '#30363d', 'paper': '#f0f2f4', 'muted': '#9aa4af',
           'lime': '#d2ef89', 'lime_hover': '#e2ff9e', 'error': '#ff9b93'}
TOKENS = {'background': PALETTE['ink'], 'surface': PALETTE['slate'],
          'raised': PALETTE['slate_light'], 'border': PALETTE['line'],
          'text': PALETTE['paper'], 'secondary': PALETTE['muted'],
          'accent': PALETTE['lime'], 'accent_hover': PALETTE['lime_hover'], 'danger': PALETTE['error']}


def stylesheet():
    t = TOKENS
    assets = (Path(__file__).resolve().parents[2] / 'assets').as_posix()
    return f'''
    QWidget {{ background-color: {t['background']}; color: {t['text']}; font-family: "Segoe UI"; font-size: 13px; }}
    QMainWindow, QDialog, QWidget#workspace {{ background: {t['background']}; }}
    QFrame#sidebar {{ background: #14171a; border-right: 1px solid {t['border']}; }}
    QFrame#card {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 12px; }}
    QFrame#jobbar {{ background: {t['surface']}; border-top: 1px solid {t['border']}; }}
    QLabel {{ background: transparent; }}
    QLabel#brand {{ font-size: 37px; font-weight: 700; letter-spacing: -2px; }}
    QLabel#title {{ font-size: 29px; font-weight: 650; }}
    QLabel#section {{ font-size: 16px; font-weight: 600; }}
    QLabel#muted {{ color: {t['secondary']}; }}
    QLabel#eyebrow {{ color: {t['accent']}; font-size: 11px; font-weight: 650; letter-spacing: 2px; }}
    QLabel#pill {{ background: #283321; color: {t['accent']}; border-radius: 10px; padding: 5px 10px; font-size: 11px; }}
    QPushButton {{ background: {t['raised']}; border: 1px solid {t['border']}; border-radius: 7px; padding: 8px 14px; min-height: 18px; font-weight: 550; }}
    QPushButton:hover {{ background: #30363d; border-color: #54606b; }}
    QPushButton:pressed {{ background: #39414a; }}
    QPushButton:focus {{ border: 1px solid {t['accent']}; }}
    QPushButton:disabled {{ color: #626a73; background: #1a1d21; border-color: #252a30; }}
    QPushButton#primary {{ background: {t['accent']}; color: #17200e; border-color: {t['accent']}; font-weight: 650; }}
    QPushButton#primary:hover {{ background: {t['accent_hover']}; }}
    QPushButton#primary:disabled {{ background: #36412a; color: #78856c; border-color: #36412a; }}
    QPushButton#nav {{ text-align: left; background: transparent; border: none; padding: 12px 16px; color: {t['secondary']}; }}
    QPushButton#nav:checked {{ background: #293224; color: {t['accent']}; }}
    QPushButton#nav:hover {{ background: #252a27; color: {t['text']}; }}
    QLineEdit, QPlainTextEdit, QTextBrowser, QSpinBox, QDoubleSpinBox, QComboBox {{
      background: #121518; border: 1px solid {t['border']}; border-radius: 6px; padding: 8px; selection-background-color: #40562b; }}
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border-color: {t['accent']}; }}
    QComboBox::drop-down {{ border: none; width: 25px; }}
    QComboBox::down-arrow, QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{assets}/chevron-down.svg"); width: 12px; height: 12px; }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{assets}/chevron-up.svg"); width: 12px; height: 12px; }}
    QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{ min-height: 18px; }}
    QComboBox QAbstractItemView {{ background: #23272c; selection-background-color: #40562b; padding: 6px; }}
    QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{ width: 18px; }}
    QTableWidget {{ background: #171a1e; alternate-background-color: #1c2025; border: 1px solid {t['border']}; gridline-color: #292f36; selection-background-color: #34452b; selection-color: {t['text']}; }}
    QTableWidget::item {{ padding: 7px; }}
    QHeaderView::section {{ background: #20252a; color: {t['secondary']}; border: none; border-bottom: 1px solid {t['border']}; padding: 9px; font-size: 11px; font-weight: 600; }}
    QTabWidget::pane {{ border: none; padding-top: 8px; }}
    QTabBar::tab {{ background: transparent; padding: 10px 12px; color: {t['secondary']}; border-bottom: 2px solid transparent; }}
    QTabBar::tab:selected {{ color: {t['accent']}; border-bottom-color: {t['accent']}; }}
    QScrollArea {{ border: none; background: transparent; }}
    QScrollBar:vertical {{ width: 9px; background: transparent; margin: 0; }}
    QScrollBar::handle:vertical {{ background: #3b434b; border-radius: 4px; min-height: 28px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QProgressBar {{ border: none; background: #30363d; border-radius: 3px; height: 5px; text-align: center; }}
    QProgressBar::chunk {{ background: {t['accent']}; border-radius: 3px; }}
    QSlider::groove:horizontal {{ background: #343c44; height: 4px; border-radius: 2px; }}
    QSlider::handle:horizontal {{ background: {t['accent']}; width: 12px; margin: -4px 0; border-radius: 6px; }}
    QListWidget {{ background: transparent; border: 1px solid {t['border']}; border-radius: 7px; padding: 6px; }}
    QListWidget::item {{ padding: 10px; border-radius: 4px; }}
    QListWidget::item:selected {{ background: #34452b; }}
    QToolTip {{ background: #eef3e5; color: #182013; border: none; padding: 6px; }}
    QCheckBox, QRadioButton {{ spacing: 8px; padding: 5px 0; }}
    QCheckBox::indicator {{ width: 14px; height: 14px; background: #20252a; border: 1px solid #69747e; border-radius: 3px; }}
    QCheckBox::indicator:checked {{ background: {t['accent']}; border-color: {t['accent']}; }}
    QSplitter::handle {{ background: #30363d; }}
    '''
