"""Voice-note handling tests for the Telegram adapter.

The six structural tests plus the photo behavioural test are locked under
``tests/channels/test_telegram.py`` and own the envelope contract. This
slot-local suite covers the voice-note path added on top of that base:
an inbound Telegram ``voice`` object must resolve through ``getFile`` and
land on ``ChannelMessage.voice_audio_ref`` — the envelope's dedicated
audio channel — rather than as a generic file Attachment.

Wire-format basis: https://core.telegram.org/bots/api#voice
"""

from __future__ import annotations

from typing import Any

import pytest

from glc.channels.catalogue.telegram.adapter import Adapter
from glc.channels.envelope import ChannelMessage
from glc.security.pairing import get_pairing_store
from tests.channels.mocks.telegram_mock import OWNER_ID, OWNER_TG_ID, TelegramMock

VOICE_FILE_ID = "AwADBAADVOICE123"


def _voice_update(mock: TelegramMock, *, file_id: str = VOICE_FILE_ID) -> dict[str, Any]:
    """Queue a real-shaped owner voice Update and register its getFile row."""
    mock._files[file_id] = {
        "file_id": file_id,
        "file_unique_id": "uniq_v",
        "file_size": 4444,
        "file_path": f"voice/file_{file_id}.oga",
    }
    return {
        "update_id": 20001,
        "message": {
            "message_id": 555,
            "date": 1441645700,
            "chat": {"id": OWNER_TG_ID, "type": "private", "username": "owner"},
            "from": {"id": OWNER_TG_ID, "is_bot": False, "username": "owner"},
            "voice": {
                "file_id": file_id,
                "file_unique_id": "uniq_v",
                "duration": 3,
                "mime_type": "audio/ogg",
                "file_size": 4444,
            },
        },
    }


@pytest.fixture
def mock() -> TelegramMock:
    return TelegramMock()


@pytest.fixture
def pair_owner():
    store = get_pairing_store()
    store.force_pair_owner("telegram", OWNER_ID, user_handle="owner")
    yield
    store.revoke("telegram", OWNER_ID)


@pytest.mark.asyncio
async def test_voice_note_resolves_to_voice_audio_ref(mock, pair_owner):
    """A voice Update resolves its file_id via getFile and encodes the
    resolved file_path on voice_audio_ref, not as a file Attachment."""
    adapter = Adapter(config={"mock": mock})
    msg = await adapter.on_message(_voice_update(mock))
    assert isinstance(msg, ChannelMessage)
    assert msg.voice_audio_ref is not None
    assert f"voice/file_{VOICE_FILE_ID}.oga" in msg.voice_audio_ref
    assert msg.attachments == [], "a voice note must not leak into attachments"
    assert msg.text is None


@pytest.mark.asyncio
async def test_voice_note_carries_trust_level(mock, pair_owner):
    """Voice notes ride the same trust classification as text — an owner
    voice note is owner_paired, so the policy engine can authorise it."""
    adapter = Adapter(config={"mock": mock})
    msg = await adapter.on_message(_voice_update(mock))
    assert msg.trust_level == "owner_paired"


@pytest.mark.asyncio
async def test_unresolvable_voice_is_dropped_not_crashed(mock, pair_owner):
    """If getFile cannot resolve the id, the adapter leaves voice_audio_ref
    unset instead of raising or emitting a dangling reference."""
    adapter = Adapter(config={"mock": mock})
    update = _voice_update(mock)
    update["message"]["voice"]["file_id"] = "UNREGISTERED"  # no getFile row
    msg = await adapter.on_message(update)
    assert msg.voice_audio_ref is None
    assert msg.attachments == []
