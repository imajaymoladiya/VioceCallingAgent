"""Place an outbound SIP call via the Vobiz trunk and dispatch the Tender247 agent.

Usage:
    python make_call.py <phone_number_e164>

Example:
    python make_call.py +919876543210

Flow:
    1. Generate a unique room name.
    2. Create an explicit agent dispatch so the worker (agent.py) joins the room.
    3. Ask LiveKit SIP service to dial the phone number through the Vobiz trunk
       and bring the answering party into the room as a participant.
    4. The worker streams audio between the caller and the AI pipeline.

The worker (agent.py) MUST be running before placing the call, otherwise the
agent will not be present when the call is answered.
"""

import argparse
import asyncio
import os
import uuid

from dotenv import load_dotenv
from livekit import api

from logging_config import setup_logging

load_dotenv()

logger = setup_logging("make-call")


async def make_call(phone_number: str, room_name: str | None = None) -> None:
    if not phone_number.startswith("+"):
        raise ValueError("phone_number must be E.164 format starting with '+'")

    trunk_id = os.environ["VOBIZ_SIP_TRUNK_ID"]
    agent_name = os.getenv("AGENT_NAME", "tender247-agent")

    if room_name is None:
        room_name = f"call-{uuid.uuid4().hex[:8]}"

    livekit_api = api.LiveKitAPI(
        url=os.environ["LIVEKIT_URL"],
        api_key=os.environ["LIVEKIT_API_KEY"],
        api_secret=os.environ["LIVEKIT_API_SECRET"],
    )

    try:
        logger.info("dispatching agent '%s' to room '%s'", agent_name, room_name)
        await livekit_api.agent_dispatch.create_dispatch(
            api.CreateAgentDispatchRequest(
                agent_name=agent_name,
                room=room_name,
                metadata=phone_number,
            )
        )

        logger.info("placing SIP call to %s via trunk %s", phone_number, trunk_id)
        sip_participant = await livekit_api.sip.create_sip_participant(
            api.CreateSIPParticipantRequest(
                sip_trunk_id=trunk_id,
                sip_call_to=phone_number,
                room_name=room_name,
                participant_identity=f"sip-{phone_number}",
                participant_name="Caller",
                wait_until_answered=True,
            )
        )

        logger.info(
            "call answered | participant=%s identity=%s room=%s",
            sip_participant.participant_id,
            sip_participant.participant_identity,
            room_name,
        )
    except Exception:
        logger.exception("failed to place call to %s", phone_number)
        raise
    finally:
        await livekit_api.aclose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Place outbound SIP call")
    parser.add_argument("phone_number", help="E.164 phone number, e.g. +919876543210")
    parser.add_argument("--room", default=None, help="Optional room name override")
    args = parser.parse_args()

    asyncio.run(make_call(args.phone_number, args.room))


if __name__ == "__main__":
    main()
