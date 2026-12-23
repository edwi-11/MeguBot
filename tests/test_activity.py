from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import select
from telegram.error import Forbidden, NetworkError

from database.models import Chat, ChatSettings, MessageActivity
from database.repositories import chats as cr
from modules.activity import module as act

from .conftest import admins, member, set_members

WED = datetime(2026, 12, 16, 15, 0, tzinfo=timezone.utc)        # semana del lunes 14/12/2026
MON = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)        # lunes siguiente


@pytest.fixture
def clock(monkeypatch):
    state = {"now": WED}
    monkeypatch.setattr(act, "_now", lambda: state["now"])
    return state


async def rows(h):
    async with h.db.session() as s:
        return (await s.execute(select(MessageActivity))).scalars().all()


def ctx(h):
    return NS(application=h.app, bot=h.app.bot)


async def talk(h, uid, n, first=None, chat_id=-100):
    for _ in range(n):
        await h.send("mensaje", user_id=uid, first=first or f"U{uid}", chat_id=chat_id)


async def test_counts_per_member_and_week_and_persists(h, clock):
    await talk(h, 50, 3, "Ana")
    await talk(h, 51, 1, "Luis")
    await h.send("/id", user_id=50)                          # los comandos no cuentan
    await h.send("beep", user_id=77, is_bot=True)            # los bots tampoco
    await act.flush_activity(h.app)
    got = {(r.user_id, r.week_start, r.count) for r in await rows(h)}
    assert got == {(50, date(2026, 12, 14), 3), (51, date(2026, 12, 14), 1)}
    clock["now"] = WED + timedelta(days=5)                   # lunes 21: semana nueva
    await talk(h, 50, 2, "Ana")
    await act.flush_activity(h.app)
    got = {(r.user_id, r.week_start): r.count for r in await rows(h)}
    assert got[(50, date(2026, 12, 14))] == 3 and got[(50, date(2026, 12, 21))] == 2   # suma por semana, sin pisar


async def test_flush_accumulates_across_flushes_and_isolates_groups(h, clock):
    await talk(h, 50, 2)
    await act.flush_activity(h.app)
    await talk(h, 50, 3)
    await talk(h, 50, 4, chat_id=-200)
    await act.flush_activity(h.app)
    got = {(r.chat_id, r.count) for r in await rows(h)}
    assert got == {(-100, 5), (-200, 4)}


async def test_activity_command_ranking(h, clock):
    await talk(h, 50, 6, "Ana")
    await talk(h, 51, 3, "Luis")
    await talk(h, 52, 1, "Eva")
    await h.send("/activity", user_id=40)                    # incluye lo aún no volcado
    t = h.texts()[-1]
    assert "Actividad de la semana" in t and "14/12 – 20/12/2026" in t and "10 mensajes de 3 miembros" in t
    assert "🥇 Ana — 6 (60%)" in t and "🥈 Luis — 3 (30%)" in t and "🥉 Eva — 1 (10%)" in t
    assert t.index("Ana") < t.index("Luis") < t.index("Eva")


async def test_activity_last_week_and_empty(h, clock):
    await h.send("/activity", user_id=40)
    assert "Aún no tengo mensajes" in h.texts()[-1]
    await talk(h, 50, 2, "Ana")
    clock["now"] = MON
    await h.send("/activity last", user_id=40)
    assert "Resumen semanal" in h.texts()[-1] and "Ana — 2 (100%)" in h.texts()[-1]
    await h.send("/activity", user_id=40)                    # semana en curso: solo el propio comando (no cuenta)
    assert "Aún no tengo mensajes" in h.texts()[-1]


async def test_names_are_escaped_and_not_mentions(h, clock):
    await talk(h, 50, 1, "<b>Ana</b>")
    await h.send("/activity", user_id=40)
    t = h.texts()[-1]
    assert "&lt;b&gt;Ana&lt;/b&gt;" in t and "tg://user" not in t     # sin menciones: no se avisa a nadie


async def test_module_disabled_stops_counting(h, clock):
    await talk(h, 50, 1)
    async with h.db.session() as s:
        await cr.set_module_enabled(s, -100, "activity", False)
    h.app.bot_data["activity_cfg"].clear()
    await talk(h, 50, 4)
    await act.flush_activity(h.app)
    assert [r.count for r in await rows(h)] == [1]


