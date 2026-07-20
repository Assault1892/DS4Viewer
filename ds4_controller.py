import zlib
import time
from PySide6.QtCore import QObject, Signal, QThread, QMutex, QMutexLocker
import hid

VENDOR_ID = 0x054c
PRODUCT_IDS = {
    0x05c4: "DualShock 4 (Gen 1)",
    0x09cc: "DualShock 4 (Gen 2 Slim/Pro)"
}

def calculate_crc32(data: bytes) -> bytes:
    """Calculates DS4 Bluetooth CRC32 seeded with 0xA2."""
    crc = zlib.crc32(bytes([0xA2]))
    crc = zlib.crc32(data, crc)
    return (crc & 0xFFFFFFFF).to_bytes(4, byteorder='little')

class DS4ReadThread(QThread):
    """Background thread to read HID input reports without blocking the GUI."""
    battery_changed = Signal(int, str)  # percent, status
    inputs_changed = Signal(dict)
    disconnected = Signal()

    def __init__(self, device, conn_type, parent=None):
        super().__init__(parent)
        self.device = device
        self.conn_type = conn_type
        self.running = True

    def run(self):
        last_battery_percent = -1
        last_battery_status = ""
        
        while self.running:
            try:
                # Read 64 bytes with 20ms timeout
                data = self.device.read(64, timeout_ms=20)
                if not data:
                    continue
                
                # Check for disconnection / invalid report
                if len(data) == 0:
                    self.disconnected.emit()
                    break

                # Determine payload shift (BT report 0x11 is shifted by 2 bytes)
                offset = 2 if data[0] == 0x11 else 0
                
                # 1. Parse Battery (Byte index 30 for USB, 32 for BT 0x11)
                battery_offset = 32 if data[0] == 0x11 else 30
                if len(data) > battery_offset:
                    byte_val = data[battery_offset]
                    capacity_code = byte_val & 0x0F
                    charging = bool((byte_val >> 4) & 0x01)
                    
                    if charging:
                        # 11 and 15 represents fully charged/connected, sometimes 10-14 is charging
                        if capacity_code >= 11:
                            percent = 100
                            status = "Fully Charged"
                        else:
                            percent = min(capacity_code * 10, 100)
                            status = "Charging"
                    else:
                        percent = min(int(capacity_code * 12.5), 100)
                        status = "Discharging"
                        
                    if percent != last_battery_percent or status != last_battery_status:
                        last_battery_percent = percent
                        last_battery_status = status
                        self.battery_changed.emit(percent, status)

                # 2. Parse Controls (Sticks, Buttons)
                if len(data) >= (8 + offset):
                    lx = data[1 + offset]
                    ly = data[2 + offset]
                    rx = data[3 + offset]
                    ry = data[4 + offset]
                    btn1 = data[5 + offset]
                    btn2 = data[6 + offset]
                    btn3 = data[7 + offset]
                    l2_val = data[8 + offset] if len(data) > (8 + offset) else 0
                    r2_val = data[9 + offset] if len(data) > (9 + offset) else 0
                    
                    # Parse touchpad data
                    # Touchpad reports start at index 34 (+2 for BT 0x11)
                    tp_offset = 34 + offset
                    touch_active = False
                    touch_x = 0.0
                    touch_y = 0.0
                    
                    if len(data) >= (tp_offset + 9):
                        f0_contact = data[tp_offset + 1]
                        f0_active = (f0_contact & 0x80) == 0
                        if f0_active:
                            # 12-bit coordinates
                            f0_x = ((data[tp_offset + 3] & 0x0F) << 8) | data[tp_offset + 2]
                            f0_y = (data[tp_offset + 4] << 4) | ((data[tp_offset + 3] >> 4) & 0x0F)
                            
                            touch_active = True
                            # Map X to 0..1919 and Y to 0..942 -> normalise to -1.0 to 1.0
                            touch_x = (f0_x / 1919.0) * 2.0 - 1.0
                            touch_y = -((f0_y / 942.0) * 2.0 - 1.0)  # Invert Y for UI drawing
                    
                    # Decode D-pad (lower 4 bits of btn1)
                    dpad_code = btn1 & 0x0F
                    dpad_map = {
                        0: (0, 1),    # Up
                        1: (1, 1),    # Up-Right
                        2: (1, 0),    # Right
                        3: (1, -1),   # Down-Right
                        4: (0, -1),   # Down
                        5: (-1, -1),  # Down-Left
                        6: (-1, 0),   # Left
                        7: (-1, 1),   # Up-Left
                        8: (0, 0)     # Released
                    }
                    dpad = dpad_map.get(dpad_code, (0, 0))

                    # Normalize sticks to float -1.0 to 1.0
                    left_stick = ((lx - 128) / 128.0, -(ly - 128) / 128.0)
                    right_stick = ((rx - 128) / 128.0, -(ry - 128) / 128.0)
                    
                    inputs = {
                        "left_stick": left_stick,
                        "right_stick": right_stick,
                        "dpad": dpad,
                        "square": bool(btn1 & 0x10),
                        "cross": bool(btn1 & 0x20),
                        "circle": bool(btn1 & 0x40),
                        "triangle": bool(btn1 & 0x80),
                        "l1": bool(btn2 & 0x01),
                        "r1": bool(btn2 & 0x02),
                        "l2_digital": bool(btn2 & 0x04),
                        "r2_digital": bool(btn2 & 0x08),
                        "share": bool(btn2 & 0x10),
                        "options": bool(btn2 & 0x20),
                        "l3": bool(btn2 & 0x40),
                        "r3": bool(btn2 & 0x80),
                        "ps": bool(btn3 & 0x01),
                        "touch_click": bool(btn3 & 0x02),
                        "l2_analog": l2_val / 255.0,
                        "r2_analog": r2_val / 255.0,
                        "touch_active": touch_active,
                        "touch_x": touch_x,
                        "touch_y": touch_y
                    }
                    self.inputs_changed.emit(inputs)
                    
            except IOError:
                # Device read failed (disconnected)
                self.disconnected.emit()
                break
            except Exception as e:
                # Other unexpected failures
                print(f"Error in read thread: {e}")
                time.sleep(0.1)

    def stop(self):
        self.running = False


