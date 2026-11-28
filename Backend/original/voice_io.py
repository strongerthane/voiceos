"""VoiceOS voice input (sounddevice) and Windows System.Speech output.

Microphone capture uses ``sounddevice`` to record 16-bit mono PCM, and
``to_audio_data`` wraps it in SpeechRecognition's native
``AudioData`` object, preserving the existing transcription path.

Transcription: Google Speech Recognition is tried first; on failure it
falls back to the Gemini API (requires GEMINI_API_KEY or GOOGLE_API_KEY
env var). Captured audio is always saved locally under ``audio_captures/``
so the user has a local copy of what was recorded.
"""

from __future__ import annotations

import queue
import subprocess
import time
import wave
import os
from typing import Callable, Dict, List, Optional

try:
    from whisper_filter import is_asr_hallucination, filter_transcript
except Exception:  # whisper_filter module must sit next to voice_io.py
    is_asr_hallucination = None  # type: ignore[assignment]
    filter_transcript = None  # type: ignore[assignment]


SAMPLE_RATE = 16_000
CHANNELS = 1
SAMPLE_WIDTH = 2  # int16 PCM
BLOCKSIZE = 1_024
CALIBRATION_SECONDS = 0.5      # short, so user doesn't speak during it
THRESHOLD_FLOOR = 3.0          # lower floor = more sensitive
THRESHOLD_MULTIPLIER = 1.05    # closer to noise floor = more sensitive
TARGET_PEAK = 28000            # peak-normalize to ~85% of int16 full scale


def list_input_devices() -> List[Dict[str, object]]:
    """Return usable input devices via sounddevice."""
    import sounddevice as sd

    return [
        {"index": index, "name": device["name"],
         "channels": int(device["max_input_channels"]),
         "default_samplerate": float(device["default_samplerate"])}
        for index, device in enumerate(sd.query_devices())
        if device["max_input_channels"] > 0
    ]


def find_working_device(min_rms: float = 2.0, test_duration: float = 0.5) -> Optional[object]:
    """Auto-detect an input device that is actually receiving audio.

    Opens each input device briefly and measures RMS. Returns the device
    with the highest average RMS if any device shows audio activity
    (avg_rms >= min_rms), otherwise returns None so the caller can use
    the default device and let calibration handle it.
    """
    import numpy as np
    import sounddevice as sd

    best_idx: Optional[int] = None
    best_rms = 0.0

    for info in list_input_devices():
        idx = info["index"]
        rms_values: List[float] = []

        def callback(indata, frames, timing, status):
            if status:
                return
            rms = float(np.sqrt(np.mean(np.square(indata.astype(np.float32)))))
            rms_values.append(rms)

        try:
            with sd.InputStream(samplerate=SAMPLE_RATE, channels=1,
                                dtype="int16", blocksize=BLOCKSIZE,
                                device=idx, callback=callback):
                time.sleep(test_duration)
        except Exception:
            continue

        if rms_values:
            avg_rms = float(np.mean(rms_values))
            print(f"[VoiceOS] device [{idx}] {info['name'][:40]} avg_rms={avg_rms:.1f}", flush=True)
            if avg_rms > best_rms:
                best_rms = avg_rms
                best_idx = idx

    if best_rms >= min_rms and best_idx is not None:
        print(f"[VoiceOS] using microphone device [{best_idx}] "
              f"(avg_rms={best_rms:.1f})", flush=True)
        return best_idx

    print(f"[VoiceOS] best device avg_rms={best_rms:.1f} < {min_rms}; using default", flush=True)
    return None


