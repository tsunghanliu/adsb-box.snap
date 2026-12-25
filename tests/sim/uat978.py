#!/usr/bin/env python3
"""978 MHz UAT Long Downlink RS(48,34) encoder and 2.083334 MSPS CU8 GFSK modulator."""

from __future__ import annotations
import math
from typing import List, Tuple

UAT_SAMPLE_RATE = 2_083_334
UAT_DOWNLINK_SYNC_WORD = 0xEACDDA4E2
UAT_SYNC_BITS = 36
UAT_RS_POLY = 0x187
UAT_RS_FCR = 120

def _gf_tables() -> Tuple[List[int], List[int]]:
    exp, log, x = [0] * 512, [0] * 256, 1
    for i in range(255):
        exp[i] = exp[i + 255] = x
        log[x] = i
        x = ((x << 1) ^ UAT_RS_POLY) if (x & 0x80) else (x << 1)
    return exp, log

_GF_EXP, _GF_LOG = _gf_tables()
_gf_mul = lambda a, b: 0 if (a == 0 or b == 0) else _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]

def uat_rs_encode(data: bytes, nroots: int = 14) -> bytes:
    """Append Reed-Solomon parity bytes matching dump978's fec.cc."""
    gen = [1]
    for i in range(nroots):
        root, nxt = _GF_EXP[(UAT_RS_FCR + i) % 255], [0] * (len(gen) + 1)
        for j, c in enumerate(gen):
            nxt[j] ^= c
            nxt[j + 1] ^= _gf_mul(c, root)
        gen = nxt
    rem = [0] * nroots
    for byte in data:
        fb = byte ^ rem[0]
        rem = rem[1:] + [0]
        if fb:
            for j in range(nroots):
                rem[j] ^= _gf_mul(gen[j + 1], fb)
    return data + bytes(rem)

def uat_rs_syndromes(codeword: bytes, nroots: int = 14) -> List[int]:
    out = []
    for i in range(nroots):
        root, acc = _GF_EXP[(UAT_RS_FCR + i) % 255], 0
        for byte in codeword:
            acc = _gf_mul(acc, root) ^ byte
        out.append(acc)
    return out

def encode_uat_long_downlink(
    icao: int = 0xA12345, callsign: str = "N978CI",
    lat: float = 25.0330, lon: float = 121.5654, alt_ft: int = 5500,
) -> bytes:
    """Build a 34-byte UAT MDB Type 1 (State Vector + Mode Status) payload."""
    p = bytearray(34)
    p[0], p[1:4] = 1 << 3, icao.to_bytes(3, "big")
    lat_raw = int(round(lat / (360.0 / (1 << 24)))) & 0x7FFFFF
    lon_raw = int(round(lon / (360.0 / (1 << 24)))) & 0xFFFFFF
    p[4], p[5] = (lat_raw >> 15) & 0xFF, (lat_raw >> 7) & 0xFF
    p[6] = ((lat_raw & 0x7F) << 1) | ((lon_raw >> 23) & 1)
    p[7], p[8], p[9] = (lon_raw >> 15) & 0xFF, (lon_raw >> 7) & 0xFF, (lon_raw & 0x7F) << 1
    alt_raw = max(1, min(4095, int(round((alt_ft + 1000) / 25.0)) + 1))
    p[10], p[11] = (alt_raw >> 4) & 0xFF, ((alt_raw & 0x0F) << 4) | 8  # NIC=8
    ns_raw, ew_raw = 101, 51  # 100 kt north, 50 kt east
    p[12], p[13] = (ns_raw >> 6) & 0x0F, ((ns_raw & 0x3F) << 2) | ((ew_raw >> 9) & 1)
    p[14], p[15], p[16] = (ew_raw >> 1) & 0xFF, (ew_raw & 1) << 7, 1 << 4
    base40 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ    "
    c = [max(0, base40.find(ch)) for ch in callsign.upper().ljust(8)[:8]]
    p[17:19] = (1 * 1600 + c[0] * 40 + c[1]).to_bytes(2, "big")
    p[19:21] = (c[2] * 1600 + c[3] * 40 + c[4]).to_bytes(2, "big")
    p[21:23] = (c[5] * 1600 + c[6] * 40 + c[7]).to_bytes(2, "big")
    p[23], p[25], p[26] = (2 << 2) | 2, (2 << 6) | (8 << 2) | 2, (1 << 7) | (1 << 1)
    return bytes(p)

def modulate_uat_downlink_cu8(payload_34: bytes, amplitude: int = 96) -> bytes:
    codeword = uat_rs_encode(payload_34, nroots=14)
    bits = [(UAT_DOWNLINK_SYNC_WORD >> s) & 1 for s in range(UAT_SYNC_BITS - 1, -1, -1)]
    bits += [(b >> s) & 1 for b in codeword for s in range(7, -1, -1)]
    dphi, guard = 2.0 * math.pi * 312_500.0 / UAT_SAMPLE_RATE, 64
    out, phi, pos = bytearray([128] * ((guard + len(bits) * 2 + guard) * 2)), 0.0, guard * 2
    for bit in bits:
        for _ in range(2):
            phi += dphi if bit else -dphi
            out[pos] = max(0, min(255, int(round(127.5 + amplitude * math.cos(phi)))))
            out[pos + 1] = max(0, min(255, int(round(127.5 + amplitude * math.sin(phi)))))
            pos += 2
    return bytes(out)

def generate_978_iq_loop(
    icao: int = 0xA12345, callsign: str = "N978CI", lat: float = 25.0330,
    lon: float = 121.5654, alt_ft: int = 5500, loop_duration_s: float = 0.25,
) -> bytes:
    mod = modulate_uat_downlink_cu8(encode_uat_long_downlink(icao, callsign, lat, lon, alt_ft))
    total = ((int(UAT_SAMPLE_RATE * loop_duration_s) + 255) // 256) * 256
    buf = bytearray([128] * (total * 2))
    buf[4000 : 4000 + len(mod)] = buf[total : total + len(mod)] = mod
    return bytes(buf)
