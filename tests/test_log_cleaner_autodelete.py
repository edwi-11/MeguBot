from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import select
from telegram.error import BadRequest, Forbidden, NetworkError

from database.models import Chat, ChatSettings, TrackedMessage
from database.repositories import chats as cr
from modules.autodelete import module as ad
from modules.logchannel import module as lc

from .conftest import admins, member, reply_from, set_members

MOD = member("administrator", can_restrict_members=True, can_delete_messages=True)
CHANNEL = -1009999


def ctx(h):
    return NS(application=h.app, bot=h.app.bot)


def roles(h, mapping):
    """Roles por (chat, usuario) para get_chat_member."""
    h.api.get_chat_member.side_effect = lambda chat_id, user_id, **kw: mapping.get((chat_id, user_id), member("member"))


async def owner_cmd(h, text, **kw):
    roles(h, {(-100, 30): member("creator"), (-100, 20): MOD, (CHANNEL, 30): member("administrator"), (CHANNEL, 20): member("administrator")})
    with admins((20, "administrator"), (30, "creator")):
        await h.send(text, user_id=kw.pop("user_id", 30), **kw)


# ------------------------------------------------------------ Canal Log
async def link(h):
    h.api.get_chat.return_value = NS(id=CHANNEL, type="channel")
    await owner_cmd(h, f"/setlog {CHANNEL}")


async def test_setlog_links_channel_and_only_sends_new_actions(h):
    await owner_cmd(h, "/ban", user_id=20, reply_to=reply_from(49, "Viejo"))          # anterior al vínculo
    await link(h)
    assert "vinculado" in h.texts()[-1]
    assert h.sent.call_args_list[-2].args[0] == CHANNEL                                # mensaje de prueba en el canal
    await owner_cmd(h, "/ban fraude", user_id=20, reply_to=reply_from(50, "Malo"))
    h.sent.reset_mock()
    await lc.log_job(ctx(h))
    channel_msgs = [c for c in h.sent.call_args_list if c.args[0] == CHANNEL]
    assert len(channel_msgs) == 1
    t = channel_msgs[0].args[1]
    assert "#BAN" in t and "Grupo Test" in t and "fraude" in t and "(<code>50</code>)" in t and "Viejo" not in t and "49" not in t
    h.sent.reset_mock()
    await lc.log_job(ctx(h))                                                           # nada nuevo: no repite
    assert h.sent.call_count == 0


async def test_setlog_from_forwarded_message_permissions_and_errors(h):
    fwd = reply_from(30, forward_origin={"type": "channel", "date": 1700000000, "message_id": 3,
                                         "chat": {"id": CHANNEL, "type": "channel", "title": "Log"}})
    await owner_cmd(h, "/setlog", reply_to=fwd)
    async with h.db.session() as s:
        assert (await s.get(ChatSettings, -100)).extra["log_channel"] == CHANNEL
    await owner_cmd(h, "/logchannel", user_id=20)
    assert str(CHANNEL) in h.texts()[-1]
    await owner_cmd(h, f"/setlog {CHANNEL}", user_id=20)                               # admin, pero no propietario
    assert "No tienes permiso" in h.texts()[-1]
    await owner_cmd(h, "/setlog")
    assert "Uso" in h.texts()[-1]
    roles(h, {(-100, 30): member("creator")})                                          # no es admin del canal
    h.api.get_chat.return_value = NS(id=CHANNEL, type="channel")
    with admins((30, "creator")):
        await h.send(f"/setlog {CHANNEL}", user_id=30)
    assert "administradores del canal" in h.texts()[-1]
    h.api.get_chat.return_value = NS(id=-555, type="supergroup")
    await owner_cmd(h, "/setlog -555")
    assert "no es un canal" in h.texts()[-1]


