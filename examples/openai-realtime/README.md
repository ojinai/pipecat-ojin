# OpenAI Realtime + Ojin avatar (Pipecat)

OpenAI's live speech-to-speech model hears you and answers in its own voice, and an
[Ojin](https://ojin.ai) avatar lip-syncs to that voice in a LiveKit room. There is no
separate speech-to-text, LLM or text-to-speech stage:

```
LiveKit mic ─▶ OpenAI Realtime (hears and speaks) ─▶ [OjinVideoService] ─▶ avatar video in the LiveKit room
```

The code is [`openai_realtime_avatar.py`](openai_realtime_avatar.py). Compared with the
[foundational example](../foundational/), `OpenAIRealtimeLLMService` replaces the STT, LLM
and TTS services; `OjinVideoService` sits right after it, in the same slot as after a TTS.

Full-duplex models like this one stream exact digital silence while they are quiet. This
example needs a `pipecat-ojin` release that drops that idle silence (it is on by default;
see "Full-duplex speech-to-speech models" in the [main README](../../README.md)), or the
avatar can fall behind during quiet stretches.

## Try it with your coding agent

Give this to Claude Code, Codex or any coding agent that can run a shell on your machine.
It needs nothing outside this repo. You fill in `.env` yourself, locally: the prompt never
asks for your keys, and the agent only checks that the variable names are set. It starts the
bot and gives you a link that opens your own room in your browser, then leaves it running
until you say "done". It uses paid OpenAI, Ojin and LiveKit sessions while it runs.

<details>
<summary>Show the prompt (copy it with the button)</summary>

```text
Set up the OpenAI Realtime + Ojin avatar example in https://github.com/ojinai/pipecat-ojin on this macOS or Linux machine, start it and open it in my own browser so I can talk to the avatar. Rules: never request, read, print, echo, log or commit any secret value, and never print or share the join link (it holds a token).
1. Prerequisites: stop, and tell me how to install it, if `uv --version` fails (https://docs.astral.sh/uv/; uv fetches Python 3.12 itself). Check `git --version` too.
2. git clone https://github.com/ojinai/pipecat-ojin && cd pipecat-ojin/examples/openai-realtime
3. `uv venv --python ">=3.11" && source .venv/bin/activate && uv pip install pipecat-ojin "pipecat-ai[openai,livekit,silero]" python-dotenv`
4. Keys stay out of this conversation. Tell me to run `(umask 077; cp env.example .env) && chmod 600 .env` myself in examples/openai-realtime and fill in, locally: OJIN_API_KEY and OJIN_CONFIG_ID (from https://ojin.ai), OPENAI_API_KEY (a key with Realtime API access and credit), LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET (a LiveKit Cloud project reachable from the internet, https://cloud.livekit.io), and LIVEKIT_ROOM_NAME set to a name only I use. Wait until I say it is done. Never open, cat or print .env. Then check only that the NAMES have a value: `for n in OJIN_API_KEY OJIN_CONFIG_ID OPENAI_API_KEY LIVEKIT_URL LIVEKIT_API_KEY LIVEKIT_API_SECRET LIVEKIT_ROOM_NAME; do grep -Eq "^(export )?$n=[\"']?[^\"'[:space:]]" .env && echo "$n set" || echo "$n MISSING"; done`. If any is MISSING, tell me which name and wait again. Also tell me LIVEKIT_ROOM_NAME must not be left as the placeholder "ojin-demo-<your-name>" or "ojin-demo".
5. Start the bot: `umask 077; PYTHONUNBUFFERED=1 python openai_realtime_avatar.py > bot.log 2>&1 & echo $! > bot.pid`, then wait about 10 s and check that the process is still running (`kill -0 $(cat bot.pid)`); if not, show me the last lines of bot.log without any secrets and go to step 8.
6. `python join_link.py` writes join-link.txt (private). Open it in my browser without echoing it: `open "$(cat join-link.txt)"` on macOS, `xdg-open "$(cat join-link.txt)"` on Linux. Tell me, without the link: allow the microphone, join, say hello and talk to the avatar. The first avatar video can take 10 to 15 s; the bot greets me when I join; libwebrtc and STUN/TURN log lines can be ignored.
7. Prove it works from bot.log, without secrets: a line showing the OpenAI Realtime connection, and the avatar joining (a participant called ojin-avatar). Report seconds from my joining to the first avatar video. Leave the bot running; say "done" when finished.
8. Cleanup (when I say "done", and also if anything above failed; skip what was never started): `kill $(cat bot.pid)` only if `ps -p $(cat bot.pid) -o command=` still shows openai_realtime_avatar.py; wait 5 s and confirm with `kill -0` that it is gone. Delete bot.log, bot.pid and join-link.txt, and confirm to me. Then report pass or fail per step.
This starts paid OpenAI, Ojin and LiveKit sessions while it runs; that is expected.
```

</details>

## What you need

1. Python 3.11 or newer and a browser with a microphone.
2. An Ojin account at [ojin.ai](https://ojin.ai): an API key (`OJIN_API_KEY`) and a Face model
   config id (`OJIN_CONFIG_ID`).
3. An OpenAI API key (`OPENAI_API_KEY`) with access to the Realtime API and credit. The example
   uses the default Realtime model of the installed Pipecat, like Pipecat's own Realtime example.
4. A [LiveKit Cloud](https://cloud.livekit.io) project (`LIVEKIT_URL`, `LIVEKIT_API_KEY`,
   `LIVEKIT_API_SECRET`). The server must be reachable by Ojin, so `localhost` will not work.

## Run

From the repository root, in a Python 3.11+ virtual environment (see the main README):

```bash
uv pip install pipecat-ojin "pipecat-ai[openai,livekit,silero]" python-dotenv
cd examples/openai-realtime
(umask 077; cp env.example .env) && chmod 600 .env   # then fill in every key, and set your own LIVEKIT_ROOM_NAME
python openai_realtime_avatar.py                      # the bot waits in the room
```

That installs `pipecat-ojin` from PyPI; to run your local checkout instead, run `uv pip install -e .`
in the root too.

In a second terminal in the same directory, create a link to the room and open it:

```bash
python join_link.py                  # writes join-link.txt (owner-only; the link holds a token)
open "$(cat join-link.txt)"          # macOS; xdg-open on Linux
```

Allow the microphone and join. The bot greets you when you join and ends when you leave. The
avatar appears as `ojin-avatar`; its first frame can take around 10 to 15 seconds. libwebrtc and
STUN/TURN errors in the bot's log about unused network interfaces, and Pipecat deprecation
warnings, can be ignored.

## Notes

- OpenAI's server-side voice detection decides when you have finished speaking and handles
  interruptions, so the pipeline has no local VAD.
- Audio runs at 24 kHz both ways. `AUDIO_SAMPLE_RATE` in the example must match what the model emits.
- Ojin joins your LiveKit room as the participant `ojin-avatar` and publishes the avatar there; the bot
  mutes it so the model never hears the avatar's own voice.
- This example is maintained by Ojin, the company behind the avatar service.
