#!/usr/bin/env python3
"""Plot a CSV written by `aggregator.py --log session.csv`.

  python tools/plot_session.py session.csv [--out session.png] [--node 1]
"""
import argparse
import csv

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--out", default="session.png")
    ap.add_argument("--node", type=int, default=None)
    ap.add_argument("--threshold", type=float, default=0.30)
    ap.add_argument("--title", default="Recorded session")
    ap.add_argument("--phases", default="", help='optional "t:label;t:label" annotations')
    args = ap.parse_args()

    rows = list(csv.DictReader(open(args.csv)))
    if args.node is not None:
        rows = [r for r in rows if int(r["node"]) == args.node]
    t = np.array([float(r["time"]) for r in rows])
    t -= t[0]
    col = lambda k: np.array([float(r[k]) for r in rows])  # noqa: E731
    score, prox, bpm = col("score"), col("proximity"), col("breath_bpm")
    motion, cal = col("motion") > 0, col("calibrating") > 0

    fig, (a1, a2) = plt.subplots(2, 1, figsize=(12, 6.2), sharex=True, gridspec_kw=dict(height_ratios=[2, 1]))
    a1.fill_between(t, 0, 1.05, where=cal, color="#95a5a6", alpha=0.3, step="mid", label="calibrating")
    a1.fill_between(t, 0, 1.05, where=motion, color="#2ecc71", alpha=0.25, step="mid", label="MOTION")
    a1.plot(t, score, color="#1f77b4", lw=1.4, label="motion score")
    a1.plot(t, prox, color="#ff7f0e", lw=1.4, label="proximity index")
    a1.axhline(args.threshold, ls="--", color="#c0392b", lw=1, label="threshold")
    a1.set_ylim(0, 1.05)
    a1.legend(loc="upper center", bbox_to_anchor=(0.5, -0.04), fontsize=8, ncol=5, frameon=False)
    a1.set_title(args.title, weight="bold")
    for item in filter(None, args.phases.split(";")):
        ts, label = item.split(":", 1)
        a1.axvline(float(ts), color="#7d3c98", lw=0.8, ls=":")
        a1.text(float(ts) + 0.5, 0.62, label, fontsize=8, color="#7d3c98", va="top", rotation=90)
    b = np.where(bpm > 0, bpm, np.nan)
    a2.plot(t, b, "o", ms=2.5, color="#8e44ad")
    a2.set_ylabel("breaths/min")
    a2.set_ylim(0, 30)
    a2.set_xlabel("seconds")
    a2.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(args.out, dpi=120, facecolor="white")
    print("written", args.out)


if __name__ == "__main__":
    main()
