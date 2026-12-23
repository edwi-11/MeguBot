from datetime import datetime, timezone
from types import SimpleNamespace as NS

from sqlalchemy import select
from telegram.error import BadRequest

from database.models import AdminLog

from .conftest import ADMIN_ALL, admins, member, reply_from, set_members

MOD = member("administrator", can_restrict_members=True, can_delete_messages=True, can_pin_messages=True,
             can_change_info=True, can_invite_users=True, can_promote_members=True)
NO_RIGHTS = member("administrator")  # administrador sin ningún derecho concreto


async def test_ban_by_reply_with_reason_and_log(h):
    set_members(h, {20: MOD})
    with admins((20, "administrator")):
        await h.send("/ban spam masivo", user_id=20, reply_to=reply_from(50))
    h.api.ban_chat_member.assert_awaited_once_with(-100, 50, until_date=None)
    assert "bloqueado" in h.texts()[-1] and "spam masivo" in h.texts()[-1]
    async with h.db.session() as s:
        log = (await s.execute(select(AdminLog))).scalars().one()
        assert (log.action, log.actor_id, log.target_id) == ("ban", 20, 50)


async def test_ban_with_duration_becomes_temporary(h):
    set_members(h, {20: MOD})
    with admins((20, "administrator")):
        await h.send("!ban 3d flood", user_id=20, reply_to=reply_from(50))
    until = h.api.ban_chat_member.await_args.kwargs["until_date"]
    delta = (until - datetime.now(timezone.utc)).total_seconds()
    assert 3 * 86400 - 60 < delta <= 3 * 86400 and "durante 3 días" in h.texts()[-1]


async def test_requires_the_specific_admin_right(h):
    set_members(h, {20: NO_RIGHTS})
    with admins((20, "administrator")):
        await h.send("/ban", user_id=20, reply_to=reply_from(50))
    h.api.ban_chat_member.assert_not_awaited()
    assert "permiso" in h.texts()[-1]


async def test_normal_user_cannot_ban(h):
    with admins((20, "administrator")):
        await h.send("/ban", user_id=40, reply_to=reply_from(50))
    h.api.ban_chat_member.assert_not_awaited()


async def test_cannot_ban_admins_bot_or_sudo(h):
    set_members(h, {20: MOD})
    with admins((20, "administrator"), (60, "administrator")):
        await h.send("/ban", user_id=20, reply_to=reply_from(60))
        await h.send("/ban", user_id=20, reply_to=reply_from(999))
        await h.send("/ban", user_id=20, reply_to=reply_from(2))
    h.api.ban_chat_member.assert_not_awaited()
    assert "administradores del grupo" in h.texts()[-3] and "mí misma" in h.texts()[-2] and "globales" in h.texts()[-1]


async def test_target_by_id_and_by_known_username(h):
    set_members(h, {20: MOD})
    await h.send("hola", user_id=51)  # Megu conoce a u51
    with admins((20, "administrator")):
        await h.send("/mute 123456", user_id=20)
        await h.send("/mute @U51", user_id=20)
        await h.send("/mute @desconocido", user_id=20)
    ids = [c.args[1] for c in h.api.restrict_chat_member.await_args_list]
    assert ids == [123456, 51] and "No conozco" in h.texts()[-1]


async def test_kick_is_ban_plus_unban_and_mute_blocks_everything(h):
    set_members(h, {20: MOD})
    with admins((20, "administrator")):
        await h.send("/kick", user_id=20, reply_to=reply_from(50))
        await h.send("/mute", user_id=20, reply_to=reply_from(51))
    h.api.ban_chat_member.assert_awaited_once()
    h.api.unban_chat_member.assert_awaited_once_with(-100, 50, only_if_banned=True)
    perms = h.api.restrict_chat_member.await_args.args[2]
    assert perms.can_send_messages is False


async def test_unban_and_unmute(h):
    set_members(h, {20: MOD})
    with admins((20, "administrator")):
        await h.send("/unban 50", user_id=20)
        await h.send("/unmute 51", user_id=20)
    h.api.unban_chat_member.assert_awaited_once_with(-100, 50, only_if_banned=True)
    assert h.api.restrict_chat_member.await_args.args[1] == 51


async def test_global_sudo_bypasses_chat_rights(h):
    with admins():
        await h.send("/ban", user_id=2, reply_to=reply_from(50))
    h.api.ban_chat_member.assert_awaited_once()


async def test_telegram_rejection_is_explained(h):
    set_members(h, {20: MOD})
    h.api.ban_chat_member.side_effect = BadRequest("Not enough rights to restrict/unrestrict chat member")
    with admins((20, "administrator")):
        await h.send("/ban", user_id=20, reply_to=reply_from(50))
    assert "No tengo los permisos" in h.texts()[-1]


async def test_pin_silent_by_default_and_loud(h):
    set_members(h, {20: MOD})
    with admins((20, "administrator")):
        await h.send("/pin", user_id=20, reply_to=reply_from(50))
        await h.send("/pin loud", user_id=20, reply_to=reply_from(50))
        await h.send("/pin", user_id=20)  # sin respuesta
    calls = h.api.pin_chat_message.await_args_list
    assert calls[0].kwargs["disable_notification"] is True and calls[1].kwargs["disable_notification"] is False
    assert len(calls) == 2 and "Responde" in h.texts()[-1]


