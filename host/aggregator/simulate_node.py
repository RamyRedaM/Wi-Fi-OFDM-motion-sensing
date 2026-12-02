#!/usr/bin/env python3
"""
Simulated ESP32 CSI node, for testing the aggregator without hardware.

It models a 2.4 GHz, 20 MHz OFDM link (router at x=0 m, sensor at x=4 m) as a
sum of propagation paths, evaluated on the 52 used subcarriers:

    H(f_k) = sum_p a_p * exp(-j 2 pi f_k tau_p)  +  human reflection  +  noise

The human adds one reflected path (router -> body -> sensor) and partly blocks
the direct path when standing on the link line. Chest motion while breathing
changes that path length by a few millimetres at ~0.25 Hz.

Default scenario (130 s):
    0-35 s   empty room          (aggregator calibrates)
   35-52 s   person walks from 4 m away straight toward the middle of the link
   52-92 s   person sits still next to the link and breathes at 15 bpm
   92-106 s  person walks away
  106-130 s  empty room

Packets use exactly the firmware's UDP format, so the aggregator cannot tell
the difference. Feedback sent back by the aggregator is printed.

  python simulate_node.py --target 127.0.0.1 --feedback-port 5567
"""
import argparse
import socket
import threading
import time

import numpy as np

import csi_protocol as proto

C = 299_792_458.0
FC = 2.437e9                        # channel 6
DF = 312.5e3
K = np.r_[0:27, -26:0]              # logical subcarrier indices for ESP order slots 0..26, 38..63
SLOTS = np.r_[0:27, 38:64]          # where they live in the 64-entry ESP32 buffer

ROUTER = np.array([0.0, 0.0])
SENSOR = np.array([4.0, 0.0])


def person_state(t, breath_hz):
    """Return (present, position xy, extra path length from breathing in m)."""
    if t < 35 or t >= 106:
        return False, None, 0.0
    if t < 52:                                   # walk toward the link, 1 m -> 4 m away
        y = 4.0 - (t - 35) / 17.0 * 3.55
        x = 2.0 + 0.15 * np.sin(2 * np.pi * 0.9 * t)    # body sway while walking
        return True, np.array([x, y]), 0.0
    if t < 92:                                   # sit still 0.45 m from the link
        breathe = 0.006 * np.sin(2 * np.pi * breath_hz * t)
        fidget = 0.0008 * np.sin(2 * np.pi * 0.03 * t)
        return True, np.array([2.0, 0.45]), 2 * (breathe + fidget)
    y = 0.45 + (t - 92) / 14.0 * 4.5             # walk away
    x = 2.0 + 0.15 * np.sin(2 * np.pi * 0.9 * t)
    return True, np.array([x, y]), 0.0


def channel(t, rng, breath_hz):
    f = FC + K * DF
    # static multipath: direct path + 4 reflections (walls, furniture)
    paths = [(1.00, 4.0), (0.45, 6.3), (0.35, 7.9), (0.25, 9.6), (0.18, 12.4)]
    present, pos, d_breath = person_state(t, breath_hz)
    los_gain = 1.0
    h = np.zeros(len(K), dtype=complex)
    if present:
        dist_to_link = abs(pos[1])                           # distance to the x axis
        los_gain = 1.0 - 0.35 * np.exp(-(dist_to_link / 0.5) ** 2)
        a_h = 0.05 + 0.45 * np.exp(-(dist_to_link / 1.0) ** 2)
        L = np.linalg.norm(pos - ROUTER) + np.linalg.norm(SENSOR - pos) + d_breath
        h += a_h * np.exp(-2j * np.pi * f * L / C)
    for i, (a, L) in enumerate(paths):
        g = los_gain if i == 0 else 1.0
        h += g * a * np.exp(-2j * np.pi * f * L / C)
    h += (rng.normal(0, 0.012, len(K)) + 1j * rng.normal(0, 0.012, len(K)))
    agc = 1.0 + rng.normal(0, 0.01)
    rssi = -52 + 20 * np.log10(abs(los_gain) + 1e-3) + rng.normal(0, 0.6)
    return h * agc * 28.0, rssi


def feedback_listener(port, stop):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("0.0.0.0", port))
    s.settimeout(0.5)
    last = 0
    while not stop.is_set():
        try:
            data, _ = s.recvfrom(64)
        except socket.timeout:
            continue
        fb = proto.parse_feedback(data)
        if fb and time.time() - last > 2.0:
            last = time.time()
            state = "CALIB" if fb["calibrating"] else ("MOTION" if fb["motion"] else "idle")
            print(f"    [sim node OLED] {state:6s} score {fb['score']:.2f} prox {fb['proximity']:.2f} "
                  f"breath {fb['breath_bpm']:.1f}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", default="127.0.0.1", help="aggregator IP")
    ap.add_argument("--port", type=int, default=5566)
    ap.add_argument("--feedback-port", type=int, default=0, help="listen for aggregator feedback (0 = off)")
    ap.add_argument("--node", type=int, default=1)
    ap.add_argument("--rate", type=float, default=100.0, help="CSI frames per second")
    ap.add_argument("--duration", type=float, default=130.0)
    ap.add_argument("--breath-bpm", type=float, default=15.0)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    rng = np.random.default_rng(args.seed)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    mac = bytes.fromhex("a4cf12345678")
    stop = threading.Event()
    if args.feedback_port:
        threading.Thread(target=feedback_listener, args=(args.feedback_port, stop), daemon=True).start()

    print(f"[sim] node {args.node} -> {args.target}:{args.port} at {args.rate:.0f} fps for {args.duration:.0f} s")
    t0 = time.time()
    seq = 0
    next_t = t0
    phase_marks = {0: "empty room", 35: "person walks toward the link", 52: "person sits still and breathes",
                   92: "person walks away", 106: "empty room"}
    shown = set()
    while True:
        now = time.time()
        t = now - t0
        if t >= args.duration:
            break
        for mark, text in phase_marks.items():
            if t >= mark and mark not in shown:
                shown.add(mark)
                print(f"[sim] t={t:5.1f}s  {text}", flush=True)
        h, rssi = channel(t, rng, args.breath_bpm / 60.0)
        iq64 = np.zeros(64, dtype=complex)
        iq64[SLOTS] = h
        pkt = proto.build_csi(seq, int(t * 1e6), rssi, 6, args.node, 0, mac, iq64)
        sock.sendto(pkt, (args.target, args.port))
        seq += 1
        next_t += 1.0 / args.rate
        delay = next_t - time.time()
        if delay > 0:
            time.sleep(delay)
    stop.set()
    print(f"[sim] done, {seq} packets sent")


if __name__ == "__main__":
    main()
