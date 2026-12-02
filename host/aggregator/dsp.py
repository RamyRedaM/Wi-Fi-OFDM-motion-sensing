"""Signal processing for CSI motion / proximity / breathing detection.

All functions take amplitude matrices shaped (frames, 52 subcarriers).
"""
import numpy as np


def hampel(x, k=7, t=3.0):
    """Hampel outlier filter: replace samples > t * MAD from the local median."""
    x = np.asarray(x, dtype=float).copy()
    h = k // 2
    if len(x) < k:
        return x
    windows = np.lib.stride_tricks.sliding_window_view(x, k)
    med = np.median(windows, axis=1)
    mad = 1.4826 * np.median(np.abs(windows - med[:, None]), axis=1)
    centre = x[h:len(x) - h]
    bad = (mad > 0) & (np.abs(centre - med) > t * mad)
    centre[bad] = med[bad]
    x[h:len(x) - h] = centre
    return x


def turbulence(amp):
    """Spatial coefficient of variation per frame. Robust to AGC gain steps."""
    amp = np.asarray(amp, dtype=float)
    return amp.std(axis=1) / (amp.mean(axis=1) + 1e-6)


def normalise_gain(amp):
    """Divide each frame by its mean so AGC gain changes cancel out."""
    amp = np.asarray(amp, dtype=float)
    return amp / (amp.mean(axis=1, keepdims=True) + 1e-6)


class Baseline:
    """Empty-room statistics captured during calibration."""

    def __init__(self, amp, rssi, fs):
        g = normalise_gain(amp)
        self.mean = g.mean(axis=0)
        self.std = g.std(axis=0) + 1e-3
        win = max(8, int(fs))
        turb = turbulence(amp)
        steps = range(0, max(1, len(turb) - win), max(1, win // 2))
        variances = [hampel(turb[i:i + win]).var() for i in steps]
        self.turb_var = float(np.median(variances)) + 1e-9
        self.rssi = float(np.median(rssi))
        self.fs = fs


def motion_score(amp_1s, base: Baseline):
    """0..1 score from the variance of spatial turbulence over ~1 s.

    ratio = var(turbulence) / empty-room var.  ratio 1 -> 0.0, ratio 100 -> 1.0
    """
    if amp_1s is None or len(amp_1s) < 10:
        return 0.0
    turb = hampel(turbulence(amp_1s), k=7, t=3.0)
    ratio = turb.var() / base.turb_var
    return float(np.clip(np.log10(max(ratio, 1.0)) / 2.0, 0.0, 1.0))


def proximity_index(amp_05s, rssi_05s, base: Baseline):
    """0..1 index of how strongly a body perturbs the link (relative, not metres).

    Combines the shape change of the CSI amplitude profile against the
    empty-room baseline (in baseline standard deviations) with RSSI loss.
    """
    if amp_05s is None or len(amp_05s) < 5:
        return 0.0, 0.0
    g = normalise_gain(amp_05s).mean(axis=0)
    dev = np.abs(g - base.mean) / base.std
    d_rssi = base.rssi - float(np.mean(rssi_05s))           # positive = attenuation
    idx = np.median(dev) / 4.0 + max(d_rssi, 0.0) / 10.0
    return float(np.clip(idx, 0.0, 1.0)), d_rssi


def breathing_rate(amp, fs, min_seconds=20, band=(0.1, 0.5)):
    """Estimate breathing rate in breaths/min from >= 20 s of quiet CSI.

    Decimate to ~10 Hz, z-score each subcarrier, take the first principal
    component, and find the FFT peak in 0.1-0.5 Hz (6-30 bpm).
    Returns (bpm, snr, freqs, spectrum) or None.
    """
    if amp is None or len(amp) < fs * min_seconds:
        return None
    dec = max(1, int(round(fs / 10.0)))
    m = (len(amp) // dec) * dec
    a = normalise_gain(amp[-m:]).reshape(-1, dec, amp.shape[1]).mean(axis=1)
    a = a - a.mean(axis=0)
    a = a / (a.std(axis=0) + 1e-6)
    u, s, _ = np.linalg.svd(a, full_matrices=False)
    pc = u[:, 0] * s[0]
    pc = pc - np.polyval(np.polyfit(np.arange(len(pc)), pc, 1), np.arange(len(pc)))  # detrend
    fs2 = fs / dec
    n_fft = max(len(pc), 1024)
    spec = np.abs(np.fft.rfft(pc * np.hanning(len(pc)), n=n_fft))
    freqs = np.fft.rfftfreq(n_fft, 1.0 / fs2)
    sel = (freqs >= band[0]) & (freqs <= band[1])
    if sel.sum() < 3:
        return None
    i = int(np.argmax(spec[sel]))
    outside = spec[(freqs > 0.05) & (freqs <= 1.5) & ~sel]
    noise = np.median(outside) if outside.size else np.median(spec[sel])
    snr = float(spec[sel][i] / (noise + 1e-9))
    return float(freqs[sel][i] * 60.0), snr, freqs, spec


def proximity_label(p):
    if p < 0.15:
        return "far / none"
    if p < 0.45:
        return "approaching"
    return "very near link"