async def test_setlog_needs_write_access_and_unset(h):
    h.api.get_chat.return_value = NS(id=CHANNEL, type="channel")
    h.sent.side_effect = [BadRequest("Chat not found")]
    await owner_cmd(h, f"/setlog {CHANNEL}")
    h.sent.side_effect = None
    assert "No puedo escribir en ese canal" in h.texts()[-1]
    await link(h)
    await owner_cmd(h, "/unsetlog")
    async with h.db.session() as s:
        assert "log_channel" not in (await s.get(ChatSettings, -100)).extra
    await owner_cmd(h, "/unsetlog")
    assert "no tiene canal" in h.texts()[-1]


async def test_log_job_failures_and_batching(h):
    await link(h)
    for i in range(20):
        await owner_cmd(h, "/warn x", user_id=20, reply_to=reply_from(60 + i))       # no conectable aquí: usa grupo; genera registros
    async with h.db.session() as s:
        from database.models import AdminLog
        n_logs = len((await s.execute(select(AdminLog).where(AdminLog.chat_id == -100, AdminLog.action == "warn"))).scalars().all())
    assert n_logs == 20
    h.sent.reset_mock()
    await lc.log_job(ctx(h))
    await lc.log_job(ctx(h))
    chan = [c for c in h.sent.call_args_list if c.args[0] == CHANNEL]
    assert len(chan) == 2 and chan[0].args[1].count("#ADVERTENCIA") == 15 and chan[1].args[1].count("#ADVERTENCIA") == 5
    # fallo transitorio: no avanza el puntero y se reintenta
    await owner_cmd(h, "/ban", user_id=20, reply_to=reply_from(90))
    h.sent.reset_mock()
    h.sent.side_effect = NetworkError("caída")
    await lc.log_job(ctx(h))
    h.sent.side_effect = None
    await lc.log_job(ctx(h))
    assert any("#BAN" in c.args[1] for c in h.sent.call_args_list if c.args[0] == CHANNEL)
    # el canal desaparece: se desvincula y se avisa al grupo
    await owner_cmd(h, "/ban", user_id=20, reply_to=reply_from(91))
    h.sent.reset_mock()
    h.sent.side_effect = Forbidden("bot was kicked from the channel")
    await lc.log_job(ctx(h))
    h.sent.side_effect = None
    async with h.db.session() as s:
        assert "log_channel" not in (await s.get(ChatSettings, -100)).extra


# ------------------------------------------------------------ Cleaner
async def clean(h, text, user_id=50, chat_id=-100, **kw):
    h.api.delete_message.reset_mock()
    with admins((20, "administrator")):
        await h.send(text, user_id=user_id, chat_id=chat_id, **kw)
    return h.api.delete_message.await_count == 1


async def test_cleancommands_deletes_known_commands_after_running_them(h):
    await owner_cmd(h, "/cleancommands on", user_id=20)
    assert await clean(h, "/id") and "<code>50</code>" in h.texts()[-1]                # se ejecutó y luego se borró
    assert await clean(h, "!flip")
    assert not await clean(h, "hola normal")
    assert not await clean(h, "/comandodesconocido")                                   # texto azul aún apagado
    assert not await clean(h, "/id", chat_id=-200)                                     # otro grupo
    await owner_cmd(h, "/cleancommands off", user_id=20)
    h.app.bot_data["cleaner_cfg"].clear()
    assert not await clean(h, "/id")


async def test_cleanbluetext_rules(h):
    await owner_cmd(h, "/cleanbluetext on", user_id=20)
    assert await clean(h, "/comandodesconocido")
    assert not await clean(h, "/comandodesconocido", user_id=20)                        # administradores exentos
    assert not await clean(h, "/otrocomando@OtroBot")                                   # dirigido a otro bot
    assert not await clean(h, "!desconocido")                                           # solo la barra
    assert not await clean(h, "/id")                                                    # comandos conocidos: aparte
    await owner_cmd(h, "/cleanignore rank", user_id=20)
    assert not await clean(h, "/rank")
    assert await clean(h, "/otro")
    await owner_cmd(h, "/cleanunignore rank", user_id=20)
    assert await clean(h, "/rank")
    await owner_cmd(h, "/cleaner", user_id=20)
    assert "texto azul" in h.texts()[-1].lower() and "sí" in h.texts()[-1]


