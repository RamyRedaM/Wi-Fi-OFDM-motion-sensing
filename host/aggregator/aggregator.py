#!/usr/bin/env python3
"""
Wi-Fi OFDM motion sensing: CSI aggregator.

Receives raw CSI from one or more ESP32 nodes running firmware/csi_streamer,
then for each node:
  * calibrates an empty-room baseline (at start-up, or when the node's button
    is held for 2 s),
  * computes a motion score, a proximity index and a breathing-rate estimate,
  * applies on/off hysteresis to decide MOTION / idle,
  * sends the result back to the node (OLED, LED, buzzer),
  * prints a status line, optionally logs CSV and draws a live dashboard.

Examples
  python aggregator.py                          # console only
  python aggregator.py --plot                   # live dashboard window
  python aggregator.py --log session.csv        # log every evaluation
  python aggregator.py --headless --duration 120 --save-dashboard dash.png
"""
import argparse
import collections
import socket
import sys
import threading
import time

import numpy as np

import csi_protocol as proto
import dsp

EVAL_PERIOD_S = 0.25
HISTORY_S = 40


class Node:
    def __init__(self, node_id, addr_ip, args):
        self.node_id = node_id
        self.ip = addr_ip
        self.args = args
        n = int(200 * HISTORY_S)                 # room for up to 200 pps
        self.amp = collections.deque(maxlen=n)
        self.rssi = collections.deque(maxlen=n)
        self.t = collections.deque(maxlen=n)
        self.lock = threading.Lock()
        self.packets = 0
        self.last_flags = 0
        self.baseline = None
        self.cal_started = None
        self.motion = False
        self.on_hits = 0
        self.off_hits = 0
        self.last = dict(score=0.0, prox=0.0, d_rssi=0.0, bpm=None, snr=0.0)
        self.hist = collections.deque(maxlen=int(120 / EVAL_PERIOD_S))  # 2 min of results
        self.breath_spec = None

    # --------------------------------------------------------------- ingest
    def push(self, frame: proto.CsiFrame, now):
        with self.lock:
            self.amp.append(frame.amp)
            self.rssi.append(frame.rssi)
            self.t.append(now)
            self.packets += 1
        # long press on the node -> recalibrate (rising edge of the flag)
        if (frame.flags & proto.FLAG_RECAL_REQ) and not (self.last_flags & proto.FLAG_RECAL_REQ):
            print(f"[node {self.node_id}] recalibration requested from the button")
            self.start_calibration(now)
        self.last_flags = frame.flags

    def window(self, seconds):
        with self.lock:
            if not self.t:
                return None, None
            t = np.fromiter(self.t, float)
            sel = t >= t[-1] - seconds
            k = int(sel.sum())
            amp = np.array(list(self.amp)[-k:])
            rssi = np.array(list(self.rssi)[-k:], dtype=float)
        return amp, rssi

    def fs(self):
        with self.lock:
            if len(self.t) < 20:
                return 100.0
            t = list(self.t)[-200:]
        return max(1.0, (len(t) - 1) / (t[-1] - t[0] + 1e-9))

    # ---------------------------------------------------------- calibration
    def start_calibration(self, now):
        self.baseline = None
        self.cal_started = now
        self.motion = False
        self.on_hits = self.off_hits = 0

    def calibrating(self):
        return self.baseline is None

    def try_finish_calibration(self, now):
        if self.cal_started is None:
            self.cal_started = now
        if now - self.cal_started < self.args.calibration:
            return
        amp, rssi = self.window(self.args.calibration)
        fs = self.fs()
        if amp is None or len(amp) < self.args.calibration * fs * 0.5:
            return
        self.baseline = dsp.Baseline(amp, rssi, fs)
        print(f"[node {self.node_id}] calibrated: turbulence var {self.baseline.turb_var:.3e}, "
              f"RSSI {self.baseline.rssi:.1f} dBm, {fs:.0f} frames/s")

    # ------------------------------------------------------------ evaluate
    def evaluate(self, now):
        if self.calibrating():
            self.try_finish_calibration(now)
            amp1, _ = self.window(1.0)
            # show raw activity during calibration so the user sees the room is not empty
            score = 0.0
            if amp1 is not None and len(amp1) > 10:
                score = float(np.clip(dsp.turbulence(amp1).std() * 20, 0, 1))
            self.last.update(score=score, prox=0.0, d_rssi=0.0, bpm=None, snr=0.0)
            return

        base = self.baseline
        amp1, _ = self.window(1.0)
        amp05, rssi05 = self.window(0.5)
        score = dsp.motion_score(amp1, base)
        prox, d_rssi = dsp.proximity_index(amp05, rssi05, base)

        if score >= self.args.threshold:
            self.on_hits += 1
            self.off_hits = 0
        else:
            self.off_hits += 1
            self.on_hits = 0
        if not self.motion and self.on_hits >= self.args.on_hits:
            self.motion = True
        elif self.motion and self.off_hits >= self.args.off_hits:
            self.motion = False

        bpm, snr = None, 0.0
        self.breath_spec = None
        if not self.motion and prox >= self.args.breath_min_prox:
            amp30, _ = self.window(30.0)
            res = dsp.breathing_rate(amp30, self.fs())
            if res:
                b, s, freqs, spec = res
                self.breath_spec = (freqs, spec)
                if s >= self.args.breath_snr:
                    bpm, snr = b, s
        self.last.update(score=score, prox=prox, d_rssi=d_rssi, bpm=bpm, snr=snr)

    def record(self, now):
        self.hist.append((now, self.last["score"], self.last["prox"],
                          self.motion, self.calibrating(), self.last["bpm"] or 0.0))

    def status_line(self):
        if self.calibrating():
            left = max(0.0, self.args.calibration - (time.time() - (self.cal_started or time.time())))
            return (f"node {self.node_id} | CALIBRATING {left:4.1f}s (keep the room empty) | "
                    f"activity {self.last['score']:.2f} | fs {self.fs():.0f} Hz")
        L = self.last
        br = f"{L['bpm']:.1f} bpm (snr {L['snr']:.1f})" if L["bpm"] else "-"
        return (f"node {self.node_id} | {'MOTION' if self.motion else 'idle  '} | "
                f"score {L['score']:.2f} | prox {L['prox']:.2f} ({dsp.proximity_label(L['prox'])}) | "
                f"dRSSI {L['d_rssi']:+.1f} dB | breath {br} | fs {self.fs():.0f} Hz")

    def feedback(self):
        L = self.last
        return proto.build_feedback(self.node_id, self.motion, self.calibrating(), L["score"],
                                    self.args.threshold, L["prox"], L["bpm"] or 0.0)


