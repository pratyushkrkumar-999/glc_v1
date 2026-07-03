"""Manual live runner for the Telegram adapter.

Drives the real adapter against a real Telegram bot so you can watch a
message (text, photo, or voice note) flow through on_message into a typed
ChannelMessage, and see send() reply back inside Telegram. This is a
developer harness for the demo — it is not imported by the gateway and is
not part of the graded adapter surface.

Setup (PowerShell):
    $env:TELEGRAM_BOT_TOKEN = "123456:paste-your-BotFather-token"
    python -m uv run python glc/channels/catalogue/telegram/dev/live_run.py

Then open Telegram, find your bot, and send it a message or a voice note.
The first person to message the bot is paired as the owner for this demo
so you can see the owner_paired trust level; anyone else stays untrusted,
which is the trust boundary in action. Press Ctrl+C to stop.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any

import httpx

from glc.channels.catalogue.telegram.adapter import Adapter
from glc.channels.envelope import ChannelReply
from glc.security.pairing import get_pairing_store


def _maybe_pair_owner(update: dict[str, Any]) -> None:
    """Demo convenience: pair the first sender we ever see as the owner."""
    store = get_pairing_store()
    if store.owners("telegram"):
        return
    message = update.get("message") or {}
    sender = message.get("from") or {}
    sender_id = str(sender.get("id", ""))
    if not sender_id:
        return
    handle = sender.get("username") or sender_id
    store.force_pair_owner("telegram", sender_id, user_handle=handle)
    print(f"[paired] {handle} ({sender_id}) is now the owner for this demo.\n")


def _reply_text_for(envelope: Any) -> str:
    if envelope.voice_audio_ref:
        return "Got your voice note - resolved to voice_audio_ref."
    if envelope.attachments:
        return "Got your photo - resolved to an image attachment."
    return f"Echo [{envelope.trust_level}]: {envelope.text}"


def _print_envelope(envelope: Any) -> None:
    print("---- inbound ChannelMessage ----")
    print(f"  from            : {envelope.user_handle} ({envelope.channel_user_id})")
    print(f"  trust_level     : {envelope.trust_level}")
    print(f"  text            : {envelope.text}")
    print(f"  voice_audio_ref : {envelope.voice_audio_ref}")
    print(f"  attachments     : {envelope.attachments}")
    print()


async def main() -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN first (get one from @BotFather).")

    adapter = Adapter()  # no mock -> real Bot API mode
    base = f"https://api.telegram.org/bot{token}"
    offset = 0
    print("Listening. Send your bot a text, photo, or voice note. Ctrl+C to stop.\n")

    async with httpx.AsyncClient(timeout=45.0) as client:
        while True:
            resp = await client.get(
                f"{base}/getUpdates",
                params={"offset": offset, "timeout": 30},
            )
            data = resp.json()
            if not data.get("ok"):
                print(f"[telegram error] {data}")
                await asyncio.sleep(2)
                continue

            for update in data.get("result", []):
                offset = update["update_id"] + 1
                _maybe_pair_owner(update)

                envelope = await adapter.on_message(update)
                if envelope is None:
                    continue

                _print_envelope(envelope)
                await adapter.send(
                    ChannelReply(
                        channel="telegram",
                        channel_user_id=envelope.channel_user_id,
                        text=_reply_text_for(envelope),
                    )
                )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nstopped.")