async def test_cleaner_permissions_and_toggle(h):
    with admins((20, "administrator")):
        await h.send("/cleancommands on", user_id=40)
    assert "No tienes permiso" in h.texts()[-1]
    await owner_cmd(h, "/cleancommands maybe", user_id=20)
    assert "on" in h.texts()[-1] and "off" in h.texts()[-1]
    await owner_cmd(h, "/cleancommands on", user_id=20)
    async with h.db.session() as s:
        await cr.set_module_enabled(s, -100, "cleaner", False)
    h.app.bot_data["cleaner_cfg"].clear()
    assert not await clean(h, "/id")


async def test_cleaner_delete_failure_is_harmless(h):
    await owner_cmd(h, "/cleancommands on", user_id=20)
    h.api.delete_message.side_effect = BadRequest("Message can't be deleted")
    with admins((20, "administrator")):
        await h.send("/id", user_id=50)
    assert "<code>50</code>" in h.texts()[-1]


# ------------------------------------------------------------ Eliminación
T0 = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def clock(monkeypatch):
    state = {"now": T0}
    monkeypatch.setattr(ad, "_now", lambda: state["now"])
    return state


async def tracked(h):
    async with h.db.session() as s:
        return (await s.execute(select(TrackedMessage).order_by(TrackedMessage.id))).scalars().all()


async def reset_queue(h):
    """Vacía la cola (el propio comando de configuración también queda en ella, como cualquier otro mensaje)."""
    from sqlalchemy import delete as sa_delete

    await ad.flush_tracked(h.app)
    async with h.db.session() as s:
        await s.execute(sa_delete(TrackedMessage))


async def say(h, n=1, chat_id=-100, user_id=50, first="Ana"):
    ids = []
    for _ in range(n):
        await h.send("mensaje", user_id=user_id, chat_id=chat_id, first=first)
        ids.append(h.app.bot_data["autodelete_buffer"][-1][1] if h.app.bot_data.get("autodelete_buffer") else None)
    return ids


async def test_autodelete_config_and_validation(h):
    await owner_cmd(h, "/autodelete", user_id=20)
    assert "desactivado" in h.texts()[-1]
    await owner_cmd(h, "/autodelete 6h", user_id=20)
    assert "todos los mensajes" in h.texts()[-1] and "6 horas" in h.texts()[-1]
    await owner_cmd(h, "/autodelete 30m multimedia", user_id=20)
    assert "solo multimedia" in h.texts()[-1]
    for bad, frag in (("/autodelete 1m", "entre 5 minutos y 46 horas"), ("/autodelete 3d", "entre 5 minutos y 46 horas"),
                      ("/autodelete 2h cosas", "Uso"), ("/autodelete abc", "Duración inválida")):
        await owner_cmd(h, bad, user_id=20)
        assert frag in h.texts()[-1]
    with admins((20, "administrator")):
        await h.send("/autodelete 6h", user_id=40)
    assert "No tienes permiso" in h.texts()[-1]


async def test_sweep_deletes_only_what_is_due_and_keeps_pinned(h, clock):
    await owner_cmd(h, "/autodelete 6h", user_id=20)
    await reset_queue(h)
    old = await say(h, 3)                                           # t0
    clock["now"] = T0 + timedelta(hours=5)
    new = await say(h, 2)                                           # t0 + 5 h
    await ad.flush_tracked(h.app)
    h.api.get_chat.return_value = NS(pinned_message=NS(message_id=old[1]))
    clock["now"] = T0 + timedelta(hours=7)                          # solo vencieron los de t0
    await ad.sweep_job(ctx(h))
    deleted = [i for c in h.api.delete_messages.await_args_list for i in c.args[1]]
    assert sorted(deleted) == sorted(set(old) - {old[1]})           # el fijado se conserva
    assert all(c.args[0] == -100 for c in h.api.delete_messages.await_args_list)
    left = [t.message_id for t in await tracked(h)]
    assert set(new) <= set(left) and not (set(old) - {old[1]}) & set(left)
    clock["now"] = T0 + timedelta(hours=12)
    h.api.delete_messages.reset_mock()
    await ad.sweep_job(ctx(h))
    assert sorted(i for c in h.api.delete_messages.await_args_list for i in c.args[1]) == sorted(new)        # el fijado ya salió de la cola: se conserva


