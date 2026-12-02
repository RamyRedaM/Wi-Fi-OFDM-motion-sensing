#!/usr/bin/env python3
"""Render the csi_streamer OLED screens to PNG, pixel for pixel.

Uses the firmware's own 5x7 font table (firmware/csi_streamer/main/font5x7.h)
and mirrors the layout in ui.c, so the preview matches the real 128x64 panel.

  python tools/render_oled_preview.py   ->  docs/images/oled-screens.png
"""
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT_H = ROOT / "firmware" / "csi_streamer" / "main" / "font5x7.h"
W, H = 128, 64


def load_font():
    txt = FONT_H.read_text()
    body = txt[txt.index("{", txt.index("FONT5X7")) + 1:]
    glyphs = re.findall(r"\{(0x[0-9A-Fa-f]{2}(?:\s*,\s*0x[0-9A-Fa-f]{2}){4})\}", body)
    font = [[int(v, 16) for v in g.split(",")] for g in glyphs]
    assert len(font) == 95, len(font)
    return font


FONT = load_font()


class Oled:
    def __init__(self):
        self.fb = np.zeros((H, W), dtype=bool)

    def px(self, x, y, on=True):
        if 0 <= x < W and 0 <= y < H:
            self.fb[y, x] = on

    def hline(self, x, y, w):
        for i in range(w):
            self.px(x + i, y)

    def vline(self, x, y, h):
        for i in range(h):
            self.px(x, y + i)

    def rect(self, x, y, w, h):
        self.hline(x, y, w); self.hline(x, y + h - 1, w)
        self.vline(x, y, h); self.vline(x + w - 1, y, h)

    def fill(self, x, y, w, h, on=True):
        for j in range(h):
            for i in range(w):
                self.px(x + i, y + j, on)

    def text(self, x, y, s, scale=1):
        for ch in s:
            c = ord(ch)
            if c < 0x20 or c > 0x7E:
                c = ord("?")
            g = FONT[c - 0x20]
            for col in range(5):
                for row in range(8):
                    if g[col] & (1 << row):
                        self.fill(x + col * scale, y + row * scale, scale, scale)
            x += 6 * scale
        return x

    def centered(self, y, s, scale=1):
        self.text((W - len(s) * 6 * scale) // 2, y, s, scale)

    def bar(self, y, v, thr):
        v = min(max(v, 0), 1)
        self.rect(0, y, 128, 10)
        self.fill(2, y + 2, int(v * 124), 6)
        if 0 < thr < 1:
            self.vline(2 + int(thr * 124), y - 2, 14)


def prox_label(p):
    return "far" if p < 0.15 else ("approach" if p < 0.45 else "NEAR")


def status(o, rssi=-54, pps=99, buzzer=True):
    o.text(0, 0, f"N1 {rssi:4d}dBm {pps:3d}pps {'B' if buzzer else '-'}")
    o.hline(0, 9, 128)


def screen_wifi():
    o = Oled()
    o.centered(2, "Wi-Fi OFDM"); o.centered(12, "motion sensing")
    o.centered(30, "WiFi...", 2); o.centered(54, "YourSSID")
    return o, "1. Connecting to WiFi"


def screen_nohost():
    o = Oled(); status(o)
    o.centered(16, "NO HOST", 2); o.centered(38, "streaming to"); o.centered(50, "192.168.1.50")
    return o, "2. Streaming, aggregator not running"


def screen_calib():
    o = Oled(); status(o)
    o.centered(14, "CALIB", 2); o.centered(36, "keep the room empty"); o.bar(50, 0.06, 0)
    return o, "3. Calibrating empty room"


def screen_idle():
    o = Oled(); status(o)
    o.centered(13, "idle", 2); o.bar(32, 0.03, 0.30)
    o.text(0, 45, f"s0.03 p0.07 {prox_label(0.07)}"); o.text(0, 56, "breath --")
    return o, "4. Empty room, idle"


def screen_motion():
    o = Oled(); status(o, rssi=-57)
    o.centered(13, "MOTION", 2); o.bar(32, 0.92, 0.30)
    o.text(0, 45, f"s0.92 p0.31 {prox_label(0.31)}"); o.text(0, 56, "breath --")
    return o, "5. Person walking toward the link"


def screen_breath():
    o = Oled(); status(o, rssi=-56)
    o.centered(13, "idle", 2); o.bar(32, 0.08, 0.30)
    o.text(0, 45, f"s0.08 p1.00 {prox_label(1.0)}"); o.text(0, 56, "breath 15.2 bpm")
    return o, "6. Sitting still near the link"


def screen_toast():
    o = Oled()
    o.centered(12, "Wi-Fi OFDM"); o.centered(28, "RECAL", 2)
    return o, "7. Button held 2 s"


def to_image(o, scale=4):
    on, off = (120, 200, 255), (8, 10, 14)
    img = Image.new("RGB", (W, H), off)
    pix = img.load()
    for y in range(H):
        for x in range(W):
            if o.fb[y, x]:
                pix[x, y] = on
    return img.resize((W * scale, H * scale), Image.NEAREST)


def main():
    screens = [screen_wifi(), screen_nohost(), screen_calib(), screen_idle(),
               screen_motion(), screen_breath(), screen_toast()]
    sc, pad, cap = 3, 22, 26
    cols = 4
    rows = (len(screens) + cols - 1) // cols
    cw, ch = W * sc + 2 * pad, H * sc + 2 * pad + cap
    sheet = Image.new("RGB", (cols * cw, rows * ch + 40), (245, 246, 248))
    d = ImageDraw.Draw(sheet)
    try:
        f = ImageFont.truetype("DejaVuSans.ttf", 15)
        fb = ImageFont.truetype("DejaVuSans-Bold.ttf", 18)
    except OSError:
        f = fb = ImageFont.load_default()
    d.text((pad, 10), "csi_streamer OLED screens (SSD1306 128x64, rendered from the firmware font and layout)",
           fill=(30, 30, 30), font=fb)
    for i, (o, label) in enumerate(screens):
        x0 = (i % cols) * cw + pad
        y0 = (i // cols) * ch + pad + 40
        d.rectangle([x0 - 8, y0 - 8, x0 + W * sc + 8, y0 + H * sc + 8], fill=(21, 67, 96))
        sheet.paste(to_image(o, sc), (x0, y0))
        d.text((x0, y0 + H * sc + 12), label, fill=(40, 40, 40), font=f)
    out = ROOT / "docs" / "images" / "oled-screens.png"
    sheet.save(out)
    print("written", out)


if __name__ == "__main__":
    main()
