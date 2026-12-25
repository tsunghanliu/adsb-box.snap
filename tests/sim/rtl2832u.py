#!/usr/bin/env python3
"""EP0 USB standard and RTL2832U/R820T vendor control transfer handler."""

from __future__ import annotations
import errno, struct
from typing import Dict, Tuple
from rtl2832u_desc import (
    USB_DT_CONFIG, USB_DT_DEVICE, USB_DT_QUALIFIER, USB_DT_STRING,
    build_descriptors, build_rtl2832_eeprom,
)

USB_REQ_GET_STATUS, USB_REQ_CLEAR_FEATURE, USB_REQ_SET_FEATURE = 0x00, 0x01, 0x03
USB_REQ_GET_DESCRIPTOR, USB_REQ_GET_CONFIG, USB_REQ_SET_CONFIG = 0x06, 0x08, 0x09
USB_REQ_GET_INTERFACE, USB_REQ_SET_INTERFACE = 0x0A, 0x0B

RTL_BLOCK_IIC = 6
R820T_I2C_ADDR = 0x34
EEPROM_I2C_ADDR = 0xA0


class Rtl2832uControlModel:
    """Emulates USB enumeration, RTL2832U registers, EEPROM, and R820T I2C tuner."""

    def __init__(self, serial: str, manufacturer: str = "Realtek", product: str = "RTL2838UHIDIR") -> None:
        self.serial = serial
        self.configured_value = 0
        self.regs: Dict[Tuple[int, int], int] = {}
        self.i2c_ptr: Dict[int, int] = {}
        self.eeprom = build_rtl2832_eeprom(manufacturer, product, serial)
        self.descs = build_descriptors(manufacturer, product, serial)
        # Raw pre-bitrev R820T registers: 0x00=0x69 chip ID, 0x02=0x02 (bitrev 0x40 PLL lock),
        # 0x04=0x80 (bitrev 0x01 filter calibration code).
        self.r820t_regs = bytearray(32)
        self.r820t_regs[0], self.r820t_regs[2], self.r820t_regs[4] = 0x69, 0x02, 0x80

    def handle_control(self, setup: bytes, out_data: bytes) -> Tuple[int, bytes]:
        bm_req, b_req, w_val, w_idx, w_len = struct.unpack("<BBHHH", setup)
        req_type, is_in = (bm_req >> 5) & 0x03, bool(bm_req & 0x80)
        if req_type == 0:
            return self._handle_standard(b_req, w_val, w_len, is_in)
        if req_type == 2:
            return self._handle_vendor(w_val, w_idx, w_len, is_in, out_data)
        return (-errno.EPIPE, b"")

    def _handle_standard(self, b_req: int, w_val: int, w_len: int, is_in: bool) -> Tuple[int, bytes]:
        if b_req == USB_REQ_GET_DESCRIPTOR and is_in:
            dt, idx = (w_val >> 8) & 0xFF, w_val & 0xFF
            by_type = {
                USB_DT_DEVICE: self.descs["device"],
                USB_DT_CONFIG: self.descs["config"],
                USB_DT_QUALIFIER: self.descs["qualifier"],
            }
            if dt in by_type:
                return (0, by_type[dt][:w_len])  # type: ignore[index]
            strings = self.descs["strings"]
            if dt == USB_DT_STRING and idx in strings:  # type: ignore[operator]
                return (0, strings[idx][:w_len])  # type: ignore[index]
            return (-errno.EPIPE, b"")
        if b_req == USB_REQ_SET_CONFIG:
            self.configured_value = w_val & 0xFF
            return (0, b"")
        if b_req == USB_REQ_GET_CONFIG and is_in:
            return (0, bytes([self.configured_value])[:w_len])
        if b_req in (USB_REQ_SET_INTERFACE, USB_REQ_CLEAR_FEATURE, USB_REQ_SET_FEATURE):
            return (0, b"")
        if b_req == USB_REQ_GET_INTERFACE and is_in:
            return (0, b"\x00"[:w_len])
        if b_req == USB_REQ_GET_STATUS and is_in:
            return (0, b"\x00\x00"[:w_len])
        return (-errno.EPIPE, b"")

    def _handle_vendor(self, w_val: int, w_idx: int, w_len: int, is_in: bool, out_data: bytes) -> Tuple[int, bytes]:
        block = (w_idx >> 8) & 0xFF
        if block == RTL_BLOCK_IIC:
            addr = w_val & 0xFF
            if not is_in:
                if out_data:
                    reg = out_data[0]
                    self.i2c_ptr[addr] = reg
                    if addr == R820T_I2C_ADDR:
                        for i, v in enumerate(out_data[1:]):
                            if 5 <= reg + i < len(self.r820t_regs):
                                self.r820t_regs[reg + i] = v
                return (0, b"")
            reg = self.i2c_ptr.get(addr, 0)
            if addr == R820T_I2C_ADDR:
                return (0, bytes(self.r820t_regs[reg + i] if reg + i < len(self.r820t_regs) else 0 for i in range(w_len)))
            if addr == EEPROM_I2C_ADDR:
                self.i2c_ptr[addr] = (reg + w_len) % len(self.eeprom)
                return (0, bytes(self.eeprom[(reg + i) % len(self.eeprom)] for i in range(w_len)))
            return (0, bytes(w_len))
        if not is_in:
            for i, v in enumerate(out_data):
                self.regs[(block, (w_val + i) & 0xFFFF)] = v
            return (0, b"")
        return (0, bytes(self.regs.get((block, (w_val + i) & 0xFFFF), 0) for i in range(w_len)))