def to_audio_data(pcm: bytes, sample_rate: int, gain: float = 1.0) -> "object":
    """Convert signed 16-bit PCM into SpeechRecognition ``AudioData``.

    Applies an optional fixed gain multiplier, or peak-normalizes when
    ``gain`` is 0 (scales the loudest sample to ``TARGET_PEAK``).
    """
    import numpy as np
    import speech_recognition as sr

    arr = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
    if gain == 0.0:
        peak = float(np.max(np.abs(arr))) if arr.size else 0.0
        if peak > 0:
            gain = TARGET_PEAK / peak
    if gain != 1.0:
        arr = np.clip(arr * gain, -32768, 32767).astype("<i2")
        pcm = arr.tobytes()
    return sr.AudioData(pcm, sample_rate, SAMPLE_WIDTH)


def record_audio_data(
    duration: float = 5.0,
    *,
    device: Optional[object] = None,
    sample_rate: int = SAMPLE_RATE,
    on_level: Optional[Callable[[float], None]] = None,
) -> "object":
    """Record a fixed duration and return it as SpeechRecognition AudioData."""
    import numpy as np
    import sounddevice as sd

    frame_count = max(1, int(duration * sample_rate))
    chunks = queue.Queue()

    def callback(indata, frames, timing, status):
        if status:
            print(f"microphone status: {status}")
        chunks.put(indata.copy())
        level = float(np.sqrt(np.mean(np.square(indata.astype(np.float32)))))
        if on_level:
            on_level(min(1.0, level / 2_000.0))

    # Use explicit sd.InputStream (sd.rec owns its own callback; passing
    # callback= to sd.rec is invalid). Collect exactly N frames from the queue.
    recording = np.empty((frame_count, CHANNELS), dtype=np.int16)
    captured = 0
    try:
        with sd.InputStream(samplerate=sample_rate, channels=CHANNELS,
                            dtype="int16", device=device, callback=callback):
            while captured < frame_count:
                try:
                    chunk = chunks.get(timeout=3.0)
                except queue.Empty as exc:
                    raise TimeoutError("microphone did not deliver audio") from exc
                count = min(len(chunk), frame_count - captured)
                recording[captured:captured + count] = chunk[:count]
                captured += count
    finally:
        if on_level:
            on_level(0.0)
    return to_audio_data(recording.tobytes(), sample_rate)


def _record_utterance(
    timeout: float,
    phrase_time_limit: float,
    *,
    device: Optional[object] = None,
    sample_rate: int = SAMPLE_RATE,
    on_level: Optional[Callable[[float], None]] = None,
) -> "object":
    """Record from first speech until a short silence, as ``AudioData``.

    The callback feeds a queue so nothing touches Tk from the audio thread. A
    brief ambient calibration creates a per-device speech threshold.
    """
    import numpy as np
    import sounddevice as sd

    chunks: "queue.Queue[tuple[bytes, float]]" = queue.Queue()

    def callback(indata, frames, timing, status):
        if status:
            print(f"microphone status: {status}")
        chunk = indata.copy()
        rms = float(np.sqrt(np.mean(np.square(chunk.astype(np.float32)))))
        chunks.put((chunk.tobytes(), rms))
        if on_level:
            on_level(min(1.0, rms / 2_000.0))

    ambient: List[float] = []
    collected: List[bytes] = []
    started = False
    last_voice = 0.0
    listen_started = time.monotonic()
    phrase_started = 0.0

    with sd.InputStream(samplerate=sample_rate, channels=CHANNELS,
                        dtype="int16", blocksize=BLOCKSIZE, device=device,
                        callback=callback):
        calibration_until = listen_started + CALIBRATION_SECONDS
        while time.monotonic() < calibration_until:
            try:
                _, rms = chunks.get(timeout=0.10)
                ambient.append(rms)
            except queue.Empty:
                pass

        noise_floor = float(np.median(ambient)) if ambient else 50.0
        threshold = max(THRESHOLD_FLOOR, noise_floor * THRESHOLD_MULTIPLIER)
        print(f"[VoiceOS] calibration: noise_floor={noise_floor:.1f} threshold={threshold:.1f} device={device}", flush=True)
        if noise_floor < 2.0:
            print("[VoiceOS] WARNING: noise floor is near zero — no microphone audio detected. "
                  "Check Windows microphone privacy settings and ensure the mic is not muted.", flush=True)
        print("Listening…", flush=True)
        while True:
            now = time.monotonic()
            if not started and now - listen_started >= timeout:
                raise TimeoutError("no speech detected before timeout")
            if started and now - phrase_started >= phrase_time_limit:
                break
            try:
                pcm, rms = chunks.get(timeout=0.12)
            except queue.Empty:
                continue
            if not started:
                if rms >= threshold:
                    started = True
                    print(f"[VoiceOS] speech started rms={rms:.1f}", flush=True)
                    phrase_started = now
                    last_voice = now
                    collected.append(pcm)
            else:
                collected.append(pcm)
                if rms >= threshold:
                    last_voice = now
                elif now - last_voice >= 1.0:
                    print(f"[VoiceOS] speech ended rms={rms:.1f}", flush=True)
                    break

    if on_level:
        on_level(0.0)
    if not collected:
        raise TimeoutError("no speech captured")
    return to_audio_data(b"".join(collected), sample_rate, gain=0.0)


