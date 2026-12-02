#!/usr/bin/env python3
"""Generate the README diagrams: system block diagram, breadboard wiring and
link placement / Fresnel zone.  Output: docs/images/*.png

  python tools/make_diagrams.py
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import Ellipse, FancyArrowPatch, FancyBboxPatch, Rectangle, Circle  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "docs" / "images"
OUT.mkdir(parents=True, exist_ok=True)


def box(ax, x, y, w, h, text, fc="#eef4fb", ec="#1f5fbf", fs=10, weight="normal"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc=fc, ec=ec, lw=1.6))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, weight=weight)


def arrow(ax, p, q, text="", color="#444", style="-|>", ls="-", fs=8.5, off=(0, 0.12)):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=14, lw=1.5,
                                 color=color, linestyle=ls))
    if text:
        ax.text((p[0] + q[0]) / 2 + off[0], (p[1] + q[1]) / 2 + off[1], text,
                ha="center", va="bottom", fontsize=fs, color=color)


# ---------------------------------------------------------------- block diagram
def block_diagram():
    fig, ax = plt.subplots(figsize=(13.4, 6.2))
    ax.set_xlim(0, 13.4)
    ax.set_ylim(0, 6.2)
    ax.axis("off")

    box(ax, 0.3, 3.6, 2.3, 1.5, "Home WiFi router\n2.4 GHz, fixed channel\n20 MHz", fc="#fdf2e9", ec="#d35400")
    box(ax, 4.6, 3.6, 3.0, 1.5, "ESP32-S3 sensor node\nCSI capture\n(64 OFDM subcarriers)", fc="#eafaf1", ec="#1e8449",
        weight="bold")
    # radio link
    for dy in (-0.25, 0, 0.25):
        ax.annotate("", xy=(4.55, 4.35 + dy), xytext=(2.65, 4.35 + dy),
                    arrowprops=dict(arrowstyle="-|>", color="#d35400", lw=1.2, ls=(0, (4, 3))))
    ax.text(3.6, 4.95, "frames ~100/s\n(ping replies)", ha="center", fontsize=8.5, color="#d35400")
    ax.text(3.6, 3.25, "person moving in\nthe Fresnel zone\nchanges H(f)", ha="center", fontsize=8.5, color="#7d3c98")

    # local IO
    box(ax, 4.2, 0.6, 0.9, 0.7, "OLED", fs=9)
    box(ax, 5.25, 0.6, 0.75, 0.7, "LED", fs=9)
    box(ax, 6.15, 0.6, 0.95, 0.7, "Buzzer", fs=9)
    box(ax, 7.25, 0.6, 0.95, 0.7, "Button", fs=9)
    for x in (4.65, 5.62, 6.62):
        arrow(ax, (x + 0.4 if x < 5 else x, 3.55), (x, 1.35), color="#1e8449")
    arrow(ax, (7.7, 1.35), (7.3, 3.55), color="#1e8449")

    # paths
    box(ax, 9.3, 4.6, 3.4, 1.2, "Path A: ESPectre (ESPHome)\non-device DSP, no PC needed", fc="#eef4fb")
    box(ax, 9.3, 2.9, 3.4, 1.2, "Path B: aggregator.py\nmotion, proximity, breathing\nlive dashboard, CSV log", fc="#eef4fb")
    box(ax, 9.3, 1.2, 3.4, 1.2, "Path C: wisense_bridge.py\npresence, activity, fall,\nbreathing, people count", fc="#eef4fb")
    box(ax, 9.3, 0.05, 3.4, 0.8, "Home Assistant", fc="#f4f6f7", ec="#7f8c8d", fs=9)

    arrow(ax, (7.65, 4.75), (9.25, 5.2), "ESPHome API", color="#1f5fbf")
    arrow(ax, (7.65, 4.2), (9.25, 3.6), "UDP 5566: raw CSI", color="#1f5fbf", off=(0.1, 0.18))
    arrow(ax, (9.25, 3.2), (7.65, 3.85), "UDP 5567: status", color="#1e8449", off=(0, -0.42))
    arrow(ax, (7.65, 3.9), (9.25, 1.9), "", color="#1f5fbf", ls="--")
    ax.plot([12.7, 13.05, 13.05], [5.2, 5.2, 0.45], color="#7f8c8d", lw=1.3)
    arrow(ax, (13.05, 0.45), (12.75, 0.45), color="#7f8c8d")
    ax.text(13.1, 2.9, "entities", rotation=90, fontsize=8.5, color="#7f8c8d", va="center")
    ax.text(6.5, 5.9, "Wi-Fi OFDM motion sensing: system overview", ha="center", fontsize=14, weight="bold")
    fig.savefig(OUT / "block-diagram.png", dpi=130, bbox_inches="tight", facecolor="white")
    plt.close(fig)


# ---------------------------------------------------------------- breadboard wiring
def wiring():
    fig, ax = plt.subplots(figsize=(13, 7.9))
    ax.set_xlim(0, 13)
    ax.set_ylim(0, 7.9)
    ax.axis("off")
    ax.set_facecolor("white")

    # breadboard
    ax.add_patch(Rectangle((0.3, 0.3), 12.4, 3.0, fc="#f2f3f4", ec="#b3b6b7", lw=1.2))
    for y in (0.55, 0.85, 2.75, 3.05):
        for x in np.arange(0.6, 12.5, 0.3):
            ax.add_patch(Circle((x, y), 0.04, color="#aab7b8"))
    ax.plot([0.45, 12.55], [0.45, 0.45], color="#2e86c1", lw=1.5)
    ax.plot([0.45, 12.55], [0.95, 0.95], color="#c0392b", lw=1.5)
    ax.text(0.35, 0.62, "GND rail", fontsize=7.5, color="#2e86c1", rotation=90, va="center")
    ax.text(12.62, 0.7, "+5V rail", fontsize=7.5, color="#c0392b", rotation=90, va="center")
    ax.plot([0.45, 12.55], [2.65, 2.65], color="#2e86c1", lw=1.5)
    ax.plot([0.45, 12.55], [3.15, 3.15], color="#c0392b", lw=1.5)
    ax.text(0.35, 2.9, "GND / 3V3", fontsize=7.5, color="#555", rotation=90, va="center")

    # ESP32 board
    ax.add_patch(FancyBboxPatch((3.6, 4.0), 5.4, 2.6, boxstyle="round,pad=0.02", fc="#1b2631", ec="#000", lw=1))
    ax.add_patch(Rectangle((5.0, 4.9), 2.6, 1.2, fc="#909497", ec="#555"))
    ax.text(6.3, 5.5, "ESP32-S3-WROOM-1U", color="black", ha="center", fontsize=9, weight="bold")
    ax.text(6.3, 6.3, "ESP32-S3-DevKitC-1U", color="white", ha="center", fontsize=9)
    ax.add_patch(Rectangle((8.9, 5.0), 0.35, 0.6, fc="#bdc3c7", ec="#555"))
    ax.text(9.07, 5.75, "USB-C 5 V", fontsize=8, ha="center")
    ax.add_patch(Circle((4.05, 6.1), 0.12, fc="#f1c40f", ec="#7d6608"))
    ax.text(2.2, 7.45, "U.FL > RP-SMA dipole", fontsize=8.5, ha="center")
    ax.plot([4.05, 2.2], [6.1, 6.3], color="#555", lw=2)
    ax.plot([2.2, 2.2], [6.3, 7.3], color="black", lw=5)

    pins = {  # name: x position on the bottom header
        "GND": 3.9, "5V": 4.3, "3V3": 4.7, "GPIO4": 5.3, "GPIO5": 5.8, "GPIO6": 6.3,
        "GPIO8": 6.8, "GPIO9": 7.3,
    }
    for n, x in pins.items():
        ax.add_patch(Rectangle((x - 0.08, 3.92), 0.16, 0.16, fc="#d4ac0d", ec="#7d6608"))
        ax.text(x, 4.15, n, fontsize=7.2, ha="center", va="bottom", rotation=60, color="white")

    # components on the breadboard
    # OLED
    ax.add_patch(Rectangle((9.6, 4.1), 2.6, 1.8, fc="#154360", ec="#000"))
    ax.add_patch(Rectangle((9.8, 4.4), 2.2, 1.2, fc="#0b0b0b", ec="#2e86c1"))
    ax.text(10.9, 5.0, "SSD1306\n128x64", color="#5dade2", ha="center", va="center", fontsize=8)
    oled_pins = {"GND": 10.0, "VCC": 10.5, "SCL": 11.0, "SDA": 11.5}
    for n, x in oled_pins.items():
        ax.text(x, 5.95, n, fontsize=7, ha="center", color="white")
    # LED + R1
    ax.add_patch(Rectangle((5.6, 1.7), 0.5, 0.18, fc="#e8daef", ec="#6c3483"))
    ax.text(5.85, 1.45, "R1 330R", fontsize=7.5, ha="center")
    ax.add_patch(Circle((6.6, 1.78), 0.16, fc="#58d68d", ec="#1e8449"))
    ax.text(6.6, 1.45, "LED1", fontsize=7.5, ha="center")
    # button
    ax.add_patch(Rectangle((7.6, 1.6), 0.45, 0.45, fc="#2c3e50", ec="#000"))
    ax.add_patch(Circle((7.825, 1.825), 0.12, fc="#7f8c8d"))
    ax.text(7.82, 1.4, "SW1", fontsize=7.5, ha="center")
    # buzzer driver
    ax.add_patch(Rectangle((2.6, 1.6), 0.5, 0.18, fc="#e8daef", ec="#6c3483"))
    ax.text(2.85, 1.38, "R2 1k", fontsize=7.5, ha="center")
    ax.add_patch(Rectangle((3.4, 1.55), 0.32, 0.32, fc="#17202a"))
    ax.text(3.56, 1.38, "Q1", fontsize=7.5, ha="center")
    ax.add_patch(Circle((1.8, 1.9), 0.32, fc="#17202a"))
    ax.text(1.8, 1.9, "BZ", color="white", fontsize=7.5, ha="center", va="center")
    ax.text(1.8, 1.4, "BZ1 (+) to 5V", fontsize=7.5, ha="center")

    def wire(xs, ys, color, label=None, lx=None, ly=None):
        ax.plot(xs, ys, color=color, lw=2.4, solid_capstyle="round")
        if label:
            ax.text(lx, ly, label, fontsize=8, color=color, weight="bold")

    wire([3.9, 3.9], [3.92, 2.65], "#2e86c1")
    wire([4.3, 4.3, 12.4, 12.4], [3.92, 3.5, 3.5, 0.95], "#c0392b", "5V", 12.0, 3.55)
    wire([4.7, 4.7], [3.92, 3.15], "#e74c3c", "3V3", 4.75, 3.3)
    wire([5.3, 5.3, 2.6], [3.92, 2.3, 1.69], "#8e44ad", "GPIO4 > R2", 3.4, 2.35)
    wire([5.8, 5.85], [3.92, 1.88], "#27ae60", "GPIO5 > R1", 5.9, 2.4)
    wire([6.3, 7.7], [3.92, 2.05], "#f39c12", "GPIO6 > SW1", 7.1, 2.9)
    wire([6.8, 6.8, 11.5, 11.5], [3.92, 3.7, 3.7, 4.1], "#2471a3", "SDA", 9.0, 3.75)
    wire([7.3, 7.3, 11.0, 11.0], [3.92, 3.82, 3.82, 4.1], "#d4ac0d", "SCL", 9.0, 3.87)
    wire([10.5, 10.5, 9.2, 9.2], [4.1, 3.3, 3.3, 3.15], "#e74c3c")
    wire([10.0, 10.0, 9.4, 9.4], [4.1, 3.4, 3.4, 2.65], "#2e86c1")
    wire([6.75, 7.0, 7.0], [1.78, 1.78, 0.45], "#2e86c1")
    wire([8.05, 8.4, 8.4], [1.83, 1.83, 0.45], "#2e86c1")
    wire([3.56, 3.56], [1.55, 0.45], "#2e86c1")
    wire([0.75, 0.75], [2.65, 0.45], "#2e86c1", "GND jumper", 0.82, 1.1)
    wire([3.56, 2.1], [1.87, 1.9], "#555")
    wire([3.1, 3.4], [1.69, 1.69], "#555")
    wire([1.8, 1.8, 1.0, 1.0], [2.22, 2.5, 2.5, 0.95], "#c0392b")
    ax.text(6.5, 7.75, "Breadboard wiring (pictorial).  C1/C2/C3, D1 and R3 omitted for clarity: see the schematic",
            ha="center", fontsize=11, weight="bold")
    fig.savefig(OUT / "wiring-breadboard.png", dpi=130, bbox_inches="tight", facecolor="white")
    plt.close(fig)


# ---------------------------------------------------------------- placement / Fresnel
def placement():
    lam = 299_792_458.0 / 2.437e9
    d = 4.0
    fig, ax = plt.subplots(figsize=(13, 5.6))
    x = np.linspace(0.001, d - 0.001, 400)
    r = np.sqrt(lam * x * (d - x) / d)
    ax.fill_between(x, -r, r, color="#f9e79f", alpha=0.8, label="1st Fresnel zone (most sensitive)")
    ax.fill_between(x, -3 * r, 3 * r, color="#fcf3cf", alpha=0.6, label="sensitive area (~3x)")
    ax.plot([0, d], [0, 0], color="#d35400", lw=1.5, ls="--")
    ax.plot(0, 0, "s", ms=16, color="#d35400")
    ax.text(0, -0.35, "Router", ha="center", fontsize=10, weight="bold")
    ax.plot(d, 0, "o", ms=16, color="#1e8449")
    ax.text(d, -0.35, "ESP32 sensor", ha="center", fontsize=10, weight="bold")
    rmax = np.sqrt(lam * d / 4)
    ax.annotate("", xy=(2, rmax), xytext=(2, 0), arrowprops=dict(arrowstyle="<->", color="#7d6608"))
    ax.text(2.07, rmax / 2, f"r = {rmax:.2f} m", fontsize=9, color="#7d6608")
    # person path
    ys = np.linspace(2.6, 0.45, 6)
    ax.plot([2] * len(ys), ys, ":", color="#7d3c98")
    for y in ys:
        ax.plot(2, y, "o", color="#7d3c98", alpha=0.25 + 0.75 * (2.6 - y) / 2.2, ms=10)
    ax.text(2.12, 1.9, "person approaching:\nmotion score and\nproximity index rise", fontsize=9, color="#7d3c98")
    ax.text(4.75, 2.55,
            "Tips\n"
            "- 3 to 5 m link, both at 0.8 to 1.2 m height\n"
            "- antennas vertical, same polarisation\n"
            "- area to watch BETWEEN router and sensor\n"
            "- fix the router channel, 20 MHz width\n"
            "- concrete walls attenuate a lot",
            fontsize=8.8, va="top", family="monospace",
            bbox=dict(fc="white", ec="#bbb"))
    ax.set_xlim(-0.6, 7.9)
    ax.set_ylim(-1.4, 2.8)
    ax.set_aspect("equal")
    ax.set_xlabel("metres")
    ax.legend(loc="lower right", fontsize=8.5)
    ax.set_title(f"Link placement, top view (2.4 GHz, lambda = {lam * 100:.1f} cm, link = {d:.0f} m)",
                 fontsize=11, weight="bold")
    fig.savefig(OUT / "placement-fresnel.png", dpi=130, bbox_inches="tight", facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    block_diagram()
    wiring()
    placement()
    print("written to", OUT)
