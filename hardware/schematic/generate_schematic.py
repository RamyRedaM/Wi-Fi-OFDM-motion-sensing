#!/usr/bin/env python3
"""Render the WiFi CSI sensor schematic to SVG and PNG with schemdraw.

Usage:  python generate_schematic.py
Writes schematic.svg / schematic.png next to this script and copies the PNG
into docs/images/.  Requires: pip install schemdraw matplotlib
"""
import shutil
from pathlib import Path

import schemdraw
import schemdraw.elements as elm

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
schemdraw.config(fontsize=11, lw=1.4)

RED, BLUE, GREY, DARK = "#c0392b", "#1f5fbf", "#666666", "#333333"


def net(d, at, name, loc="right", color=BLUE):
    """Net-label flag: dot plus coloured name. Same name = same wire."""
    d.add(elm.Dot(radius=0.08).at(at))
    d.add(elm.Label().at(at).label(name, loc=loc, color=color, fontsize=10))


def title(d, xy, text):
    d.add(elm.Label().at(xy).label(text, fontsize=12, color=GREY, halign="left"))


def pins(spec, side):
    """spec: list of names top->bottom. schemdraw counts slots bottom->top."""
    n = len(spec)
    return [elm.IcPin(name=nm, side=side, slot=f"{n - i}/{n}", anchorname=f"{side[0]}{i + 1}")
            for i, nm in enumerate(spec) if nm]


