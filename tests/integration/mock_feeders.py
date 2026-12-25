#!/usr/bin/env python3
"""Local loopback TCP mock endpoints for safely testing ADS-B feeders in CI."""

from __future__ import annotations
import argparse, json, os, signal, socket, sys, threading, time
from typing import Dict

def contains_beast_icao(buf: bytes, icao_hex: str) -> bool:
    """Return True if `buf` contains a Beast Mode-S long frame (0x1a 0x33) for `icao_hex`."""
    icao_bytes, i, n = bytes.fromhex(icao_hex), 0, len(buf)
    while i + 2 < n:
        if buf[i] == 0x1A and buf[i + 1] == 0x33:
            frame, j = bytearray(), i + 2
            while j < n and len(frame) < 21:
                if buf[j] == 0x1A:
                    if j + 1 >= n or buf[j + 1] != 0x1A:
                        break
                    j += 1
                frame.append(buf[j])
                j += 1
            if len(frame) == 21 and frame[8:11] == icao_bytes:
                return True
        i += 1
    return False

class MockEndpoint:
    def __init__(self, name: str, port: int, icao_hex: str, state: Dict[str, dict], lock: threading.Lock, status_file: str) -> None:
        self.name, self.icao_hex, self.state, self.lock, self.status_file = name, icao_hex, state, lock, status_file
        self.stop_ev, self.sock = threading.Event(), socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", port))
        self.sock.listen(8)
        self.sock.settimeout(0.5)
        self.state[name] = {"port": port, "connections": 0, "bytes_received": 0, "saw_icao": False}

    def flush(self) -> None:
        tmp = self.status_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.state, fh, indent=2)
        os.replace(tmp, self.status_file)

    def _handle_client(self, conn: socket.socket) -> None:
        conn.settimeout(1.0)
        buf = bytearray()
        with self.lock:
            self.state[self.name]["connections"] += 1
            self.flush()
        with conn:
            while not self.stop_ev.is_set():
                try:
                    data = conn.recv(4096)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not data:
                    break
                buf = (buf + data)[-4096:] if len(buf) > 65536 else (buf + data)
                matched = contains_beast_icao(bytes(buf), self.icao_hex)
                with self.lock:
                    self.state[self.name]["bytes_received"] += len(data)
                    self.state[self.name]["saw_icao"] |= matched
                    self.flush()

    def serve(self) -> None:
        while not self.stop_ev.is_set():
            try:
                conn, _ = self.sock.accept()
            except (socket.timeout, OSError):
                continue
            threading.Thread(target=self._handle_client, args=(conn,), daemon=True).start()

def main() -> int:
    p = argparse.ArgumentParser(description="Run local mock ADS-B feeder endpoints.")
    for flag, kw in [("--status-file", {"required": True}), ("--icao", {"default": "899001"}),
                     ("--adsbx-beast-port", {"type": int, "default": 39005}),
                     ("--adsbx-mlat-port", {"type": int, "default": 31090}), ("--opensky-port", {"type": int, "default": 10004})]:
        p.add_argument(flag, **kw)
    args = p.parse_args()
    state, lock, stop_ev = {}, threading.Lock(), threading.Event()
    specs = [("adsbx_beast", args.adsbx_beast_port), ("adsbx_mlat", args.adsbx_mlat_port), ("opensky", args.opensky_port)]
    eps = [MockEndpoint(n, port, args.icao, state, lock, args.status_file) for n, port in specs]
    eps[0].flush()
    signal.signal(signal.SIGINT, lambda *_: stop_ev.set())
    signal.signal(signal.SIGTERM, lambda *_: stop_ev.set())
    threads = [threading.Thread(target=ep.serve, daemon=True) for ep in eps]
    for t in threads: t.start()
    try:
        while not stop_ev.is_set(): time.sleep(0.2)
    finally:
        for ep in eps: ep.stop_ev.set(); ep.sock.close()
        for t in threads: t.join(timeout=2.0)
    return 0

if __name__ == "__main__": sys.exit(main())
