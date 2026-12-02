#!/usr/bin/env python3
"""Render a text log as a terminal-style PNG (for documentation).

  python tools/render_terminal.py log.txt out.png [--title "..."]
"""
import argparse

from PIL import Image, ImageDraw, ImageFont


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("out")
    ap.add_argument("--title", default="terminal")
    args = ap.parse_args()
    lines = open(args.log).read().rstrip("\n").split("\n")
    try:
        font = ImageFont.truetype("DejaVuSansMono.ttf", 15)
    except OSError:
        font = ImageFont.load_default()
    lh, pad, bar = 20, 16, 30
    width = max(font.getlength(line) for line in lines) + 2 * pad
    img = Image.new("RGB", (int(width), bar + pad * 2 + lh * len(lines)), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, img.width, bar], fill=(232, 234, 237))
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([12 + i * 20, 9, 24 + i * 20, 21], fill=c)
    d.text((80, 6), args.title, fill=(60, 60, 60), font=font)
    for i, line in enumerate(lines):
        color = (36, 41, 47)
        if "MOTION" in line:
            color = (26, 127, 55)
        elif "CALIBRAT" in line:
            color = (110, 119, 129)
        elif "breath 1" in line or "breath 2" in line:
            color = (130, 80, 223)
        elif line.startswith("[") or line.startswith("$"):
            color = (9, 105, 218)
        d.text((pad, bar + pad + i * lh), line, fill=color, font=font)
    d.rectangle([0, 0, img.width - 1, img.height - 1], outline=(200, 204, 208))
    img.save(args.out)
    print("written", args.out)


if __name__ == "__main__":
    main()
