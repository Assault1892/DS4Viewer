import math
import time
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QSlider, QPushButton,
    QComboBox, QGridLayout, QProgressBar, QFrame, QSizePolicy,
    QGraphicsDropShadowEffect, QColorDialog
)
from PySide6.QtCore import Qt, QTimer, Slot, Signal
from PySide6.QtGui import QColor, QFont, QPalette

HAS_OBJC = False
try:
    import objc
    objc.loadBundle('GameController', bundle_path='/System/Library/Frameworks/GameController.framework', module_globals=globals())
    from GameController import GCController
    HAS_OBJC = True
except ImportError:
    pass

class TouchpadWidget(QFrame):
    """Custom widget to draw touchpad touch position in real-time."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(120, 54)
        self.setStyleSheet("""
            QFrame {
                background-color: #16161a;
                border: 1px solid #2c2c35;
                border-radius: 6px;
            }
        """)
        self.touch_active = False
        self.tx = 0.0
        self.ty = 0.0
        
    def set_touch(self, active, x, y):
        self.touch_active = active
        self.tx = x
        self.ty = y
        self.update()
        
    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.touch_active:
            return
            
        from PySide6.QtGui import QPainter, QBrush, QPen
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        
        w = self.width()
        h = self.height()
        
        # GameController x, y are -1.0 to 1.0 (with y=1.0 at top)
        px = int((self.tx + 1.0) / 2.0 * w)
        py = int((1.0 - self.ty) / 2.0 * h)
        
        # Clamp to bounds
        px = max(6, min(px, w - 6))
        py = max(6, min(py, h - 6))
        
        # Draw glowing touch indicator dot
        painter.setBrush(QBrush(QColor("#0a84ff")))
        painter.setPen(QPen(QColor("#0a84ff"), 2))
        painter.drawEllipse(px - 6, py - 6, 12, 12)
        
        # Inner white core
        painter.setBrush(QBrush(QColor("#ffffff")))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(px - 3, py - 3, 6, 6)

class AnalogStickWidget(QFrame):
    """Custom widget to draw an analog stick with a moving thumb cap and click glow."""
    def __init__(self, label_text="LS", parent=None):
        super().__init__(parent)
        self.setFixedSize(54, 54)
        self.setStyleSheet("""
            QFrame {
                background-color: #16161a;
                border: 1px solid #2c2c35;
                border-radius: 27px;
            }
        """)
        self.label_text = label_text
        self.sx = 0.0
        self.sy = 0.0
        self.clicked = False
        
    def set_state(self, x, y, clicked):
        self.sx = x
        self.sy = y
        self.clicked = clicked
        self.update()
        
    def paintEvent(self, event):
        super().paintEvent(event)
        from PySide6.QtGui import QPainter, QBrush, QPen, QColor
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        
        w = self.width()
        h = self.height()
        cx = w / 2.0
        cy = h / 2.0
        max_r = cx - 9.0 # maximum deflection radius
        
        # 1. Draw outer boundary guideline
        painter.setBrush(Qt.NoBrush)
        border_color = QColor("#30d158") if self.clicked else QColor("#3a3a40")
        painter.setPen(QPen(border_color, 1, Qt.DashLine))
        painter.drawEllipse(6, 6, w - 12, h - 12)
        
        # 2. Calculate thumb cap center position
        tx = cx + (self.sx * max_r)
        ty = cy - (self.sy * max_r)
        
        # 3. Draw thumb cap
        cap_r = 7.0
        if self.clicked:
            # Glow bright green when clicked
            painter.setBrush(QBrush(QColor("#30d158")))
            painter.setPen(QPen(QColor("#30d158"), 2))
        else:
            painter.setBrush(QBrush(QColor("#8e8e93")))
            painter.setPen(QPen(QColor("#5c5c64"), 1))
            
        painter.drawEllipse(tx - cap_r, ty - cap_r, cap_r * 2.0, cap_r * 2.0)
        
        # Draw a small center dot
        if self.clicked:
            painter.setBrush(QBrush(QColor("#ffffff")))
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(tx - 2, ty - 2, 4, 4)

class LiveControllerMap(QFrame):
    """Custom widget to draw button diagnostic indicators in a clean grid."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        
        # Title
        title = QLabel("LIVE INPUT DIAGNOSTICS")
        title.setStyleSheet("font-weight: bold; color: #0a84ff; font-size: 12px; letter-spacing: 1px;")
        title.setFixedHeight(22)
        layout.addWidget(title)
        
        # Grid layout mimicking the physical DS4 controller
        grid = QGridLayout()
        grid.setSpacing(4)
        self.buttons = {}
        
        # Helper to add indicator labels
        def create_indicator(name, text, row, col, rowspan=1, colspan=1):
            lbl = QLabel(text)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            lbl.setStyleSheet(self._indicator_style(False))
            grid.addWidget(lbl, row, col, rowspan, colspan)
            self.buttons[name] = lbl
            return lbl

        # --- ROW 0: Triggers (L2 / R2) ---
        # L2 Container Frame (ProgressBar and text overlayed, matching L1 width)
        l2_container = QFrame()
        l2_container.setStyleSheet("background-color: transparent; border: none; padding: 0;")
        l2_container_layout = QGridLayout(l2_container)
        l2_container_layout.setContentsMargins(0, 0, 0, 0)
        
        self.bar_l2 = QProgressBar()
        self.bar_l2.setOrientation(Qt.Vertical)
        self.bar_l2.setRange(0, 100)
        self.bar_l2.setValue(0)
        self.bar_l2.setTextVisible(False)
        self.bar_l2.setFixedHeight(25)
        self.bar_l2.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.bar_l2.setStyleSheet(self._progress_style("#30d158"))
        
        lbl_l2 = QLabel("L2")
        lbl_l2.setAlignment(Qt.AlignCenter)
        lbl_l2.setStyleSheet("font-size: 9px; font-weight: bold; color: #ffffff; background: transparent;")
        
        l2_container_layout.addWidget(self.bar_l2, 0, 0)
        l2_container_layout.addWidget(lbl_l2, 0, 0, Qt.AlignCenter)
        grid.addWidget(l2_container, 0, 0, 1, 3)

        # R2 Container Frame (ProgressBar and text overlayed, matching R1 width)
        r2_container = QFrame()
        r2_container.setStyleSheet("background-color: transparent; border: none; padding: 0;")
        r2_container_layout = QGridLayout(r2_container)
        r2_container_layout.setContentsMargins(0, 0, 0, 0)
        
        self.bar_r2 = QProgressBar()
        self.bar_r2.setOrientation(Qt.Vertical)
        self.bar_r2.setRange(0, 100)
        self.bar_r2.setValue(0)
        self.bar_r2.setTextVisible(False)
        self.bar_r2.setFixedHeight(25)
        self.bar_r2.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.bar_r2.setStyleSheet(self._progress_style("#30d158"))
        
        lbl_r2 = QLabel("R2")
        lbl_r2.setAlignment(Qt.AlignCenter)
        lbl_r2.setStyleSheet("font-size: 9px; font-weight: bold; color: #ffffff; background: transparent;")
        
        r2_container_layout.addWidget(self.bar_r2, 0, 0)
        r2_container_layout.addWidget(lbl_r2, 0, 0, Qt.AlignCenter)
        grid.addWidget(r2_container, 0, 6, 1, 3)

        # --- ROW 1: Bumpers (L1 / R1) ---
        create_indicator("l1", "L1", 1, 0, 1, 3)
        create_indicator("r1", "R1", 1, 6, 1, 3)

        # --- ROW 2: Share, Options, Touchpad Click ---
        create_indicator("share", "SHARE", 2, 0, 1, 3)
        create_indicator("touch_click", "TOUCHPAD CLICK", 2, 3, 1, 3)
        create_indicator("options", "OPTIONS", 2, 6, 1, 3)

        # --- ROW 3, 4, 5: D-pad & Action Buttons to the left and right of Touchpad ---
        # D-pad (Left side of Touchpad)
        create_indicator("dpad_up", "▲", 3, 1)
        create_indicator("dpad_left", "◀", 4, 0)
        create_indicator("dpad_right", "▶", 4, 2)
        create_indicator("dpad_down", "▼", 5, 1)

        # Touchpad Visualizer in the center
        self.touchpad_view = TouchpadWidget()
        grid.addWidget(self.touchpad_view, 3, 3, 3, 3, Qt.AlignCenter)

        # Action Buttons (Right side of Touchpad)
        create_indicator("triangle", "▲", 3, 7)
        create_indicator("square", "■", 4, 6)
        create_indicator("circle", "●", 4, 8)
        create_indicator("cross", "✖", 5, 7)

        # --- ROW 6 & 7: Sticks (LS / RS) & PS Home ---
        # Left Stick Layout
        lstick_container = QFrame()
        lstick_container.setStyleSheet("background-color: transparent; border: none; padding: 0;")
        lstick_layout = QVBoxLayout(lstick_container)
        lstick_layout.setContentsMargins(0, 0, 0, 0)
        lstick_layout.setSpacing(2)
        lstick_layout.setAlignment(Qt.AlignCenter)
        
        self.stick_l = AnalogStickWidget("LS")
        self.lbl_lstick = QLabel("LS: (0.00, 0.00)")
        self.lbl_lstick.setAlignment(Qt.AlignCenter)
        self.lbl_lstick.setStyleSheet("font-family: monospace; color: #aeaeb2; font-size: 9px;")
        
        lstick_layout.addWidget(self.stick_l)
        lstick_layout.addWidget(self.lbl_lstick)
        grid.addWidget(lstick_container, 6, 1, 2, 2, Qt.AlignCenter)

        # Right Stick Layout
        rstick_container = QFrame()
        rstick_container.setStyleSheet("background-color: transparent; border: none; padding: 0;")
        rstick_layout = QVBoxLayout(rstick_container)
        rstick_layout.setContentsMargins(0, 0, 0, 0)
        rstick_layout.setSpacing(2)
        rstick_layout.setAlignment(Qt.AlignCenter)
        
        self.stick_r = AnalogStickWidget("RS")
        self.lbl_rstick = QLabel("RS: (0.00, 0.00)")
        self.lbl_rstick.setAlignment(Qt.AlignCenter)
        self.lbl_rstick.setStyleSheet("font-family: monospace; color: #aeaeb2; font-size: 9px;")
        
        rstick_layout.addWidget(self.stick_r)
        rstick_layout.addWidget(self.lbl_rstick)
        grid.addWidget(rstick_container, 6, 6, 2, 2, Qt.AlignCenter)

        # PS Home Button (Centered)
        create_indicator("ps", "PS", 6, 3, 2, 3)

        layout.addLayout(grid)

    def _indicator_style(self, active: bool) -> str:
        if active:
            return """
                background-color: #30d158;
                color: #121214;
                font-weight: bold;
                border: 1px solid #30d158;
                border-radius: 6px;
                padding: 4px;
            """
        else:
            return """
                background-color: #2c2c30;
                color: #aeaeb2;
                font-weight: bold;
                border: 1px solid #3a3a40;
                border-radius: 6px;
                padding: 4px;
            """

    def _progress_style(self, color_hex: str) -> str:
        return f"""
            QProgressBar {{
                background-color: #2c2c30;
                border: 1px solid #3a3a40;
                border-radius: 6px;
            }}
            QProgressBar::chunk {{
                background-color: {color_hex};
                border-radius: 5px;
            }}
        """

    def update_inputs(self, inputs: dict):
        """Updates the states of visual indicators based on controller input."""
        # Update digital buttons
        for btn_key, widget in self.buttons.items():
            if btn_key.startswith("dpad_"):
                # Dpad special check
                dir_name = btn_key.split("_")[1]
                dx, dy = inputs.get("dpad", (0, 0))
                active = False
                if dir_name == "up" and dy == 1: active = True
                elif dir_name == "down" and dy == -1: active = True
                elif dir_name == "left" and dx == -1: active = True
                elif dir_name == "right" and dx == 1: active = True
                widget.setStyleSheet(self._indicator_style(active))
            else:
                active = inputs.get(btn_key, False)
                # Fallback check for bumpers/digital triggers
                if btn_key == "l2" and inputs.get("l2_digital", False): active = True
                if btn_key == "r2" and inputs.get("r2_digital", False): active = True
                widget.setStyleSheet(self._indicator_style(active))
                
        # Update analog triggers (fill from bottom to top)
        self.bar_l2.setValue(int(inputs.get("l2_analog", 0.0) * 100))
        self.bar_r2.setValue(int(inputs.get("r2_analog", 0.0) * 100))
        
        # Update sticks coordinates and visual states
        ls_x, ls_y = inputs.get("left_stick", (0.0, 0.0))
        rs_x, rs_y = inputs.get("right_stick", (0.0, 0.0))
        l3_clicked = inputs.get("l3", False)
        r3_clicked = inputs.get("r3", False)
        
        self.stick_l.set_state(ls_x, ls_y, l3_clicked)
        self.stick_r.set_state(rs_x, rs_y, r3_clicked)
        
        self.lbl_lstick.setText(f"LS: ({ls_x:+.2f}, {ls_y:+.2f})")
        self.lbl_rstick.setText(f"RS: ({rs_x:+.2f}, {rs_y:+.2f})")
        
        # Update touchpad coordinates from direct HID parsing
        tp_active = inputs.get("touch_active", False)
        tp_x = inputs.get("touch_x", 0.0)
        tp_y = inputs.get("touch_y", 0.0)
        self.touchpad_view.set_touch(tp_active, tp_x, tp_y)




