# Changelog

All notable changes to `pipecat-ojin` are documented here. This project follows
[Semantic Versioning](https://semver.org/).

## [0.1.8] - 2026-12-11

- **Fixed: the avatar fell further behind during quiet stretches of a full-duplex
  speech-to-speech model.** Those models stream exact digital silence (all-zero
  PCM) while quiet. The avatar renders it as idle, but it was still queued, so the
  next reply played from the oldest queued silence and the lag grew with every
  quiet second (seconds after a minute or two). `OjinVideoService` and
  `OjinSTVWebRTCService` now pass a short silence through (500 ms), then drop
  older silence and keep only the newest 200 ms as a lead-in to the next audible
  audio, so lag stays flat and speech starts promptly. No noise-floor workaround
  is needed. Normal TTS audio is unchanged unless it holds an all-zero run longer
  than 500 ms (a long pause is then shortened to about 700 ms); set
  `drop_idle_silence=False` to keep such pauses intact.
- New `OjinVideoSettings` fields, all optional: `drop_idle_silence` (default
  `True`; set `False` for the old behaviour), `idle_silence_hangover_ms` (500),
  `idle_silence_preroll_ms` (200) and `idle_silence_peak_threshold` (0 = exact
  digital silence only; raise it to treat very quiet noise as silence too).

## [0.1.7] - 2026-11-23

- Added `examples/foundational/ojin_livekit_avatar.py`, a single-file example that
  runs a voice agent with the Ojin avatar published into a LiveKit room through
  direct WebRTC.
- README: added the company attribution, how to run the examples, and a tested
  Pipecat version note (v1.3.0 and v1.16.0, unit tests).
- Added missing docstrings in `pipecat_ojin.video`. No behaviour changes.

## [0.1.6] - 2026-10-01

- A pushed error now leads with the client's error code when it has one —
  `WEBRTC_JOIN_TIMEOUT: Timed out: the session was not ready within 90 s` — on
  both `OjinVideoService` and `OjinSTVWebRTCService`. The code was dropped
  before, so a pipeline error handler could only guess the cause from the prose.

## [0.1.5] - 2026-09-14

- **Direct WebRTC on `OjinVideoService`.** New `OjinVideoSettings.webrtc`
  (`ojin.stv.WebRTCSettings`): when set, the inference server publishes the
  avatar straight into your Daily or LiveKit room and the service pushes no
  audio/video frames downstream (disable the transport's audio/video out). Every
  lifecycle frame is unchanged; `OjinFirstVideoFrame` is pushed from the client's
  `FIRST_FRAME` event in this mode. Leave `webrtc` unset for the WebSocket path.
- A WebRTC session that cannot be opened (or that loses the room) is a fatal
  `push_error` naming the cause — `WEBRTC_AUTH_FAILED`, `WEBRTC_NETWORK_FAILED`,
  `WEBRTC_INVALID_SETTINGS`, `WEBRTC_JOIN_TIMEOUT`, `WEBRTC_ROOM_LOST` or
  `WEBRTC_NOT_SUPPORTED` — ojin-client 0.11 removed the silent relay fallback.
- `OjinSTVWebRTCService` is kept for existing callers; new code should use
  `OjinVideoService` with `webrtc=`.
- Dependency floor raised: `ojin-client[stv]>=0.11.0`.

## [0.1.4] - 2026-07-17

- `OjinSTVWebRTCService` — direct-WebRTC avatar adapter (`FrameProcessor` over
  `ojin.stv.OjinSTVWebRTCClient`). The inference server publishes the avatar's
  A/V into the room itself, so the service pushes no audio/video frames
  downstream: it forwards TTS audio to the client and maps the client's
  metadata-derived lifecycle events onto the same Pipecat frames
  `OjinVideoService` emits (including the stock speaking-boundary frames and
  the per-session trace dump on End/Cancel).
- Re-export `WebRTCSettings` from `ojin.stv` for caller convenience.
- Fixed the stale `__version__` (reported "0.1.0" since 0.1.1).
- Dependency floor raised: `ojin-client[stv]>=0.9.2` (first release with
  `OjinSTVWebRTCClient`).

## [0.1.0] - 2026-06-17

Initial release. Standalone Pipecat integration for Ojin, built on upstream
`pipecat-ai` and `ojin-client[stv]`:

- `OjinVideoService` — lip-synced talking-avatar face (`FrameProcessor` over
  `ojin.stv.OjinSTVClient`), with an optional playback-start gate and per-session
  Perfetto tracing.
- `examples/ojin-bot/` — a runnable browser/Daily voice + avatar agent.
