"""One-time setup for the outbound SIP trunk on LiveKit.

Use this only if you need to (re)create the trunk on LiveKit. The Vobiz trunk
ID provided in .env (VOBIZ_SIP_TRUNK_ID) appears to already exist, so you
typically do NOT need to run this. Run only when:

    - Setting up LiveKit + Vobiz for the first time, OR
    - The existing trunk was deleted, OR
    - You need to verify / list current trunks.

Commands:
    python setup_sip_trunk.py list           # show all outbound trunks
    python setup_sip_trunk.py create         # create the Vobiz outbound trunk
    python setup_sip_trunk.py delete <id>    # delete a trunk by id
"""

import argparse
import asyncio
import logging
import os

from dotenv import load_dotenv
from livekit import api

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("sip-setup")


def _client() -> api.LiveKitAPI:
    return api.LiveKitAPI(
        url=os.environ["LIVEKIT_URL"],
        api_key=os.environ["LIVEKIT_API_KEY"],
        api_secret=os.environ["LIVEKIT_API_SECRET"],
    )


async def list_trunks() -> None:
    lk = _client()
    try:
        trunks = await lk.sip.list_sip_outbound_trunk(api.ListSIPOutboundTrunkRequest())
        if not trunks.items:
            print("No outbound trunks configured.")
            return
        for t in trunks.items:
            print(f"- id={t.sip_trunk_id} name={t.name} address={t.address} numbers={list(t.numbers)}")
    finally:
        await lk.aclose()


async def create_trunk() -> None:
    lk = _client()
    try:
        trunk = api.SIPOutboundTrunkInfo(
            name="Vobiz Outbound",
            address=os.environ["VOBIZ_SIP_DOMAIN"],
            numbers=[os.environ["VOBIZ_OUTBOUND_NUMBER"]],
            auth_username=os.environ["VOBIZ_USERNAME"],
            auth_password=os.environ["VOBIZ_PASSWORD"],
        )
        result = await lk.sip.create_sip_outbound_trunk(
            api.CreateSIPOutboundTrunkRequest(trunk=trunk)
        )
        print(f"Created trunk: {result.sip_trunk_id}")
        print("Add this to your .env as VOBIZ_SIP_TRUNK_ID")
    finally:
        await lk.aclose()


async def delete_trunk(trunk_id: str) -> None:
    lk = _client()
    try:
        await lk.sip.delete_sip_trunk(api.DeleteSIPTrunkRequest(sip_trunk_id=trunk_id))
        print(f"Deleted trunk: {trunk_id}")
    finally:
        await lk.aclose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage LiveKit SIP outbound trunks")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("create")
    delete = sub.add_parser("delete")
    delete.add_argument("trunk_id")

    args = parser.parse_args()

    if args.cmd == "list":
        asyncio.run(list_trunks())
    elif args.cmd == "create":
        asyncio.run(create_trunk())
    elif args.cmd == "delete":
        asyncio.run(delete_trunk(args.trunk_id))


if __name__ == "__main__":
    main()
