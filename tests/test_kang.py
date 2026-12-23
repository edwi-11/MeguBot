from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from telegram.error import BadRequest
from telegram.ext import ExtBot

from modules.stickers import module as stk

from .conftest import reply_from


@pytest.fixture
def api(h, monkeypatch):
    monkeypatch.setattr(stk, "COOLDOWN", 0.0)
    create, add = AsyncMock(return_value=True), AsyncMock(return_value=True)
    monkeypatch.setattr(ExtBot, "create_new_sticker_set", create)
    monkeypatch.setattr(ExtBot, "add_sticker_to_set", add)
    return NS(create=create, add=add, get=h.api.get_sticker_set)


def sticker(**over):
    data = {"file_id": "STK1", "file_unique_id": "U1", "width": 1, "height": 1, "type": "regular",
            "is_animated": False, "is_video": False, "emoji": "😂", **over}
    return reply_from(51, sticker=data)


@pytest.mark.parametrize("cmd", ["kang", "steal"])
async def test_creates_pack_when_missing(h, api, cmd):
    api.get.side_effect = BadRequest("Stickerset_invalid")
    await h.send(f"/{cmd}", user_id=50, first="Luis", reply_to=sticker())
    user_id, name, title, stickers = api.create.await_args.args
    assert (user_id, name, title) == (50, f"{cmd}_50_by_MeguTestBot", f"Luis {cmd} pack")
    assert stickers[0].format == "static" and "Pack creado" in h.texts()[-1]


@pytest.mark.parametrize("flags,fmt", [({"is_animated": True}, "animated"), ({"is_video": True}, "video")])
async def test_adds_moving_sticker_to_existing_pack(h, api, flags, fmt):
    api.get.return_value = NS(stickers=[1])
    await h.send("/kang 🔥", user_id=50, reply_to=sticker(**flags))
    added = api.add.await_args.args[2]
    assert added.format == fmt and added.emoji_list == ("🔥",)
    api.create.assert_not_awaited()


async def test_full_pack_opens_second(h, api):
    api.get.side_effect = [NS(stickers=[0] * 120), BadRequest("Stickerset_invalid")]
    await h.send("/kang", user_id=50, first="Luis", reply_to=sticker())
    assert api.create.await_args.args[1:3] == ("kang2_50_by_MeguTestBot", "Luis kang pack 2")


async def test_errors(h, api):
    await h.send("/kang", user_id=50)
    assert "Responde a un sticker" in h.texts()[-1]
    api.get.side_effect = BadRequest("Stickerset_invalid")
    api.create.side_effect = BadRequest("Peer_id_invalid")
    await h.send("/kang", user_id=50, reply_to=sticker())
    assert "/start" in h.texts()[-1]
