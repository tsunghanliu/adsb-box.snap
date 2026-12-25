#!/usr/bin/env python3
"""Linux kernel USB/IP wire PDU framing and cyclic IQ ring buffer helpers."""

from __future__ import annotations
import socket, struct
from typing import Optional, Tuple

USBIP_CMD_SUBMIT, USBIP_CMD_UNLINK = 0x00000001, 0x00000002
USBIP_RET_SUBMIT, USBIP_RET_UNLINK = 0x00000003, 0x00000004
USBIP_DIR_OUT, USBIP_DIR_IN, USB_SPEED_HIGH = 0, 1, 3


def recv_exact(sock: socket.socket, n: int) -> Optional[bytes]:
    buf = bytearray()
    while len(buf) < n:
        try:
            chunk = sock.recv(n - len(buf))
        except OSError:
            return None
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def unpack_header(hdr: bytes) -> Tuple[int, int, int, int, int]:
    return struct.unpack(">IIIII", hdr[:20])


def unpack_submit(hdr: bytes) -> Tuple[int, int, bytes]:
    flags, buf_len, _, _, _, setup = struct.unpack(">IIiii8s", hdr[20:48])
    return flags, buf_len, setup


def pack_ret_submit(seqnum: int, status: int, actual_length: int, payload: bytes = b"") -> bytes:
    hdr = struct.pack(
        ">IIIIIiiiii8s", USBIP_RET_SUBMIT, seqnum, 0, 0, 0,
        status, actual_length, 0, 0, 0, b"\x00" * 8,
    )
    return hdr + payload


def pack_ret_unlink(seqnum: int, status: int) -> bytes:
    return struct.pack(">IIIIIi24s", USBIP_RET_UNLINK, seqnum, 0, 0, 0, status, b"\x00" * 24)


class CyclicIqStream:
    """Slices arbitrary lengths from a pre-built IQ loop buffer."""

    def __init__(self, iq_loop: bytes) -> None:
        self._loop, self._pos = iq_loop, 0

    def read(self, length: int) -> bytes:
        loop, n = self._loop, len(self._loop)
        if not length or not n:
            return b""
        if self._pos + length <= n:
            out = loop[self._pos : self._pos + length]
            self._pos = (self._pos + length) % n
            return out
        out_buf, rem, pos = bytearray(), length, self._pos
        while rem > 0:
            take = min(rem, n - pos)
            out_buf.extend(loop[pos : pos + take])
            pos, rem = (pos + take) % n, rem - take
        self._pos = pos
        return bytes(out_buf)
