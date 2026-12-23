import random
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from telegram.error import BadRequest

from modules.entertainment import module as fun
from modules.stickers import module as stk

from .conftest import reply_from

STICKER = {"sticker": {"file_id": "STK1", "file_unique_id": "U1", "width": 1, "height": 1, "type": "regular", "is_animated": False,
                       "is_video": False, "emoji": "😂", "set_name": "HotCherry"}}


@pytest.fixture(autouse=True)
def no_cooldown(monkeypatch):
    monkeypatch.setattr(fun, "COOLDOWN", 0.0)
    monkeypatch.setattr(stk, "COOLDOWN", 0.0)


# ------------------------------------------------------------------ entretenimiento
async def test_dice_games(h):
    await h.send("/dice", user_id=50)
    assert h.api.send_dice.await_args.kwargs["emoji"] == "🎲"
    await h.send("!dice dardo", user_id=50)
    assert h.api.send_dice.await_args.kwargs["emoji"] == "🎯"
    await h.send("/dado slots", user_id=50)
    assert h.api.send_dice.await_args.kwargs["emoji"] == "🎰"
    await h.send("/dice ajedrez", user_id=50)
    assert "Juegos:" in h.texts()[-1] and h.api.send_dice.await_count == 3


async def test_cooldown_applies_to_games(h, monkeypatch):
    monkeypatch.setattr(fun, "COOLDOWN", 30.0)
    await h.send("/flip", user_id=50)
    await h.send("/flip", user_id=50)
    assert "Más despacio" in h.texts()[-1]
    await h.send("/flip", user_id=51)  # otro usuario no se ve afectado
    assert "Cara" in h.texts()[-1] or "Cruz" in h.texts()[-1]


async def test_roll_formats_and_limits(h):
    random.seed(1)
    await h.send("/roll 2d6+3", user_id=50)
    t = h.texts()[-1]
    assert t.startswith("🎲 2d6+3: [") and "+ 3 =" in t
    rolls = eval(t.split(": ")[1].split("]")[0] + "]")
    assert all(1 <= r <= 6 for r in rolls) and t.endswith(str(sum(rolls) + 3))
    await h.send("/roll", user_id=50)
    assert "1d6" in h.texts()[-1]
    await h.send("/roll d20-2", user_id=50)
    assert "- 2 =" in h.texts()[-1]
    for bad in ("0d6", "21d6", "2d1", "2d1001", "hola"):
        await h.send(f"/roll {bad}", user_id=50)
        assert "Formato" in h.texts()[-1] or "Entre 1 y 20" in h.texts()[-1]


async def test_flip_8ball_choose(h):
    await h.send("/flip", user_id=50)
    assert h.texts()[-1] in ("🪙 Cara", "🪙 Cruz")
    await h.send("/8ball", user_id=50)
    assert "Hazme una pregunta" in h.texts()[-1]
    await h.send("/8ball ¿Funciona?", user_id=50)
    assert h.texts()[-1].startswith("🎱 ") and h.texts()[-1][2:].strip() in fun.BALL
    await h.send("/choose pizza | sushi o tacos, ramen", user_id=50)
    assert any(f"<b>{o}</b>" in h.texts()[-1] for o in ("pizza", "sushi", "tacos", "ramen"))
    await h.send("/choose solo", user_id=50)
    assert "al menos dos" in h.texts()[-1]


async def test_social_actions(h):
    random.seed(2)
    await h.send("/hug", user_id=50, first="Ana", reply_to=reply_from(51, "Luis"))
    t = h.texts()[-1]
    assert "Ana" in t and "Luis" in t and "tg://user?id=51" in t and t.startswith("🤗")
    await h.send("/pat", user_id=50, first="Ana")
    assert "Ana" in h.texts()[-1] and "tg://user?id=50" in h.texts()[-1]
    await h.send("/slap", user_id=50, first="Ana", reply_to=reply_from(50, "Ana"))   # a sí misma
    assert "Ana" in h.texts()[-1]
    for c in ("poke", "highfive"):
        await h.send(f"/{c}", user_id=50)
        assert "Ana" in h.texts()[-1]


async def test_rps_only_the_player_can_press(h, monkeypatch):
    await h.send("/rps", user_id=50)
    kb = h.sent.call_args.kwargs["reply_markup"].inline_keyboard[0]
    assert [b.callback_data for b in kb] == ["rps:50:r", "rps:50:p", "rps:50:s"]
    await h.callback("rps:50:r", user_id=99)
    h.api.edit_message_text.assert_not_awaited()
    monkeypatch.setattr(random, "choice", lambda seq: "s")          # el bot saca tijera
    await h.callback("rps:50:r", user_id=50)
    assert "Ganaste" in h.api.edit_message_text.await_args.kwargs["text"]
    await h.callback("rps:50:s", user_id=50)
    assert "Empate" in h.api.edit_message_text.await_args.kwargs["text"]
    await h.callback("rps:50:p", user_id=50)
    assert "Gané yo" in h.api.edit_message_text.await_args.kwargs["text"]


