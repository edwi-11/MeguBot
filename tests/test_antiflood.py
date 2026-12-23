from datetime import datetime, timezone

from database.repositories import chats as cr

from .conftest import admins, member, reply_from, set_members

MOD = member("administrator", can_restrict_members=True)


async def _setup(h, cmd):
    set_members(h, {20: MOD})
    with admins((20, "administrator")):
        await h.send(cmd, user_id=20)


async def test_disabled_by_default(h):
    for _ in range(10):
        await h.send("spam", user_id=50)
    h.api.restrict_chat_member.assert_not_awaited()


async def test_consecutive_messages_trigger_mute(h):
    await _setup(h, "/setflood 4")
    for _ in range(3):
        await h.send("spam", user_id=50)
    h.api.restrict_chat_member.assert_not_awaited()
    with admins((20, "administrator")):
        await h.send("spam", user_id=50)
    h.api.restrict_chat_member.assert_awaited_once()
    assert h.api.restrict_chat_member.await_args.args[1] == 50
    assert "silenciado" in h.texts()[-1]


async def test_other_user_resets_the_streak(h):
    await _setup(h, "/setflood 3")
    for uid in (50, 50, 51, 50, 50, 51):
        await h.send("hola", user_id=uid)
    h.api.restrict_chat_member.assert_not_awaited()


async def test_admins_and_bots_are_exempt(h):
    await _setup(h, "/setflood 3")
    with admins((20, "administrator")):
        for _ in range(6):
            await h.send("hola", user_id=20)
    for _ in range(6):
        await h.send("beep", user_id=77, is_bot=True)
    h.api.restrict_chat_member.assert_not_awaited()
    h.api.ban_chat_member.assert_not_awaited()


async def test_modes_ban_kick_tmute_tban(h):
    await _setup(h, "/setflood 3")
    for mode, dur in (("ban", None), ("kick", None), ("tmute", "1h"), ("tban", "2d")):
        for m in (h.api.ban_chat_member, h.api.unban_chat_member, h.api.restrict_chat_member):
            m.reset_mock()
        set_members(h, {20: MOD})
        with admins((20, "administrator")):
            await h.send(f"/setfloodmode {mode} {dur or ''}".strip(), user_id=20)
            for _ in range(3):
                await h.send("x", user_id=50)
        if mode == "ban":
            assert h.api.ban_chat_member.await_args.kwargs["until_date"] is None
        elif mode == "kick":
            h.api.unban_chat_member.assert_awaited_once()
        elif mode == "tmute":
            until = h.api.restrict_chat_member.await_args.kwargs["until_date"]
            assert 3500 < (until - datetime.now(timezone.utc)).total_seconds() <= 3600
        else:
            until = h.api.ban_chat_member.await_args.kwargs["until_date"]
            assert (until - datetime.now(timezone.utc)).days == 1  # ~2 días


async def test_setflood_validation_and_off(h):
    await _setup(h, "/setflood 2")
    assert "mínimo" in h.texts()[-1]
    await _setup(h, "/setflood abc")
    assert "Uso" in h.texts()[-1]
    await _setup(h, "/setfloodmode tmute")
    assert "duración" in h.texts()[-1]
    await _setup(h, "/setfloodmode explotar")
    assert "Uso" in h.texts()[-1]
    await _setup(h, "/setflood 3")
    await _setup(h, "/setflood off")
    for _ in range(5):
        await h.send("x", user_id=50)
    h.api.restrict_chat_member.assert_not_awaited()


async def test_flood_command_shows_config_and_normal_users_cannot_set(h):
    with admins((20, "administrator")):
        await h.send("/setflood 5", user_id=40)
    assert "No tienes permiso" in h.texts()[-1]
    await _setup(h, "/setflood 5")
    await _setup(h, "/setfloodmode tban 3d")
    await h.send("/flood", user_id=40)
    t = h.texts()[-1]
    assert "5" in t and "tban" in t and "3 días" in t


async def test_settings_are_per_group(h):
    await _setup(h, "/setflood 3")
    for _ in range(3):
        await h.send("x", user_id=50, chat_id=-200)  # otro grupo: sin configurar
    h.api.restrict_chat_member.assert_not_awaited()


async def test_module_disabled_in_group_stops_flood_control(h):
    await _setup(h, "/setflood 3")
    async with h.db.session() as s:
        await cr.set_module_enabled(s, -100, "antiflood", False)
    h.app.bot_data["flood_cfg"].clear()
    for _ in range(5):
        await h.send("x", user_id=50)
    h.api.restrict_chat_member.assert_not_awaited()


async def test_missing_rights_are_reported_not_crashing(h):
    from telegram.error import BadRequest

    await _setup(h, "/setflood 3")
    h.api.restrict_chat_member.side_effect = BadRequest("Not enough rights")
    for _ in range(3):
        await h.send("x", user_id=50)
    assert "no tengo permisos" in h.texts()[-1]
