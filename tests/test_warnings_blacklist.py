from datetime import datetime, timezone

import pytest
from sqlalchemy import select
from telegram.error import BadRequest

from database.models import AdminLog, Warning
from modules.triggers import module as trig

from .conftest import admins, member, reply_from, set_members

MOD = member("administrator", can_restrict_members=True)


async def cmd(h, text, user_id=20, **kw):
    set_members(h, {20: MOD, 30: member("creator")})
    with admins((20, "administrator"), (30, "creator")):
        await h.send(text, user_id=user_id, **kw)


async def warns_of(h, uid):
    async with h.db.session() as s:
        return (await s.execute(select(Warning).where(Warning.user_id == uid))).scalars().all()


# ---------------------------------------------------------------------- warns
async def test_warn_counts_until_limit_then_bans_and_resets(h):
    for i in (1, 2):
        await cmd(h, "/warn spam", reply_to=reply_from(50))
        assert f"{i}/3" in h.texts()[-1]
    h.api.ban_chat_member.assert_not_awaited()
    await cmd(h, "/warn spam", reply_to=reply_from(50))
    h.api.ban_chat_member.assert_awaited_once()
    assert "3/3" in h.texts()[-1] and "bloqueado" in h.texts()[-1]
    assert await warns_of(h, 50) == []


async def test_configurable_limit_and_mode(h):
    await cmd(h, "/setwarnlimit 2")
    await cmd(h, "/setwarnmode tmute 1d")
    await cmd(h, "/warn", reply_to=reply_from(50))
    await cmd(h, "/warn", reply_to=reply_from(50))
    until = h.api.restrict_chat_member.await_args.kwargs["until_date"]
    assert 86000 < (until - datetime.now(timezone.utc)).total_seconds() <= 86400
    assert "silenciado durante 1 día" in h.texts()[-1]


async def test_setwarn_validation(h):
    await cmd(h, "/setwarnlimit 1")
    assert "entre 2 y 100" in h.texts()[-1]
    await cmd(h, "/setwarnmode tban")
    assert "duración" in h.texts()[-1]
    await cmd(h, "/setwarnmode explotar")
    assert "Uso" in h.texts()[-1]


async def test_unwarn_resetwarns_and_list(h):
    await cmd(h, "/warn uno", reply_to=reply_from(50))
    await cmd(h, "/warn dos", reply_to=reply_from(50))
    await cmd(h, "/warns", reply_to=reply_from(50))
    t = h.texts()[-1]
    assert "2/3" in t and "uno" in t and "dos" in t
    await cmd(h, "/unwarn", reply_to=reply_from(50))
    assert len(await warns_of(h, 50)) == 1
    await cmd(h, "/resetwarns", reply_to=reply_from(50))
    assert await warns_of(h, 50) == []
    await cmd(h, "/unwarn", reply_to=reply_from(50))
    assert "no tiene advertencias" in h.texts()[-1]


async def test_warns_visibility_rules(h):
    await cmd(h, "/warn x", reply_to=reply_from(50))
    with admins((20, "administrator")):
        await h.send("/warns", user_id=50)                                # las propias
        assert "1/3" in h.texts()[-1]
        await h.send("/warns", user_id=51, reply_to=reply_from(50))      # de otro: solo admins
    assert "Solo los administradores" in h.texts()[-1]


async def test_cannot_warn_admin_or_without_right(h):
    with admins((20, "administrator"), (60, "administrator")):
        set_members(h, {20: MOD})
        await h.send("/warn", user_id=20, reply_to=reply_from(60))
        await h.send("/warn", user_id=40, reply_to=reply_from(50))
    assert "administradores del grupo" in h.texts()[-2] and "No tienes permiso" in h.texts()[-1]
    assert await warns_of(h, 60) == [] and await warns_of(h, 50) == []


async def test_failed_action_does_not_store_the_warning(h):
    await cmd(h, "/setwarnlimit 2")
    await cmd(h, "/warn", reply_to=reply_from(50))
    h.api.ban_chat_member.side_effect = BadRequest("Not enough rights")
    await cmd(h, "/warn", reply_to=reply_from(50))
    assert "No tengo los permisos" in h.texts()[-1]
    assert len(await warns_of(h, 50)) == 1


