"""Example: OpenAI's live speech-to-speech model with an Ojin avatar face, in LiveKit.

OpenAI's Realtime model hears the user and answers with its own voice, with no
separate speech-to-text, LLM or text-to-speech stages. ``OjinVideoService`` takes the
model's audio and renders the lip-synced avatar from it:

    transport.input() -> user aggregator -> OpenAI Realtime -> [OjinVideoService]
        -> transport.output() -> assistant aggregator

Because ``OjinVideoSettings.webrtc`` is set, the Ojin inference server joins your
LiveKit room as the ``ojin-avatar`` participant and publishes the avatar's audio and
video there itself. The bot only sends the model's audio and control messages to Ojin,
so the transport's audio and video out are disabled.

Full-duplex models stream exact digital silence while they are quiet. ``pipecat-ojin`` 0.1.8 and
newer drop that idle silence so the avatar does not fall behind
(on by default; see "Full-duplex speech-to-speech models" in the repository README).

Install (in a Python 3.11+ virtual environment at the repository root, as in the
README; run from the root, then ``cd examples/openai-realtime``):

    pip install -e . "pipecat-ai[openai,livekit,silero]" python-dotenv

(``-e .`` installs this checkout, which has the idle-silence handling from 0.1.8; once
that is on PyPI, ``pip install pipecat-ojin`` works too.)

Configure a ``.env`` file in the directory you run from (never commit it):

    OJIN_API_KEY, OJIN_CONFIG_ID          from https://ojin.ai
    OPENAI_API_KEY                        a key with Realtime API access and credit
    LIVEKIT_URL                           wss://<your-project>.livekit.cloud
    LIVEKIT_API_KEY, LIVEKIT_API_SECRET   used here to mint the bot and avatar tokens
    LIVEKIT_ROOM_NAME                     optional, defaults to "ojin-demo" (shared; set your own)

Run:

    python openai_realtime_avatar.py

Then join the same room from any LiveKit client with a token for your own participant
(see the README). The bot greets you when you join. The LiveKit server must be
reachable by Ojin, so a server on ``localhost`` will not work.

This example is maintained by Ojin, the company behind the avatar service.
"""

import asyncio
import os
from datetime import timedelta

from dotenv import load_dotenv
from livekit import api as livekit_api
from ojin import is_avatar_identity
from ojin.stv import WebRTCProvider, WebRTCSettings
from pipecat.frames.frames import LLMRunFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
)
from pipecat.services.openai.realtime.events import (
    AudioConfiguration,
    AudioInput,
    InputAudioNoiseReduction,
    InputAudioTranscription,
    SessionProperties,
)
from pipecat.services.openai.realtime.llm import OpenAIRealtimeLLMService
from pipecat.transports.livekit.transport import LiveKitParams, LiveKitTransport
from pipecat.workers.runner import WorkerRunner

from pipecat_ojin import OjinVideoService, OjinVideoSettings

load_dotenv(override=True)

# OpenAI Realtime speaks and listens at 24 kHz PCM. Ojin must be told the same rate.
AUDIO_SAMPLE_RATE = 24000

INSTRUCTIONS = (
    "You are a friendly assistant with a video avatar. Your replies are spoken "
    "aloud, so keep them short and natural: one or two sentences, no lists. "
    "Respond in English."
)


def mint_token(identity: str, room: str, *, avatar: bool = False) -> str:
    """Create a short-lived LiveKit access token for ``identity`` in ``room``.

    The avatar token only needs to join and publish, so it cannot subscribe or send
    data. Its identity must be ``ojin-avatar`` so the bot can tell it apart.
    """
    grants = livekit_api.VideoGrants(
        room_join=True,
        room=room,
        can_publish=True,
        can_subscribe=not avatar,
        can_publish_data=not avatar,
    )
    return (
        livekit_api.AccessToken(
            os.environ["LIVEKIT_API_KEY"], os.environ["LIVEKIT_API_SECRET"]
        )
        .with_identity(identity)
        .with_grants(grants)
        .with_ttl(timedelta(hours=1))
        .to_jwt()
    )


async def main() -> None:
    """Build the pipeline and run it until the user leaves the room."""
    url = os.environ["LIVEKIT_URL"]
    room = os.getenv("LIVEKIT_ROOM_NAME") or "ojin-demo"

    # The bot is a normal LiveKit participant. It publishes nothing itself: the
    # avatar's media comes from Ojin straight into the room.
    transport = LiveKitTransport(
        url,
        mint_token("pipecat-bot", room),
        room,
        params=LiveKitParams(audio_in_enabled=True, audio_out_enabled=False),
    )

    # The speech-to-speech model: it replaces STT, the LLM and TTS. The service's
    # default model is used (Pipecat's own Realtime example does the same). OpenAI's
    # server-side voice detection decides when the user has finished and handles
    # interruptions.
    llm = OpenAIRealtimeLLMService(
        api_key=os.environ["OPENAI_API_KEY"],
        settings=OpenAIRealtimeLLMService.Settings(
            system_instruction=INSTRUCTIONS,
            session_properties=SessionProperties(
                audio=AudioConfiguration(
                    input=AudioInput(
                        transcription=InputAudioTranscription(),
                        noise_reduction=InputAudioNoiseReduction(type="near_field"),
                    )
                ),
            ),
        ),
    )

    # The one line that adds the face. Ojin joins the room as "ojin-avatar" with
    # the token below; give it a long join timeout because a cold start can be slow.
    avatar = OjinVideoService(
        OjinVideoSettings(
            api_key=os.environ["OJIN_API_KEY"],
            config_id=os.environ["OJIN_CONFIG_ID"],
            webrtc=WebRTCSettings(
                provider=WebRTCProvider.LIVEKIT,
                room_url=url,
                token=mint_token("ojin-avatar", room, avatar=True),
                audio_sample_rate=AUDIO_SAMPLE_RATE,
                webrtc_join_timeout_s=90.0,
            ),
        )
    )

    context = LLMContext(
        [{"role": "developer", "content": "Greet the user and ask how you can help."}]
    )
    # OpenAI Realtime drives turn-taking on the server, so no local VAD is needed.
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(context)

    pipeline = Pipeline(
        [
            transport.input(),
            user_aggregator,
            llm,
            avatar,
            transport.output(),
            assistant_aggregator,
        ]
    )
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(
            audio_in_sample_rate=AUDIO_SAMPLE_RATE,
            audio_out_sample_rate=AUDIO_SAMPLE_RATE,
            allow_interruptions=True,
        ),
    )

    user_id: str | None = None  # the participant who started the conversation

    @transport.event_handler("on_audio_track_subscribed")
    async def on_audio_track_subscribed(_transport, participant_id: str) -> None:
        if is_avatar_identity(participant_id):
            # Do not let the bot hear the avatar's own voice.
            await transport.mute_participant(participant_id)

    @transport.event_handler("on_participant_connected")
    async def on_participant_connected(_transport, participant_id: str) -> None:
        nonlocal user_id
        if user_id is None and not is_avatar_identity(participant_id):
            user_id = participant_id
            await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_participant_disconnected")
    async def on_participant_disconnected(
        _transport, participant_id: str, *_args
    ) -> None:
        # Other viewers may come and go; only the user who started the call ends it.
        if participant_id == user_id:
            await worker.cancel()

    runner = WorkerRunner()
    await runner.add_workers(worker)
    await runner.run()


if __name__ == "__main__":
    asyncio.run(main())