# ============================================================== networking
def receiver(sock, nodes, nodes_lock, args, stop):
    while not stop.is_set():
        try:
            data, (ip, _port) = sock.recvfrom(2048)
        except socket.timeout:
            continue
        frame = proto.parse_csi(data)
        if frame is None:
            continue
        now = time.time()
        with nodes_lock:
            node = nodes.get(frame.node_id)
            if node is None:
                node = nodes[frame.node_id] = Node(frame.node_id, ip, args)
                node.start_calibration(now)
                print(f"[node {frame.node_id}] first packet from {ip} (AP {frame.mac}, ch {frame.channel}); "
                      f"calibrating for {args.calibration:.0f} s, keep the room empty")
            node.ip = ip
        node.push(frame, now)


# ============================================================== dashboard
def draw_dashboard(fig, node: Node, args):
    fig.clf()
    gs = fig.add_gridspec(3, 2, height_ratios=[1.25, 1.0, 0.9], width_ratios=[3, 1.25],
                          hspace=0.45, wspace=0.25)
    ax_w = fig.add_subplot(gs[0, :])
    ax_s = fig.add_subplot(gs[1, :])
    ax_b = fig.add_subplot(gs[2, 0])
    ax_i = fig.add_subplot(gs[2, 1])

    amp, _ = node.window(10.0)
    if amp is not None and len(amp) > 10:
        if node.baseline is not None:
            z = (dsp.normalise_gain(amp) - node.baseline.mean) / node.baseline.std
            title = "CSI amplitude deviation from empty-room baseline (σ), last 10 s"
        else:
            g = dsp.normalise_gain(amp)
            z = (g - g.mean(axis=0)) / (g.std(axis=0) + 1e-3)
            title = "CSI amplitude (z-score), calibrating"
        ax_w.imshow(z.T, aspect="auto", origin="lower", cmap="RdBu_r", vmin=-4, vmax=4,
                    extent=(-len(z) / node.fs(), 0, 0, proto.N_USED))
        ax_w.set_title(title, fontsize=10)
        ax_w.set_ylabel("subcarrier (52 used)")
        ax_w.set_xlabel("seconds")

    if node.hist:
        h = np.array(node.hist, dtype=float)
        t = h[:, 0] - h[-1, 0]
        ax_s.plot(t, h[:, 1], label="motion score", color="#1f77b4", lw=1.6)
        ax_s.plot(t, h[:, 2], label="proximity index", color="#ff7f0e", lw=1.6)
        ax_s.axhline(args.threshold, ls="--", c="#c0392b", lw=1, label="threshold")
        motion = h[:, 3] > 0
        cal = h[:, 4] > 0
        ax_s.fill_between(t, 0, 1.05, where=motion, color="#2ecc71", alpha=0.18, step="mid", label="MOTION")
        ax_s.fill_between(t, 0, 1.05, where=cal, color="#95a5a6", alpha=0.25, step="mid", label="calibrating")
        ax_s.set_ylim(0, 1.05)
        ax_s.set_xlim(min(t[0], -10), 0)
        ax_s.set_xlabel("seconds")
        ax_s.legend(loc="upper left", fontsize=8, ncol=5)
        ax_s.set_title("Detection timeline", fontsize=10)

    if node.breath_spec is not None:
        f, s = node.breath_spec
        sel = f <= 1.0
        ax_b.plot(f[sel] * 60, s[sel] / (s[sel].max() + 1e-9), color="#8e44ad")
        ax_b.axvspan(6, 30, color="#8e44ad", alpha=0.08)
        ax_b.set_xlabel("breaths / min")
        ax_b.set_title("Breathing spectrum (1st PC, last 30 s)", fontsize=10)
        ax_b.set_yticks([])
    else:
        ax_b.text(0.5, 0.5, "breathing spectrum appears when\nsomeone is still near the link",
                  ha="center", va="center", fontsize=9, color="#777")
        ax_b.set_axis_off()

    ax_i.set_axis_off()
    L = node.last
    state = "CALIBRATING" if node.calibrating() else ("MOTION" if node.motion else "idle")
    color = "#7f8c8d" if node.calibrating() else ("#27ae60" if node.motion else "#34495e")
    ax_i.text(0.0, 0.92, f"Node {node.node_id}  ({node.ip})", fontsize=10, transform=ax_i.transAxes)
    ax_i.text(0.0, 0.62, state, fontsize=20, weight="bold", color=color, transform=ax_i.transAxes)
    lines = [f"score      {L['score']:.2f}  (thr {args.threshold:.2f})",
             f"proximity  {L['prox']:.2f}  {dsp.proximity_label(L['prox'])}",
             f"dRSSI      {L['d_rssi']:+.1f} dB",
             f"breathing  {L['bpm']:.1f} bpm" if L["bpm"] else "breathing  -",
             f"rate       {node.fs():.0f} frames/s"]
    ax_i.text(0.0, 0.0, "\n".join(lines), fontsize=9, family="monospace", transform=ax_i.transAxes)
    fig.suptitle("Wi-Fi OFDM motion sensing  |  CSI aggregator", fontsize=12, weight="bold")


