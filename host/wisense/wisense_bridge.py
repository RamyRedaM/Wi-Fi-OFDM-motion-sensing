#!/usr/bin/env python3
"""
Path C: run the WiSense library on the CSI stream from firmware/csi_streamer.

WiSense (pip install wisense) ships sources for ESP32-CSI-Tool serial output,
its own JSON-over-UDP protocol and CSV files. This script adds a fourth source,
EspUdpCSISource, that reads this project's binary UDP format directly, so the
same ESP32 firmware feeds either the aggregator (Path B) or WiSense (Path C).

Each second it reports WiSense's presence, activity, fall, breathing and
occupant-count results.

  python wisense_bridge.py --port 5566 --calibration 30

Do not run aggregator.py on the same port at the same time.
"""
import argparse
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "aggregator"))
import csi_protocol as proto  # noqa: E402

from wisense.core import CSIBuffer, StreamWorker, calibrate  # noqa: E402
from wisense.core.connection import CSIFrame, CSISource  # noqa: E402
from wisense.activity import ActivityClassifier  # noqa: E402
from wisense.exceptions import InsufficientSignalError  # noqa: E402
from wisense.fall import FallDetector  # noqa: E402
from wisense.people import count_occupants  # noqa: E402
from wisense.presence import PresenceDetector  # noqa: E402
from wisense.vitals import estimate_breathing_rate  # noqa: E402


class EspUdpCSISource(CSISource):
    """WiSense source for the csi_streamer binary UDP packets (csi_proto.h)."""

    def __init__(self, port=5566, host="0.0.0.0", node_id=None, timeout=1.0):
        super().__init__()
        self.port, self.host, self.node_id, self.timeout = port, host, node_id, timeout
        self._sock = None

    def connect(self):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((self.host, self.port))
        self._sock.settimeout(self.timeout)
        self._connected = True

    def disconnect(self):
        if self._sock is not None:
            self._sock.close()
            self._sock = None
        self._connected = False

    def read_frame(self):
        self._require_connected()
        while True:
            try:
                data, _ = self._sock.recvfrom(2048)
            except socket.timeout:
                return None          # WiSense treats None as "no frame right now"
            f = proto.parse_csi(data)
            if f is None or (self.node_id is not None and f.node_id != self.node_id):
                continue
            return CSIFrame(timestamp=time.time(), amplitude=f.amp, phase=f.phase,
                            rssi=float(f.rssi), mac=f.mac)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=5566)
    ap.add_argument("--node", type=int, default=None, help="only use this node id")
    ap.add_argument("--calibration", type=float, default=30.0, help="empty-room seconds")
    ap.add_argument("--rate", type=float, default=100.0, help="CSI frames per second sent by the node")
    ap.add_argument("--duration", type=float, default=0, help="stop after N seconds (0 = forever)")
    args = ap.parse_args()

    source = EspUdpCSISource(port=args.port, node_id=args.node)
    buffer = CSIBuffer(capacity=int(args.rate * 35))
    presence, activity, fall = PresenceDetector(), ActivityClassifier(), FallDetector()

    with source:
        print(f"[wisense] calibrating for {args.calibration:.0f} s on UDP {args.port}, keep the room empty...")
        profile = calibrate(source, duration_seconds=args.calibration)
        print(f"[wisense] calibration done ({len(profile.baseline_mean)} subcarriers)")
        worker = StreamWorker(source, buffer)
        worker.start()
        t0 = time.time()
        try:
            while not args.duration or time.time() - t0 < args.duration:
                time.sleep(1.0)
                win1 = buffer.snapshot(int(args.rate))           # ~1 s
                if len(win1) < 8:
                    print("[wisense] waiting for frames...")
                    continue
                try:
                    p = presence.detect(win1, calibration=profile)
                    a = activity.classify(win1, calibration=profile)
                    f = fall.detect(win1, calibration=profile)
                except InsufficientSignalError:
                    continue
                win20 = buffer.snapshot(int(args.rate * 20))      # ~20 s
                bpm = None
                if p.present and a.label.value == "still" and len(win20) >= args.rate * 15:
                    bpm = estimate_breathing_rate(win20, sample_rate_hz=args.rate)
                people = count_occupants(win20, sample_rate_hz=args.rate, calibration=profile) \
                    if len(win20) >= args.rate * 5 else 0
                print(f"[wisense] present={p.present!s:5} ({p.confidence:.2f}) | activity={a.label.value:12} "
                      f"({a.confidence:.2f}) | fall={'YES ' + f.severity.name if f else 'no':8} | "
                      f"breath={f'{bpm:.1f} bpm' if bpm else '-':9} | people={people}", flush=True)
        except KeyboardInterrupt:
            pass
        finally:
            worker.stop()


if __name__ == "__main__":
    main()
