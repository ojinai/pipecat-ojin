"""Idle-silence gate: keep digital silence from queueing up ahead of the next speech.

Full-duplex speech-to-speech models (for example the realtime models of the large
LLM providers) stream audio continuously and send exact digital silence (all-zero
PCM) while they are quiet. The Ojin inference server renders all-zero audio as an
idle avatar, not as speech, so the client's audio buffer for the turn keeps growing
with silence that never plays. When speech finally arrives, playback starts from
the oldest queued audio and the avatar runs behind by everything queued: the lag
grows for as long as the quiet lasts.

:class:`IdleSilenceGate` sits in front of ``send_tts_audio``. A short stretch of
silence passes through untouched (natural pauses keep their timing). Beyond that
only the newest ``preroll_ms`` of silence is kept, and it is released just before
the next audible frame so speech starts promptly with a short lead-in. Everything
older is dropped.
"""

from __future__ import annotations

import sys
from array import array
from typing import Any, Optional

_BYTES_PER_SAMPLE = 2


def _is_silent(pcm: bytes, peak_threshold: int) -> bool:
    """Whether every int16 sample in ``pcm`` has ``abs(sample) <= peak_threshold``."""
    if peak_threshold <= 0:
        return not any(pcm)
    usable = len(pcm) - (len(pcm) % _BYTES_PER_SAMPLE)
    samples = array("h")
    samples.frombytes(pcm[:usable])
    if sys.byteorder == "big":  # pragma: no cover - PCM here is little-endian
        samples.byteswap()
    return all(-peak_threshold <= s <= peak_threshold for s in samples)


class IdleSilenceGate:
    """Drop old silence instead of queueing it; keep a short pre-roll for speech."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        hangover_ms: float = 500.0,
        preroll_ms: float = 200.0,
        peak_threshold: int = 0,
    ) -> None:
        """Configure the gate.

        Args:
            enabled: when ``False`` every chunk passes through unchanged.
            hangover_ms: silence forwarded as-is after audible audio (or after a
                reset) before dropping starts.
            preroll_ms: the most silence kept to lead into the next audible chunk.
            peak_threshold: a chunk is silent when every sample's absolute value
                is at most this. ``0`` means exact digital silence only.
        """
        self._enabled = enabled
        self._hangover_ms = max(0.0, hangover_ms)
        self._preroll_ms = max(0.0, preroll_ms)
        self._peak_threshold = max(0, peak_threshold)
        self._silent_ms = 0.0
        self._preroll = bytearray()
        self._format: Optional[tuple[int, int]] = None
        self.dropped_ms = 0.0

    @classmethod
    def from_settings(cls, settings: Any) -> IdleSilenceGate:
        """Build a gate from an ``OjinVideoSettings``."""
        return cls(
            enabled=settings.drop_idle_silence,
            hangover_ms=settings.idle_silence_hangover_ms,
            preroll_ms=settings.idle_silence_preroll_ms,
            peak_threshold=settings.idle_silence_peak_threshold,
        )

    def reset(self) -> None:
        """Forget the silence run and the held pre-roll (new turn or barge-in)."""
        self._silent_ms = 0.0
        self._preroll.clear()

    def process(self, pcm: bytes, sample_rate: int, num_channels: int) -> bytes:
        """Return the PCM to send now (possibly empty) for one incoming chunk."""
        if not self._enabled or not pcm:
            return pcm
        fmt = (sample_rate, num_channels)
        if fmt != self._format:
            self._format = fmt
            self._preroll.clear()
        frame_bytes = num_channels * _BYTES_PER_SAMPLE
        duration_ms = len(pcm) / (sample_rate * frame_bytes) * 1000.0

        if not _is_silent(pcm, self._peak_threshold):
            lead_in = bytes(self._preroll)
            self._preroll.clear()
            self._silent_ms = 0.0
            return lead_in + pcm if lead_in else pcm

        if self._silent_ms < self._hangover_ms:
            self._silent_ms += duration_ms
            return pcm

        self._silent_ms += duration_ms
        self._preroll.extend(pcm)
        keep = int(self._preroll_ms / 1000.0 * sample_rate) * frame_bytes
        excess = len(self._preroll) - keep
        if excess > 0:
            excess -= excess % frame_bytes
            del self._preroll[:excess]
            self.dropped_ms += excess / (sample_rate * frame_bytes) * 1000.0
        return b""
