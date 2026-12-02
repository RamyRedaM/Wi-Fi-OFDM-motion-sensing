"""Wire protocol shared with firmware/csi_streamer/main/csi_proto.h (little-endian)."""
import struct
from dataclasses import dataclass

import numpy as np

CSI_MAGIC = 0x31495343        # "CSI1"
FEEDBACK_MAGIC = 0x314B4246   # "FBK1"

CSI_HDR = struct.Struct("<IIIbBBB6sH")      # 24 bytes, csi_hdr_t
FEEDBACK = struct.Struct("<IBBBBffff")      # 24 bytes, feedback_t

FLAG_BUTTON = 0x01
FLAG_RECAL_REQ = 0x02

# ESP32 L-LTF order: index 0..31 = subcarriers 0..+31, index 32..63 = -32..-1.
# Drop DC (0) and the guard bands (+27..+31, -32..-27): 52 usable subcarriers.
USED_SUBCARRIERS = np.r_[1:27, 38:64]
N_USED = len(USED_SUBCARRIERS)


@dataclass
class CsiFrame:
    seq: int
    ts_us: int
    rssi: int
    channel: int
    node_id: int
    flags: int
    mac: str
    amp: np.ndarray      # (52,) float32 amplitudes
    phase: np.ndarray    # (52,) float32 raw phases (radians)


def parse_csi(data: bytes):
    """Return a CsiFrame, or None if the datagram is not a valid L-LTF CSI packet."""
    if len(data) < CSI_HDR.size:
        return None
    magic, seq, ts_us, rssi, ch, node, flags, mac, n = CSI_HDR.unpack_from(data)
    if magic != CSI_MAGIC or n < 128 or len(data) < CSI_HDR.size + n:
        return None
    raw = np.frombuffer(data, dtype=np.int8, count=128, offset=CSI_HDR.size).astype(np.float32)
    iq = raw.reshape(64, 2)                  # ESP32 stores [imag, real] per subcarrier
    h = (iq[:, 1] + 1j * iq[:, 0])[USED_SUBCARRIERS]
    return CsiFrame(seq, ts_us, rssi, ch, node, flags, mac.hex(":"),
                    np.abs(h).astype(np.float32), np.angle(h).astype(np.float32))


def build_csi(seq, ts_us, rssi, channel, node_id, flags, mac: bytes, iq64: np.ndarray) -> bytes:
    """Pack a CSI datagram. iq64: complex array of 64 subcarriers in ESP32 order."""
    buf = np.empty(128, dtype=np.int8)
    buf[0::2] = np.clip(np.round(iq64.imag), -128, 127).astype(np.int8)
    buf[1::2] = np.clip(np.round(iq64.real), -128, 127).astype(np.int8)
    hdr = CSI_HDR.pack(CSI_MAGIC, seq & 0xFFFFFFFF, ts_us & 0xFFFFFFFF, int(rssi),
                       channel, node_id, flags, mac, 128)
    return hdr + buf.tobytes()


def build_feedback(node_id, motion, calibrating, score, threshold, proximity, breath_bpm) -> bytes:
    return FEEDBACK.pack(FEEDBACK_MAGIC, node_id, int(bool(motion)), int(bool(calibrating)), 0,
                         float(score), float(threshold), float(proximity), float(breath_bpm or 0.0))


def parse_feedback(data: bytes):
    if len(data) != FEEDBACK.size:
        return None
    magic, node, motion, cal, _, score, thr, prox, bpm = FEEDBACK.unpack(data)
    if magic != FEEDBACK_MAGIC:
        return None
    return dict(node_id=node, motion=bool(motion), calibrating=bool(cal), score=score,
                threshold=thr, proximity=prox, breath_bpm=bpm)
