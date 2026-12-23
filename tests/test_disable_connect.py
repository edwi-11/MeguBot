from types import SimpleNamespace as NS

import pytest
from sqlalchemy import select

from database.models import Blacklist, Connection
from database.repositories import chats as cr

from .conftest import admins, member, reply_from, set_members

ADM = member("administrator", can_restrict_members=True, can_delete_messages=True)


async def cmd(h, text, user_id=20, **kw):
    set_members(h, {20: ADM, 21: ADM})
    with admins((20, "administrator"), (21, "administrator")):
        await h.send(text, user_id=user_id, **kw)


# ------------------------------------------------------------ Desactivados
async def test_disabled_commands_are_silent_for_users_but_not_admins(h):
    await cmd(h, "/disable hug dado")
    assert "/hug" in h.texts()[-1] and "/dice" in h.texts()[-1]          # «dado» es alias de dice: se guarda el nombre principal
    n = h.sent.call_count
    with admins((20, "administrator")):
        await h.send("/hug", user_id=50)
        await h.send("!hug", user_id=50)                                 # con ! también
        await h.send("/dice", user_id=50)
    assert h.sent.call_count == n and h.api.send_dice.await_count == 0
    await cmd(h, "/hug")                                                 # un administrador sí puede
    assert "abraza" in h.texts()[-1] or "abrazo" in h.texts()[-1] or "abrazos" in h.texts()[-1]
    await h.send("/flip", user_id=50)                                    # lo no desactivado sigue funcionando
    assert h.texts()[-1] in ("🪙 Cara", "🪙 Cruz")


async def test_enable_list_and_validation(h):
    await cmd(h, "/disable hug slap")
    await cmd(h, "/disabled")
    assert "/hug" in h.texts()[-1] and "/slap" in h.texts()[-1]
    await cmd(h, "/enable hug")
    await cmd(h, "/disabled")
    assert "/hug" not in h.texts()[-1] and "/slap" in h.texts()[-1]
    await cmd(h, "/enable todo")
    await cmd(h, "/disabled")
    assert "No hay comandos desactivados" in h.texts()[-1]
    for bad, frag in (("/disable help", "no se puede desactivar"), ("/disable disable", "no se puede desactivar"),
                      ("/disable noexiste", "No existe el comando"), ("/disable", "Uso")):
        await cmd(h, bad)
        assert frag in h.texts()[-1]
    with admins((20, "administrator")):
        await h.send("/disable hug", user_id=40)
    assert "No tienes permiso" in h.texts()[-1]


async def test_disabledel_and_isolation_and_module_toggle(h):
    await cmd(h, "/disable hug")
    await cmd(h, "/disabledel on")
    h.api.delete_message.reset_mock()
    with admins((20, "administrator")):
        await h.send("/hug", user_id=50)
    h.api.delete_message.assert_awaited_once()
    n = h.sent.call_count
    with admins((20, "administrator")):
        await h.send("/hug", user_id=50, chat_id=-200)                   # otro grupo: no está desactivado
    assert h.sent.call_count == n + 1
    async with h.db.session() as s:
        await cr.set_module_enabled(s, -100, "disable", False)
    h.app.bot_data["disabled_cache"].clear()
    n = h.sent.call_count
    with admins((20, "administrator")):
        await h.send("/hug", user_id=50)
    assert h.sent.call_count == n + 1                                    # módulo apagado: restricciones levantadas


# ------------------------------------------------------------ Conexiones
async def conn_row(h, uid=20):
    async with h.db.session() as s:
        return await s.get(Connection, uid)


async def present(h, chat_id=-100, title="Grupo Test"):
    await h.my_chat_member("member", chat_id=chat_id, title=title)


