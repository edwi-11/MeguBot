import pytest
from sqlalchemy import select

from database.models import AdminLog, FreeUser
from modules.triggers import module as trig

from .conftest import admins, member, reply_from, set_members

MOD = member("administrator", can_restrict_members=True)
STICKER = {"sticker": {"file_id": "S", "file_unique_id": "u", "width": 1, "height": 1, "type": "regular", "is_animated": False, "is_video": False}}
PHOTO = {"photo": [{"file_id": "P", "file_unique_id": "u", "width": 1, "height": 1}]}
ANIM = {"animation": {"file_id": "A", "file_unique_id": "u", "width": 1, "height": 1, "duration": 1},
        "document": {"file_id": "A", "file_unique_id": "u"}}
DOC = {"document": {"file_id": "D", "file_unique_id": "u"}}
USER = {"id": 70, "is_bot": False, "first_name": "Otro"}
FWD = {"forward_origin": {"type": "user", "date": 1700000000, "sender_user": USER}}
URL = {"text": "mira https://x.com", "entities": [{"type": "url", "offset": 5, "length": 13}]}
TXT_LINK = {"text": "pulsa aquí", "entities": [{"type": "text_link", "offset": 6, "length": 4, "url": "https://x.com"}]}


async def cmd(h, text, user_id=20, **kw):
    set_members(h, {20: MOD})
    with admins((20, "administrator")):
        await h.send(text, user_id=user_id, **kw)


async def deleted(h, **fields):
    h.api.delete_message.reset_mock()
    with admins((20, "administrator")):
        await h.send_media(user_id=fields.pop("user_id", 50), **fields)
    return h.api.delete_message.await_count == 1


# ---------------------------------------------------------------- Libres
async def test_free_list_and_permissions(h):
    await cmd(h, "/free", reply_to=reply_from(50, "Ana"))
    assert "libre" in h.texts()[-1]
    await cmd(h, "/free", reply_to=reply_from(50, "Ana"))
    assert "ya es libre" in h.texts()[-1]
    await cmd(h, "/free 51")
    await cmd(h, "/frees")
    t = h.texts()[-1]
    assert "(2)" in t and "50" in t and "51" in t
    await cmd(h, "/free", user_id=40, reply_to=reply_from(52))
    assert "No tienes permiso" in h.texts()[-1]
    await cmd(h, "/unfree 50")
    await cmd(h, "/unfree 50")
    assert "no estaba" in h.texts()[-1]
    async with h.db.session() as s:
        assert [f.user_id for f in (await s.execute(select(FreeUser))).scalars()] == [51]
        assert {"free", "unfree"} <= {l.action for l in (await s.execute(select(AdminLog))).scalars()}


async def test_free_users_skip_flood_and_blacklist_but_others_do_not(h):
    await cmd(h, "/setflood 3")
    await cmd(h, "/addblacklist malo")
    await cmd(h, "/free 50")
    with admins((20, "administrator")):
        for _ in range(5):
            await h.send("x", user_id=50)
        await h.send("malo", user_id=50)
    h.api.restrict_chat_member.assert_not_awaited()
    h.api.delete_message.assert_not_awaited()
    with admins((20, "administrator")):
        for _ in range(3):
            await h.send("x", user_id=51)
        await h.send("malo", user_id=51)
    assert h.api.restrict_chat_member.await_args.args[1] == 51
    h.api.delete_message.assert_awaited_once()
    await cmd(h, "/unfree 50")
    h.app.bot_data["free_cache"].clear()
    with admins((20, "administrator")):
        await h.send("malo", user_id=50)
    assert h.api.delete_message.await_count == 2        # al dejar de ser libre vuelve a aplicarse


async def test_free_is_per_group(h):
    await cmd(h, "/free 50")
    await cmd(h, "/setflood 3", chat_id=-200)
    with admins((20, "administrator")):
        for _ in range(3):
            await h.send("x", user_id=50, chat_id=-200)
    assert h.api.restrict_chat_member.await_args.args[1] == 50


async def test_free_does_not_block_manual_sanctions(h):
    await cmd(h, "/free 50")
    await cmd(h, "/ban", reply_to=reply_from(50))
    h.api.ban_chat_member.assert_awaited_once()