class DS4Controller(QObject):
    """Coordinates connections to the DS4 controller and handles LED / Rumble writes."""
    connected = Signal(str)      # connection type: "USB" or "Bluetooth"
    disconnected = Signal()
    battery_changed = Signal(int, str)  # percent, status
    inputs_changed = Signal(dict)
    error_occurred = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.device = None
        self.device_info = None
        self.conn_type = "USB"
        self.read_thread = None
        self.write_mutex = QMutex()
        self.is_connected = False
        
        # Keep track of active settings to prevent redundant writes
        self.current_r = 0
        self.current_g = 0
        self.current_b = 0
        self.current_blink_on = 0
        self.current_blink_off = 0
        self.current_weak_rumble = 0
        self.current_strong_rumble = 0

    def scan_and_connect(self) -> bool:
        """Scans for connected DS4 controllers. Returns True if successfully connected."""
        if self.is_connected:
            return True
            
        try:
            devices = hid.enumerate()
            ds4_device_info = None
            
            # Look for matching VID/PID
            for d in devices:
                if d['vendor_id'] == VENDOR_ID and d['product_id'] in PRODUCT_IDS:
                    ds4_device_info = d
                    break
                    
            if not ds4_device_info:
                return False

            self.device_info = ds4_device_info
            
            # Open device
            self.device = hid.device()
            self.device.open_path(ds4_device_info['path'])
            self.device.set_nonblocking(True)
            
            # Request Feature Report 0x02 to activate touchpad/IMU data streaming
            try:
                self.device.get_feature_report(0x02, 64)
            except Exception:
                pass
            
            # Determine connection type
            bus_type = ds4_device_info.get('bus_type', 0)
            if bus_type == 1:
                self.conn_type = "USB"
            elif bus_type == 2:
                self.conn_type = "BT"
            else:
                # Fallback heuristics
                path_str = str(ds4_device_info['path']).lower()
                if "bluetooth" in path_str or "bt" in path_str or ds4_device_info.get('interface_number', -1) == -1:
                    self.conn_type = "BT"
                else:
                    self.conn_type = "USB"
                    
            self.is_connected = True
            self.connected.emit(self.conn_type)
            
            # Start background read loop
            self.read_thread = DS4ReadThread(self.device, self.conn_type)
            self.read_thread.battery_changed.connect(self.battery_changed.emit)
            self.read_thread.inputs_changed.connect(self.inputs_changed.emit)
            self.read_thread.disconnected.connect(self._handle_disconnection)
            self.read_thread.start()
            
            # Apply default state (turn on LED to default blue, clear rumbles)
            self.set_lightbar(0, 0, 255)
            
            return True
            
        except Exception as e:
            self.error_occurred.emit(str(e))
            self.disconnect_device()
            return False

    def _handle_disconnection(self):
        """Called internally when read thread detects device failure."""
        self.disconnect_device()
        self.disconnected.emit()

    def disconnect_device(self):
        """Cleanly stops threads and closes the HID device descriptor."""
        self.is_connected = False
        
        if self.read_thread:
            self.read_thread.stop()
            self.read_thread.wait(500)
            self.read_thread = None
            
        with QMutexLocker(self.write_mutex):
            if self.device:
                try:
                    # Reset LED and rumble before closing
                    self._send_led_report_raw(0, 0, 0, 0, 0, 0, 0)
                    self.device.close()
                except Exception:
                    pass
                self.device = None
        self.device_info = None

    def set_lightbar(self, r: int, g: int, b: int, blink_on: int = 0, blink_off: int = 0):
        """Sets the LED color and hardware flashing."""
        self.current_r = r
        self.current_g = g
        self.current_b = b
        self.current_blink_on = blink_on
        self.current_blink_off = blink_off
        self._update_controller()

    def set_rumble(self, weak: int, strong: int):
        """Sets the weak and strong vibration levels (0-255)."""
        self.current_weak_rumble = weak
        self.current_strong_rumble = strong
        self._update_controller()

    def _update_controller(self):
        """Writes current LED and rumble values to the hardware."""
        if not self.is_connected or not self.device:
            return
            
        with QMutexLocker(self.write_mutex):
            try:
                self._send_led_report_raw(
                    self.current_r, self.current_g, self.current_b,
                    self.current_blink_on, self.current_blink_off,
                    self.current_weak_rumble, self.current_strong_rumble
                )
            except IOError as e:
                print(f"Write failed: {e}")
                self._handle_disconnection()
            except Exception as e:
                self.error_occurred.emit(f"Write error: {e}")

    def _send_led_report_raw(self, r, g, b, blink_on, blink_off, weak, strong):
        """Constructs and writes the raw HID packet based on USB/BT connection."""
        if not self.device:
            return
            
        if self.conn_type == "USB":
            report = bytearray(32)
            report[0] = 0x05
            report[1] = 0x07  # Enable motor (0x01) + LED (0x02) + Blink (0x04)
            report[2] = 0x00
            report[3] = 0x00
            report[4] = weak
            report[5] = strong
            report[6] = r
            report[7] = g
            report[8] = b
            report[9] = blink_on
            report[10] = blink_off
            self.device.write(report)
        else:
            # Bluetooth Report 0x11
            report = bytearray(78)
            report[0] = 0x11
            report[1] = 0xC0  # HID + CRC flags
            report[2] = 0x00
            report[3] = 0x07  # Enable flags: motor (0x01) + LED (0x02) + Blink (0x04)
            report[4] = 0x00
            report[5] = 0x00
            report[6] = weak
            report[7] = strong
            report[8] = r
            report[9] = g
            report[10] = b
            report[11] = blink_on
            report[12] = blink_off
            
            # Append CRC32
            crc = calculate_crc32(bytes(report[:74]))
            report[74:78] = crc
            self.device.write(report)