async def test_media_only_mode_and_group_isolation(h, clock):
    await owner_cmd(h, "/autodelete 1h multimedia", user_id=20)
    STICKER = {"sticker": {"file_id": "S", "file_unique_id": "u", "width": 1, "height": 1, "type": "regular", "is_animated": False, "is_video": False}}
    await h.send("solo texto", user_id=50)
    await h.send_media(user_id=50, **STICKER)
    await h.send_media(user_id=50, chat_id=-200, **STICKER)         # otro grupo sin borrado automático
    await ad.flush_tracked(h.app)
    rows = await tracked(h)
    assert len(rows) == 1 and rows[0].chat_id == -100 and rows[0].media is True


async def test_off_clears_queue_and_too_old_rows_are_dropped_without_trying(h, clock):
    await owner_cmd(h, "/autodelete 6h", user_id=20)
    await reset_queue(h)
    await say(h, 2)
    await ad.flush_tracked(h.app)
    clock["now"] = T0 + timedelta(hours=48)                         # ya no se pueden borrar (límite de Telegram)
    await ad.sweep_job(ctx(h))
    h.api.delete_messages.assert_not_awaited()
    assert await tracked(h) == []
    clock["now"] = T0
    await say(h, 2)
    await owner_cmd(h, "/autodelete off", user_id=20)
    assert await tracked(h) == [] and "desactivado" in h.texts()[-1]
    await say(h, 1)
    await ad.flush_tracked(h.app)
    assert await tracked(h) == []                                   # apagado: no se vuelve a guardar nada


async def test_missing_rights_warn_once_and_keep_queue_then_forbidden_marks_left(h, clock):
    await owner_cmd(h, "/autodelete 1h", user_id=20)
    await reset_queue(h)
    await say(h, 2)
    await ad.flush_tracked(h.app)
    clock["now"] = T0 + timedelta(hours=2)
    h.api.delete_messages.side_effect = BadRequest("Not enough rights to delete messages")
    h.sent.reset_mock()
    await ad.sweep_job(ctx(h))
    await ad.sweep_job(ctx(h))
    warns = [c for c in h.sent.call_args_list if "permiso para borrar" in str(c)]
    assert len(warns) == 1 and len(await tracked(h)) == 2           # avisa una vez y conserva la cola
    h.api.delete_messages.side_effect = Forbidden("bot was kicked")
    await ad.sweep_job(ctx(h))
    async with h.db.session() as s:
        assert (await s.get(Chat, -100)).is_present is False
    assert await tracked(h) == []


async def test_transient_error_keeps_rows_and_flush_hook_runs_on_flush_stats(h, clock):
    from modules.core.tracking import flush_stats

    await owner_cmd(h, "/autodelete 1h", user_id=20)
    await reset_queue(h)
    await say(h, 2)
    await flush_stats(h.app)                                        # el gancho común vuelca también la cola de Eliminación
    assert len(await tracked(h)) == 2
    clock["now"] = T0 + timedelta(hours=2)
    h.api.delete_messages.side_effect = NetworkError("caída")
    await ad.sweep_job(ctx(h))
    assert len(await tracked(h)) == 2
    h.api.delete_messages.side_effect = None
    await ad.sweep_job(ctx(h))
    assert await tracked(h) == []