# ---------------------------------------------------------------- Bloqueos
async def test_block_media_types(h):
    await cmd(h, "/block sticker gif foto")
    assert "Bloqueado" in h.texts()[-1]
    assert await deleted(h, **STICKER) and await deleted(h, **PHOTO) and await deleted(h, **ANIM)
    assert not await deleted(h, **DOC)               # los GIF no cuentan como «archivo»
    assert not await deleted(h, text="solo texto")
    await cmd(h, "/unblock sticker")
    assert not await deleted(h, **STICKER) and await deleted(h, **PHOTO)
    await cmd(h, "/unblock todo")
    assert not await deleted(h, **PHOTO)


async def test_block_links_forwards_and_edits(h):
    await cmd(h, "/block enlaces reenviados")
    assert await deleted(h, **URL) and await deleted(h, **TXT_LINK) and await deleted(h, **FWD, text="hola")
    assert not await deleted(h, text="sin enlaces")
    assert await deleted(h, edited=True, **URL)      # editar un mensaje para añadir un enlace


async def test_automatic_forwards_from_linked_channel_are_exempt(h):
    await cmd(h, "/block reenviados")
    auto = {"forward_origin": {"type": "channel", "date": 1700000000, "chat": {"id": -1009, "type": "channel", "title": "C"}, "message_id": 3},
            "is_automatic_forward": True, "sender_chat": {"id": -1009, "type": "channel", "title": "C"}}
    assert not await deleted(h, user_id=777000, text="post del canal", **auto)


async def test_admins_free_and_bots_are_exempt(h):
    await cmd(h, "/block sticker")
    assert not await deleted(h, user_id=20, **STICKER)            # administrador
    await cmd(h, "/free 50")
    assert not await deleted(h, user_id=50, **STICKER)            # libre
    assert await deleted(h, user_id=51, **STICKER)                # usuario normal
    assert not await deleted(h, user_id=2, **STICKER)             # administrador global


async def test_block_validation_listing_and_aliases(h):
    await cmd(h, "/block")
    assert "Uso" in h.texts()[-1]
    await cmd(h, "/block explotar")
    assert "Tipo desconocido" in h.texts()[-1]
    await cmd(h, "/block photo link stickers")                    # alias en inglés y plurales
    await h.send("/blocks", user_id=40)
    t = h.texts()[-1]
    assert "🚫 photo" in t and "🚫 url" in t and "🚫 sticker" in t and "✅ video" in t
    await cmd(h, "/block v")                                      # una letra suelta no es un alias válido
    assert "Tipo desconocido" in h.texts()[-1]
    with admins((20, "administrator")):
        await h.send("/block sticker", user_id=40)
    assert "No tienes permiso" in h.texts()[-1]


async def test_block_is_per_group_and_module_toggle(h):
    from database.repositories import chats as cr

    await cmd(h, "/block sticker")
    assert not await deleted(h, chat_id=-200, **STICKER)
    async with h.db.session() as s:
        await cr.set_module_enabled(s, -100, "block", False)
    h.app.bot_data["block_cache"].clear()
    assert not await deleted(h, **STICKER)


async def test_blocked_message_stops_other_handlers_and_is_logged(h, monkeypatch):
    monkeypatch.setattr(trig, "COOLDOWN", 0.0)
    await cmd(h, "/settrigger hola respuesta")
    await cmd(h, "/block enlaces")
    n = h.sent.call_count
    assert await deleted(h, text="hola https://x.com", entities=[{"type": "url", "offset": 5, "length": 13}])
    assert h.sent.call_count == n                                  # el trigger no se disparó
    async with h.db.session() as s:
        log = [l for l in (await s.execute(select(AdminLog))).scalars() if l.action == "block_delete"]
    assert log and log[0].details == "url" and log[0].target_id == 50


async def test_delete_failure_is_not_fatal(h):
    from telegram.error import BadRequest

    await cmd(h, "/block sticker")
    h.api.delete_message.side_effect = BadRequest("Message can't be deleted")
    with admins((20, "administrator")):
        await h.send_media(user_id=50, **STICKER)
        await h.send("/id", user_id=50)
    assert "<code>50</code>" in h.texts()[-1]