async def test_unwarn_button_admin_only(h):
    await cmd(h, "/warn x", reply_to=reply_from(50))
    wid = (await warns_of(h, 50))[0].id
    kb = h.sent.call_args.kwargs["reply_markup"].inline_keyboard[0][0]
    assert kb.callback_data == f"unwarn:{wid}"
    set_members(h, {20: MOD})
    await h.callback(kb.callback_data, user_id=40)
    assert len(await warns_of(h, 50)) == 1
    await h.callback(kb.callback_data, user_id=20)
    assert await warns_of(h, 50) == []
    assert "retirada" in h.api.edit_message_text.await_args.kwargs["text"]


async def test_warn_log_and_group_isolation(h):
    await cmd(h, "/warn x", reply_to=reply_from(50))
    async with h.db.session() as s:
        assert "warn" in [l.action for l in (await s.execute(select(AdminLog))).scalars()]
    set_members(h, {20: MOD})
    with admins((20, "administrator")):
        await h.send("/warns", user_id=50, chat_id=-300)
    assert "no tiene advertencias" in h.texts()[-1]


# ------------------------------------------------------------------ blacklist
async def test_blacklist_deletes_for_users_not_admins(h):
    await cmd(h, '/addblacklist spam "compra ya"')
    assert "spam" in h.texts()[-1]
    await h.send("esto es SPAM", user_id=50)
    h.api.delete_message.assert_awaited_once()
    h.api.delete_message.reset_mock()
    await h.send("COMPRA   ya!!", user_id=50)
    h.api.delete_message.assert_awaited_once()
    h.api.delete_message.reset_mock()
    with admins((20, "administrator")):
        await h.send("spam", user_id=20)          # admin exento
    await h.send("spammer antispam", user_id=50)  # solo palabras completas
    h.api.delete_message.assert_not_awaited()


async def test_edited_messages_are_checked(h):
    await cmd(h, "/addblacklist malo")
    await h.send("hola", user_id=50)
    await h.edit("ahora malo", user_id=50)
    h.api.delete_message.assert_awaited_once()


async def test_blacklist_list_remove_and_log(h):
    await cmd(h, "/addblacklist uno dos")
    await cmd(h, "/addblacklist uno")
    assert "ya estaban" in h.texts()[-1]
    await h.send("/blacklist", user_id=50)
    assert "uno" in h.texts()[-1] and "dos" in h.texts()[-1]
    await cmd(h, "/unblacklist uno")
    await h.send("uno", user_id=50)
    h.api.delete_message.assert_not_awaited()
    await h.send("dos", user_id=50)
    h.api.delete_message.assert_awaited_once()
    async with h.db.session() as s:
        actions = [l.action for l in (await s.execute(select(AdminLog))).scalars()]
    assert "blacklist_delete" in actions and "addblacklist" in actions


async def test_blacklist_mode_warn_and_tmute(h):
    await cmd(h, "/addblacklist malo")
    await cmd(h, "/blacklistmode warn")
    await h.send("malo", user_id=50)
    assert len(await warns_of(h, 50)) == 1 and "1/3" in h.texts()[-1]
    await cmd(h, "/blacklistmode tmute 1h")
    await h.send("malo", user_id=51)
    assert h.api.restrict_chat_member.await_args.args[1] == 51
    await cmd(h, "/blacklistmode tmute")
    assert "duración" in h.texts()[-1]


async def test_blacklisted_message_does_not_trigger_other_handlers(h, monkeypatch):
    monkeypatch.setattr(trig, "COOLDOWN", 0.0)
    await cmd(h, "/settrigger spam respuesta")
    await cmd(h, "/addblacklist spam")
    n = h.sent.call_count
    await h.send("spam", user_id=50)
    assert h.sent.call_count == n and h.api.delete_message.await_count == 1


async def test_blacklist_permissions_and_isolation(h):
    with admins((20, "administrator")):
        await h.send("/addblacklist x", user_id=40)
    assert "No tienes permiso" in h.texts()[-1]
    await cmd(h, "/addblacklist malo")
    await h.send("malo", user_id=50, chat_id=-300)
    h.api.delete_message.assert_not_awaited()


async def test_blacklist_module_can_be_disabled(h):
    from database.repositories import chats as cr

    await cmd(h, "/addblacklist malo")
    async with h.db.session() as s:
        await cr.set_module_enabled(s, -100, "blacklist", False)
    h.app.bot_data["blacklist_cache"].clear()
    await h.send("malo", user_id=50)
    h.api.delete_message.assert_not_awaited()
