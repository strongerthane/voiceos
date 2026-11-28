"""Energy-based voice activity detection.

Simple RMS-based VAD that classifies audio frames as speech or silence.
Designed to work with the sounddevice capture pipeline already used by
voice_io.py, but can be used standalone.
"""

from __future__ import annotations

from typing import Optional

import numpy as np


class VoiceActivityDetector:
    """Base class for VAD implementations."""

    def is_speech(self, frame: np.ndarray, sample_rate: int) -> bool:
        """Return True if ``frame`` (1D float32 array) contains speech."""
        raise NotImplementedError


class EnergyVAD(VoiceActivityDetector):
    """RMS energy threshold VAD.

    Computes the RMS energy of each frame and compares it against a
    threshold derived from a short calibration period of ambient noise.
    """

    def __init__(self, threshold: float = 150.0,
                 noise_floor_multiplier: float = 1.05,
                 min_threshold: float = 3.0) -> None:
        self.threshold = threshold
        self.noise_floor_multiplier = noise_floor_multiplier
        self.min_threshold = min_threshold
        self._calibrated_threshold: Optional[float] = None

    def calibrate(self, frames: list[np.ndarray], sample_rate: int) -> float:
        """Estimate a per-device threshold from ambient-noise frames.

        Returns the computed threshold (noise_floor * multiplier, floored
        at min_threshold).
        """
        if not frames:
            self._calibrated_threshold = self.min_threshold
            return self._calibrated_threshold
        rms_values = [float(np.sqrt(np.mean(np.square(f.astype(np.float32)))))
                      for f in frames if f.size]
        noise_floor = float(np.median(rms_values)) if rms_values else 50.0
        threshold = max(self.min_threshold,
                        noise_floor * self.noise_floor_multiplier)
        self._calibrated_threshold = threshold
        return threshold

    @property
    def threshold_value(self) -> float:
        return self._calibrated_threshold if self._calibrated_threshold is not None else self.threshold

    def is_speech(self, frame: np.ndarray, sample_rate: int) -> bool:
        rms = float(np.sqrt(np.mean(np.square(frame.astype(np.float32))))) if frame.size else 0.0
        return rms >= self.threshold_value


def rms(frame: np.ndarray) -> float:
    """Return the RMS energy of a float32 audio frame."""
    if frame.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(frame.astype(np.float32)))))