# ============================================================== main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=5566, help="UDP port for CSI from the nodes")
    ap.add_argument("--feedback-port", type=int, default=5567, help="UDP port on the nodes for status")
    ap.add_argument("--no-feedback", action="store_true", help="do not send status back to the nodes")
    ap.add_argument("--calibration", type=float, default=30.0, help="empty-room calibration seconds")
    ap.add_argument("--threshold", type=float, default=0.30, help="motion score threshold 0..1")
    ap.add_argument("--on-hits", type=int, default=4, help="evaluations above threshold to enter MOTION")
    ap.add_argument("--off-hits", type=int, default=8, help="evaluations below threshold to leave MOTION")
    ap.add_argument("--breath-snr", type=float, default=3.0, help="min spectral SNR to report breathing")
    ap.add_argument("--breath-min-prox", type=float, default=0.10, help="min proximity to try breathing")
    ap.add_argument("--plot", action="store_true", help="show the live dashboard")
    ap.add_argument("--node", type=int, default=None, help="node shown in the dashboard (default: first)")
    ap.add_argument("--log", default="", help="append evaluations to this CSV file")
    ap.add_argument("--headless", action="store_true", help="no window (for servers / screenshots)")
    ap.add_argument("--duration", type=float, default=0, help="stop after N seconds (0 = run forever)")
    ap.add_argument("--save-dashboard", default="", help="save the dashboard PNG here when stopping")
    ap.add_argument("--save-at", default="", help="also save dashboard PNGs at these seconds, e.g. 50,85")
    ap.add_argument("--quiet", action="store_true", help="print one line per second instead of 4")
    args = ap.parse_args()

    if args.headless or args.save_dashboard or args.save_at:
        import matplotlib
        if args.headless:
            matplotlib.use("Agg")
    if args.plot or args.save_dashboard or args.save_at:
        import matplotlib.pyplot as plt
        if args.plot and not args.headless:
            plt.ion()
        fig = plt.figure(figsize=(12, 8))
    save_at = sorted(float(x) for x in args.save_at.split(",") if x.strip())

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", args.port))
    sock.settimeout(0.5)
    fb_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    nodes, nodes_lock, stop = {}, threading.Lock(), threading.Event()
    threading.Thread(target=receiver, args=(sock, nodes, nodes_lock, args, stop), daemon=True).start()
    print(f"[aggregator] listening for CSI on UDP {args.port}; status goes back to nodes on UDP "
          f"{args.feedback_port}. Ctrl+C to stop.")

    logf = open(args.log, "a") if args.log else None
    if logf and logf.tell() == 0:
        logf.write("time,node,calibrating,motion,score,proximity,d_rssi,breath_bpm,fs\n")

    t0 = time.time()
    tick = 0
    try:
        while True:
            time.sleep(EVAL_PERIOD_S)
            now = time.time()
            with nodes_lock:
                current = list(nodes.values())
            for node in current:
                node.evaluate(now)
                node.record(now)
                if not args.quiet or tick % 4 == 0:
                    print(node.status_line(), flush=True)
                if not args.no_feedback:
                    try:
                        fb_sock.sendto(node.feedback(), (node.ip, args.feedback_port))
                    except OSError:
                        pass
                if logf:
                    L = node.last
                    logf.write(f"{now:.3f},{node.node_id},{int(node.calibrating())},{int(node.motion)},"
                               f"{L['score']:.4f},{L['prox']:.4f},{L['d_rssi']:.2f},"
                               f"{L['bpm'] or 0:.2f},{node.fs():.1f}\n")
            if logf:
                logf.flush()

            shown = None
            if current:
                shown = nodes.get(args.node) if args.node is not None else current[0]
            if shown is not None and args.plot and not args.headless and tick % 2 == 0:
                draw_dashboard(fig, shown, args)
                plt.pause(0.001)
            elapsed = now - t0
            while save_at and elapsed >= save_at[0] and shown is not None:
                draw_dashboard(fig, shown, args)
                path = args.save_dashboard.replace(".png", "") or "dashboard"
                fig.savefig(f"{path}_{int(save_at[0])}s.png", dpi=110, facecolor="white")
                print(f"[aggregator] saved {path}_{int(save_at[0])}s.png")
                save_at.pop(0)
            tick += 1
            if args.duration and elapsed >= args.duration:
                break
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        if args.save_dashboard and nodes:
            node = nodes.get(args.node) if args.node is not None else list(nodes.values())[0]
            draw_dashboard(fig, node, args)
            fig.savefig(args.save_dashboard, dpi=110, facecolor="white")
            print(f"[aggregator] saved {args.save_dashboard}")
        if logf:
            logf.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
