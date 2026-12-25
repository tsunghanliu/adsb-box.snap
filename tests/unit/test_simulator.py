#!/usr/bin/env python3
"""Unit tests for synthetic RF signal generators and virtual USB/IP RTL-SDR server."""

from __future__ import annotations
import os, socket, struct, sys, threading, unittest
from typing import Tuple

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO_ROOT, "tests", "sim"))

import modes1090, rtl2832u, rtl2832u_desc, uat978, usbip_proto  # noqa: E402
from usbip_server import UsbIpRtlSdrServer  # noqa: E402


class TestSignals(unittest.TestCase):
    def test_modes_df17_crc_and_iq_alignment(self) -> None:
        frames = [
            modes1090.encode_adsb_identification(0x899001, "CI1090"),
            modes1090.encode_adsb_position(0x899001, 25.0330, 121.5654, 35000, odd=0),
            modes1090.encode_adsb_position(0x899001, 25.0330, 121.5654, 35000, odd=1),
            modes1090.encode_adsb_velocity(0x899001, 450.0, 90.0),
        ]
        for frame in frames:
            self.assertEqual((len(frame), frame[0] >> 3, modes1090.modes_crc24(frame)), (14, 17, 0))
        iq = modes1090.generate_1090_iq_loop(loop_duration_s=0.05)
        self.assertGreater(len(iq), 100_000)
        self.assertEqual(len(iq) % 512, 0)

    def test_uat_rs_parity_and_iq_alignment(self) -> None:
        payload = uat978.encode_uat_long_downlink(icao=0xA12345, callsign="N978CI")
        self.assertEqual((len(payload), payload[0] >> 3), (34, 1))
        cw = uat978.uat_rs_encode(payload, nroots=14)
        self.assertEqual(len(cw), 48)
        self.assertEqual(uat978.uat_rs_syndromes(cw, nroots=14), [0] * 14)
        iq = uat978.generate_978_iq_loop(loop_duration_s=0.05)
        self.assertGreater(len(iq), 100_000)
        self.assertEqual(len(iq) % 512, 0)


class TestVirtualRtlSdrProtocol(unittest.TestCase):
    def _submit(
        self, sock: socket.socket, seq: int, direction: int, ep: int,
        buf_len: int, setup: bytes = b"\x00" * 8, out_data: bytes = b"",
    ) -> Tuple[int, int, bytes]:
        hdr = struct.pack(
            ">IIIIIIIiii8s", usbip_proto.USBIP_CMD_SUBMIT, seq, 0x00010002,
            direction, ep, 0, buf_len, 0, 0, 0, setup,
        )
        sock.sendall(hdr + out_data)
        ret = usbip_proto.recv_exact(sock, 48)
        assert ret is not None
        cmd, rseq, _, _, _ = usbip_proto.unpack_header(ret)
        status, actual, _, _, _, _ = struct.unpack(">iiiii8s", ret[20:48])
        self.assertEqual((cmd, rseq), (usbip_proto.USBIP_RET_SUBMIT, seq))
        payload = b""
        if direction == usbip_proto.USBIP_DIR_IN and actual > 0:
            data = usbip_proto.recv_exact(sock, actual)
            assert data is not None
            payload = data
        return status, actual, payload

    def test_usbip_enumeration_r820t_and_bulk_stream(self) -> None:
        iq = bytes([128, 128] * 512)
        srv = UsbIpRtlSdrServer(serial="10900001", iq_loop=iq, sample_rate=2_400_000)
        s_host, s_dev = socket.socketpair()
        t = threading.Thread(target=srv.serve_socket, args=(s_dev,), daemon=True)
        t.start()
        try:
            setup = struct.pack("<BBHHH", 0x80, rtl2832u.USB_REQ_GET_DESCRIPTOR, rtl2832u_desc.USB_DT_DEVICE << 8, 0, 18)
            st, length, data = self._submit(s_host, 1, usbip_proto.USBIP_DIR_IN, 0, 18, setup)
            self.assertEqual((st, length, struct.unpack("<HH", data[8:12])), (0, 18, (0x0BDA, 0x2838)))

            setup = struct.pack("<BBHHH", 0x80, rtl2832u.USB_REQ_GET_DESCRIPTOR, (rtl2832u_desc.USB_DT_STRING << 8) | 3, 0x0409, 64)
            st, _, data = self._submit(s_host, 2, usbip_proto.USBIP_DIR_IN, 0, 64, setup)
            self.assertEqual((st, data[2:].decode("utf-16-le")), (0, "10900001"))

            setup_wr = struct.pack("<BBHHH", 0x40, 0, rtl2832u.R820T_I2C_ADDR, (rtl2832u.RTL_BLOCK_IIC << 8) | 0x10, 1)
            self.assertEqual(self._submit(s_host, 3, usbip_proto.USBIP_DIR_OUT, 0, 1, setup_wr, b"\x00")[0], 0)
            setup_rd = struct.pack("<BBHHH", 0xC0, 0, rtl2832u.R820T_I2C_ADDR, rtl2832u.RTL_BLOCK_IIC << 8, 5)
            st, length, data = self._submit(s_host, 4, usbip_proto.USBIP_DIR_IN, 0, 5, setup_rd)
            self.assertEqual((st, length, data[0], data[2]), (0, 5, 0x69, 0x02))

            st, length, data = self._submit(s_host, 5, usbip_proto.USBIP_DIR_IN, 1, 256)
            self.assertEqual((st, length, data), (0, 256, bytes([128, 128] * 128)))
        finally:
            srv.stop()
            s_host.close()
            t.join(timeout=2.0)


if __name__ == "__main__":
    unittest.main()
