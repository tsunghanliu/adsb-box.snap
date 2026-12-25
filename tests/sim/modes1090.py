#!/usr/bin/env python3
"""1090 MHz Mode-S ADS-B (DF17) frame encoder and 2.4 MSPS UC8 IQ modulator."""

from __future__ import annotations
import math
from typing import Tuple

MODES_CRC_POLY = 0xFFF409
MODES_SAMPLE_RATE = 2_400_000

def modes_crc24(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte << 16
        for _ in range(8):
            crc = ((crc << 1) ^ MODES_CRC_POLY) if (crc & 0x800000) else (crc << 1)
        crc &= 0xFFFFFF
    return crc

def build_df17_frame(icao: int, me_bytes: bytes) -> bytes:
    header = bytes([(17 << 3) | 5, (icao >> 16) & 0xFF, (icao >> 8) & 0xFF, icao & 0xFF])
    payload = header + me_bytes
    return payload + modes_crc24(payload).to_bytes(3, "big")

def encode_adsb_identification(icao: int, callsign: str) -> bytes:
    charset = "#ABCDEFGHIJKLMNOPQRSTUVWXYZ##### ###############0123456789######"
    val = (4 << 3) | 0  # TC=4, CA=0
    for ch in callsign.upper().ljust(8)[:8]:
        idx = charset.find(ch)
        val = (val << 6) | ((idx if idx >= 0 else 32) & 0x3F)
    return build_df17_frame(icao, val.to_bytes(7, "big"))

def _cpr_nl(lat: float) -> int:
    if abs(lat) >= 87.0:
        return 1
    val = 1.0 - (1.0 - math.cos(math.pi / 30.0)) / (math.cos(math.radians(abs(lat))) ** 2)
    return 1 if val <= -1.0 else 59 if val >= 1.0 else int(math.floor(2.0 * math.pi / math.acos(val)))

def _cpr_encode(lat: float, lon: float, odd: int) -> Tuple[int, int]:
    dlat = 360.0 / (60 - odd)
    yz = int(math.floor((1 << 17) * ((lat % dlat) / dlat) + 0.5)) & 0x1FFFF
    rlat = dlat * (math.floor(lat / dlat) + yz / float(1 << 17))
    dlon = 360.0 / max(_cpr_nl(rlat) - odd, 1)
    xz = int(math.floor((1 << 17) * ((lon % dlon) / dlon) + 0.5)) & 0x1FFFF
    return yz, xz

def encode_adsb_position(icao: int, lat: float, lon: float, alt_ft: int, odd: int) -> bytes:
    lat_cpr, lon_cpr = _cpr_encode(lat, lon, odd)
    n = max(0, int(round((alt_ft + 1000) / 25.0)))
    alt12 = (((n >> 4) & 0x7F) << 5) | (1 << 4) | (n & 0x0F)
    me = (11 << 51) | (alt12 << 36) | ((odd & 1) << 34) | (lat_cpr << 17) | lon_cpr
    return build_df17_frame(icao, me.to_bytes(7, "big"))

def encode_adsb_velocity(icao: int, speed_kt: float, heading_deg: float, vrate_fpm: int = 0) -> bytes:
    rad = math.radians(heading_deg)
    ve, vn = speed_kt * math.sin(rad), speed_kt * math.cos(rad)
    ew_dir, ew_vel = (1 if ve < 0 else 0), min(1022, int(round(abs(ve))) + 1)
    ns_dir, ns_vel = (1 if vn < 0 else 0), min(1022, int(round(abs(vn))) + 1)
    vr_sign, vr_val = (1 if vrate_fpm < 0 else 0), min(510, int(round(abs(vrate_fpm) / 64.0)) + 1)
    me = ((19 << 51) | (1 << 48) | (2 << 43) | (ew_dir << 42) | (ew_vel << 32)
          | (ns_dir << 31) | (ns_vel << 21) | (vr_sign << 19) | (vr_val << 10))
    return build_df17_frame(icao, me.to_bytes(7, "big"))

def modulate_modes_frame_uc8(frame: bytes, amplitude: int = 96) -> bytes:
    guard = 24
    n_frame = int(math.ceil((8 + len(frame) * 8) * MODES_SAMPLE_RATE / 1_000_000.0))
    bits = [(b >> s) & 1 for b in frame for s in range(7, -1, -1)]
    out = bytearray([128] * ((guard + n_frame + guard) * 2))
    hi_i = min(255, 128 + amplitude)
    for s in range(n_frame):
        t_us = (s + 0.5) * 1_000_000.0 / MODES_SAMPLE_RATE
        if t_us < 8.0:
            high = (0.0 <= t_us < 0.5) or (1.0 <= t_us < 1.5) or (3.5 <= t_us < 4.0) or (4.5 <= t_us < 5.0)
        else:
            idx = int(t_us - 8.0)
            high = idx < len(bits) and (((t_us - 8.0 - idx) < 0.5) if bits[idx] else ((t_us - 8.0 - idx) >= 0.5))
        if high:
            out[(guard + s) * 2] = hi_i
    return bytes(out)

def generate_1090_iq_loop(
    icao: int = 0x899001, callsign: str = "CI1090", lat: float = 25.0330,
    lon: float = 121.5654, alt_ft: int = 35000, speed_kt: float = 450.0,
    heading_deg: float = 90.0, loop_duration_s: float = 0.25,
) -> bytes:
    frames = [
        encode_adsb_identification(icao, callsign),
        encode_adsb_position(icao, lat, lon, alt_ft, odd=0),
        encode_adsb_position(icao, lat, lon, alt_ft, odd=1),
        encode_adsb_velocity(icao, speed_kt, heading_deg),
    ] * 2
    total = ((int(MODES_SAMPLE_RATE * loop_duration_s) + 255) // 256) * 256
    buf = bytearray(total * 2)
    for i in range(0, len(buf), 2):
        buf[i], buf[i + 1] = 128 + ((i >> 1) & 1), 127 + ((i >> 2) & 1)
    for idx, frame in enumerate(frames):
        mod, off = modulate_modes_frame_uc8(frame), (idx * (total // len(frames)) + 1000) * 2
        buf[off : off + len(mod)] = mod
    return bytes(buf)
