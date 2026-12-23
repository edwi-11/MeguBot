from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from telegram.error import Forbidden

from database.models import AdminLog, Report, UserBio
from modules.reports import module as rep

from .conftest import member, reply_from, set_members

MOD = member("administrator", can_delete_messages=True)


def adm(uid, status="administrator", name="Admin", bot=False):
    return NS(status=status, user=NS(id=uid, full_name=f"{name}{uid}", is_bot=bot))


def admins_full(*ids):
    return patch("telegram.Chat.get_administrators", AsyncMock(return_value=[adm(i) for i in ids] + [adm(998, bot=True)]))


async def reports(h):
    async with h.db.session() as s:
        return (await s.execute(select(Report))).scalars().all()


async def report(h, text="/report spam", reporter=50, target=60, mid=5, **kw):
    with admins_full(20, 21):
        await h.send(text, user_id=reporter, reply_to=reply_from(target, "Malo", message_id=mid), **kw)


# --------------------------------------------------------------------- reports
async def test_report_creates_record_notifies_group_and_admins(h):
    await report(h)
    r = (await reports(h))[0]
    assert (r.reporter_id, r.reported_user_id, r.message_id, r.reason, r.status) == (50, 60, 5, "spam", "open")
    text = h.sent.call_args_list[0].kwargs["text"] if "text" in h.sent.call_args_list[0].kwargs else h.sent.call_args_list[0].args[1]
    assert "reportó a" in text and "spam" in text and "tg://user?id=20" in text and "tg://user?id=21" in text
    assert "998" not in text  # los bots no se mencionan
    kb = h.sent.call_args_list[0].kwargs["reply_markup"].inline_keyboard
    assert [b.callback_data for b in kb[-1]] == [f"rp:{r.id}:ok", f"rp:{r.id}:no", f"rp:{r.id}:del"]
    pm_targets = [c.args[0] for c in h.sent.call_args_list[1:]]
    assert sorted(pm_targets) == [20, 21]


async def test_report_includes_message_link_for_supergroups(h):
    await report(h, chat_id=-1001234567890)
    kb = h.sent.call_args_list[0].kwargs["reply_markup"].inline_keyboard
    assert kb[0][0].url == "https://t.me/c/1234567890/5"


async def test_report_pm_failures_are_ignored(h):
    h.sent.side_effect = [NS(message_id=1), Forbidden("blocked"), Forbidden("blocked")]
    await report(h)
    assert len(await reports(h)) == 1


async def test_report_validations(h):
    with admins_full(20):
        await h.send("/report", user_id=50)
        assert "Responde al mensaje" in h.texts()[-1]
        await h.send("/report", user_id=50, reply_to=reply_from(50))
        assert "ti mismo" in h.texts()[-1]
        await h.send("/report", user_id=50, reply_to=reply_from(999))
        assert "No puedes reportarme" in h.texts()[-1]
        await h.send("/report", user_id=50, reply_to=reply_from(20))
        assert "administrador" in h.texts()[-1]
    assert await reports(h) == []


async def test_duplicate_and_rate_limit(h, monkeypatch):
    await report(h, mid=5)
    await report(h, mid=5)
    assert "Ya reportaste ese mensaje" in h.texts()[-1] and len(await reports(h)) == 1
    await report(h, reporter=51, mid=5)  # otra persona sí puede
    assert len(await reports(h)) == 2
    monkeypatch.setattr(rep, "RATE_LIMIT", 2)
    await report(h, mid=6)            # 2.º reporte del usuario 50: aún permitido
    assert len(await reports(h)) == 3
    await report(h, mid=7)            # 3.º: supera el límite de 2 por hora
    assert "demasiados reportes" in h.texts()[-1] and len(await reports(h)) == 3


async def test_at_admin_trigger_and_toggle(h):
    with admins_full(20):
        await h.send("@admin publicidad", user_id=50, reply_to=reply_from(60))
    assert (await reports(h))[0].reason == "publicidad"
    set_members(h, {20: MOD})
    with admins_full(20):
        await h.send("/reports off", user_id=20)
        await h.send("/report", user_id=51, reply_to=reply_from(60))
        assert "desactivados" in h.texts()[-1]
        await h.send("/reports on", user_id=20)
        await h.send("/reports", user_id=20)
    assert "#1" in h.texts()[-1] and "publicidad" in h.texts()[-1]


