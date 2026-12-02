# Wi-Fi OFDM Motion Sensing

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE) [![CI](https://github.com/RamyRedaM/Wi-Fi-OFDM-motion-sensing/actions/workflows/ci.yml/badge.svg)](https://github.com/RamyRedaM/Wi-Fi-OFDM-motion-sensing/actions/workflows/ci.yml)

**Detect people moving near your WiFi router, with no camera, by reading the OFDM channel state information (CSI) of ordinary 2.4 GHz WiFi on an ESP32.**

### ▶ Watch: how it works in 10 seconds

[![10-second explainer: a person walks into the Wi-Fi link and the CSI dashboard switches from idle to MOTION](docs/media/wifi-motion-explainer.gif)](docs/media/wifi-motion-explainer.mp4)

*Click the animation for the full-quality MP4 with sound. The scene-by-scene theory is in [section 2.1](#21-the-explainer-video-scene-by-scene).*

![System overview](docs/images/block-diagram.png)

A person who walks into the radio path between your router and a small ESP32 board changes how the 64 OFDM subcarriers of each WiFi frame arrive. This project captures those per-subcarrier changes (the CSI) and turns them into:

| Output | Path A: ESPectre | Path B: aggregator | Path C: WiSense |
|---|:---:|:---:|:---:|
| Motion on/off | ✅ | ✅ | ✅ (presence) |
| Movement score 0 to 1 | ✅ | ✅ | |
| Proximity index ("getting closer to the link") | | ✅ | |
| Breathing rate of a still person | | ✅ | ✅ |
| Activity / fall / people count | | | ✅ |
| Home Assistant entities | ✅ | | |
| Live dashboard + CSV logging | | ✅ | |
| Needs a PC or Raspberry Pi | no | yes | yes |

All three paths use **the same circuit**: an ESP32-S3 with an external antenna, an OLED, a motion LED, a buzzer and a button.

> **What this is not:** CSI gives reliable motion and presence and a relative "how close to the link" signal. It does **not** measure distance in metres and it does **not** produce camera-like images.

---

## Contents

1. [Repository layout](#1-repository-layout)
2. [How it works](#2-how-it-works): [video walkthrough](#21-the-explainer-video-scene-by-scene), [why the stripes appear](#22-why-the-waterfall-shows-diagonal-stripes), [relation to 5G/6G ISAC](#23-relation-to-5g--6g-isac)
3. [Hardware](#3-hardware): bill of materials, schematic, wiring, placement
4. [Path A: ESPectre on ESPHome (easiest)](#4-path-a-espectre-on-esphome-easiest)
5. [Path B: raw CSI streamer + Python aggregator](#5-path-b-raw-csi-streamer--python-aggregator)
6. [Path C: WiSense library](#6-path-c-wisense-library)
7. [Try it without hardware (simulator)](#7-try-it-without-hardware-simulator)
8. [Tuning](#8-tuning)
9. [Troubleshooting](#9-troubleshooting)
10. [UDP protocol reference](#10-udp-protocol-reference)
11. [Verification status](#11-verification-status)
12. [Privacy, credits, license](#12-privacy-credits-license)

---

## 1. Repository layout

```
Wi-Fi-OFDM-motion-sensing/
├── hardware/
│   ├── schematic/generate_schematic.py   # renders schematic.svg / schematic.png
│   ├── schematic/schematic.svg
│   ├── BOM.csv                           # bill of materials
│   └── netlist.csv                       # every net, pin by pin
├── firmware/
│   ├── esphome/                          # Path A
│   │   ├── espectre-s3.yaml              # ESP32-S3 (matches the schematic)
│   │   ├── espectre-c6.yaml              # ESP32-C6 variant (WiFi 6)
│   │   └── secrets.yaml.example
│   └── csi_streamer/                     # Path B / C firmware (ESP-IDF 5.x, C)
│       ├── main/main.c                   # entry point
│       ├── main/csi.c                    # WiFi, CSI capture, ping traffic, UDP tx/rx
│       ├── main/ui.c                     # LED, buzzer, button, OLED screens
│       ├── main/oled.c, font5x7.h        # SSD1306 driver
│       ├── main/csi_proto.h              # UDP packet format
│       └── main/Kconfig.projbuild        # menuconfig options (SSID, IPs, pins)
├── host/
│   ├── aggregator/                       # Path B
│   │   ├── aggregator.py                 # detection, feedback, dashboard, CSV
│   │   ├── dsp.py                        # Hampel, turbulence, proximity, breathing
│   │   ├── csi_protocol.py               # packet parser/builder
│   │   ├── simulate_node.py              # hardware-free CSI simulator
│   │   └── tests/test_pipeline.py
│   └── wisense/wisense_bridge.py         # Path C
├── tools/                                # scripts that generate the docs images
├── docs/images/                          # screenshots and diagrams used below
└── docs/media/                           # explainer video (MP4) and its GIF preview
```

---

## 2. How it works

- A 2.4 GHz 802.11n channel (20 MHz) is **OFDM with 64 subcarriers spaced 312.5 kHz apart**. 52 carry data and pilots; DC and guard subcarriers are empty.
- Every received frame starts with known training symbols (L-LTF). The ESP32 radio estimates the channel per subcarrier, **H(f) = Y(f) / X(f)**, and hands it to the firmware through `esp_wifi_set_csi_rx_cb()`. That complex vector is the CSI.
- A human body reflects, absorbs and scatters 2.4 GHz energy, so moving through the link changes the multipath sum and makes |H(f)| fluctuate across subcarriers. Breathing adds a slow 0.1 to 0.5 Hz ripple.
- To get a steady stream of frames, the ESP32 pings the router about 100 times per second. Each reply is one CSI sample.
- Sensitivity is highest inside the **first Fresnel zone** of the router to ESP32 link: `r = sqrt(lambda * d1 * d2 / (d1 + d2))`. With lambda = 12.3 cm and a 4 m link, the radius at the midpoint is **about 0.35 m**.

Path B's signal chain (`host/aggregator/dsp.py`):

| Step | What | Why |
|---|---|---|
| 1 | Keep 52 used subcarriers, take amplitude | drop DC and guard bins |
| 2 | Divide each frame by its mean | cancels automatic gain control steps |
| 3 | Spatial turbulence = std / mean across subcarriers per frame | one number per frame that jumps with motion |
| 4 | Hampel filter, then variance over 1 s, ratio to empty-room variance | **motion score** `log10(ratio) / 2`, clipped 0 to 1 |
| 5 | On/off hysteresis (4 hits on, 8 hits off at 4 Hz) | stable MOTION / idle |
| 6 | Mean amplitude profile vs. baseline (in baseline σ) + RSSI drop | **proximity index** 0 to 1 |
| 7 | 30 s window, decimate to 10 Hz, first principal component, FFT peak in 6 to 30 bpm | **breathing rate** (only when idle and near) |

### 2.1 The explainer video, scene by scene

[![Explainer video](docs/media/wifi-motion-explainer.gif)](docs/media/wifi-motion-explainer.mp4)

The video is a cartoon illustration of the real pipeline. The left half is the room, the right half is the CSI dashboard. Real dashboard output, from the simulator, is in [section 5.4](#54-run-the-aggregator).

| Time | What you see | What is happening in the radio and the code |
|---|---|---|
| 0 to 2 s | Empty room. Blue dots fly from the router to the ESP32, one per hi-hat tick. The waterfall is faint noise, the score is flat, the state is **idle**. | Each dot is one frame answering the ESP32's ping (the firmware sends about 100 per second). For every frame the radio estimates **H(f)** on 52 subcarriers. With nothing moving, H(f) is a fixed sum of the direct path and wall reflections, so it only changes by receiver noise. This is the **empty-room baseline** the aggregator learns during calibration. |
| 2 s | The door snaps open. | A new scatterer (a person) enters the room, but far from the link: its reflected path is weak, so the CSI barely changes yet. |
| 2.5 to 5 s | The person walks toward the camera into the yellow **sensing zone**. Some dots turn orange and bounce off the chest. Diagonal red/blue stripes grow on the waterfall, the score climbs, the proximity bar fills. | The body adds a reflected path `a·e^(−j2πfτ)` to every subcarrier. As the person moves, the path length (delay τ) changes, so this term rotates in phase and beats against the static paths: subcarrier amplitudes swing up and down (the stripes, explained in 2.2). Entering the **Fresnel zone** makes the reflection strong, so the swings get bigger. The aggregator turns that into a rising **motion score** (variance of spatial turbulence vs. the baseline) and a rising **proximity index** (how far the amplitude profile has moved from the baseline). |
| 5 s | The score crosses the dashed **threshold**. The dashboard flips to **MOTION**, the ESP32's OLED says MOTION, the green LED lights and the buzzer beeps. | The hysteresis logic needs several evaluations above the threshold before it declares MOTION, so a single noisy frame cannot trigger it. The host sends the result back over UDP 5567 and the firmware drives the OLED, LED (GPIO5) and buzzer (GPIO4). In Path A, ESPectre does the same decision on the ESP32 itself. |
| 5.5 to 8 s | The person stands in the link and waves. Stripes keep moving, the score stays high, proximity reads **NEAR**. | Arm motion keeps changing the reflected path, so the variance stays high. If the person stood perfectly still, the score would fall back below the threshold. Then the only remaining signal is breathing: a slow 0.1 to 0.5 Hz ripple that Path B extracts with PCA and an FFT. |
| 8 to 10 s | End card. | |

### 2.2 Why the waterfall shows diagonal stripes

For one subcarrier at frequency *f*, the channel is the static part plus the body's reflection:

```
H(f, t) = H_static(f) + a(t) · exp(−j 2π f τ(t))
```

- **Across subcarriers (vertical axis):** the reflected term's phase changes with *f*, so |H| alternately adds and cancels. The ripple repeats every `1 / Δτ` Hz, where Δτ is the extra delay of the body path compared with the direct path. A person 1.5 m off the link adds roughly 1 m of path (Δτ ≈ 3.3 ns), so one ripple spans about 300 MHz, wider than the 20 MHz channel. Real stripes are therefore broad, often one smooth slope across the whole band. The cartoon squeezes them so they are easy to see.
- **Over time (horizontal axis):** as the person moves, τ(t) changes and the pattern slides. A path-length change of one wavelength (12.3 cm at 2.4 GHz) moves the pattern through a full cycle. That makes the stripes diagonal, and the slant is the **Doppler** of the moving body.
- **Size of the swing:** set by `a(t)`, the strength of the reflection. It is largest inside the first Fresnel zone, which is why the score rises as the person approaches the link and why placement matters (section 3.5).

The ESP32's amplitude-only view loses the absolute phase, because the router's and the ESP32's clocks are not synchronized. Amplitude still carries the add-and-cancel pattern, which is all that motion detection needs.

### 2.3 Relation to 5G / 6G ISAC

This project uses the same idea as Integrated Sensing and Communication (ISAC) in 5G-Advanced and 6G, and as IEEE 802.11bf WLAN sensing: estimate the channel from known reference symbols, remove the static clutter, then look at what changes.

| | This project | 5G-Advanced / 6G ISAC |
|---|---|---|
| Reference signal | 802.11 L-LTF (in every frame) | DMRS, CSI-RS, PRS, SRS or a dedicated sensing RS |
| Geometry | Bistatic: router transmits, ESP32 receives | Monostatic (same gNB) or bistatic / multistatic |
| Clutter removal | Empty-room baseline calibration | Background subtraction / static clutter filtering |
| What it measures | Amplitude change only: motion, presence, breathing | Coherent delay, Doppler and angle: range, velocity, position |
| Bandwidth and antennas | 20 MHz, 1 antenna | Up to hundreds of MHz, massive MIMO arrays |
| Output | "Something moved" + relative proximity | Target detection and tracking with coordinates |

In short, this project shows the detection front end of ISAC on a USD 15 board. Turning it into a radar would need coherent phase, wide bandwidth and antenna arrays.

---

## 3. Hardware

### 3.1 Bill of materials

Full list with notes: [`hardware/BOM.csv`](hardware/BOM.csv). Total about **USD 25 to 30** without the Pi/PC.

| Ref | Part | Notes |
|---|---|---|
| U1 | **ESP32-S3-DevKitC-1U** (N8R8 / N16R8) | -1U has a U.FL connector for an external antenna |
| ANT1 | 2.4 GHz dipole 3 to 5 dBi + U.FL to RP-SMA pigtail | never power the radio without it |
| U2 | SSD1306 0.96" 128x64 I2C OLED (0x3C) | |
| LED1 + R1 | green LED + 330 Ω | motion indicator |
| BZ1, Q1, R2, R3, D1 | 5 V active buzzer, S8050/2N2222, 1 kΩ, 10 kΩ, 1N4148 | low-side switch |
| SW1 + C2 | 6x6 mm button + 100 nF | short press / long press |
| C1, C3 | 100 nF, 10 µF | decoupling |

### 3.2 Schematic

![Schematic](docs/images/schematic.png)

Vector version: [`hardware/schematic/schematic.svg`](hardware/schematic/schematic.svg). It is generated from code, so you can edit and re-render it with `python hardware/schematic/generate_schematic.py`.

### 3.3 Pin map

| ESP32-S3 | Net | Goes to |
|---|---|---|
| 5V (VBUS) | +5V | BZ1 (+), D1 cathode, C3 (+) |
| 3V3 | +3V3 | OLED VCC, C1 |
| GND | GND | OLED GND, LED1 cathode, Q1 emitter, R3, SW1, C1 to C3 |
| **GPIO8** | SDA | OLED SDA |
| **GPIO9** | SCL | OLED SCL |
| **GPIO5** | LED_DRV | R1 330 Ω to LED1 anode |
| **GPIO6** | BTN | SW1 to GND, C2 to GND (internal pull-up) |
| **GPIO4** | BUZ_DRV | R2 1 kΩ to Q1 base, R3 10 kΩ base to GND |
| U.FL | ANT | external dipole |

Kept free on purpose: GPIO0/3/45/46 (strapping), GPIO19/20 (USB), GPIO26 to 37 (flash/PSRAM). ESP32-C6 pin choices are in [`hardware/netlist.csv`](hardware/netlist.csv).

### 3.4 Step-by-step wiring

![Breadboard wiring](docs/images/wiring-breadboard.png)

1. **Antenna first.** Click the U.FL pigtail onto the DevKitC-1U's U.FL socket and screw on the dipole.
2. **Rails.** Put the DevKit across the breadboard centre. Wire **5V** to the bottom red rail, **3V3** to the top red rail, and **GND** to both blue rails (add the GND jumper between the top and bottom blue rails).
3. **OLED.** VCC to 3V3, GND to GND, **SDA to GPIO8**, **SCL to GPIO9**. Place C1 (100 nF) across VCC/GND near the module.
4. **LED.** GPIO5, then R1 (330 Ω), then the LED anode (long leg). LED cathode (short leg, flat side) to GND.
5. **Button.** One side of SW1 to GPIO6, the other side to GND. C2 (100 nF) from GPIO6 to GND.
6. **Buzzer driver.** GPIO4, then R2 (1 kΩ), then the Q1 base. R3 (10 kΩ) from the base to GND. Q1 emitter to GND. Q1 collector to the buzzer (-). Buzzer (+) to 5V. D1 across the buzzer, cathode (band) on 5V. C3 (10 µF) from 5V to GND near the buzzer.
7. **Check before power:** no short between 5V/3V3 and GND (multimeter), LED and D1 polarity, Q1 pin order (S8050 TO-92 flat side facing you: E-B-C; 2N2222 is the same; check your datasheet).

### 3.5 Placement (this matters more than the circuit)

![Placement and Fresnel zone](docs/images/placement-fresnel.png)

- Put the sensor **3 to 5 m** from the router, both at **0.8 to 1.2 m** height, antennas vertical.
- The area you want to watch (a doorway, a walkway) must be **between** the router and the sensor.
- In the router settings, **fix the 2.4 GHz channel** (1, 6 or 11) and use **20 MHz** width. Automatic channel changes break the baseline.
- Keep fans, AC louvres, curtains and pet beds out of the link.
- Drywall is fine. Concrete and rebar walls attenuate a lot: keep the link in the same room or through doorways.

---

## 4. Path A: ESPectre on ESPHome (easiest)

[ESPectre](https://github.com/francescopace/espectre) runs the whole motion pipeline on the ESP32 and is now an official ESPHome component. Nothing else needs to run.

**Requirements:** Python 3.10+, ESPHome **2026.x** (needs ESP-IDF 5.5.3+ under the hood, which ESPHome downloads), a USB-C data cable, and optionally Home Assistant.

```bash
# 1. Install ESPHome
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install esphome

# 2. Secrets
cd firmware/esphome
cp secrets.yaml.example secrets.yaml
python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"   # paste as api_key
#    edit secrets.yaml: wifi_ssid, wifi_password, api_key, ota_password

# 3. Validate, build and flash over USB (first time)
esphome config espectre-s3.yaml
esphome run espectre-s3.yaml          # choose the serial port when asked
```

After the first flash, later updates go over WiFi (`esphome run espectre-s3.yaml` and choose the OTA option).

**What you will see**

1. The board chirps twice on boot.
2. The OLED shows **CALIBRATE**. Leave the room empty until it switches to **idle**.
3. Walk through the link: the movement bar jumps past the threshold marker, the screen shows **MOTION**, the LED lights and the buzzer beeps once.

**Home Assistant:** go to *Settings > Devices & services*. The device is auto-discovered as "WiFi Motion Sensor". Paste the `api_key` when asked. Entities:

| Entity | Type | Use |
|---|---|---|
| Motion | binary_sensor | automations |
| Movement Score | sensor 0 to 1 | graph it to pick a threshold |
| Calibrating | binary_sensor (diagnostic) | |
| Threshold, Motion On Hits, Motion Off Hits | number | tuning from the UI |
| Detection Profile, CSI Traffic Source, CSI Packet Spacing | select | |
| Recalibrate, Restart | button | |
| Sensing, Buzzer Alerts | switch | |
| CSI Accepted Rate, CSI Callback Rate, Traffic TX Rate, WiFi RSSI | sensor | health checks |

**Button:** short press toggles buzzer alerts. Hold for 2 s to recalibrate (three beeps).

Example automation:

```yaml
alias: Hallway light on WiFi motion
triggers:
  - trigger: state
    entity_id: binary_sensor.wifi_motion_sensor_motion
    to: "on"
conditions:
  - condition: sun
    after: sunset
actions:
  - action: light.turn_on
    target:
      entity_id: light.hallway
mode: restart
```

Using an **ESP32-C6** instead? Flash `espectre-c6.yaml` and wire OLED SDA/SCL to GPIO6/7, the LED to GPIO2, the button to GPIO3 and the buzzer driver to GPIO21.

---

## 5. Path B: raw CSI streamer + Python aggregator

Path B gives you every subcarrier, so you can see the signal, log it and experiment with your own DSP. The ESP32 streams CSI over UDP. A Python program on your PC or Raspberry Pi does the detection and **sends the result back** to the board, so the OLED, LED and buzzer still work.

```
ESP32 ──UDP 5566: CSI (24-byte header + 128 bytes I/Q)──▶ aggregator.py
ESP32 ◀──UDP 5567: status (motion, score, proximity, bpm)── aggregator.py
```

### 5.1 Install ESP-IDF (once)

Follow Espressif's guide for your OS ([ESP-IDF get started](https://docs.espressif.com/projects/esp-idf/en/v5.5/esp32s3/get-started/)). On Linux/macOS:

```bash
git clone -b release/v5.5 --recursive https://github.com/espressif/esp-idf.git ~/esp/esp-idf
cd ~/esp/esp-idf && ./install.sh esp32s3
. ~/esp/esp-idf/export.sh            # run this in every new terminal
```

Windows users can use the ESP-IDF Windows installer, or the ESP-IDF extension for VS Code.

### 5.2 Find your PC's IP

The ESP32 needs to know where to send CSI.

```bash
# Linux:   hostname -I
# macOS:   ipconfig getifaddr en0
# Windows: ipconfig   (IPv4 Address of your WiFi/Ethernet adapter)
```

Use a fixed IP or a DHCP reservation for that PC.

### 5.3 Configure, build and flash

```bash
cd firmware/csi_streamer
idf.py set-target esp32s3            # or esp32 / esp32c3
idf.py menuconfig                    # open "CSI Streamer configuration"
```

| Option | Default | Set to |
|---|---|---|
| WiFi SSID / password | YourSSID | your **2.4 GHz** network |
| Aggregator IP | 192.168.1.50 | the PC IP from 5.2 |
| Aggregator UDP port | 5566 | keep |
| Feedback UDP port | 5567 | keep |
| Node ID | 1 | 2, 3, ... for extra boards |
| Gateway ping interval | 10 ms | 10 ms = 100 frames/s |
| OLED attached / address | yes / 0x3C | 0x3D for some modules |
| GPIO pins | 8, 9, 5, 6, 4 | only if you wired differently |

Press `S` to save and `Q` to quit, then:

```bash
idf.py build
idf.py -p /dev/ttyACM0 flash monitor     # Windows: -p COM5 ; macOS: -p /dev/cu.usbmodem*
```

Expected serial log:

```
I (512) main: Wi-Fi OFDM motion sensing node starting
I (530) oled: SSD1306 ready at 0x3C
I (2110) csi: got IP 192.168.1.77  gateway 192.168.1.1
I (2115) csi: AP 9c:53:22:xx:xx:xx  channel 6  rssi -51 dBm
I (2120) csi: ping traffic every 10 ms
I (2125) csi: streaming CSI to 192.168.1.50:5566
I (2130) csi: listening for feedback on UDP 5567
```

Exit the monitor with `Ctrl+]`.

> The C firmware supports ESP32, ESP32-S3 and ESP32-C3. ESP32-C5/C6 use a different CSI configuration structure, and the build stops with a clear error. Use Path A on those chips.

### 5.4 Run the aggregator

```bash
cd host/aggregator
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python aggregator.py --plot --log session.csv
```

Allow UDP 5566 inbound through your firewall. On Windows, accept the prompt. On Linux with ufw: `sudo ufw allow 5566/udp`.

1. When the first packet arrives, the aggregator **calibrates for 30 s**. Keep the room empty.
2. Then it prints one line per evaluation (4 per second) and updates the dashboard.

![Aggregator terminal](docs/images/aggregator-terminal.png)

**Live dashboard** (`--plot`): the top panel shows each subcarrier's deviation from the empty room, the middle panel the score/proximity timeline, and the bottom panel the breathing spectrum.

| Person walking toward the link | Person sitting still next to the link |
|---|---|
| ![Dashboard motion](docs/images/dashboard-motion.png) | ![Dashboard breathing](docs/images/dashboard-breathing.png) |

**OLED screens** (driven by the aggregator's feedback):

![OLED screens](docs/images/oled-screens.png)

| Board indicator | Meaning |
|---|---|
| LED slow blink (1 Hz) | no feedback from the aggregator (not running, wrong IP, firewall) |
| LED fast blink (4 Hz) | calibrating |
| LED on | MOTION |
| one beep | new motion event (when buzzer alerts are on; 3 s cooldown) |
| button short press | buzzer alerts on/off (saved in flash), shows BUZZER ON/OFF |
| button hold 2 s | asks the aggregator to recalibrate, shows RECAL |
| `B` / `-` at top right | buzzer alerts on / off |

### 5.5 Aggregator options

| Option | Default | Meaning |
|---|---|---|
| `--plot` | off | live dashboard window |
| `--log FILE.csv` | off | append every evaluation |
| `--threshold` | 0.30 | motion score threshold |
| `--on-hits` / `--off-hits` | 4 / 8 | evaluations (at 4 Hz) to enter / leave MOTION |
| `--calibration` | 30 | empty-room seconds |
| `--breath-snr` | 3.0 | minimum spectral SNR to report breathing |
| `--node N` | first seen | which node the dashboard shows |
| `--no-feedback` | off | do not send status to the boards |
| `--headless --duration S --save-dashboard F.png` | | server / screenshot mode |

Plot a recorded session:

```bash
python ../../tools/plot_session.py session.csv --out session.png
```

![Session timeline](docs/images/session-timeline.png)

**Several sensors:** flash more boards with Node ID 2, 3 and so on, placed on different sides of the room. Each becomes its own router to sensor link. The aggregator tracks them separately and `--node` selects which one the dashboard shows.

---

## 6. Path C: WiSense library

[WiSense](https://pypi.org/project/wisense/) is a Python library with presence, fall, breathing, activity and occupant-count modules. `host/wisense/wisense_bridge.py` adds a WiSense `CSISource` that reads **this project's UDP stream**, so you keep the Path B firmware and simply run a different program on the PC.

```bash
cd host/wisense
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python wisense_bridge.py --port 5566 --calibration 30
```

Output, once per second:

```
[wisense] present=True  (0.81) | activity=walking      (0.66) | fall=no       | breath=-         | people=1
```

Notes:
- Run either `aggregator.py` or `wisense_bridge.py` on port 5566, not both.
- WiSense does not send feedback to the board, so the OLED shows **NO HOST** while it runs.
- WiSense's detectors are statistical defaults (v0.1.4 at the time of writing). In the simulator test its presence detector did **not** flag the walking person while the Path B aggregator did, so expect to tune WiSense on real captures before relying on it.

---

## 7. Try it without hardware (simulator)

`simulate_node.py` sends packets in exactly the firmware's format. It models a 4 m link as a sum of propagation paths over the 52 subcarriers, plus one person who walks in, sits still breathing at 15 bpm, then leaves:

| Time | Scenario |
|---|---|
| 0 to 35 s | empty room (calibration) |
| 35 to 52 s | person walks from 4 m away toward the middle of the link |
| 52 to 92 s | person sits 0.45 m from the link and breathes at 15 bpm |
| 92 to 106 s | person walks away |
| 106 to 130 s | empty room |

```bash
cd host/aggregator
python aggregator.py --plot                      # terminal 1
python simulate_node.py --feedback-port 5567     # terminal 2 (prints what the OLED would show)
```

Unit tests (protocol round trip, empty-room quiet, walking detected, proximity, breathing within ±1 bpm):

```bash
cd host/aggregator && python -m pytest -q tests
```

---

## 8. Tuning

| Symptom | Change |
|---|---|
| False MOTION in an empty room | raise `--threshold` (Path B) or the **Threshold** number (Path A); raise on-hits |
| Misses slow walking | lower the threshold; Path A: try **Detection Profile = high_accuracy** |
| MOTION drops while someone is still moving | raise `--off-hits` / Motion Off Hits |
| Breathing never appears | sit still within about 0.5 m of the link line for 30 s or more; lower `--breath-snr` to 2.5 |
| Proximity stays low while approaching | expected until the person is within about 1 m of the link line: it measures link disturbance, not distance |
| Detection changes after moving furniture | recalibrate (hold the button for 2 s) |

---

## 9. Troubleshooting

| Problem | Check |
|---|---|
| `fs` (frames/s) far below 100 | some routers rate-limit ping. Move closer (RSSI better than -70 dBm). Path A: set CSI Traffic Source to `dns` |
| OLED stays **NO HOST** | aggregator IP in menuconfig, PC firewall (UDP 5566 in), PC and board on the same subnet, guest WiFi isolation off |
| No packets at all | 2.4 GHz SSID (ESP32-S3 has no 5 GHz); WPA2 or WPA2/WPA3 mixed mode |
| OLED blank | swap SDA/SCL, try address 0x3D (menuconfig, or `address:` in YAML); Path A has `i2c: scan: true` in the log |
| Board resets when the buzzer sounds | add C3 (10 to 100 µF) near the buzzer; use a 1 A supply |
| Baseline drifts after hours | router changed channel or width; fix both, then recalibrate |
| `ESP32-C5/C6 use a different wifi_csi_config_t` build error | expected; use Path A on those chips |
| ESPHome cannot download fonts | needs internet access to fonts.googleapis.com on first build; or point `font: file:` to a local .ttf |

---

## 10. UDP protocol reference

Defined in [`firmware/csi_streamer/main/csi_proto.h`](firmware/csi_streamer/main/csi_proto.h) and mirrored in [`host/aggregator/csi_protocol.py`](host/aggregator/csi_protocol.py). Little-endian.

**CSI packet, ESP32 to host, UDP 5566** (24-byte header + N bytes):

| Offset | Type | Field |
|---|---|---|
| 0 | u32 | magic `0x31495343` ("CSI1") |
| 4 | u32 | sequence number |
| 8 | u32 | RX timestamp, µs |
| 12 | i8 | RSSI, dBm |
| 13 | u8 | channel |
| 14 | u8 | node id |
| 15 | u8 | flags: bit0 button held, bit1 recalibration request |
| 16 | u8[6] | transmitter MAC (the router BSSID) |
| 22 | u16 | N, CSI bytes that follow (128 for L-LTF) |
| 24 | i8[N] | `[imag, real]` per subcarrier; index 0..31 = subcarriers 0..+31, 32..63 = -32..-1 |

**Status packet, host to ESP32, UDP 5567** (24 bytes): `u32 magic 0x314B4246 ("FBK1")`, `u8 node_id`, `u8 motion`, `u8 calibrating`, `u8 reserved`, `f32 score`, `f32 threshold`, `f32 proximity`, `f32 breath_bpm`.

---

## 11. Verification status

What was checked before publishing, and what was not:

| Item | Status |
|---|---|
| `csi_streamer` firmware | **Compiles** with ESP-IDF v5.5 for `esp32s3` and `esp32` with no warnings in project code; image about 803 KB (fits the default 1 MB app partition). **Not yet flashed on a physical board.** |
| ESPHome YAMLs | **Pass `esphome config`** (ESPHome 2026.11.1, which includes the official `espectre` component). Not compiled here. |
| Aggregator + DSP | **Tested end to end** against the simulator: calibration, MOTION on approach and departure, proximity rising near the link, breathing 15.2 bpm for a simulated 15 bpm. Unit tests pass. |
| WiSense bridge | Runs against the simulator with WiSense 0.1.4; see the note in section 6 about its presence detector. |
| Images | Dashboard, terminal and timeline images come from the **simulator**, not a real room. OLED images are pixel renders from the firmware's own font and layout. Schematic and diagrams are generated by the scripts in `hardware/` and `tools/`. |

Real rooms are noisier than the model, so expect to tune thresholds (section 8). Please open an issue with your logs and a `session.csv` if detection misbehaves.

CI (`.github/workflows/ci.yml`) re-runs the unit tests, builds the firmware for both targets and validates the ESPHome configs on every push.

---

## 12. Privacy, credits, license

**Privacy.** Use this only in spaces you own or manage, and tell the people who live there or visit that it is running. WiFi sensing passes through drywall, so it can pick up activity next door. Keep the link inside your own space.

**Credits.**
- [ESPectre](https://github.com/francescopace/espectre) by Francesco Pace: Path A motion engine (ESPHome component).
- [WiSense](https://pypi.org/project/wisense/): Path C detectors.
- [wifi-ghost](https://github.com/heyfinal/wifi-ghost): inspiration for the ESP32 CSI UDP streaming design.
- Espressif ESP-IDF Wi-Fi CSI API (`esp_wifi_set_csi_config`, `esp_wifi_set_csi_rx_cb`).
- Geng, Huang, De la Torre, *DensePose From WiFi*, arXiv:2301.00250 (Carnegie Mellon University), for background on WiFi sensing.

**License.** Copyright (C) 2026 Ramy Reda.

This project is free software: you can redistribute it and/or modify it under the terms of the **GNU General Public License v3.0** as published by the Free Software Foundation. It is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See [LICENSE](LICENSE) for the full text.

ESPectre and WiSense are separate projects and keep their own licenses.
