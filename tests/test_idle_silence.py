"""Idle-silence handling: all-zero audio must not build up lag ahead of speech.

The integration tests drive the real ``OjinVideoService`` against a fake client
that feeds the real ``ojin.stv`` Synchronizer, the component that queues audio and
promotes it to playback. The fake server answers each 40 ms of audio it receives
with an idle frame for all-zero audio and a speech frame otherwise, like the
inference server does. "Lag" is the leading silence the avatar must play before
the first real speech sample of a reply, measured when the reply is promoted.
"""

from __future__ import annotations

import random

import pytest
from ojin.stv import STVConfig
from ojin.stv.events import EventEmitter
from ojin.stv.synchronizer import Synchronizer, VideoFrame
from pipecat.frames.frames import (
    InterruptionFrame,
    TTSAudioRawFrame,
    TTSStartedFrame,
)
from pipecat.processors.frame_processor import FrameDirection

from pipecat_ojin._silence import IdleSilenceGate
from pipecat_ojin.video import OjinVideoService, OjinVideoSettings

RATE = 24000
CHUNK_MS = 20
CHUNK_BYTES = RATE * CHUNK_MS // 1000 * 2
TICK_MS = 40


def _zeros(ms: int = CHUNK_MS) -> bytes:
    return b"\x00" * (RATE * ms // 1000 * 2)


def _speech(ms: int = CHUNK_MS) -> bytes:
    return b"\x10\x27" * (RATE * ms // 1000)  # constant 10000


def _lead_zero_ms(buf) -> float:
    data = bytes(buf.bytes_)
    n = len(data) - len(data.lstrip(b"\x00"))
    return n // 2 / RATE * 1000


class _SyncFakeClient:
    """Fake client + fake server around the real Synchronizer."""

    def __init__(self, align: bool = True) -> None:
        self._events = EventEmitter()
        self.sync = Synchronizer(
            STVConfig(initial_buffer_frames=0, align_audio_on_swap=align)
        )
        self.sent_ms = 0.0
        self._pending = bytearray()
        self._in_speech = False
        self.swap_lags: list[float] = []

    def on(self, event):
        return self._events.on(event)

    async def start(self) -> None:
        pass

    async def start_turn(self) -> None:
        self.sync.open_turn()

    async def interrupt(self) -> None:
        self.sync.interrupt()

    async def close(self) -> None:
        pass

    async def send_tts_audio(self, pcm, sample_rate, num_channels) -> None:
        self.sent_ms += len(pcm) / (sample_rate * num_channels * 2) * 1000
        self.sync.add_audio(pcm, sample_rate, num_channels)
        self._pending.extend(pcm)
        frame = RATE * TICK_MS // 1000 * 2
        while len(self._pending) >= frame:
            chunk = bytes(self._pending[:frame])
            del self._pending[:frame]
            silent = not any(chunk)
            if silent:
                ftype, self._in_speech = 0, False
            else:
                ftype = 1 if self._in_speech else 3
                self._in_speech = True
            self.sync.enqueue_video(VideoFrame(ftype, b"", chunk, False, 0))

    def tick(self) -> None:
        res = self.sync.tick()
        if res.swapped and self.sync.current_buffer is not None:
            self.swap_lags.append(_lead_zero_ms(self.sync.current_buffer))

    def queued_ms(self) -> float:
        total = sum(len(b.bytes_) for b in self.sync.audio_buffers)
        if self.sync.current_buffer is not None:
            total += len(self.sync.current_buffer.bytes_)
        return total / 2 / RATE * 1000


async def _run(svc: OjinVideoService, fake: _SyncFakeClient, ms: int, data) -> None:
    """Stream ``ms`` of audio in real time, ticking the synchronizer every 40 ms."""
    for i in range(ms // CHUNK_MS):
        await svc.process_frame(
            TTSAudioRawFrame(audio=data(), sample_rate=RATE, num_channels=1),
            FrameDirection.DOWNSTREAM,
        )
        if (i + 1) % (TICK_MS // CHUNK_MS) == 0:
            fake.tick()


def _service(fake, **kw) -> OjinVideoService:
    svc = OjinVideoService(OjinVideoSettings(**kw), stv_client=fake)
    return svc


async def _full_duplex(svc, fake, *, quiet_s: int, replies: int = 3) -> list[float]:
    """Alternate ``quiet_s`` seconds of digital silence with a 1 s reply."""
    await svc.process_frame(TTSStartedFrame(), FrameDirection.DOWNSTREAM)
    for _ in range(replies):
        await _run(svc, fake, quiet_s * 1000, _zeros)
        await _run(svc, fake, 1000, _speech)
    return fake.swap_lags


@pytest.mark.parametrize("align", [True, False], ids=["align-on", "align-off"])
async def test_without_the_gate_lag_grows_with_every_quiet_second(align) -> None:
    """Reproduces the report: the reply plays from the oldest queued silence."""
    results = {}
    for quiet_s in (2, 4, 8):
        fake = _SyncFakeClient(align)
        svc = _service(fake, drop_idle_silence=False)
        lags = await _full_duplex(svc, fake, quiet_s=quiet_s, replies=1)
        results[quiet_s] = lags[0]
    print(f"gate off, align={align}: lag ms by quiet seconds {results}")
    assert results[4] > results[2] + 1500
    assert results[8] > results[4] + 3500


@pytest.mark.parametrize("align", [True, False], ids=["align-on", "align-off"])
async def test_with_the_gate_lag_stays_flat_however_long_the_quiet(align) -> None:
    results = {}
    for quiet_s in (2, 4, 8, 30):
        fake = _SyncFakeClient(align)
        svc = _service(fake)
        lags = await _full_duplex(svc, fake, quiet_s=quiet_s, replies=1)
        results[quiet_s] = lags[0]
    print(f"gate on, align={align}: lag ms by quiet seconds {results}")
    # hangover (500) + pre-roll (200), independent of the quiet length
    assert max(results.values()) <= 700 + TICK_MS
    assert results[30] == results[8]


async def test_lag_does_not_accumulate_across_replies() -> None:
    fake = _SyncFakeClient()
    svc = _service(fake)
    lags = await _full_duplex(svc, fake, quiet_s=10, replies=5)
    assert len(lags) >= 1
    assert max(lags) <= 700 + TICK_MS
    assert fake.queued_ms() < 1500


async def test_queue_size_bounded_during_long_silence() -> None:
    fake = _SyncFakeClient()
    svc = _service(fake)
    await svc.process_frame(TTSStartedFrame(), FrameDirection.DOWNSTREAM)
    await _run(svc, fake, 60_000, _zeros)
    assert fake.queued_ms() <= 500 + 40
    assert fake.sent_ms <= 500 + 40


async def test_speech_after_silence_sent_with_short_lead_in_only() -> None:
    fake = _SyncFakeClient()
    svc = _service(fake)
    await svc.process_frame(TTSStartedFrame(), FrameDirection.DOWNSTREAM)
    await _run(svc, fake, 5000, _zeros)
    before = fake.sent_ms
    await _run(svc, fake, CHUNK_MS, _speech)
    assert fake.sent_ms - before == pytest.approx(200 + CHUNK_MS)


async def test_normal_tts_audio_passes_through_unchanged() -> None:
    fake = _SyncFakeClient()
    svc = _service(fake)
    await svc.process_frame(TTSStartedFrame(), FrameDirection.DOWNSTREAM)
    rng = random.Random(1)
    sent = bytearray()
    for _ in range(100):
        pcm = bytes(rng.randrange(1, 256) for _ in range(CHUNK_BYTES))
        sent.extend(pcm)
        await svc.process_frame(
            TTSAudioRawFrame(audio=pcm, sample_rate=RATE, num_channels=1),
            FrameDirection.DOWNSTREAM,
        )
    assert bytes(fake.sync.audio_buffers[-1].bytes_) == bytes(sent)


async def test_short_pause_inside_tts_is_kept_as_is() -> None:
    fake = _SyncFakeClient()
    svc = _service(fake)
    await svc.process_frame(TTSStartedFrame(), FrameDirection.DOWNSTREAM)
    stream = _speech(200) + _zeros(400) + _speech(200)
    for i in range(0, len(stream), CHUNK_BYTES):
        await svc.process_frame(
            TTSAudioRawFrame(
                audio=stream[i : i + CHUNK_BYTES], sample_rate=RATE, num_channels=1
            ),
            FrameDirection.DOWNSTREAM,
        )
    assert bytes(fake.sync.audio_buffers[-1].bytes_) == stream


async def test_new_turn_and_interruption_reset_the_hangover() -> None:
    fake = _SyncFakeClient()
    svc = _service(fake)
    await svc.process_frame(TTSStartedFrame(), FrameDirection.DOWNSTREAM)
    await _run(svc, fake, 3000, _zeros)
    await svc.process_frame(InterruptionFrame(), FrameDirection.DOWNSTREAM)
    before = fake.sent_ms
    await _run(svc, fake, 400, _zeros)
    assert fake.sent_ms - before == pytest.approx(400)


class TestGate:
    def test_disabled_is_passthrough(self) -> None:
        gate = IdleSilenceGate(enabled=False)
        for _ in range(100):
            assert gate.process(_zeros(), RATE, 1) == _zeros()

    def test_threshold_treats_noise_floor_as_silence(self) -> None:
        gate = IdleSilenceGate(hangover_ms=0, preroll_ms=0, peak_threshold=4)
        noise = b"\x04\x00\xfc\xff" * 240  # +4, -4
        assert gate.process(noise, RATE, 1) == b""
        loud = b"\x05\x00" * 480
        assert gate.process(loud, RATE, 1) == loud

    def test_exact_zero_threshold_keeps_noise_floor(self) -> None:
        gate = IdleSilenceGate(hangover_ms=0, preroll_ms=0)
        noise = b"\x01\x00" * 480
        assert gate.process(noise, RATE, 1) == noise

    def test_preroll_is_frame_aligned_for_stereo(self) -> None:
        gate = IdleSilenceGate(hangover_ms=0, preroll_ms=10)
        gate.process(b"\x00" * 4800, 24000, 2)
        out = gate.process(b"\x01\x00" * 4, 24000, 2)
        assert len(out) % 4 == 0
        assert len(out) == 24000 * 10 // 1000 * 4 + 8

    def test_format_change_drops_held_preroll(self) -> None:
        gate = IdleSilenceGate(hangover_ms=0, preroll_ms=100)
        gate.process(_zeros(), RATE, 1)
        out = gate.process(b"\x01\x00" * 160, 16000, 1)
        assert out == b"\x01\x00" * 160