async def test_weekly_job_posts_previous_week_once(h, clock):
    await talk(h, 50, 5, "Ana")
    await talk(h, 51, 2, "Luis")
    clock["now"] = MON
    n = h.sent.call_count
    await act.weekly_job(ctx(h))
    assert h.sent.call_count == n + 1
    t = h.sent.call_args.args[1]
    assert "Resumen semanal" in t and "Grupo Test" in t and "7 mensajes de 2 miembros" in t and "Ana — 5" in t
    await act.weekly_job(ctx(h))                             # segunda pasada: no repite
    assert h.sent.call_count == n + 1
    async with h.db.session() as s:
        assert (await s.get(ChatSettings, -100)).extra["summary_last"] == "2026-12-21"


async def test_weekly_job_waits_for_configured_hour_and_zone(h, clock):
    await talk(h, 50, 2)
    set_members(h, {20: member("administrator")})
    with admins((20, "administrator")):
        await h.send("/weeklysummary tz America/Managua", user_id=20)
        await h.send("/weeklysummary hour 9", user_id=20)
    assert "America/Managua" in h.texts()[-1]
    n = h.sent.call_count
    clock["now"] = datetime(2026, 12, 21, 14, 0, tzinfo=timezone.utc)   # 08:00 en Managua (UTC-6): aún no
    await act.weekly_job(ctx(h))
    assert h.sent.call_count == n
    clock["now"] = datetime(2026, 12, 21, 16, 0, tzinfo=timezone.utc)   # 10:00 en Managua: toca
    await act.weekly_job(ctx(h))
    assert h.sent.call_count == n + 1


async def test_weekly_job_catches_up_after_downtime(h, clock):
    await talk(h, 50, 2)
    clock["now"] = MON + timedelta(days=1, hours=5)          # el bot estuvo apagado el lunes
    n = h.sent.call_count
    await act.weekly_job(ctx(h))
    assert h.sent.call_count == n + 1


async def test_weekly_job_respects_off_and_module_toggle_and_empty_weeks(h, clock):
    await talk(h, 50, 2)
    set_members(h, {20: member("administrator")})
    with admins((20, "administrator")):
        await h.send("/weeklysummary off", user_id=20)
    clock["now"] = MON
    n = h.sent.call_count
    await act.weekly_job(ctx(h))
    assert h.sent.call_count == n
    with admins((20, "administrator")):
        await h.send("/weeklysummary on", user_id=20)
    n = h.sent.call_count
    clock["now"] = MON + timedelta(days=14)                  # semana sin mensajes: no se publica nada
    await act.weekly_job(ctx(h))
    assert h.sent.call_count == n
    async with h.db.session() as s:
        assert (await s.get(ChatSettings, -100)).extra["summary_last"] == "2027-01-04"


async def test_weekly_job_send_failures(h, clock):
    await talk(h, 50, 2)
    clock["now"] = MON
    h.sent.side_effect = NetworkError("caída")               # transitorio: se reintenta
    await act.weekly_job(ctx(h))
    async with h.db.session() as s:
        assert "summary_last" not in (await s.get(ChatSettings, -100)).extra
    h.sent.side_effect = Forbidden("kicked")                 # el bot ya no está: se marca como salido
    await act.weekly_job(ctx(h))
    async with h.db.session() as s:
        assert (await s.get(Chat, -100)).is_present is False


async def test_retention_purges_old_weeks(h, clock):
    await talk(h, 50, 1)
    await act.flush_activity(h.app)
    clock["now"] = WED + timedelta(weeks=10)
    await act.weekly_job(ctx(h))
    assert await rows(h) == []


async def test_config_command_validation_and_permissions(h, clock):
    with admins((20, "administrator")):
        await h.send("/weeklysummary off", user_id=40)
    assert "No tienes permiso" in h.texts()[-1]
    set_members(h, {20: member("administrator")})
    with admins((20, "administrator")):
        await h.send("/weeklysummary tz Marte/Olimpo", user_id=20)
        assert "Zona horaria desconocida" in h.texts()[-1]
        await h.send("/weeklysummary hour 30", user_id=20)
        assert "Uso" in h.texts()[-1]
        await h.send("/weeklysummary", user_id=20)
    assert "activado" in h.texts()[-1] and "09:00" in h.texts()[-1]


def test_week_start_uses_chat_timezone():
    from zoneinfo import ZoneInfo

    sunday_late_utc = datetime(2026, 12, 21, 3, 0, tzinfo=timezone.utc)       # lunes 03:00 UTC = domingo 21:00 en Managua
    assert act.week_start_for(sunday_late_utc, ZoneInfo("UTC")) == date(2026, 12, 21)
    assert act.week_start_for(sunday_late_utc, ZoneInfo("America/Managua")) == date(2026, 12, 14)
