# pipecat-ojin

Ojin's [Pipecat](https://github.com/pipecat-ai/pipecat) integration: drop a
**lip-synced talking-avatar face** (`OjinVideoService`) into your existing pipeline in minutes.

`OjinVideoService` is the one stage that turns a voice agent into a video-call
avatar — it lip-syncs to whatever your TTS produces and streams the avatar video
back. It sits in the same slot as other video services in pipecat:

```
transport.input() -> STT -> LLM -> TTS -> [OjinVideoService] -> transport.output()
```

This package is a thin adapter over the framework-agnostic
[`ojin-client`](https://github.com/ojinai/python-sdk) SDK — all avatar behaviour
(A/V sync, audio-as-clock playback, barge-in re-sync) lives in the SDK. It is
**not** a fork of Pipecat — it depends on `pipecat-ai` as a library.

The SDK also **shapes the audio it forwards** to Ojin — priming a lead, then
coalescing your TTS into large chunks — so the inference head never starves and
lip-sync stays stable, whatever cadence your TTS produces. You don't manage
input buffering, the playback clock, or frame-dropping; `OjinVideoService` just
sits after your TTS and lip-syncs to it.

## Maintained by Ojin

`pipecat-ojin` is written and maintained by [Ojin](https://ojin.ai), the company
that provides the avatar service. It is a community integration: the Pipecat team
does not review or maintain it. Report issues at
[github.com/ojinai/pipecat-ojin/issues](https://github.com/ojinai/pipecat-ojin/issues).

## Install

Needs Python 3.11 or newer. Use a virtual environment (macOS ships an older system Python).
If you are trying the examples below, clone this repository first and run these
commands in its root; otherwise run them in your own project:

```bash
uv venv --python ">=3.11" && source .venv/bin/activate   # uv finds or downloads a suitable Python
uv pip install pipecat-ojin
# without uv: python3 -m venv .venv (with a 3.11+ python3) && source .venv/bin/activate && pip install pipecat-ojin
```

This pulls in `pipecat-ai` and `ojin-client[stv]`. You provide the STT / LLM /
TTS services for your pipeline (e.g. `pip install "pipecat-ai[deepgram,groq,elevenlabs]"`).

## Quickstart — the avatar face

```python
from pipecat.pipeline.pipeline import Pipeline
from pipecat_ojin import OjinVideoService, OjinVideoSettings

avatar = OjinVideoService(
    OjinVideoSettings(
        api_key="OJIN_API_KEY",
        config_id="OJIN_CONFIG_ID",   # the Face model to drive
    )
)

pipeline = Pipeline(
    [transport.input(), stt, llm, tts, avatar, transport.output()]
)
```

The avatar's frame size comes from your Face model (`config_id`) — set your
transport's `video_out_width` / `video_out_height` to match it. The size is not
fixed: a test run of the foundational example received 1024×1024 video from the
avatar, so check your own Face model's size.

Get your `OJIN_API_KEY` and a Face model `OJIN_CONFIG_ID` from
[ojin.ai](https://ojin.ai) (docs: [docs.ojin.ai](https://docs.ojin.ai)).

### Session tracing (optional)

Pass an `ojin.stv.OjinSessionTrace` to record a per-call Perfetto trace; the
service dumps it on close:

```python
from ojin.stv import OjinSessionTrace

trace = OjinSessionTrace(session_id="my-call", config_id="OJIN_CONFIG_ID")
avatar = OjinVideoService(OjinVideoSettings(...), session_trace=trace)
```

### Direct WebRTC (LiveKit / Daily)

If your pipeline runs on a LiveKit or Daily transport, Ojin can publish the avatar
**straight into the room** instead of streaming frames through your bot. Add
`webrtc` to the settings — the rest of the pipeline is unchanged:

```python
from ojin.stv import WebRTCProvider
from pipecat_ojin import OjinVideoService, OjinVideoSettings, WebRTCSettings

avatar = OjinVideoService(
    OjinVideoSettings(
        api_key="OJIN_API_KEY",
        config_id="OJIN_CONFIG_ID",
        webrtc=WebRTCSettings(
            provider=WebRTCProvider.LIVEKIT,  # Daily: WebRTCProvider.DAILY
            room_url=room_url,                # your wss:// server URL (Daily: the room URL)
            token=avatar_token,               # the ojin-avatar participant's credential
            audio_sample_rate=24000,          # your TTS output rate
        ),
    )
)
```

`provider` also accepts the plain strings `"livekit"` and `"daily"`.

- The inference server joins as the participant **`ojin-avatar`**. On LiveKit the
  avatar's token must carry that identity and allow publishing; on Daily use a
  meeting token for the room.
- The service pushes **no audio/video frames** in this mode — set the transport's
  `audio_out_enabled` / `video_out_enabled` to `False`. `OjinVideoInitializedFrame`,
  `OjinFirstVideoFrame` and the speaking frames are emitted exactly as before.
- Stop your bot from hearing the avatar: unsubscribe from the participant for which
  `ojin.is_avatar_participant(participant)` (Daily) or
  `ojin.is_avatar_identity(identity)` (LiveKit) is true.
- There is no fallback: if the avatar can't join, or later drops out of the room, the
  service pushes a fatal error naming the cause — `WEBRTC_AUTH_FAILED`,
  `WEBRTC_NETWORK_FAILED`, `WEBRTC_INVALID_SETTINGS`, `WEBRTC_JOIN_TIMEOUT`,
  `WEBRTC_ROOM_LOST` or `WEBRTC_NOT_SUPPORTED`.

`OjinSTVWebRTCService` (the earlier direct-WebRTC adapter) still works, but new
code should use `OjinVideoService` with `webrtc=`.

## Examples

- **Single-file foundational example:**
  [`examples/foundational/ojin_livekit_avatar.py`](examples/foundational/ojin_livekit_avatar.py)
  runs a voice agent (Deepgram, Groq, ElevenLabs) and has the Ojin avatar join a
  LiveKit room through direct WebRTC. The LiveKit server must be reachable by Ojin,
  so a server on `localhost` will not work.

  1. Clone this repository and create the venv in its root (see Install). Install the
     example's dependencies from the root with the command in the file's docstring. That
     command installs `pipecat-ojin` **from PyPI**, not from your checkout. To run your
     local checkout instead (for example when contributing), also run
     `uv pip install -e .` (or `pip install -e .`) in the root. Then `cd examples/foundational`.
  2. Copy [`env.example`](examples/foundational/env.example) to `.env` in that
     directory and fill in every key; it says where
     each one comes from. Set `LIVEKIT_ROOM_NAME` to a name only you use: the
     default, `ojin-demo`, is shared by everyone who runs the example on a project, and
     `env.example` ships a placeholder (`ojin-demo-<your-name>`) that you must replace.
  3. Run `python ojin_livekit_avatar.py`. The bot greets you when you join and
     exits when you (any participant other than the avatar) leave.
  4. Join the room and watch. Create a token for yourself (the example's own
     `livekit` package can do it; use the same room name and the key and secret from
     your `.env`):

     ```bash
     python -c "from livekit import api; print(api.AccessToken('KEY', 'SECRET').with_identity('me').with_grants(api.VideoGrants(room_join=True, room='ojin-demo-<your-name>')).to_jwt())"
     ```

     Then open [meet.livekit.io](https://meet.livekit.io), choose **Custom**, and paste
     your `LIVEKIT_URL` and the token. The avatar appears as `ojin-avatar`; the first
     frame can take around 10 to 15 seconds. libwebrtc and STUN/TURN errors in the
     bot's log about unused network interfaces, and Pipecat deprecation warnings,
     can be ignored.
- **OpenAI Realtime (speech-to-speech):** [`examples/openai-realtime/`](examples/openai-realtime/)
  runs OpenAI's live speech-to-speech model in a LiveKit room with the Ojin avatar rendering
  its voice, with its own README and `env.example`. It relies on the idle-silence handling
  described under "Full-duplex speech-to-speech models" below.
- **Fuller agent:** [`examples/ojin-bot/`](examples/ojin-bot/) is also runnable (browser
  WebRTC or Daily) and has its own README and `env.example`. The foundational example
  above is the one to start with for LiveKit.

## Deployment

`OjinVideoService` connects to Ojin over a WebSocket built for **server-to-server**
use on a stable connection. Run your pipeline on a backend — ideally in **US East**,
near Ojin's inference — for the lowest latency, and deliver the final media to your
users over a realtime transport such as WebRTC or Daily. With direct WebRTC the
avatar's media skips your backend entirely; only the lightweight control channel
runs from your pipeline.

## Troubleshooting

- **Avatar's mouth barely moves** — confirm TTS audio is actually flowing into
  `OjinVideoService`. The SDK shapes the feed for you, so this usually means the
  pipeline isn't producing audio rather than a chunking problem.
- **Garbled or stretched video** — your transport's `video_out_width` /
  `video_out_height` must match the Face model's frame size (`image_size`, e.g. `1024×1024`).
- **Higher latency than expected** — run the pipeline server-side in US East over a
  stable connection; don't run it on an end-user device.
- **`No backend servers available`** — inference capacity is momentarily exhausted; retry shortly.

Full guidance lives at **[docs.ojin.ai](https://docs.ojin.ai)** → Guides → Optimizing Performance / Troubleshooting.

## Full-duplex speech-to-speech models

Full-duplex models stream exact digital silence (all-zero PCM) while they are
quiet. The service passes the first 500 ms of such silence through, then drops
older silence and keeps only the newest 200 ms as a lead-in to the next audible
audio, so the avatar does not fall behind during long quiet stretches. This is on
by default. Audio from normal TTS services is unchanged unless it contains an
all-zero run longer than the 500 ms passthrough (for example a long pause from an
SSML break): such a pause is shortened to about 700 ms. To keep long TTS pauses
intact, or to tune the gate, set `OjinVideoSettings(drop_idle_silence=False)`, `idle_silence_hangover_ms`,
`idle_silence_preroll_ms` or `idle_silence_peak_threshold` (0 means exact digital
silence only).

## Compatibility

| Requirement | Version |
|---|---|
| Python | >= 3.11 |
| `pipecat-ai` | >= 1.3.0 |
| `ojin-client[stv]` | >= 0.11.0 |

**Tested with Pipecat v1.3.0 and v1.16.0** (Python 3.12, `ojin-client` 0.12.4):
the unit suite (`pytest tests`, 73 tests, no network) passes on both, as of
2026-11-18. The suite uses fakes, so it does not exercise a live Ojin session.
The foundational example was checked only for imports and pipeline construction
against both versions; run it against your own accounts before relying on it.

## License

BSD-2-Clause. See [LICENSE](LICENSE).
