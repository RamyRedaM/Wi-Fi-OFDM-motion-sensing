"""Offline tests: protocol round trip and DSP on the simulated channel.

  cd host/aggregator && python -m pytest -q tests
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import csi_protocol as proto  # noqa: E402
import dsp  # noqa: E402
import simulate_node as sim  # noqa: E402

FS = 100


def frames(t_start, seconds, seed=1):
    rng = np.random.default_rng(seed)
    amp, rssi = [], []
    for i in range(int(seconds * FS)):
        h, r = sim.channel(t_start + i / FS, rng, 0.25)
        iq = np.zeros(64, dtype=complex)
        iq[sim.SLOTS] = h
        f = proto.parse_csi(proto.build_csi(i, i * 10000, r, 6, 1, 0, b"\x01" * 6, iq))
        amp.append(f.amp)
        rssi.append(f.rssi)
    return np.array(amp), np.array(rssi, dtype=float)


def test_protocol_roundtrip():
    iq = np.zeros(64, dtype=complex)
    iq[sim.SLOTS] = 10 + 5j
    f = proto.parse_csi(proto.build_csi(7, 1234, -50, 6, 3, proto.FLAG_RECAL_REQ, b"\xaa" * 6, iq))
    assert f.seq == 7 and f.node_id == 3 and f.rssi == -50 and f.flags == proto.FLAG_RECAL_REQ
    assert f.amp.shape == (52,)
    assert np.allclose(f.amp, abs(10 + 5j), atol=0.01)
    fb = proto.parse_feedback(proto.build_feedback(3, True, False, 0.5, 0.3, 0.2, 15.0))
    assert fb["motion"] and fb["node_id"] == 3 and abs(fb["breath_bpm"] - 15) < 1e-6


def test_empty_room_is_quiet():
    amp, rssi = frames(0, 30)
    base = dsp.Baseline(amp, rssi, FS)
    test_amp, _ = frames(5, 1, seed=2)
    assert dsp.motion_score(test_amp, base) < 0.2


def test_walking_person_triggers_motion():
    amp, rssi = frames(0, 30)
    base = dsp.Baseline(amp, rssi, FS)
    walk, _ = frames(45, 1, seed=3)
    assert dsp.motion_score(walk, base) > 0.6


def test_sitting_person_is_near_and_breathing_is_found():
    amp, rssi = frames(0, 30)
    base = dsp.Baseline(amp, rssi, FS)
    sit, sit_rssi = frames(60, 30, seed=4)
    prox, _ = dsp.proximity_index(sit[-50:], sit_rssi[-50:], base)
    assert prox > 0.45
    bpm, snr, _, _ = dsp.breathing_rate(sit, FS)
    assert abs(bpm - 15.0) < 1.0 and snr > 3


def test_hampel_removes_spike():
    x = np.random.default_rng(0).normal(0, 1, 50)
    x[25] = 100
    assert abs(dsp.hampel(x)[25]) < 3
