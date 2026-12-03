"""Continuous listening for SignBridge.

The microphone stays open. A simple voice-activity detector (VAD) splits the
audio into utterances: speech starts when the loudness rises clearly above the
room's background noise, and ends after a short silence. Each utterance is
transcribed with faster-whisper and published as an event the UI polls.

While the app itself is speaking a signed message aloud, audio is ignored, so
the app never transcribes its own voice.
"""

from __future__ import annotations

import logging
import os
import queue
import time
from collections import deque
from dataclasses import dataclass, field
from threading import Event, Lock, Thread
from typing import Callable

import numpy as np

LOGGER = logging.getLogger("signbridge.speech")
SAMPLE_RATE = 16_000
BLOCK_SECONDS = 0.1
BLOCK = int(SAMPLE_RATE * BLOCK_SECONDS)


@dataclass
class SpeechSegmenter:
    """Turn a stream of 100 ms audio blocks into complete utterances."""

    start_factor: float = 3.0       # speech = this many times louder than background
    min_level: float = 0.006        # never treat anything quieter than this as speech
    end_silence: float = 0.8        # seconds of quiet that end an utterance
    min_speech: float = 0.3         # shorter sounds (clicks, coughs) are dropped
    max_utterance: float = 15.0     # long speech is cut and sent in pieces
    pre_roll: float = 0.3           # audio kept from just before speech started
    noise: float = 0.003
    _levels: deque = field(init=False)
    _pre: deque = field(init=False)
    _current: list = field(init=False, default_factory=list)
    _speech_time: float = field(init=False, default=0.0)
    _silence_time: float = field(init=False, default=0.0)

    def __post_init__(self) -> None:
        self._pre = deque(maxlen=max(int(self.pre_roll / BLOCK_SECONDS), 1))
        # Background noise = the quiet end of the last 5 seconds. Speech has
        # pauses between words, so a steady fan or traffic sets this level,
        # while a person talking does not.
        self._levels = deque(maxlen=int(5 / BLOCK_SECONDS))

    @property
    def in_speech(self) -> bool:
        return bool(self._current)

    def reset(self) -> None:
        self._pre.clear()
        self._current = []
        self._speech_time = self._silence_time = 0.0

    def threshold(self) -> float:
        return max(self.noise * self.start_factor, self.min_level)

    def push(self, block: np.ndarray) -> np.ndarray | None:
        """Add one block; return a finished utterance when one ends."""
        level = float(np.sqrt(np.mean(np.square(block)))) if block.size else 0.0
        self._levels.append(level)
        warming_up = len(self._levels) < 5  # learn the room for half a second first
        if not warming_up:
            self.noise = float(np.percentile(self._levels, 20))
        loud = level >= self.threshold()
        duration = block.size / SAMPLE_RATE

        if not self._current:
            if loud and not warming_up:
                self._current = [*self._pre, block]
                self._speech_time, self._silence_time = duration, 0.0
            else:
                self._pre.append(block)
            return None

        self._current.append(block)
        if loud:
            self._speech_time += duration
            self._silence_time = 0.0
        else:
            self._silence_time += duration
        total = sum(b.size for b in self._current) / SAMPLE_RATE
        if self._silence_time < self.end_silence and total < self.max_utterance:
            return None

        audio, spoken = np.concatenate(self._current), self._speech_time
        self._current = []
        self._pre.clear()
        self._speech_time = self._silence_time = 0.0
        return audio if spoken >= self.min_speech else None


@dataclass
class ListenEvent:
    id: int
    text: str
    created: float


class ContinuousListener:
    """Microphone -> VAD -> Whisper, running in background threads."""

    def __init__(self, is_app_speaking: Callable[[], bool], get_whisper: Callable[[], object]):
        self._is_app_speaking = is_app_speaking
        self._get_whisper = get_whisper
        self._lock = Lock()
        self._stop = Event()
        self._thread: Thread | None = None
        self._utterances: queue.Queue = queue.Queue()
        self.events: list[ListenEvent] = []
        self.state = "off"
        self.error = ""
        self.level = 0.0
        self._next_id = 1
        self._transcribing = False

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        with self._lock:
            if self.running and self._stop.is_set():
                self._thread.join(timeout=2)  # a stop is still finishing
            if self.running:
                return
            self._stop.clear()
            self.error = ""
            self.state = "loading"
            self._thread = Thread(target=self._run, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.state = "off"
        self.level = 0.0

    def events_after(self, after: int) -> list[dict]:
        with self._lock:
            return [vars(e) for e in self.events if e.id > after]

    def _publish(self, text: str) -> None:
        with self._lock:
            self.events.append(ListenEvent(self._next_id, text, time.time()))
            self._next_id += 1
            self.events = self.events[-50:]

    def _run(self) -> None:
        try:
            import sounddevice as sd

            self._get_whisper()  # load the model before saying "listening"
            blocks: queue.Queue = queue.Queue()
            worker = Thread(target=self._transcribe_loop, daemon=True)
            worker.start()
            segmenter = SpeechSegmenter()
            quiet_until = 0.0

            def on_audio(data, _frames, _time, _status) -> None:
                blocks.put(data[:, 0].copy())

            with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                blocksize=BLOCK, callback=on_audio):
                while not self._stop.is_set():
                    try:
                        block = blocks.get(timeout=0.5)
                    except queue.Empty:
                        continue
                    self.level = float(np.sqrt(np.mean(np.square(block))))
                    if self._is_app_speaking():
                        # Ignore our own text-to-speech, plus a short echo tail.
                        segmenter.reset()
                        quiet_until = time.monotonic() + 0.4
                        self.state = "paused"
                        continue
                    if time.monotonic() < quiet_until:
                        continue
                    utterance = segmenter.push(block)
                    if utterance is not None:
                        self._utterances.put(utterance)
                    if segmenter.in_speech:
                        self.state = "hearing"
                    elif self._transcribing or not self._utterances.empty():
                        self.state = "transcribing"
                    else:
                        self.state = "listening"
        except Exception as exc:  # microphone missing, permission denied, model download failed
            LOGGER.exception("Continuous listening failed")
            self.error = str(exc)
            self.state = "error"
        finally:
            self._utterances.put(None)
            if self.state != "error":
                self.state = "off"

    def _transcribe_loop(self) -> None:
        whisper = self._get_whisper()
        language = os.getenv("SIGNBRIDGE_SPEECH_LANGUAGE", "en") or None
        while True:
            audio = self._utterances.get()
            if audio is None:
                return
            self._transcribing = True
            try:
                peak = float(np.max(np.abs(audio)))
                if peak > 1e-4:
                    audio = audio * min(0.95 / peak, 8.0)
                segments, _ = whisper.transcribe(
                    audio, language=language, beam_size=5, temperature=0.0,
                    vad_filter=True, condition_on_previous_text=False,
                )
                text = " ".join(s.text for s in segments).strip()
                if text:
                    self._publish(text)
            except Exception:
                LOGGER.exception("Transcription failed")
            finally:
                self._transcribing = False