async def test_unpin_and_unpinall_owner_only(h):
    set_members(h, {20: MOD})
    with admins((20, "administrator"), (30, "creator")):
        await h.send("/unpin", user_id=20)
        await h.send("/unpinall", user_id=20)   # admin normal: no basta
        await h.send("/unpinall", user_id=30)   # propietario real
    h.api.unpin_chat_message.assert_awaited_once()
    h.api.unpin_all_chat_messages.assert_awaited_once()


async def test_purge_reply_and_count(h):
    set_members(h, {20: MOD})
    with admins((20, "administrator")):
        await h.send("/purge", user_id=20, reply_to=reply_from(50))
    ids = [i for c in h.api.delete_messages.await_args_list for i in c.args[1]]   # todos los lotes
    assert ids[0] == 5 and len(ids) >= 2 and ids == sorted(ids) and all(len(c.args[1]) <= 100 for c in h.api.delete_messages.await_args_list)
    from .conftest import _ids
    h.api.delete_messages.reset_mock()
    for _ in range(400):  # avanzar los IDs de mensaje para que el rango no quede recortado en 1
        next(_ids)
    with admins((20, "administrator")):
        await h.send("/purge 250", user_id=20)
    sizes = [len(c.args[1]) for c in h.api.delete_messages.await_args_list]
    assert sum(sizes) == 251 and max(sizes) <= 100
    with admins((20, "administrator")):
        await h.send("/purge 5000", user_id=20)
    assert "entre 1 y 1000" in h.texts()[-1]


async def test_title_validation_and_set(h):
    set_members(h, {20: MOD, 50: member("administrator")})
    with admins((20, "administrator"), (50, "administrator")):
        await h.send("/title " + "x" * 17, user_id=20, reply_to=reply_from(50))
        await h.send("/title Jefa", user_id=20, reply_to=reply_from(50))
    h.api.set_chat_administrator_custom_title.assert_awaited_once_with(-100, 50, "Jefa")
    assert "16 caracteres" in h.texts()[-2]


async def test_promote_only_grants_rights_the_bot_has(h):
    bot_rights = member("administrator", can_promote_members=True, can_delete_messages=True, can_pin_messages=True,
                        can_restrict_members=False, can_invite_users=True, can_manage_video_chats=False, can_change_info=False)
    set_members(h, {20: MOD, 999: bot_rights})
    with admins((20, "administrator")):
        await h.send("/promote Moderadora", user_id=20, reply_to=reply_from(50))
    kw = h.api.promote_chat_member.await_args.kwargs
    assert kw["can_delete_messages"] is True and kw["can_restrict_members"] is False and kw["can_manage_chat"] is True
    assert "can_promote_members" not in kw
    h.api.set_chat_administrator_custom_title.assert_awaited_once_with(-100, 50, "Moderadora")


async def test_demote(h):
    set_members(h, {20: MOD, 50: member("administrator")})
    with admins((20, "administrator")):
        await h.send("/demote", user_id=20, reply_to=reply_from(50))
    assert h.api.promote_chat_member.await_args.kwargs["can_delete_messages"] is False


async def test_admins_list_and_admincache(h):
    owner = NS(status="creator", user=NS(id=30, full_name="Dueña", is_bot=False), custom_title="Jefa")
    adm = NS(status="administrator", user=NS(id=20, full_name="Ana", is_bot=False), custom_title=None)
    botm = NS(status="administrator", user=NS(id=998, full_name="OtroBot", is_bot=True), custom_title=None)
    from unittest.mock import AsyncMock, patch

    with patch("telegram.Chat.get_administrators", AsyncMock(return_value=[owner, adm, botm])):
        await h.send("/admins", user_id=40)
        t = h.texts()[-1]
        assert "👑" in t and "Dueña" in t and "Jefa" in t and "Ana" in t and "OtroBot" not in t
        await h.send("/reload", user_id=20)  # alias de /admincache; 20 es admin según la caché fresca
    assert "actualizada" in h.texts()[-1]


async def test_link_uses_public_username_or_export(h):
    set_members(h, {20: MOD})
    h.api.export_chat_invite_link.return_value = "https://t.me/+abc"
    with admins((20, "administrator")):
        await h.send("/link", user_id=20)
    assert h.texts()[-1] == "https://t.me/+abc"


async def test_setchattitle(h):
    set_members(h, {20: MOD})
    with admins((20, "administrator")):
        await h.send("/setchattitle Club Megu", user_id=20)
    h.api.set_chat_title.assert_awaited_once_with(-100, "Club Megu")


async def test_delacc_finds_deleted_accounts(h):
    set_members(h, {20: MOD})
    for uid in (60, 61, 62):
        await h.send("hola", user_id=uid)
    deleted = member("member")
    deleted.user.first_name = "Deleted Account"
    set_members(h, {20: MOD, 61: deleted, 62: deleted})
    h.sent.return_value = NS(message_id=1, edit_text=__import__("unittest.mock").mock.AsyncMock())
    with admins((20, "administrator")):
        await h.send("/delacc clean", user_id=20)
    kicked = [c.args[1] for c in h.api.ban_chat_member.await_args_list]
    assert sorted(kicked) == [61, 62]
    h.sent.return_value.edit_text.assert_awaited()
