"""LiveKit multilingual calling agent for Tender247 support.

Pipeline:
  - VAD: Silero
  - STT: Sarvam Saarika v2.5 (auto-detects Hindi / English / Gujarati / others)
  - LLM: Google Gemini 2.5 Flash
  - TTS: Sarvam Bulbul v2 (target language switched at runtime via tool)

Run as a worker:
    python agent.py dev          # development mode (hot reload)
    python agent.py start        # production mode

The worker registers itself with LiveKit Cloud using the AGENT_NAME from .env.
Outbound calls placed via make_call.py will dispatch this agent to the call room.
"""

import os
from typing import Literal

# Disable OpenTelemetry SDK before importing livekit-agents so the OTLP exporter
# never starts. LiveKit Cloud's telemetry endpoint returns 429 once the free
# quota is hit and floods the log with traceback noise.
os.environ.setdefault("OTEL_SDK_DISABLED", "true")

from dotenv import load_dotenv

from livekit.agents import (
    Agent,
    AgentSession,
    JobContext,
    RoomInputOptions,
    RunContext,
    WorkerOptions,
    cli,
    function_tool,
)
from livekit.plugins import google, sarvam, silero

from logging_config import setup_logging
from prompts import GREETING_INSTRUCTION, TENDER247_SUPPORT_PROMPT

load_dotenv()

logger = setup_logging("tender247-agent")


LANGUAGE_TO_CODE = {
    "english": "en-IN",
    "hindi": "hi-IN",
    "gujarati": "gu-IN",
}


class Tender247SupportAgent(Agent):
    def __init__(self) -> None:
        super().__init__(instructions=TENDER247_SUPPORT_PROMPT)
        self._current_language = "english"

    @function_tool
    async def set_voice_language(
        self,
        context: RunContext,
        language: Literal["english", "hindi", "gujarati"],
    ) -> str:
        """Switch the spoken voice language for replies.

        Call this BEFORE replying whenever the caller starts speaking a different
        language so the next reply is pronounced naturally in that language.

        Args:
            language: One of 'english', 'hindi', 'gujarati'.
        """
        code = LANGUAGE_TO_CODE[language]
        try:
            tts = self.session.tts
            if tts is None:
                logger.warning("set_voice_language called before TTS was attached")
                return "TTS not ready yet"
            tts.update_options(target_language_code=code)
            self._current_language = language
            logger.info("voice language switched -> %s (%s)", language, code)
            return f"Voice language is now {language}."
        except Exception as exc:
            logger.exception("failed to switch voice language to %s", language)
            return f"Could not switch language: {exc}"


async def entrypoint(ctx: JobContext):
    logger.info("agent entrypoint started | room=%s", ctx.room.name)

    try:
        await ctx.connect()
        logger.info("connected to room %s", ctx.room.name)

        session = AgentSession(
            vad=silero.VAD.load(
                min_silence_duration=0.5,
                activation_threshold=0.5,
            ),
            stt=sarvam.STT(
                language="unknown",
                model="saarika:v2.5",
            ),
            llm=google.LLM(
                model="gemini-2.5-flash",
                temperature=0.7,
            ),
            tts=sarvam.TTS(
                target_language_code="en-IN",
                speaker="anushka",
                model="bulbul:v2",
            ),
        )

        @session.on("user_input_transcribed")
        def _on_user_transcript(ev):
            if getattr(ev, "is_final", True):
                logger.info(
                    "USER [%s]: %s",
                    getattr(ev, "language", "?"),
                    getattr(ev, "transcript", ""),
                )

        @session.on("conversation_item_added")
        def _on_item_added(ev):
            item = getattr(ev, "item", None)
            if item is None:
                return
            role = getattr(item, "role", "?")
            text = getattr(item, "text_content", None) or ""
            if text:
                logger.info("%s: %s", role.upper(), text)

        await session.start(
            agent=Tender247SupportAgent(),
            room=ctx.room,
            room_input_options=RoomInputOptions(),
        )
        logger.info("session started")

        await session.generate_reply(instructions=GREETING_INSTRUCTION)
    except Exception:
        logger.exception("agent entrypoint crashed")
        raise


if __name__ == "__main__":
    agent_name = os.getenv("AGENT_NAME", "tender247-agent")
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            agent_name=agent_name,
        )
    )
