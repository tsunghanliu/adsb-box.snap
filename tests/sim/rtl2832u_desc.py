#!/usr/bin/env python3
"""USB 2.0 descriptors and EEPROM image builder for an RTL2838UHIDIR dongle."""

from __future__ import annotations
import struct
from typing import Dict

USB_DT_DEVICE, USB_DT_CONFIG, USB_DT_STRING = 0x01, 0x02, 0x03
USB_DT_INTERFACE, USB_DT_ENDPOINT, USB_DT_QUALIFIER = 0x04, 0x05, 0x06

RTL_VID = 0x0BDA
RTL_PID = 0x2838


def usb_string_descriptor(text: str) -> bytes:
    enc = text.encode("utf-16-le")
    return bytes([2 + len(enc), USB_DT_STRING]) + enc


def build_rtl2832_eeprom(manufacturer: str, product: str, serial: str) -> bytes:
    """Build a 256-byte RTL2832U I2C EEPROM image."""
    buf = bytearray(256)
    buf[0:9] = bytes([0x28, 0x32, RTL_VID & 0xFF, RTL_VID >> 8, RTL_PID & 0xFF, RTL_PID >> 8, 0, 2, 2])
    pos = 9
    for text in (manufacturer, product, serial):
        desc = usb_string_descriptor(text)
        if pos + len(desc) <= 256:
            buf[pos : pos + len(desc)] = desc
            pos += len(desc)
    return bytes(buf)


def build_descriptors(manufacturer: str, product: str, serial: str) -> Dict[str, object]:
    """Return USB 2.0 High-Speed device, qualifier, config, and string descriptors."""
    dev_desc = struct.pack(
        "<BBHBBBBHHHBBBB", 18, USB_DT_DEVICE, 0x0200, 0, 0, 0, 64,
        RTL_VID, RTL_PID, 0x0100, 1, 2, 3, 1,
    )
    qual_desc = struct.pack("<BBHBBBBBB", 10, USB_DT_QUALIFIER, 0x0200, 0, 0, 0, 64, 1, 0)
    # Configuration (9) + Interface 0 (9) + Bulk IN EP 0x81 wMaxPacketSize=512 (7) = 25 bytes
    cfg_desc = (
        struct.pack("<BBHBBBBB", 9, USB_DT_CONFIG, 25, 1, 1, 0, 0x80, 250)
        + struct.pack("<BBBBBBBBB", 9, USB_DT_INTERFACE, 0, 0, 1, 0xFF, 0xFF, 0xFF, 0)
        + struct.pack("<BBBBHB", 7, USB_DT_ENDPOINT, 0x81, 0x02, 512, 0)
    )
    str_descs = {
        0: struct.pack("<BBH", 4, USB_DT_STRING, 0x0409),
        1: usb_string_descriptor(manufacturer),
        2: usb_string_descriptor(product),
        3: usb_string_descriptor(serial),
    }
    return {"device": dev_desc, "qualifier": qual_desc, "config": cfg_desc, "strings": str_descs}
