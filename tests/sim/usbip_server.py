#!/usr/bin/env python3
"""USB/IP server with immediate EP0 handling and paced Bulk IN IQ streaming."""

from __future__ import annotations
import collections, errno, socket, struct, threading, time
from typing import Deque, Tuple
from rtl2832u import Rtl2832uControlModel
from usbip_proto import (
    USBIP_CMD_SUBMIT, USBIP_CMD_UNLINK, USBIP_DIR_IN, USBIP_DIR_OUT,
    CyclicIqStream, pack_ret_submit, pack_ret_unlink, recv_exact, unpack_header, unpack_submit,
)


class UsbIpRtlSdrServer:
    """Serves USB/IP PDUs for one virtual RTL-SDR over a kernel-attached socket."""

    def __init__(self, serial: str, iq_loop: bytes, sample_rate: int) -> None:
        self.model = Rtl2832uControlModel(serial=serial)
        self.serial, self.sample_rate = serial, sample_rate
        self._iq = CyclicIqStream(iq_loop)
        self._cv = threading.Condition()
        self._pending_bulk: Deque[Tuple[int, int]] = collections.deque()
        self._stop = threading.Event()

    def serve_socket(self, sock: socket.socket) -> None:
        tx_lock = threading.Lock()
        self._stop.clear()

        def send_all(data: bytes) -> bool:
            try:
                with tx_lock:
                    sock.sendall(data)
                return True
            except OSError:
                return False

        def bulk_worker() -> None:
            rate_bps, deadline = float(self.sample_rate * 2), time.monotonic()
            while not self._stop.is_set():
                with self._cv:
                    while not self._pending_bulk and not self._stop.is_set():
                        self._cv.wait(timeout=0.05)
                    if self._stop.is_set():
                        return
                    seq, length = self._pending_bulk.popleft()
                deadline = max(deadline, time.monotonic() - 0.1) + length / rate_bps
                while not self._stop.is_set() and (rem := deadline - time.monotonic()) > 0:
                    time.sleep(min(rem, 0.005))
                if self._stop.is_set() or not send_all(pack_ret_submit(seq, 0, length, self._iq.read(length))):
                    self._stop.set()
                    return

        worker = threading.Thread(target=bulk_worker, daemon=True, name=f"bulk-{self.serial}")
        worker.start()
        try:
            while not self._stop.is_set():
                hdr = recv_exact(sock, 48)
                if hdr is None:
                    break
                cmd, seq, _, direction, ep = unpack_header(hdr)
                if cmd == USBIP_CMD_SUBMIT:
                    _, buf_len, setup = unpack_submit(hdr)
                    out_data = recv_exact(sock, buf_len) if (direction == USBIP_DIR_OUT and buf_len) else b""
                    if out_data is None:
                        break
                    if ep == 0:
                        st, resp = self.model.handle_control(setup, out_data)
                        pkt = pack_ret_submit(seq, st, len(resp), resp) if direction == USBIP_DIR_IN else pack_ret_submit(seq, st, len(out_data) if st == 0 else 0)
                        if not send_all(pkt):
                            break
                    elif ep == 1 and direction == USBIP_DIR_IN:
                        with self._cv:
                            self._pending_bulk.append((seq, buf_len))
                            self._cv.notify()
                    elif not send_all(pack_ret_submit(seq, -errno.EPIPE, 0)):
                        break
                elif cmd == USBIP_CMD_UNLINK:
                    (target,) = struct.unpack(">I", hdr[20:24])
                    with self._cv:
                        before = len(self._pending_bulk)
                        self._pending_bulk = collections.deque(u for u in self._pending_bulk if u[0] != target)
                        removed = len(self._pending_bulk) != before
                    if not send_all(pack_ret_unlink(seq, -errno.ECONNRESET if removed else 0)):
                        break
                else:
                    break
        finally:
            self.stop()
            sock.close()
            worker.join(timeout=2.0)

    def stop(self) -> None:
        self._stop.set()
        with self._cv:
            self._pending_bulk.clear()
            self._cv.notify_all()