def _save_audio_locally(pcm: bytes, sample_rate: int, prefix: str = "utterance") -> Optional[str]:
    """Save captured PCM audio as a WAV file under ``audio_captures/``.

    Returns the file path, or None if saving fails. This gives the user a
    local copy of everything the microphone picked up.
    """
    try:
        os.makedirs("audio_captures", exist_ok=True)
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        path = f"audio_captures/{prefix}_{timestamp}.wav"
        with wave.open(path, "wb") as wf:
            wf.setnchannels(CHANNELS)
            wf.setsampwidth(SAMPLE_WIDTH)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm)
        print(f"[VoiceOS] Audio saved locally: {path}", flush=True)
        return path
    except Exception as exc:
        print(f"[VoiceOS] Failed to save audio locally: {exc}", flush=True)
        return None


def transcribe_audio_gemini(audio: "object") -> str:
    """Transcribe AudioData using the Gemini API as a fallback.

    Requires GEMINI_API_KEY or GOOGLE_API_KEY environment variable.
    Saves the audio to a temporary WAV and sends it to Gemini for
    transcription.
    """
    import google.generativeai as genai

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise ValueError(
            "No Gemini API key found. Set GEMINI_API_KEY or GOOGLE_API_KEY "
            "environment variable to use Gemini transcription fallback."
        )

    genai.configure(api_key=api_key)

    # Save audio to a temporary WAV file for Gemini to process.
    import tempfile
    pcm = audio.frame_data
    sample_rate = audio.sample_rate
    sample_width = audio.sample_width

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name
        with wave.open(tmp_path, "wb") as wf:
            wf.setnchannels(CHANNELS)
            wf.setsampwidth(sample_width)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm)

        # Upload to Gemini and request transcription.
        uploaded = genai.upload_file(tmp_path)
        model = genai.GenerativeModel("gemini-1.5-flash")
        response = model.generate_content([
            "Transcribe this audio file exactly as spoken. Return only the "
            "transcribed text, no additional commentary.",
            uploaded,
        ])
        return response.text.strip()
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def transcribe_audio(audio: "object", recognizer: Optional["object"] = None) -> str:
    """Run an AudioData object through the transcription pipeline.

    Tries Google Speech Recognition first. If that fails (UnknownValueError
    or RequestError), falls back to the Gemini API. Results are passed
    through the ASR hallucination filter so background noise isn't
    transcribed as phantom speech. The raw audio is always saved locally
    under ``audio_captures/`` before transcription.
    """
    import speech_recognition as sr

    # Save a local copy of the captured audio.
    try:
        _save_audio_locally(audio.frame_data, audio.sample_rate)
    except Exception:
        pass

    recognizer = recognizer or sr.Recognizer()
    raw_text = None
    # 1) Try Google Speech Recognition first.
    try:
        raw_text = recognizer.recognize_google(audio)
    except sr.UnknownValueError:
        print("[VoiceOS] Google Speech Recognition could not understand audio, "
              "trying Gemini fallback…", flush=True)
    except sr.RequestError as exc:
        print(f"[VoiceOS] Google Speech request failed: {exc}, "
              "trying Gemini fallback…", flush=True)

    if raw_text is None:
        # 2) Fall back to Gemini API.
        try:
            raw_text = transcribe_audio_gemini(audio)
        except Exception:
            raise ValueError(
                "Transcription failed. Google Speech could not understand the "
                "audio, and Gemini fallback also failed. Try speaking more "
                "clearly or set GEMINI_API_KEY/GOOGLE_API_KEY."
            )

    # Filter known ASR hallucinations (e.g. Whisper/Google emitting
    # "thank you", "bye", "the end" on silence/background noise).
    if filter_transcript is not None:
        filtered = filter_transcript(raw_text)
        if filtered != raw_text:
            if filtered:
                print(f"[VoiceOS] Filtered ASR hallucination: {raw_text!r} -> {filtered!r}", flush=True)
            else:
                print(f"[VoiceOS] Filtered ASR hallucination: {raw_text!r} (silence)", flush=True)
        return filtered
    return raw_text


