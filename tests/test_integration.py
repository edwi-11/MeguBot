"""Pruebas integrales: reinicios sobre una base de datos real en disco, varios grupos y coste por mensaje."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import event, select

from database.models import AFK, BotStatistic, Chat, ChatSettings, FederationBan, LastfmLink, Trigger, UserBio, Warning
from database.repositories import chats as cr
from modules.activity import module as act

from .conftest import admins, member, open_harness, reply_from, set_members

ADM = member("administrator", can_restrict_members=True, can_delete_messages=True, can_pin_messages=True)


@pytest.fixture
def dburl(tmp_path):
    return f"sqlite+aiosqlite:///{tmp_path / 'megu.db'}"


async def test_everything_survives_a_restart(dburl, monkeypatch):
    week = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(act, "_now", lambda: week)
    # ---------- primera ejecución ----------
    async with open_harness(dburl) as h:
        set_members(h, {20: ADM, 30: member("creator")})
        await h.my_chat_member("member", chat_id=-1, title="Uno")
        await h.my_chat_member("member", chat_id=-2, title="Dos")
        await h.my_chat_member("kicked", chat_id=-2)
        with admins((20, "administrator"), (30, "creator")):
            await h.send("/setflood 4", user_id=20, chat_id=-1)
            await h.send("/settrigger hola Hola {first}", user_id=20, chat_id=-1)
            await h.send("/warn motivo", user_id=20, chat_id=-1, reply_to=reply_from(50))
            await h.send("/usebio Fan del anime", user_id=50, chat_id=-1)
            await h.send("/rules", user_id=50, chat_id=-1)
            await h.send("/weeklysummary tz America/Managua", user_id=20, chat_id=-1)
        await h.send("brb comiendo", user_id=51, chat_id=-1, first="Luis")
        for _ in range(7):
            await h.send("mensaje", user_id=50, chat_id=-1, first="Ana")
        async with h.db.session() as s:
            await cr.set_module_enabled(s, -1, "notes", False)
    # (el cierre de la aplicación vuelca los contadores pendientes igual que al parar el servicio)

    # ---------- segunda ejecución sobre la misma base de datos ----------
    async with open_harness(dburl) as h2:
        async with h2.db.session() as s:
            assert (await s.get(Chat, -1)).is_present is True and (await s.get(Chat, -2)).is_present is False
            assert await cr.count_present_groups(s) == 1
            st = await s.get(ChatSettings, -1)
            assert st.flood_limit == 4 and st.extra["summary_tz"] == "America/Managua"
            assert not await cr.is_module_enabled(s, -1, "notes")
            assert (await s.execute(select(Trigger.keyword))).scalar_one() == "hola"
            assert len((await s.execute(select(Warning))).scalars().all()) == 1
            assert (await s.get(UserBio, 50)).bio == "Fan del anime"
            assert (await s.get(AFK, 51)).reason == "comiendo"
            assert (await s.get(BotStatistic, "messages_processed")).value >= 9
        # los estados vuelven a funcionar tras el reinicio
        await h2.send("hola", user_id=60, chat_id=-1, first="Eva")
        assert h2.sent.call_args.args[1] == "Hola Eva"                       # el trigger sigue activo
        set_members(h2, {})
        await h2.send("hola @u51", user_id=60, chat_id=-1,
                      entities=[{"type": "mention", "offset": 5, "length": 4}])
        assert "Motivo: comiendo" in h2.texts()[-1]                          # el AFK sigue vigente
        await h2.send("/activity", user_id=60, chat_id=-1)
        assert "Ana — 7" in h2.texts()[-1]                                   # la actividad semanal se conservó
        await h2.send("/stats", user_id=60, chat_id=-1)
        assert "Grupos donde estoy: 1" in h2.texts()[-1]                     # solo el grupo en el que sigue estando


async def test_groups_are_fully_independent(h):
    set_members(h, {20: ADM, 21: ADM})
    for cid in (-1, -2, -3):
        await h.my_chat_member("member", chat_id=cid, title=f"G{cid}")
    with admins((20, "administrator"), (21, "administrator")):
        await h.send("/setflood 3", user_id=20, chat_id=-1)
        await h.send("/setwelcome Bienvenido a UNO", user_id=20, chat_id=-1)
        await h.send("/setwelcome Bienvenido a DOS", user_id=21, chat_id=-2)
        await h.send("/addblacklist malo", user_id=20, chat_id=-1)
        await h.send("/save nota solo en uno", user_id=20, chat_id=-1)
    async with h.db.session() as s:
        await cr.set_module_enabled(s, -3, "rules", False)
    # flood solo en -1
    for cid in (-1, -2, -3):
        for _ in range(3):
            await h.send("x", user_id=50, chat_id=cid)
    assert [c.args[1] for c in h.api.restrict_chat_member.await_args_list] == [50]
    # bienvenidas distintas
    for cid, texto in ((-1, "UNO"), (-2, "DOS")):
        await h.service(chat_id=cid, new_chat_members=[{"id": 60, "is_bot": False, "first_name": "N"}])
        assert h.sent.call_args.args[1] == f"Bienvenido a {texto}"
    # blacklist y notas solo en -1
    h.api.delete_message.reset_mock()
    await h.send("malo", user_id=50, chat_id=-2)
    h.api.delete_message.assert_not_awaited()
    await h.send("malo", user_id=50, chat_id=-1)
    h.api.delete_message.assert_awaited_once()
    await h.send("/get nota", user_id=50, chat_id=-2)
    assert "No encuentro la nota" in h.texts()[-1]
    await h.send("/get nota", user_id=50, chat_id=-1)
    assert h.sent.call_args.args[1] == "solo en uno"
    # módulo apagado solo en -3
    n = h.sent.call_count
    await h.send("/rules", user_id=50, chat_id=-3)
    assert h.sent.call_count == n
    await h.send("/rules", user_id=50, chat_id=-2)
    assert h.sent.call_count == n + 1


async def test_steady_state_message_costs_no_database_queries(h):
    """Con las cachés calientes, un mensaje normal en un grupo no debe consultar la base de datos."""
    set_members(h, {20: ADM})
    await h.send("hola", user_id=50)
    await h.send("hola", user_id=50)               # calienta las cachés de todos los módulos
    statements = []
    event.listen(h.db.engine.sync_engine, "before_cursor_execute", lambda *a: statements.append(a[2]))
    await h.send("otro mensaje normal", user_id=50)
    await h.send("y otro más", user_id=50)
    assert statements == [], statements


async def test_one_failing_module_does_not_stop_the_others(h, monkeypatch):
    from modules.triggers import module as trig

    set_members(h, {20: ADM})
    with admins((20, "administrator")):
        await h.send("/settrigger hola respuesta", user_id=20)
    h.app.bot_data["trigger_cache"].clear()

    async def boom(*a, **k):
        raise RuntimeError("fallo simulado")

    monkeypatch.setattr(trig, "send_saved", boom)
    await h.send("hola", user_id=50)                         # el trigger falla (se registra) ...
    await h.send("/id", user_id=50)                          # ... pero el bot sigue respondiendo
    assert "<code>50</code>" in h.texts()[-1]
    assert any("Error en Megu" in (c.args[1] if len(c.args) > 1 else c.kwargs.get("text", "")) for c in h.sent.call_args_list)


async def test_every_loaded_module_documents_every_command(h):
    from modules.core import help_text as ht

    for m in h.registry.all():
        assert m.description, m.name
        for c in m.commands:
            assert c.description and c.syntax, f"{m.name}/{c.name}"
        text = ht.render_module(m)
        for c in m.commands:
            assert f"/{c.name}" in text
    assert len(h.registry.loaded_names()) == 30