class MainWindow(QWidget):
    """Main window of the application containing the complete control layout."""
    
    # Internal signals
    lightbar_update_requested = Signal(int, int, int, int, int)
    rumble_update_requested = Signal(int, int)
    scan_requested = Signal()

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        
        # Effect properties
        self.effect_type = "None"
        self.effect_speed = 50
        self.current_hue = 240
        
        # Animation timer
        self.anim_timer = QTimer(self)
        self.anim_timer.setInterval(20)  # 50 fps
        self.anim_timer.timeout.connect(self._run_effect_step)
        self.anim_step = 0.0
        
        # Auto-connect scan timer
        self.scan_timer = QTimer(self)
        self.scan_timer.setInterval(2000)
        self.scan_timer.timeout.connect(self._auto_scan)
        self.scan_timer.start()
        
        # Start Cocoa gamepad discovery for touchpad on macOS
        if HAS_OBJC:
            try:
                GCController.startWirelessControllerDiscoveryWithCompletionHandler_(None)
            except Exception as e:
                print(f"Warning: Could not start GameController discovery: {e}")
        
        self.init_ui()
        self._apply_theme()
        
        # Wire up controller
        self.controller.connected.connect(self._on_connected)
        self.controller.disconnected.connect(self._on_disconnected)
        self.controller.battery_changed.connect(self._on_battery_changed)
        self.controller.inputs_changed.connect(self.live_map.update_inputs)
        
        # Check initial connection status
        self._auto_scan()

    def init_ui(self):
        self.setWindowTitle("DS4Viewer")
        self.setFixedSize(1000, 740)
        
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(20)
        
        # ------------------ LEFT COLUMN ------------------
        left_col = QVBoxLayout()
        left_col.setSpacing(16)
        
        # Connection Card (Top Left)
        self.conn_card = QFrame()
        self.conn_card.setObjectName("ConnCard")
        self.conn_card.setFixedHeight(140)
        conn_layout = QVBoxLayout(self.conn_card)
        conn_layout.setContentsMargins(16, 16, 16, 16)
        conn_layout.setSpacing(10)
        
        conn_title = QLabel("CONNECTION STATUS")
        conn_title.setStyleSheet("font-weight: bold; color: #0a84ff; font-size: 12px; letter-spacing: 1px;")
        conn_title.setFixedHeight(22)
        
        h_status = QHBoxLayout()
        self.lbl_status_pill = QLabel("SEARCHING")
        self.lbl_status_pill.setObjectName("StatusPill")
        self.lbl_status_pill.setAlignment(Qt.AlignCenter)
        self.lbl_status_pill.setFixedSize(140, 28)
        self.lbl_status_pill.setStyleSheet(self._status_pill_style("searching"))
        
        self.btn_scan = QPushButton("SCAN")
        self.btn_scan.setFixedSize(70, 28)
        self.btn_scan.clicked.connect(self._manual_scan)
        
        h_status.addWidget(self.lbl_status_pill)
        h_status.addStretch()
        h_status.addWidget(self.btn_scan)
        
        self.lbl_conn_details = QLabel("Searching for controller...")
        self.lbl_conn_details.setObjectName("ConnDetails")
        
        conn_layout.addWidget(conn_title)
        conn_layout.addLayout(h_status)
        conn_layout.addWidget(self.lbl_conn_details)
        left_col.addWidget(self.conn_card)
        
        # LED Control Card
        self.led_card = QFrame()
        self.led_card.setObjectName("Card")
        led_layout = QVBoxLayout(self.led_card)
        led_layout.setContentsMargins(16, 16, 16, 16)
        led_layout.setSpacing(12)
        
        led_title = QLabel("LIGHTBAR SETTINGS")
        led_title.setStyleSheet("font-weight: bold; color: #0a84ff; font-size: 12px; letter-spacing: 1px;")
        led_title.setFixedHeight(22)
        led_layout.addWidget(led_title)
        
        # Red Slider
        r_layout = QHBoxLayout()
        lbl_r = QLabel("R")
        lbl_r.setFixedWidth(15)
        self.slide_r = QSlider(Qt.Horizontal)
        self.slide_r.setRange(0, 255)
        self.slide_r.setValue(0)
        self.slide_r.setObjectName("SlideRed")
        self.slide_r.valueChanged.connect(self._on_color_slider_changed)
        self.lbl_r_val = QLabel("0")
        self.lbl_r_val.setFixedWidth(40)
        self.lbl_r_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        r_layout.addWidget(lbl_r)
        r_layout.addWidget(self.slide_r)
        r_layout.addWidget(self.lbl_r_val)
        led_layout.addLayout(r_layout)
        
        # Green Slider
        g_layout = QHBoxLayout()
        lbl_g = QLabel("G")
        lbl_g.setFixedWidth(15)
        self.slide_g = QSlider(Qt.Horizontal)
        self.slide_g.setRange(0, 255)
        self.slide_g.setValue(0)
        self.slide_g.setObjectName("SlideGreen")
        self.slide_g.valueChanged.connect(self._on_color_slider_changed)
        self.lbl_g_val = QLabel("0")
        self.lbl_g_val.setFixedWidth(40)
        self.lbl_g_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        g_layout.addWidget(lbl_g)
        g_layout.addWidget(self.slide_g)
        g_layout.addWidget(self.lbl_g_val)
        led_layout.addLayout(g_layout)
        
        # Blue Slider
        b_layout = QHBoxLayout()
        lbl_b = QLabel("B")
        lbl_b.setFixedWidth(15)
        self.slide_b = QSlider(Qt.Horizontal)
        self.slide_b.setRange(0, 255)
        self.slide_b.setValue(255)  # Default color is Blue
        self.slide_b.setObjectName("SlideBlue")
        self.slide_b.valueChanged.connect(self._on_color_slider_changed)
        self.lbl_b_val = QLabel("255")
        self.lbl_b_val.setFixedWidth(40)
        self.lbl_b_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        b_layout.addWidget(lbl_b)
        b_layout.addWidget(self.slide_b)
        b_layout.addWidget(self.lbl_b_val)
        led_layout.addLayout(b_layout)
        
        # Saturation Slider
        s_layout = QHBoxLayout()
        lbl_s = QLabel("S")
        lbl_s.setFixedWidth(15)
        self.slide_s = QSlider(Qt.Horizontal)
        self.slide_s.setRange(0, 100)
        self.slide_s.setValue(100)
        self.slide_s.setObjectName("SlideSat")
        self.slide_s.valueChanged.connect(self._on_hsv_slider_changed)
        self.lbl_s_val = QLabel("100%")
        self.lbl_s_val.setFixedWidth(40)
        self.lbl_s_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        s_layout.addWidget(lbl_s)
        s_layout.addWidget(self.slide_s)
        s_layout.addWidget(self.lbl_s_val)
        led_layout.addLayout(s_layout)

        # Brightness Slider
        v_layout = QHBoxLayout()
        lbl_v = QLabel("V")
        lbl_v.setFixedWidth(15)
        self.slide_v = QSlider(Qt.Horizontal)
        self.slide_v.setRange(0, 100)
        self.slide_v.setValue(100)
        self.slide_v.setObjectName("SlideBright")
        self.slide_v.valueChanged.connect(self._on_hsv_slider_changed)
        self.lbl_v_val = QLabel("100%")
        self.lbl_v_val.setFixedWidth(40)
        self.lbl_v_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        v_layout.addWidget(lbl_v)
        v_layout.addWidget(self.slide_v)
        v_layout.addWidget(self.lbl_v_val)
        led_layout.addLayout(v_layout)

        # Color Picker Button
        self.btn_picker = QPushButton("🎨 Open Color Picker...")
        self.btn_picker.setStyleSheet("margin-top: 4px; margin-bottom: 4px;")
        self.btn_picker.clicked.connect(self._open_color_dialog)
        led_layout.addWidget(self.btn_picker)
        
        # Presets Title
        lbl_presets = QLabel("COLOR PRESETS")
        lbl_presets.setStyleSheet("font-size: 10px; font-weight: bold; color: #8e8e93; margin-top: 6px;")
        led_layout.addWidget(lbl_presets)
        
        # Presets Grid
        presets_layout = QHBoxLayout()
        presets_layout.setSpacing(8)
        
        presets = [
            ("Blue", "#007aff", (0, 0, 255)),
            ("Red", "#ff453a", (255, 0, 0)),
            ("Green", "#30d158", (0, 255, 0)),
            ("Pink", "#ff375f", (255, 0, 128)),
            ("Amber", "#ff9f0a", (255, 128, 0)),
            ("White", "#ffffff", (255, 255, 255)),
            ("Off", "#2c2c2e", (0, 0, 0)),
        ]
        
        for name, color_hex, rgb in presets:
            btn = QPushButton()
            btn.setObjectName("PresetBtn")
            btn.setToolTip(name)
            btn.setFixedSize(30, 30)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {color_hex};
                    border: 2px solid #1c1c1e;
                    border-radius: 15px;
                }}
                QPushButton:hover {{
                    border: 2px solid #8e8e93;
                }}
            """)
            btn.clicked.connect(lambda checked=False, r=rgb[0], g=rgb[1], b=rgb[2]: self._apply_preset(r, g, b))
            presets_layout.addWidget(btn)
            
        led_layout.addLayout(presets_layout)
        left_col.addWidget(self.led_card)
        
        # Animation & Effects Card
        self.effect_card = QFrame()
        self.effect_card.setObjectName("Card")
        effect_layout = QVBoxLayout(self.effect_card)
        effect_layout.setContentsMargins(16, 16, 16, 16)
        effect_layout.setSpacing(10)
        
        effect_title = QLabel("LIGHTBAR EFFECTS")
        effect_title.setStyleSheet("font-weight: bold; color: #0a84ff; font-size: 12px; letter-spacing: 1px;")
        effect_title.setFixedHeight(22)
        effect_layout.addWidget(effect_title)
        
        # Effect Type dropdown
        combo_layout = QHBoxLayout()
        lbl_mode = QLabel("Mode:")
        self.combo_mode = QComboBox()
        self.combo_mode.addItems(["Static Color", "Smooth Breathing", "Rainbow Cycle", "Hardware Flash"])
        self.combo_mode.currentTextChanged.connect(self._on_effect_changed)
        combo_layout.addWidget(lbl_mode)
        combo_layout.addWidget(self.combo_mode, 1)
        effect_layout.addLayout(combo_layout)
        
        # Speed slider (shown for breathing/rainbow)
        self.speed_layout_widget = QWidget()
        self.speed_layout_widget.setFixedHeight(22)
        speed_layout = QHBoxLayout(self.speed_layout_widget)
        speed_layout.setContentsMargins(0, 0, 0, 0)
        lbl_speed = QLabel("Speed")
        lbl_speed.setFixedWidth(45)
        self.slide_speed = QSlider(Qt.Horizontal)
        self.slide_speed.setRange(5, 150)
        self.slide_speed.setValue(50)
        self.slide_speed.setEnabled(False)  # Initial mode is Static Color
        self.slide_speed.valueChanged.connect(self._on_speed_changed)
        self.lbl_speed_val = QLabel("50")
        self.lbl_speed_val.setFixedWidth(40)
        self.lbl_speed_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        speed_layout.addWidget(lbl_speed)
        speed_layout.addWidget(self.slide_speed)
        speed_layout.addWidget(self.lbl_speed_val)
        effect_layout.addWidget(self.speed_layout_widget)
        
        # Hardware Flash Settings (shown for flash mode)
        self.flash_layout_widget = QWidget()
        self.flash_layout_widget.setVisible(False)
        flash_layout = QVBoxLayout(self.flash_layout_widget)
        flash_layout.setContentsMargins(0, 0, 0, 0)
        flash_layout.setSpacing(6)
        
        f_on_lay = QHBoxLayout()
        lbl_f_on = QLabel("On Time:")
        lbl_f_on.setFixedWidth(55)
        self.slide_f_on = QSlider(Qt.Horizontal)
        self.slide_f_on.setRange(10, 255)
        self.slide_f_on.setValue(50)
        self.slide_f_on.valueChanged.connect(self._on_flash_sliders_changed)
        f_on_lay.addWidget(lbl_f_on)
        f_on_lay.addWidget(self.slide_f_on)
        flash_layout.addLayout(f_on_lay)
        
        f_off_lay = QHBoxLayout()
        lbl_f_off = QLabel("Off Time:")
        lbl_f_off.setFixedWidth(55)
        self.slide_f_off = QSlider(Qt.Horizontal)
        self.slide_f_off.setRange(10, 255)
        self.slide_f_off.setValue(50)
        self.slide_f_off.valueChanged.connect(self._on_flash_sliders_changed)
        f_off_lay.addWidget(lbl_f_off)
        f_off_lay.addWidget(self.slide_f_off)
        flash_layout.addLayout(f_off_lay)
        
        effect_layout.addWidget(self.flash_layout_widget)
        
        left_col.addWidget(self.effect_card)
        main_layout.addLayout(left_col, 1)
        
        # ------------------ RIGHT COLUMN ------------------
        right_col = QVBoxLayout()
        right_col.setSpacing(16)
        
        # Top row: Color Preview & Battery
        top_right = QHBoxLayout()
        top_right.setSpacing(16)
        
        # Color Preview panel (Large Rounded Box)
        self.preview_box = QFrame()
        self.preview_box.setObjectName("PreviewBox")
        self.preview_box.setFixedSize(140, 140)
        self.preview_box.setStyleSheet("""
            QFrame#PreviewBox {
                background-color: #0000ff;
                border: 3px solid #ffffff;
                border-radius: 70px; /* Perfect circle */
            }
        """)
        
        # Glow drop shadow effect
        self.shadow_effect = QGraphicsDropShadowEffect(self)
        self.shadow_effect.setBlurRadius(35)
        self.shadow_effect.setOffset(0, 0)
        self.shadow_effect.setColor(QColor(0, 0, 255))
        self.preview_box.setGraphicsEffect(self.shadow_effect)
        
        # Battery Indicator
        self.battery_card = QFrame()
        self.battery_card.setObjectName("Card")
        self.battery_card.setFixedHeight(140)
        bat_layout = QVBoxLayout(self.battery_card)
        bat_layout.setContentsMargins(16, 16, 16, 16)
        bat_layout.setSpacing(4)
        
        bat_title = QLabel("BATTERY STATUS")
        bat_title.setStyleSheet("font-weight: bold; color: #0a84ff; font-size: 12px; letter-spacing: 1px;")
        bat_title.setFixedHeight(22)
        bat_layout.addWidget(bat_title)
        
        self.lbl_bat_percent = QLabel("---")
        self.lbl_bat_percent.setStyleSheet("font-size: 24px; font-weight: bold; color: #e2e2e7;")
        bat_layout.addWidget(self.lbl_bat_percent)
        
        self.lbl_bat_status = QLabel("Checking status...")
        self.lbl_bat_status.setStyleSheet("font-size: 11px; color: #aeaeb2;")
        bat_layout.addWidget(self.lbl_bat_status)
        
        self.bat_bar = QProgressBar()
        self.bat_bar.setRange(0, 100)
        self.bat_bar.setValue(0)
        self.bat_bar.setTextVisible(False)
        self.bat_bar.setFixedHeight(8)
        self.bat_bar.setStyleSheet(self._battery_bar_style("#2c2c30"))
        bat_layout.addWidget(self.bat_bar)
        
        top_right.addWidget(self.preview_box)
        top_right.addWidget(self.battery_card, 1)
        right_col.addLayout(top_right)
        
        # Diagnostics: Live Map
        self.live_map = LiveControllerMap()
        right_col.addWidget(self.live_map, 1)
        
        # Diagnostics: Rumble Test
        self.rumble_card = QFrame()
        self.rumble_card.setObjectName("Card")
        rum_layout = QVBoxLayout(self.rumble_card)
        rum_layout.setContentsMargins(16, 16, 16, 16)
        rum_layout.setSpacing(10)
        
        rum_title = QLabel("VIBRATION MOTOR TESTER")
        rum_title.setStyleSheet("font-weight: bold; color: #0a84ff; font-size: 12px; letter-spacing: 1px;")
        rum_title.setFixedHeight(22)
        rum_layout.addWidget(rum_title)
        
        h_rumble_sliders = QHBoxLayout()
        h_rumble_sliders.setSpacing(12)
        
        v_weak = QHBoxLayout()
        lbl_weak = QLabel("Weak:")
        self.slide_weak = QSlider(Qt.Horizontal)
        self.slide_weak.setRange(0, 255)
        self.slide_weak.setValue(0)
        self.slide_weak.valueChanged.connect(self._on_rumble_changed)
        v_weak.addWidget(lbl_weak)
        v_weak.addWidget(self.slide_weak)
        h_rumble_sliders.addLayout(v_weak)
        
        v_strong = QHBoxLayout()
        lbl_strong = QLabel("Strong:")
        self.slide_strong = QSlider(Qt.Horizontal)
        self.slide_strong.setRange(0, 255)
        self.slide_strong.setValue(0)
        self.slide_strong.valueChanged.connect(self._on_rumble_changed)
        v_strong.addWidget(lbl_strong)
        v_strong.addWidget(self.slide_strong)
        h_rumble_sliders.addLayout(v_strong)
        
        rum_layout.addLayout(h_rumble_sliders)
        
        # Pulse test button
        self.btn_rumble_test = QPushButton("Trigger 0.5s Pulse")
        self.btn_rumble_test.clicked.connect(self._pulse_rumble)
        rum_layout.addWidget(self.btn_rumble_test)
        
        right_col.addWidget(self.rumble_card)
        main_layout.addLayout(right_col, 1)

    def _apply_theme(self):
        """Sets the premium stylesheet (charcoal theme)."""
        self.setStyleSheet("""
            QWidget {
                background-color: #121214;
                color: #e2e2e7;
                font-family: 'Inter', -apple-system, sans-serif;
                font-size: 13px;
            }
            QFrame#Card {
                background-color: #1c1c1e;
                border: 1px solid #2c2c30;
                border-radius: 12px;
            }
            QFrame#ConnCard {
                background-color: #1c1c1e;
                border: 1px solid #2c2c30;
                border-radius: 12px;
            }
            QLabel#ConnDetails {
                font-size: 11px;
                color: #aeaeb2;
            }
            QSlider::groove:horizontal {
                height: 6px;
                background-color: #2c2c2e;
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                background-color: #aeaeb2;
                width: 16px;
                height: 16px;
                margin: -5px 0px;
                border-radius: 8px;
            }
            QSlider::handle:horizontal:hover {
                background-color: #0a84ff;
            }
            QSlider#SlideRed::handle:horizontal {
                background-color: #ff453a;
            }
            QSlider#SlideGreen::handle:horizontal {
                background-color: #30d158;
            }
            QSlider#SlideBlue::handle:horizontal {
                background-color: #0a84ff;
            }
            QSlider#SlideSat::handle:horizontal {
                background-color: #bf5af2;
            }
            QSlider#SlideBright::handle:horizontal {
                background-color: #ffd60a;
            }
            QPushButton {
                background-color: #2c2c2e;
                border: 1px solid #3e3e42;
                border-radius: 8px;
                color: #e2e2e7;
                font-weight: bold;
                font-size: 11px;
                padding: 4px 10px;
            }
            QPushButton:hover {
                background-color: #3a3a3c;
                border: 1px solid #4e4e52;
            }
            QPushButton:pressed {
                background-color: #1c1c1e;
            }
            QComboBox {
                background-color: #2c2c2e;
                border: 1px solid #3e3e42;
                border-radius: 8px;
                color: #e2e2e7;
                padding: 4px 8px;
                min-width: 120px;
            }
            QComboBox::drop-down {
                border: 0px;
            }
            QComboBox QAbstractItemView {
                background-color: #1c1c1e;
                border: 1px solid #2c2c30;
                selection-background-color: #0a84ff;
                selection-color: #ffffff;
            }
        """)

    def _status_pill_style(self, state: str) -> str:
        if state == "searching":
            return """
                background-color: #1e1b12;
                color: #ff9f0a;
                border: 1px solid #ff9f0a;
                border-radius: 14px;
                font-weight: bold;
                font-size: 10px;
                letter-spacing: 1px;
            """
        elif state == "usb":
            return """
                background-color: #121e15;
                color: #30d158;
                border: 1px solid #30d158;
                border-radius: 14px;
                font-weight: bold;
                font-size: 10px;
                letter-spacing: 1px;
            """
        elif state == "bt":
            return """
                background-color: #121824;
                color: #0a84ff;
                border: 1px solid #0a84ff;
                border-radius: 14px;
                font-weight: bold;
                font-size: 10px;
                letter-spacing: 1px;
            """
        else: # disconnected
            return """
                background-color: #241212;
                color: #ff453a;
                border: 1px solid #ff453a;
                border-radius: 14px;
                font-weight: bold;
                font-size: 10px;
                letter-spacing: 1px;
            """

    def _battery_bar_style(self, fill_color: str) -> str:
        return f"""
            QProgressBar {{
                background-color: #2c2c30;
                border: 0px;
                border-radius: 4px;
            }}
            QProgressBar::chunk {{
                background-color: {fill_color};
                border-radius: 4px;
            }}
        """

    # ------------------ EVENT HANDLERS ------------------
    
    def _apply_preset(self, r, g, b):
        """Helper to set slider values from color presets."""
        # Stop animated effects if running
        if self.effect_type != "None":
            self.combo_mode.setCurrentText("Static Color")
            
        self.slide_r.setValue(r)
        self.slide_g.setValue(g)
        self.slide_b.setValue(b)
        self._update_color()

    def _on_color_slider_changed(self):
        """Called when Red, Green, or Blue sliders are moved."""
        r = self.slide_r.value()
        g = self.slide_g.value()
        b = self.slide_b.value()
        
        self.lbl_r_val.setText(str(r))
        self.lbl_g_val.setText(str(g))
        self.lbl_b_val.setText(str(b))
        
        # Update HSV sliders
        color = QColor(r, g, b)
        h = color.hue()
        if h != -1:
            self.current_hue = h
        s = round(color.saturation() / 2.55)
        v = round(color.value() / 2.55)
        
        self.slide_s.blockSignals(True)
        self.slide_v.blockSignals(True)
        self.slide_s.setValue(s)
        self.slide_v.setValue(v)
        self.lbl_s_val.setText(f"{s}%")
        self.lbl_v_val.setText(f"{v}%")
        self.slide_s.blockSignals(False)
        self.slide_v.blockSignals(False)
        
        self._update_color()

    def _on_hsv_slider_changed(self):
        """Called when Saturation or Value sliders are moved."""
        s = self.slide_s.value()
        v = self.slide_v.value()
        h = self.current_hue
        
        self.lbl_s_val.setText(f"{s}%")
        self.lbl_v_val.setText(f"{v}%")
        
        # Convert HSV to RGB
        color = QColor.fromHsv(h, round(s * 2.55), round(v * 2.55))
        r, g, b, _ = color.getRgb()
        
        # Update RGB sliders without triggering their valueChanged slots
        self.slide_r.blockSignals(True)
        self.slide_g.blockSignals(True)
        self.slide_b.blockSignals(True)
        self.slide_r.setValue(r)
        self.slide_g.setValue(g)
        self.slide_b.setValue(b)
        self.lbl_r_val.setText(str(r))
        self.lbl_g_val.setText(str(g))
        self.lbl_b_val.setText(str(b))
        self.slide_r.blockSignals(False)
        self.slide_g.blockSignals(False)
        self.slide_b.blockSignals(False)
        
        self._update_color()

    def _open_color_dialog(self):
        """Opens standard OS color dialog."""
        initial_color = QColor(self.slide_r.value(), self.slide_g.value(), self.slide_b.value())
        color = QColorDialog.getColor(initial_color, self, "Select Lightbar Color")
        if color.isValid():
            self._apply_preset(color.red(), color.green(), color.blue())

    def _update_color(self):
        """Applies color to virtual lightbar and physical controller."""
        # If breathing or rainbow is running, they control the color
        if self.effect_type in ("Breathing", "Rainbow"):
            return
            
        r = self.slide_r.value()
        g = self.slide_g.value()
        b = self.slide_b.value()
        
        # Handle hardware blink parameters if in Flash mode
        blink_on = 0
        blink_off = 0
        if self.effect_type == "Flash":
            blink_on = self.slide_f_on.value()
            blink_off = self.slide_f_off.value()
            
        self._set_physical_and_virtual_color(r, g, b, blink_on, blink_off)

    def _set_physical_and_virtual_color(self, r, g, b, blink_on=0, blink_off=0):
        """Updates the physical lightbar color AND the GUI preview box."""
        # Update physical controller
        self.controller.set_lightbar(r, g, b, blink_on, blink_off)
        
        # Update Virtual Lightbar
        color_hex = f"#{r:02x}{g:02x}{b:02x}"
        self.preview_box.setStyleSheet(f"""
            QFrame#PreviewBox {{
                background-color: {color_hex};
                border: 3px solid #ffffff;
                border-radius: 70px;
            }}
        """)
        
        # Update drop shadow glow color
        self.shadow_effect.setColor(QColor(r, g, b))
        


    def _on_rumble_changed(self):
        """Triggers rumble updates when test sliders are adjusted."""
        weak = self.slide_weak.value()
        strong = self.slide_strong.value()
        self.controller.set_rumble(weak, strong)

    def _pulse_rumble(self):
        """Briefly shakes the controller for test feedback."""
        self.slide_weak.setValue(255)
        self.slide_strong.setValue(255)
        self.controller.set_rumble(255, 255)
        
        # Shut off after 500ms
        QTimer.singleShot(500, self._stop_rumble_pulse)

    def _stop_rumble_pulse(self):
        self.slide_weak.setValue(0)
        self.slide_strong.setValue(0)
        self.controller.set_rumble(0, 0)

    # ------------------ EFFECT TIMER ANIMATIONS ------------------
    
    def _on_effect_changed(self, text):
        """Enables/disables UI sliders depending on chosen effect mode."""
        self.anim_timer.stop()
        
        if text == "Static Color":
            self.effect_type = "None"
            self.speed_layout_widget.setVisible(True)
            self.slide_speed.setEnabled(False)
            self.flash_layout_widget.setVisible(False)
            self._enable_color_sliders(True)
            self._update_color()
        elif text == "Smooth Breathing":
            self.effect_type = "Breathing"
            self.speed_layout_widget.setVisible(True)
            self.slide_speed.setEnabled(True)
            self.flash_layout_widget.setVisible(False)
            self._enable_color_sliders(True)  # Breathing fades CURRENT color
            self.anim_step = 0.0
            self.anim_timer.start()
        elif text == "Rainbow Cycle":
            self.effect_type = "Rainbow"
            self.speed_layout_widget.setVisible(True)
            self.slide_speed.setEnabled(True)
            self.flash_layout_widget.setVisible(False)
            self._enable_color_sliders(False) # Rainbow ignores sliders
            self.anim_step = 0.0
            self.anim_timer.start()
        elif text == "Hardware Flash":
            self.effect_type = "Flash"
            self.speed_layout_widget.setVisible(False)
            self.slide_speed.setEnabled(False)
            self.flash_layout_widget.setVisible(True)
            self._enable_color_sliders(True)
            self._update_color()

    def _enable_color_sliders(self, enabled: bool):
        self.slide_r.setEnabled(enabled)
        self.slide_g.setEnabled(enabled)
        self.slide_b.setEnabled(enabled)

    def _on_speed_changed(self, val):
        self.effect_speed = val
        self.lbl_speed_val.setText(str(val))

    def _on_flash_sliders_changed(self):
        if self.effect_type == "Flash":
            self._update_color()

    def _run_effect_step(self):
        """Called every 20ms by anim_timer to write fading/cycling LED reports."""
        if not self.controller.is_connected:
            return
            
        # Speed modifier
        step_increment = (self.effect_speed / 100.0) * 0.05
        self.anim_step += step_increment
        
        if self.effect_type == "Breathing":
            # Current base color from sliders
            base_r = self.slide_r.value()
            base_g = self.slide_g.value()
            base_b = self.slide_b.value()
            
            # Breathing is a sine wave between 0.0 and 1.0
            scalar = (math.sin(self.anim_step) + 1.0) / 2.0
            
            r = int(base_r * scalar)
            g = int(base_g * scalar)
            b = int(base_b * scalar)
            self._set_physical_and_virtual_color(r, g, b)
            
        elif self.effect_type == "Rainbow":
            # Cycle hue
            hue = (self.anim_step / (2 * math.pi)) % 1.0
            color = QColor.fromHsvF(hue, 1.0, 1.0)
            r, g, b, _ = color.getRgb()
            self._set_physical_and_virtual_color(r, g, b)

    # ------------------ SCANNING AND CONNECTIVITY ------------------
    
    def _auto_scan(self):
        """Invoked by scan_timer to check for controller if not connected."""
        if not self.controller.is_connected:
            self.lbl_status_pill.setText("SEARCHING")
            self.lbl_status_pill.setStyleSheet(self._status_pill_style("searching"))
            self.lbl_conn_details.setText("Searching for controllers...")
            self.controller.scan_and_connect()

    def _manual_scan(self):
        """Explicitly re-scans when 'SCAN' button is clicked."""
        self.btn_scan.setEnabled(False)
        self.lbl_conn_details.setText("Scanning HID ports...")
        
        # Stop connections first to ensure clean scan
        self.controller.disconnect_device()
        
        connected = self.controller.scan_and_connect()
        if not connected:
            self.lbl_status_pill.setText("DISCONNECTED")
            self.lbl_status_pill.setStyleSheet(self._status_pill_style("disconnected"))
            self.lbl_conn_details.setText("No DualShock 4 controllers found.")
            
        self.btn_scan.setEnabled(True)

    def _on_connected(self, conn_type):
        """Callback from controller signal when successfully opened."""
        self.btn_scan.setEnabled(True)
        
        if conn_type == "USB":
            self.lbl_status_pill.setText("CONNECTED (USB)")
            self.lbl_status_pill.setStyleSheet(self._status_pill_style("usb"))
            prod_name = self.controller.device_info.get("product_string", "Wireless Controller")
            self.lbl_conn_details.setText(f"{prod_name} opened in USB mode.")
        else:
            self.lbl_status_pill.setText("CONNECTED (BT)")
            self.lbl_status_pill.setStyleSheet(self._status_pill_style("bt"))
            prod_name = self.controller.device_info.get("product_string", "Wireless Controller")
            self.lbl_conn_details.setText(f"{prod_name} opened in Bluetooth mode.")
            
        # Re-apply current slider configuration
        self._on_effect_changed(self.combo_mode.currentText())

    def _on_disconnected(self):
        """Callback from controller signal on device connection loss."""
        self.lbl_status_pill.setText("DISCONNECTED")
        self.lbl_status_pill.setStyleSheet(self._status_pill_style("disconnected"))
        self.lbl_conn_details.setText("Controller disconnected.")
        self.lbl_bat_percent.setText("---")
        self.lbl_bat_status.setText("Checking status...")
        self.bat_bar.setValue(0)
        self.bat_bar.setStyleSheet(self._battery_bar_style("#2c2c30"))

    def _on_battery_changed(self, percent, status):
        """Callback from controller when battery readout changes."""
        self.lbl_bat_percent.setText(f"{percent}%")
        self.lbl_bat_status.setText(status.upper())
        self.bat_bar.setValue(percent)
        
        # Color code battery bar
        if "charging" in status.lower():
            color = "#30d158"  # Green
        elif percent > 50:
            color = "#30d158"  # Green
        elif percent > 20:
            color = "#ff9f0a"  # Orange
        else:
            color = "#ff453a"  # Red
            
        self.bat_bar.setStyleSheet(self._battery_bar_style(color))

    def closeEvent(self, event):
        """Ensure connection threads are cleanly stopped before closing window."""
        self.anim_timer.stop()
        self.scan_timer.stop()
        self.controller.disconnect_device()
        super().closeEvent(event)
