FONT = "'Segoe UI Variable Text', 'Segoe UI', 'Inter', 'Helvetica Neue', sans-serif"

QSS = f"""
* {{ font-family: {FONT}; color: #e6ecf5; font-size: 13px; }}
QMainWindow, #Root {{ background: #08090d; }}
QToolTip {{ background: #161925; color: #e6ecf5; border: 1px solid #2a2f3f; padding: 5px 8px; border-radius: 6px; }}

/* ---------- top bar ---------- */
#TopBar {{ background: #08090d; }}
#Brand {{ font-size: 17px; font-weight: 700; letter-spacing: 3px; color: #ffffff; }}
#BrandSub {{ font-size: 17px; font-weight: 300; letter-spacing: 3px; color: #a78bfa; }}
#Pill {{ border-radius: 13px; padding: 4px 12px; font-size: 12px; font-weight: 600; }}
#Stats {{ color: #6b7388; font-size: 12px; }}
QPushButton#IconBtn {{ background: transparent; border: none; border-radius: 9px; padding: 7px; }}
QPushButton#IconBtn:hover {{ background: #1a1d29; }}
QPushButton#IconBtn:pressed {{ background: #232737; }}
QPushButton#IconBtn:checked {{ background: #1f1a33; }}
QPushButton#StartBtn {{ border: none; border-radius: 10px; padding: 8px 18px; font-weight: 600;
    color: #ffffff; background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #8b5cf6, stop:1 #6366f1); }}
QPushButton#StartBtn:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #9d74ff, stop:1 #7c7ff7); }}
QPushButton#StartBtn[running="true"] {{ background: #1a1d29; color: #fda4af; border: 1px solid #3a2330; }}
QPushButton#StartBtn[running="true"]:hover {{ background: #241a22; }}

/* ---------- viewport ---------- */
#Stage {{ background: #0c0d13; border: 1px solid #171a24; border-radius: 16px; }}

/* ---------- side panel ---------- */
#Side {{ background: #08090d; }}
QTabWidget::pane {{ border: none; background: transparent; top: -1px; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: #7b8296; padding: 8px 14px; margin-right: 4px;
    border-radius: 9px; font-weight: 600; }}
QTabBar::tab:hover {{ color: #e6ecf5; background: #13151e; }}
QTabBar::tab:selected {{ color: #ffffff; background: #1a1d29; }}
QScrollArea {{ border: none; background: transparent; }}
#TabPage {{ background: transparent; }}
#Card {{ background: #0f1118; border: 1px solid #191c27; border-radius: 14px; }}
#CardTitle {{ color: #8a90a6; font-size: 11px; font-weight: 700; letter-spacing: 1.5px; }}
#Hint {{ color: #7b8296; font-size: 12px; }}
#Value {{ color: #c4b5fd; font-size: 12px; font-weight: 600; }}
#FieldLabel {{ color: #c3c9d6; font-size: 13px; }}

#Segmented {{ background: #08090d; border: 1px solid #1c1f2b; border-radius: 10px; }}
QPushButton#Seg, QPushButton#SegSmall {{ background: transparent; border: none; border-radius: 7px;
    padding: 6px 4px; color: #9aa1b5; font-weight: 600; }}
QPushButton#SegSmall {{ padding: 5px 0px; font-size: 12px; }}
QPushButton#Seg:hover, QPushButton#SegSmall:hover {{ color: #ffffff; background: #151824; }}
QPushButton#Seg:checked, QPushButton#SegSmall:checked {{ color: #ffffff;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #7c3aed, stop:1 #4f46e5); }}

QPushButton {{ background: #151824; border: 1px solid #20243a; border-radius: 9px; padding: 7px 12px; }}
QPushButton:hover {{ background: #1b1f2e; border-color: #3b3f5c; }}
QPushButton#Swatch {{ border-radius: 9px; min-width: 40px; max-width: 40px; min-height: 26px; padding: 0; }}
QPushButton#Chip {{ border-radius: 14px; padding: 6px 12px; font-size: 12px; font-weight: 600; color: #b8bfd0; }}
QPushButton#Chip:checked {{ background: #241c3d; border-color: #7c3aed; color: #ffffff; }}

QComboBox {{ background: #151824; border: 1px solid #20243a; border-radius: 9px; padding: 6px 10px; }}
QComboBox:hover {{ border-color: #3b3f5c; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: #151824; border: 1px solid #2a2f3f; border-radius: 8px; padding: 4px;
    selection-background-color: #2e2350; outline: none; }}

QSlider::groove:horizontal {{ height: 4px; background: #1f2230; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ border-radius: 2px;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #8b5cf6, stop:1 #22d3ee); }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: #ffffff; }}
QSlider::handle:horizontal:hover {{ background: #e9e3ff; }}

QScrollBar:vertical {{ background: transparent; width: 6px; margin: 4px 0; }}
QScrollBar::handle:vertical {{ background: #232737; border-radius: 3px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QProgressBar {{ background: #151824; border: none; border-radius: 4px; height: 8px; text-align: center; }}
QProgressBar::chunk {{ background: #8b5cf6; border-radius: 4px; }}
QMessageBox, QDialog {{ background: #0f1118; }}
"""
