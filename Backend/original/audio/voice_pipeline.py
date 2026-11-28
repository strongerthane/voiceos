"""End-to-end voice capture pipeline: sounddevice → VAD → STT.

Replaces the monolithic listen() flow with a modular pipeline that can be
wired into the event bus. Captures audio from the microphone, applies
energy-based VAD to detect speech, then transcribes via the STT registry.
"""

from __future__ import annotations

import queue
import time
from typing import Callable, Optional

import numpy as np
import sounddevice as sd

from audio.voice_activity import EnergyVAD, rms
from stt.registry import get_registry

SAMPLE_RATE = 16_000
CHANNELS = 1
SAMPLE_WIDTH = 2  # int16 PCM
BLOCKSIZE = 1_024
CALIBRATION_SECONDS = 0.5
DEFAULT_TIMEOUT = 3.0
DEFAULT_PHRASE_LIMIT = 5.0
SILENCE_END_SEC = 1.0


class VoicePipeline:
    """Capture one utterance and transcribe it.

    Parameters
    ----------
    device : int | None
        sounddevice input device index. None uses the default.
    on_level : callable | None
        Called with a 0-1 level meter value on each audio block.
    vad : EnergyVAD | None
        VAD instance. A new one is created if None.
    stt_provider : str | None
        STT provider name from the registry. None uses the default.
    """

    def __init__(self, device: Optional[int] = None,
                 on_level: Optional[Callable[[float], None]] = None,
                 vad: Optional[EnergyVAD] = None,
                 stt_provider: Optional[str] = None) -> None:
        self.device = device
        self.on_level = on_level
        self.vad = vad or EnergyVAD()
        self.stt_provider = stt_provider
        self.noise_floor: float = 50.0

    def _record_utterance(self, timeout: float, phrase_time_limit: float):
        """Record from first speech until a short silence, returning PCM bytes."""
        chunks: "queue.Queue[tuple[bytes, float]]" = queue.Queue()

        def callback(indata, frames, timing, status):
            if status:
                print(f"microphone status: {status}")
            chunk = indata.copy()
            frame_rms = rms(chunk)
            chunks.put((chunk.tobytes(), frame_rms))
            if self.on_level:
                self.on_level(min(1.0, frame_rms / 2_000.0))

        ambient: list[float] = []
        collected: list[bytes] = []
        started = False
        last_voice = 0.0
        listen_started = time.monotonic()
        phrase_started = 0.0

        with sd.InputStream(samplerate=SAMPLE_RATE, channels=CHANNELS,
                            dtype="int16", blocksize=BLOCKSIZE,
                            device=self.device, callback=callback):
            calibration_until = listen_started + CALIBRATION_SECONDS
            while time.monotonic() < calibration_until:
                try:
                    _, frame_rms = chunks.get(timeout=0.10)
                    ambient.append(frame_rms)
                except queue.Empty:
                    pass

            # Calibrate VAD from ambient RMS captured during the warm-up.
            if ambient:
                noise_floor = float(np.median(ambient))
                self.noise_floor = noise_floor
                threshold = max(3.0, noise_floor * 1.05)
                self.vad._calibrated_threshold = threshold
                print(f"[VoiceOS] calibration: noise_floor={noise_floor:.1f} "
                      f"threshold={threshold:.1f}", flush=True)
            else:
                self.vad._calibrated_threshold = 3.0
                print("[VoiceOS] WARNING: no ambient audio captured during "
                      "calibration", flush=True)

            print("Listening…", flush=True)
            while True:
                now = time.monotonic()
                if not started and now - listen_started >= timeout:
                    raise TimeoutError("no speech detected before timeout")
                if started and now - phrase_started >= phrase_time_limit:
                    break
                try:
                    pcm, frame_rms = chunks.get(timeout=0.12)
                except queue.Empty:
                    continue
                if not started:
                    if frame_rms >= self.vad.threshold_value:
                        started = True
                        phrase_started = now
                        last_voice = now
                        collected.append(pcm)
                        print(f"[VoiceOS] speech started rms={frame_rms:.1f}",
                              flush=True)
                else:
                    collected.append(pcm)
                    if frame_rms >= self.vad.threshold_value:
                        last_voice = now
                    elif now - last_voice >= SILENCE_END_SEC:
                        print(f"[VoiceOS] speech ended rms={frame_rms:.1f}",
                              flush=True)
                        break

        if self.on_level:
            self.on_level(0.0)
        if not collected:
            raise TimeoutError("no speech captured")
        return b"".join(collected)

    def listen(self, timeout: float = DEFAULT_TIMEOUT,
               phrase_time_limit: float = DEFAULT_PHRASE_LIMIT,
               skip_silence: bool = True) -> Optional[str]:
        """Capture one utterance and return its transcription.

        Returns None if no speech was captured, the audio was below the
        energy threshold (silence), or transcription failed.
        """
        try:
            import sounddevice  # noqa: F401
        except ImportError as exc:
            print(f"Speech-to-text unavailable: {exc}")
            return None

        try:
            pcm = self._record_utterance(timeout, phrase_time_limit)
        except Exception as exc:
            if self.on_level:
                self.on_level(0.0)
            print(f"No speech captured ({exc})")
            return None

        # Energy pre-check: skip STT on near-silence. Threshold is relative
        # to the calibrated noise floor so quiet mics and quiet rooms still work.
        if skip_silence:
            try:
                arr = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
                energy = rms(arr)
                silence_threshold = max(50.0, self.noise_floor * 3.0)
                if energy < silence_threshold:
                    print(f"[VoiceOS] captured audio below speech energy "
                          f"(rms={energy:.0f} < {silence_threshold:.0f}), "
                          f"skipping STT", flush=True)
                    if self.on_level:
                        self.on_level(0.0)
                    return None
            except Exception:
                pass

        try:
            from stt.registry import get_registry
            text = get_registry().transcribe(pcm, SAMPLE_RATE,
                                             provider_name=self.stt_provider)
            print(f"Heard: {text}")
            return text
        except Exception as exc:
            print(f"Could not transcribe ({type(exc).__name__}: {exc})")
            return None
