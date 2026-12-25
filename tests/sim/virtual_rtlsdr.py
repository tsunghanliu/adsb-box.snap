#!/usr/bin/env python3
"""Attach virtual USB RTL-SDR dongles to the Linux kernel via vhci-hcd."""

from __future__ import annotations
import argparse, os, signal, socket, sys, threading, time
from typing import List, Optional, Tuple
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import modes1090, uat978  # noqa: E402
from usbip_proto import USB_SPEED_HIGH  # noqa: E402
from usbip_server import UsbIpRtlSdrServer  # noqa: E402

VHCI_SYSFS_DIR = "/sys/devices/platform/vhci_hcd.0"

def find_free_vhci_hs_ports(count: int) -> List[int]:
    ports: List[int] = []
    with open(os.path.join(VHCI_SYSFS_DIR, "status"), encoding="utf-8") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) >= 3 and parts[0] == "hs" and parts[2] == "004":
                ports.append(int(parts[1]))
                if len(ports) == count:
                    return ports
    raise RuntimeError(f"Need {count} free vhci_hcd HS ports, found only {len(ports)}")

def attach_to_vhci(server: UsbIpRtlSdrServer, rhport: int, devid: int) -> Tuple[threading.Thread, socket.socket]:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    client_sock = socket.create_connection(("127.0.0.1", listener.getsockname()[1]))
    client_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    server_sock, _ = listener.accept()
    server_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    listener.close()
    thread = threading.Thread(target=server.serve_socket, args=(server_sock,), daemon=True)
    thread.start()
    try:
        with open(os.path.join(VHCI_SYSFS_DIR, "attach"), "w", encoding="ascii") as fh:
            fh.write(f"{rhport} {client_sock.fileno()} {devid} {USB_SPEED_HIGH}\n")
    except Exception:
        server.stop()
        server_sock.close()
        client_sock.close()
        raise
    client_sock.close()
    return thread, server_sock

def parse_device_spec(spec: str) -> Tuple[str, str]:
    mode, sep, serial = spec.partition(":")
    if not sep or mode not in ("1090", "978") or not serial:
        raise argparse.ArgumentTypeError(f"Invalid --device {spec!r}; expected <1090|978>:<serial>")
    return mode, serial

def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Attach virtual USB RTL-SDR dongles via vhci-hcd.")
    parser.add_argument("--device", action="append", type=parse_device_spec, required=True)
    parser.add_argument("--ready-file")
    args = parser.parse_args(argv)
    if not os.path.isdir(VHCI_SYSFS_DIR):
        print(f"ERROR: {VHCI_SYSFS_DIR} not found; run `sudo modprobe vhci-hcd` first.", file=sys.stderr)
        return 1
    servers = [
        UsbIpRtlSdrServer(s, modes1090.generate_1090_iq_loop(), modes1090.MODES_SAMPLE_RATE) if m == "1090"
        else UsbIpRtlSdrServer(s, uat978.generate_978_iq_loop(), uat978.UAT_SAMPLE_RATE)
        for m, s in args.device
    ]
    attached: List[Tuple[int, UsbIpRtlSdrServer, threading.Thread, socket.socket]] = []
    stop_ev = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop_ev.set())
    signal.signal(signal.SIGTERM, lambda *_: stop_ev.set())
    try:
        for idx, (rhport, srv) in enumerate(zip(find_free_vhci_hs_ports(len(servers)), servers)):
            devid = (1 << 16) | (2 + idx)
            t, s = attach_to_vhci(srv, rhport, devid)
            attached.append((rhport, srv, t, s))
            print(f"Attached virtual RTL-SDR SN={srv.serial} on vhci_hcd port {rhport} (devid=0x{devid:08x})", flush=True)
        time.sleep(1.0)
        if args.ready_file:
            with open(args.ready_file, "w", encoding="ascii") as fh:
                fh.write("ready\n")
        while not stop_ev.is_set() and any(t.is_alive() for _, _, t, _ in attached):
            stop_ev.wait(timeout=0.5)
    finally:
        for rhport, srv, t, s in attached:
            srv.stop()
            try:
                with open(os.path.join(VHCI_SYSFS_DIR, "detach"), "w", encoding="ascii") as fh:
                    fh.write(f"{rhport}\n")
            except OSError:
                pass
            s.close()
            t.join(timeout=2.0)
    return 0

if __name__ == "__main__":
    sys.exit(main())