async def test_reports_command_admin_only(h):
    with admins_full(20):
        await h.send("/reports", user_id=50)
    assert "No tienes permiso" in h.texts()[-1]


async def test_buttons_manage_reports(h):
    await report(h)
    rid = (await reports(h))[0].id
    set_members(h, {20: MOD})
    await h.callback(f"rp:{rid}:ok", user_id=40)                 # no admin
    assert (await reports(h))[0].status == "open"
    await h.callback(f"rp:{rid}:del", user_id=20)                 # admin con permiso de borrar
    r = (await reports(h))[0]
    assert r.status == "resolved" and r.handled_by == 20
    h.api.delete_message.assert_awaited_once_with(-100, 5)
    h.api.answer_callback_query.reset_mock()
    await h.callback(f"rp:{rid}:no", user_id=20)                  # ya gestionado
    assert (await reports(h))[0].status == "resolved"
    async with h.db.session() as s:
        assert "report_resolved" in [l.action for l in (await s.execute(select(AdminLog))).scalars()]


async def test_dismiss_and_missing_delete_right(h):
    await report(h)
    rid = (await reports(h))[0].id
    set_members(h, {21: member("administrator")})  # admin sin permiso de borrar
    await h.callback(f"rp:{rid}:del", user_id=21)
    h.api.delete_message.assert_not_awaited()
    set_members(h, {21: member("administrator")})
    await h.callback(f"rp:{rid}:no", user_id=21)
    assert (await reports(h))[0].status == "dismissed"


# ------------------------------------------------------------------------- bio
async def bio_row(h, uid):
    async with h.db.session() as s:
        return await s.get(UserBio, uid)


async def test_own_bio_set_show_clear(h):
    await h.send("/usebio Fan del anime y del café", user_id=50, first="Luis")
    row = await bio_row(h, 50)
    assert row.bio == "Fan del anime y del café" and row.created_by == 50 and row.created_at.tzinfo is not None
    await h.send("/bio", user_id=50, first="Luis")
    assert "Fan del anime" in h.texts()[-1]
    await h.send("/clearbio", user_id=50)
    assert await bio_row(h, 50) is None
    await h.send("/clearbio", user_id=50)
    assert "no tiene biografía" in h.texts()[-1]


async def test_bio_of_others_requires_admin_and_records_author(h):
    with admins_full(20):
        await h.send("/usebio troll", user_id=51, reply_to=reply_from(60, "Malo"))
        assert "Solo los administradores" in h.texts()[-1] and await bio_row(h, 60) is None
        await h.send("/usebio Moderador veterano", user_id=20, reply_to=reply_from(60, "Malo"))
    row = await bio_row(h, 60)
    assert row.bio == "Moderador veterano" and row.created_by == 20
    await h.send("/usebio", user_id=51, reply_to=reply_from(60, "Malo"))   # cualquiera puede consultarla
    assert "Moderador veterano" in h.texts()[-1] and "escrita por" in h.texts()[-1]
    with admins_full(20):
        await h.send("/clearbio", user_id=51, reply_to=reply_from(60))
        assert "Solo los administradores" in h.texts()[-1]
        await h.send("/clearbio", user_id=20, reply_to=reply_from(60))
    assert await bio_row(h, 60) is None


async def test_bio_length_limit_and_empty_state(h):
    await h.send("/usebio " + "x" * 301, user_id=50)
    assert "máximo 300" in h.texts()[-1]
    await h.send("/usebio", user_id=50)
    assert "No tienes biografía" in h.texts()[-1]


async def test_bio_update_resets_author_and_date(h):
    await h.send("/usebio uno", user_id=50)
    first = (await bio_row(h, 50)).created_at
    await h.send("/usebio dos", user_id=50)
    row = await bio_row(h, 50)
    assert row.bio == "dos" and row.created_at >= first