async def test_inline_mode(h):
    await h.inline("")
    ids = [r.id for r in h.api.answer_inline_query.await_args.args[1]] if h.api.answer_inline_query.await_args.args[1:] else \
        [r.id for r in h.api.answer_inline_query.await_args.kwargs["results"]]
    assert ids == ["dice", "coin", "8ball"]
    await h.inline("2d6+1")
    res = h.api.answer_inline_query.await_args.kwargs["results"]
    assert res[0].id == "roll" and "2d6" in res[0].input_message_content.message_text
    await h.inline("pizza | sushi")
    res = h.api.answer_inline_query.await_args.kwargs["results"]
    assert res[0].id == "choose" and res[0].input_message_content.message_text.startswith("🤔 Elijo: ")
    assert h.api.answer_inline_query.await_args.kwargs["cache_time"] == 0


async def test_fun_module_can_be_disabled_per_group(h):
    from database.repositories import chats as cr

    async with h.db.session() as s:
        await cr.upsert_chat(s, NS(id=-100, title="G", type="supergroup", username=None))
        await cr.set_module_enabled(s, -100, "entertainment", False)
    n = h.sent.call_count
    await h.send("/flip", user_id=50)
    assert h.sent.call_count == n


# ---------------------------------------------------------------------- stickers
def pack(*emojis, name="HotCherry"):
    return NS(name=name, title="Hot Cherry", stickers=[NS(file_id=f"F{i}", emoji=e) for i, e in enumerate(emojis, 1)])


async def test_stickerid(h):
    await h.send("/stickerid", user_id=50, reply_to=reply_from(51, **STICKER))
    t = h.texts()[-1]
    assert "STK1" in t and "HotCherry" in t and "😂" in t and "estático" in t
    await h.send("/stickerid", user_id=50)
    assert "Responde a un sticker" in h.texts()[-1]


async def test_getsticker_sends_original_file(h):
    h.api.get_file.return_value = NS(download_as_bytearray=AsyncMock(return_value=bytearray(b"RIFFwebp")))
    await h.send("/getsticker", user_id=50, reply_to=reply_from(51, **STICKER))
    doc = h.api.send_document.await_args.kwargs["document"]
    assert doc.name == "sticker.webp" and doc.getvalue() == b"RIFFwebp"


async def test_sticker_from_pack_by_emoji_number_and_random(h):
    h.api.get_sticker_set.return_value = pack("😂", "😍", "😂", "🔥")
    await h.send("/sticker HotCherry 😍", user_id=50)
    assert h.api.send_sticker.await_args.kwargs["sticker"] == "F2"
    await h.send("/sticker https://t.me/addstickers/HotCherry 4", user_id=50)
    assert h.api.send_sticker.await_args.kwargs["sticker"] == "F4"
    h.api.get_sticker_set.assert_awaited_with("HotCherry")
    await h.send("/sticker HotCherry", user_id=50)
    assert h.api.send_sticker.await_args.kwargs["sticker"] in {"F1", "F2", "F3", "F4"}
    await h.send("/sticker HotCherry 9", user_id=50)
    assert "4 stickers" in h.texts()[-1]
    await h.send("/sticker HotCherry 🎉", user_id=50)
    assert "Ningún sticker" in h.texts()[-1]
    await h.send("/sticker", user_id=50)
    assert "Uso" in h.texts()[-1]


async def test_unknown_pack_and_pack_info(h):
    h.api.get_sticker_set.side_effect = BadRequest("Stickerset_invalid")
    await h.send("/stickerpack noexiste", user_id=50)
    assert "No existe el pack" in h.texts()[-1]
    h.api.get_sticker_set.side_effect = None
    h.api.get_sticker_set.return_value = pack("😂", "😍")
    await h.send("/stickerpack", user_id=50, reply_to=reply_from(51, **STICKER))   # nombre tomado del sticker respondido
    t = h.texts()[-1]
    assert "Hot Cherry" in t and "Stickers: 2" in t and "t.me/addstickers/HotCherry" in t
    await h.send("/stickerpack", user_id=50)
    assert "Indica el nombre del pack" in h.texts()[-1]