async def test_connect_from_group_and_manage_from_private(h):
    await present(h)
    await cmd(h, "/connect")
    assert "Conectado" in h.texts()[-1] and (await conn_row(h)).chat_id == -100
    await cmd(h, "/addblacklist spam", chat_type="private", chat_id=20)           # en privado, sobre el grupo
    assert h.sent.call_args.kwargs["chat_id"] == 20 and "spam" in h.texts()[-1]    # la respuesta llega al privado
    async with h.db.session() as s:
        assert [b.chat_id for b in (await s.execute(select(Blacklist))).scalars()] == [-100]
    await cmd(h, "/setrules Reglas del grupo", chat_type="private", chat_id=20)
    await h.send("/rules", user_id=50)
    assert h.sent.call_args.args[1] == "Reglas del grupo"                          # se guardó en el grupo
    await cmd(h, "/rules", chat_type="private", chat_id=20)
    assert h.sent.call_args.args[0] == 20 and h.sent.call_args.args[1] == "Reglas del grupo"


async def test_private_admin_commands_still_check_real_permissions(h):
    await present(h)
    await cmd(h, "/connect")
    set_members(h, {})                                                             # pierde el cargo de administrador
    with admins():
        await h.send("/setrules secreto", user_id=20, chat_type="private", chat_id=20)
    assert "No tienes permiso" in h.texts()[-1]
    await h.send("/rules", user_id=20, chat_type="private", chat_id=20)
    assert "aún no tiene reglas" in h.texts()[-1]


async def test_only_admins_can_connect(h):
    await present(h)
    set_members(h, {20: ADM})
    with admins((20, "administrator")):
        await h.send("/connect", user_id=40)
        assert "Solo los administradores" in h.texts()[-1] and await conn_row(h, 40) is None
        await h.send("/connect -100", user_id=40, chat_type="private", chat_id=40)
    assert "Solo los administradores" in h.texts()[-1] and await conn_row(h, 40) is None
    await h.send("/connect -100", user_id=20, chat_type="private", chat_id=20)
    assert (await conn_row(h)).chat_id == -100
    await h.send("/connect -999", user_id=20, chat_type="private", chat_id=20)
    assert "No conozco ese grupo" in h.texts()[-1]


async def test_connect_picker_and_username(h):
    await present(h, -100, "Uno")
    await present(h, -200, "Dos")
    for cid in (-100, -200):
        await h.send("hola", user_id=20, chat_id=cid)
    h.api.get_chat_member.side_effect = lambda chat_id, user_id, **kw: ADM if (user_id == 20 and chat_id == -200) else member("member")
    await h.send("/connect", user_id=20, chat_type="private", chat_id=20)
    cbs = [b.callback_data for row in h.sent.call_args.kwargs["reply_markup"].inline_keyboard for b in row]
    assert cbs == ["cn:-200"]
    await h.callback("cn:-100", user_id=20)                                         # no es admin allí: rechazado
    assert await conn_row(h) is None
    await h.callback("cn:-200", user_id=20)
    assert (await conn_row(h)).chat_id == -200 and "Conectado a" in h.api.edit_message_text.await_args.kwargs["text"]


async def test_connection_status_disconnect_and_hint(h):
    await present(h)
    await h.send("/setrules x", user_id=20, chat_type="private", chat_id=20)
    assert "solo funciona en grupos" in h.texts()[-1] and "/connect" in h.texts()[-1]
    await h.send("/connection", user_id=20, chat_type="private", chat_id=20)
    assert "No estás conectado" in h.texts()[-1]
    await cmd(h, "/connect")
    await h.send("/connection", user_id=20, chat_type="private", chat_id=20)
    assert "Grupo Test" in h.texts()[-1]
    await h.send("/disconnect", user_id=20, chat_type="private", chat_id=20)
    assert await conn_row(h) is None
    await h.send("/disconnect", user_id=20, chat_type="private", chat_id=20)
    assert "No estás conectado" in h.texts()[-1]


async def test_connection_is_dropped_when_bot_leaves_and_unsafe_commands_stay_in_groups(h):
    await present(h)
    await cmd(h, "/connect")
    await cmd(h, "/warn", chat_type="private", chat_id=20, reply_to=reply_from(50))   # /warn (botones) no es conectable
    assert "solo funciona en grupos" in h.texts()[-1]
    await h.my_chat_member("kicked", chat_id=-100)
    await h.send("/setrules x", user_id=20, chat_type="private", chat_id=20)
    assert "solo funciona en grupos" in h.texts()[-1]
    assert await conn_row(h) is None