with schemdraw.Drawing(show=False) as d:
    d.config(unit=2.0)

    # ================================================================ U1 ESP32-S3
    left = ["5V (VBUS)", "GND", "", "U.FL  ANT"]
    right = ["3V3", "GPIO8 / SDA", "GPIO9 / SCL", "GPIO5", "GPIO6", "GPIO4", "GND"]
    esp = d.add(elm.Ic(pins=pins(left, "left") + pins(right, "right"),
                       w=5.0, pinspacing=1.0, edgepadH=0.6, leadlen=1.0,
                       label="U1  ESP32-S3-DevKitC-1U  (N8R8 / N16R8)", lblloc="top",
                       lblsize=12).at((0, 0)))
    net(d, esp.l1, "+5V", loc="left", color=RED)
    net(d, esp.l2, "GND", loc="left", color=DARK)
    net(d, esp.r1, "+3V3", color=RED)
    net(d, esp.r2, "SDA")
    net(d, esp.r3, "SCL")
    net(d, esp.r4, "LED_DRV")
    net(d, esp.r5, "BTN")
    net(d, esp.r6, "BUZ_DRV")
    net(d, esp.r7, "GND", color=DARK)
    d.add(elm.Line().at(esp.l4).left(1.4))
    d.add(elm.Antenna().label("ANT1  2.4 GHz dipole, 3-5 dBi\nRP-SMA via U.FL pigtail", loc="left", fontsize=9))

    # ================================================================ POWER
    px, py = -14.0, 4.0
    title(d, (px, py + 1.4), "POWER  (USB-C on the DevKit)")
    net(d, (px + 1.0, py), "+5V (VBUS)", loc="left", color=RED)
    d.add(elm.Capacitor(polar=True).at((px + 1.0, py)).down(1.8)
          .label("C3  10 µF\n(100 µF ok)", loc="bottom", ofst=(0.9, 0), fontsize=9))
    d.add(elm.Ground(lead=False))
    d.add(elm.Label().at((px + 3.4, py - 0.4)).label(
        "5 V / 1 A USB supply.\nC3 sits close to BZ1 to\nabsorb buzzer current spikes.",
        fontsize=8, color=GREY, halign="left"))

    # ================================================================ BUZZER DRIVER
    zx, zy = -12.5, -6.5
    title(d, (zx, zy + 5.2), "BUZZER DRIVER  (low-side NPN switch)")
    net(d, (zx, zy), "BUZ_DRV", loc="left")
    d.add(elm.Resistor().at((zx, zy)).right(2.4).label("R2  1 kΩ", fontsize=9))
    b = d.here
    q = d.add(elm.BjtNpn(circle=True).anchor("base")
              .label("Q1  S8050 / 2N2222", loc="right", ofst=(0.2, 0), fontsize=9))
    d.add(elm.Dot().at(b))
    d.add(elm.Resistor().at(b).down(2.0).label("R3  10 kΩ\n(pull-down)", loc="top", fontsize=9))
    d.add(elm.Ground(lead=False))
    d.add(elm.Line().at(q.emitter).down(1.2))
    d.add(elm.Ground(lead=False))
    d.add(elm.Line().at(q.collector).up(0.8))
    c_top = d.here
    d.add(elm.Dot())
    d.add(elm.ResistorIEC().up(2.2).label("BZ1\nactive buzzer 5 V\n(+) to top", loc="top", fontsize=9))
    v_top = d.here
    net(d, v_top, "+5V", loc="top", color=RED)
    d.add(elm.Line().at(c_top).right(2.8))
    d.add(elm.Diode().up(2.2).label("D1\n1N4148\nflyback", loc="bottom", fontsize=9))
    d.add(elm.Line().left(2.8))

    # ================================================================ OLED
    ox, oy = 11.5, 3.0
    title(d, (ox, oy + 2.6), "DISPLAY  (I²C, address 0x3C)")
    oled = d.add(elm.Ic(pins=pins(["VCC", "GND", "SCL", "SDA"], "left"),
                        w=3.0, pinspacing=0.9, edgepadH=0.5, leadlen=1.0,
                        label="U2  SSD1306 0.96\" 128x64 OLED", lblloc="top", lblsize=10).at((ox + 4.0, oy - 2.2)).theta(0))
    net(d, oled.l1, "+3V3", loc="left", color=RED)
    net(d, oled.l2, "GND", loc="left", color=DARK)
    net(d, oled.l3, "SCL", loc="left")
    net(d, oled.l4, "SDA", loc="left")
    net(d, (ox + 0.6, oy + 1.0), "+3V3", loc="top", color=RED)
    d.add(elm.Capacitor().at((ox + 0.6, oy + 1.0)).down(1.4).label("C1\n100 nF", loc="bottom", ofst=(0.6, 0), fontsize=9))
    d.add(elm.Ground(lead=False))
    d.add(elm.Label().at((ox, oy - 4.9)).label(
        "C1 close to the OLED VCC pin. Most modules include\n4.7 kΩ SDA/SCL pull-ups; add them if yours does not.",
        fontsize=8, color=GREY, halign="left"))

    # ================================================================ LED
    lx, ly = 12.5, -4.2
    title(d, (lx, ly + 1.3), "MOTION LED")
    net(d, (lx + 0.8, ly), "LED_DRV", loc="left")
    d.add(elm.Resistor().at((lx + 0.8, ly)).right(2.2).label("R1  330 Ω", fontsize=9))
    d.add(elm.LED().right(2.2).label("LED1 green", loc="bottom", fontsize=9))
    d.add(elm.Line().right(0.6))
    d.add(elm.Ground())
    d.add(elm.Label().at((lx, ly - 1.4)).label("≈ 4 mA from a 3.3 V GPIO", fontsize=8, color=GREY, halign="left"))

    # ================================================================ BUTTON
    bx, by = 12.5, -8.0
    title(d, (bx, by + 1.3), "BUTTON  (active low)")
    net(d, (bx + 0.8, by), "BTN", loc="left")
    d.add(elm.Line().at((bx + 0.8, by)).right(1.2))
    j = d.here
    d.add(elm.Dot())
    d.add(elm.Button().right(2.2).label("SW1 tactile", fontsize=9))
    d.add(elm.Line().right(0.6))
    d.add(elm.Ground())
    d.add(elm.Capacitor().at(j).down(1.4).label("C2 100 nF\ndebounce", loc="bottom", ofst=(0.7, 0), fontsize=9))
    d.add(elm.Ground(lead=False))
    d.add(elm.Label().at((bx + 4.2, by - 1.5)).label("internal pull-up\nenabled in firmware",
                                                     fontsize=8, color=GREY, halign="left"))

    # ================================================================ title block
    d.add(elm.Label().at((-14.0, -11.6)).label(
        "Wi-Fi OFDM Motion Sensing  |  ESP32-S3 CSI presence sensor  |  rev 1.0  |  github.com/RamyRedaM/Wi-Fi-OFDM-motion-sensing",
        fontsize=10, color=DARK, halign="left"))
    d.add(elm.Label().at((-14.0, -12.3)).label(
        "Net labels with the same name are connected.  Pins kept free on purpose: GPIO0/3/45/46 (strapping), "
        "GPIO19/20 (USB), GPIO26-37 (flash / PSRAM).",
        fontsize=9, color=GREY, halign="left"))

    d.save(str(HERE / "schematic.svg"), transparent=False)
    d.save(str(HERE / "schematic.png"), dpi=170, transparent=False)

shutil.copy(HERE / "schematic.png", ROOT / "docs" / "images" / "schematic.png")
print("written:", HERE / "schematic.svg", HERE / "schematic.png")