def listen(
    timeout: float = 3.0,
    phrase_time_limit: float = 5.0,
    *,
    device: Optional[object] = None,
    on_level: Optional[Callable[[float], None]] = None,
) -> Optional[str]:
    """Capture one utterance with sounddevice and return its transcription."""
    try:
        import sounddevice  # noqa: F401 - gives a clear missing-package error
        import speech_recognition  # noqa: F401
    except ImportError as exc:
        print(f"Speech-to-text unavailable: {exc}")
        return None

    # Auto-detect a working microphone when no device is specified.
    # (Calibration in _record_utterance handles threshold per-device.)

    try:
        audio = _record_utterance(timeout, phrase_time_limit, device=device,
                                  on_level=on_level)
    except Exception as exc:
        if on_level:
            on_level(0.0)
        print(f"No speech captured ({exc})")
        return None

    # Energy pre-check: skip STT entirely if captured audio is essentially
    # silence/background noise. This avoids sending non-speech to Google
    # / Gemini which can produce phantom transcripts (hallucinations).
    try:
        import numpy as np
        pcm = np.frombuffer(audio.frame_data, dtype="<i2").astype(np.float32)
        rms = float(np.sqrt(np.mean(np.square(pcm)))) if pcm.size else 0.0
        if rms < 150.0:  # well below typical speech RMS (~2000+)
            print(f"[VoiceOS] captured audio below speech energy (rms={rms:.0f}), skipping STT", flush=True)
            if on_level:
                on_level(0.0)
            return None
    except Exception:
        pass  # if we can't measure, proceed to STT as before

    try:
        text = transcribe_audio(audio)
        print(f"Heard: {text}")
        return text
    except Exception as exc:
        print(f"Could not transcribe ({type(exc).__name__}: {exc})")
        return None


def say(text: str, rate: int = 1) -> bool:
    """Speak through Windows System.Speech (SAPI). Returns True on success."""
    if not text:
        return False
    try:
        # Validate rate is an integer in SAPI's valid range (-10 to 10)
        # to avoid injection or out-of-range behavior via the command string.
        rate = int(rate)
        if rate < -10 or rate > 10:
            rate = max(-10, min(10, rate))
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.Rate = {rate}; "
            "$s.Speak([Console]::In.ReadToEnd())"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            input=text, check=False, timeout=max(15, len(text) // 8),
            capture_output=True, text=True,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f"Text-to-speech failed ({exc})")
        return False


if __name__ == "__main__":
    print("VoiceOS sounddevice diagnostics")
    for microphone in list_input_devices():
        print(f"  [{microphone['index']}] {microphone['name']}")
