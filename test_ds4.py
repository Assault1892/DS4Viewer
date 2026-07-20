import sys
import time
import zlib
import hid

# Vendor and Product IDs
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

def send_led_usb(device, r, g, b, blink_on=0, blink_off=0):
    """Sends output report for USB connection (Report ID 0x05)."""
    # 32 bytes total including report ID
    report = bytearray(32)
    report[0] = 0x05
    report[1] = 0x07  # Enable motor (0x01) + LED (0x02) + Blink (0x04)
    report[2] = 0x00
    report[3] = 0x00
    report[4] = 0x00  # Weak rumble
    report[5] = 0x00  # Strong rumble
    report[6] = r
    report[7] = g
    report[8] = b
    report[9] = blink_on
    report[10] = blink_off
    # bytes 11-31 are 0
    device.write(report)
    print(f"Sent USB (0x05) color report: R={r} G={g} B={b}")

def send_led_bt(device, r, g, b, blink_on=0, blink_off=0):
    """Sends output report for Bluetooth connection (Report ID 0x11)."""
    # 78 bytes total: 74 bytes data + 4 bytes CRC
    report = bytearray(78)
    report[0] = 0x11
    report[1] = 0xC0  # HID + CRC flags
    report[2] = 0x00
    report[3] = 0x07  # Enable flags: motor (0x01) + LED (0x02) + Blink (0x04)
    report[4] = 0x00
    report[5] = 0x00
    report[6] = 0x00  # Weak rumble
    report[7] = 0x00  # Strong rumble
    report[8] = r
    report[9] = g
    report[10] = b
    report[11] = blink_on
    report[12] = blink_off
    # bytes 13-73 are 0
    
    # Calculate CRC32 over bytes 0-73 and append to bytes 74-77
    crc = calculate_crc32(bytes(report[:74]))
    report[74:78] = crc
    
    device.write(report)
    print(f"Sent Bluetooth (0x11) color report: R={r} G={g} B={b}")

def main():
    print("Scanning for DualShock 4 controllers...")
    devices = hid.enumerate()
    ds4_devices = []
    
    for d in devices:
        if d['vendor_id'] == VENDOR_ID and d['product_id'] in PRODUCT_IDS:
            ds4_devices.append(d)
            
    if not ds4_devices:
        print("No DualShock 4 controllers detected via HID.")
        print("\nAll connected HID devices:")
        for d in devices[:15]:
            print(f"VID: 0x{d['vendor_id']:04x}, PID: 0x{d['product_id']:04x}, Path: {d['path']}, BusType: {d.get('bus_type')}, Man: {d.get('manufacturer_string')}, Prod: {d.get('product_string')}")
        return

    print(f"\nFound {len(ds4_devices)} DualShock 4 controller(s):")
    for idx, d in enumerate(ds4_devices):
        prod_name = PRODUCT_IDS[d['product_id']]
        bus_type_str = "USB" if d.get('bus_type') == 1 else "Bluetooth" if d.get('bus_type') == 2 else "Unknown"
        print(f"[{idx}] {prod_name}")
        print(f"    Path: {d['path']}")
        print(f"    Bus Type: {bus_type_str} ({d.get('bus_type')})")
        print(f"    Manufacturer: {d.get('manufacturer_string')}")
        print(f"    Product: {d.get('product_string')}")
        print(f"    Interface Number: {d.get('interface_number')}")

    # Select device
    if len(ds4_devices) == 1:
        choice = 0
    else:
        try:
            choice = int(input(f"\nSelect controller index (0-{len(ds4_devices)-1}): "))
        except (ValueError, IndexError):
            print("Invalid selection.")
            return

    dev_info = ds4_devices[choice]
    
    print(f"\nOpening controller at path {dev_info['path']}...")
    try:
        dev = hid.device()
        dev.open_path(dev_info['path'])
        dev.set_nonblocking(True)
        print("Successfully opened device!")
        
        # Request Feature Report 0x02 (calibration data) to activate touchpad/IMU data streaming
        try:
            feat = dev.get_feature_report(0x02, 64)
            print(f"Requested Feature Report 0x02 (length={len(feat)} bytes)")
        except Exception as feat_err:
            print(f"Warning: Could not request Feature Report 0x02: {feat_err}")
    except Exception as e:
        print(f"Failed to open device: {e}")
        return

    # Determine connection type
    bus_type = dev_info.get('bus_type', 0)
    if bus_type == 1:
        conn_type = "USB"
    elif bus_type == 2:
        conn_type = "BT"
    else:
        # Heuristic check
        path_str = str(dev_info['path']).lower()
        if "bluetooth" in path_str or "bt" in path_str or dev_info.get('interface_number') == -1:
            conn_type = "BT"
        else:
            conn_type = "USB"

    print(f"Assumed connection type: {conn_type}")
    
    try:
        # Set lightbar to default blue
        if conn_type == "USB":
            send_led_usb(dev, 0, 0, 255)
        else:
            send_led_bt(dev, 0, 0, 255)
            
        print("\nReading input reports for 6 seconds. Please slide your finger on the Touchpad...")
        start_time = time.time()
        while time.time() - start_time < 6.0:
            try:
                data = dev.read(64, timeout_ms=10)
                if data:
                    offset = 2 if data[0] == 0x11 else 0
                    
                    # Touchpad reports start at index 34 (+2 for BT 0x11)
                    tp_offset = 34 + offset
                    if len(data) >= (tp_offset + 9):
                        # Finger 0
                        f0_contact = data[tp_offset + 1]
                        f0_active = (f0_contact & 0x80) == 0
                        f0_x = ((data[tp_offset + 3] & 0x0F) << 8) | data[tp_offset + 2]
                        f0_y = (data[tp_offset + 4] << 4) | ((data[tp_offset + 3] >> 4) & 0x0F)
                        
                        # Finger 1
                        f1_contact = data[tp_offset + 5]
                        f1_active = (f1_contact & 0x80) == 0
                        f1_x = ((data[tp_offset + 7] & 0x0F) << 8) | data[tp_offset + 6]
                        f1_y = (data[tp_offset + 8] << 4) | ((data[tp_offset + 7] >> 4) & 0x0F)
                        
                        tp_str = []
                        if f0_active:
                            tp_str.append(f"Finger 0: ({f0_x}, {f0_y})")
                        if f1_active:
                            tp_str.append(f"Finger 1: ({f1_x}, {f1_y})")
                            
                        if tp_str:
                            print(f"Touchpad -> {', '.join(tp_str)}")
            except Exception as read_err:
                print(f"Read error: {read_err}")
                break
                
        # Turn LED off
        print("\nTurning off lightbar...")
        if conn_type == "USB":
            send_led_usb(dev, 0, 0, 0)
        else:
            send_led_bt(dev, 0, 0, 0)
            
    finally:
        dev.close()
        print("\nDevice closed.")

if __name__ == "__main__":
    main()
