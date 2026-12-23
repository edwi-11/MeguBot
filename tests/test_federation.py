import re
import uuid

import pytest
from sqlalchemy import select

from database.models import Federation, FederationBan, FederationMember
from modules.federation import module as fed

from .conftest import admins, member, reply_from, set_members

OWNER, FADMIN, GOWNER = 20, 21, 30  # propietario de la federación, admin federal, propietario de los grupos


async def newfed(h, name="Anime ES", user=OWNER):
    await h.send(f"/newfed {name}", user_id=user, chat_type="private", chat_id=user)
    return re.search(r"<code>([0-9a-f-]{36})</code>", h.texts()[-1]).group(1)


async def join(h, fid, chat_id):
    set_members(h, {GOWNER: member("creator")})
    with admins((GOWNER, "creator")):
        await h.send(f"/joinfed {fid}", user_id=GOWNER, chat_id=chat_id)


async def setup(h, chats=(-100, -200)):
    fid = await newfed(h)
    for c in chats:
        await join(h, fid, c)
    return fid


def banned_chats(h):
    return sorted(c.args[0] for c in h.api.ban_chat_member.await_args_list)


async def test_newfed_info_and_limit(h):
    fid = await newfed(h)
    assert uuid.UUID(fid)
    await h.send(f"/fedinfo {fid}", user_id=40, chat_type="private", chat_id=40)
    t = h.texts()[-1]
    assert "Anime ES" in t and "Grupos: 0" in t and "bloqueados: 0" in t
    for i in range(4):
        await newfed(h, f"F{i}")
    await h.send("/newfed otra", user_id=OWNER, chat_type="private", chat_id=OWNER)
    assert "máximo" in h.texts()[-1]
    await h.send("/newfed", user_id=OWNER, chat_type="private", chat_id=OWNER)
    assert "Uso" in h.texts()[-1]


async def test_join_requires_group_owner_and_single_federation(h):
    fid = await newfed(h)
    set_members(h, {GOWNER: member("creator"), 22: member("administrator")})
    with admins((GOWNER, "creator"), (22, "administrator")):
        await h.send(f"/joinfed {fid}", user_id=22)
    assert "No tienes permiso" in h.texts()[-1]
    await join(h, fid, -100)
    assert "se unió" in h.texts()[-1]
    other = await newfed(h, "Otra")
    await join(h, other, -100)
    assert "ya está en una federación" in h.texts()[-1]
    await h.send(f"/joinfed {uuid.uuid4()}", user_id=GOWNER)
    assert "No existe" in h.texts()[-1] or "No tienes permiso" in h.texts()[-1]


async def test_fban_only_hits_member_chats(h):
    await setup(h, chats=(-100, -200))
    await h.send("hola", user_id=60, chat_id=-300)  # grupo ajeno a la federación
    await h.send("/fban spam masivo", user_id=OWNER, reply_to=reply_from(60, "Malo"))
    assert banned_chats(h) == [-200, -100]
    assert "2/2 grupos" in h.texts()[-1] and "spam masivo" in h.texts()[-1]
    async with h.db.session() as s:
        b = (await s.execute(select(FederationBan))).scalars().one()
        assert (b.user_id, b.banned_by, b.reason) == (60, OWNER, "spam masivo")


async def test_fban_permissions_and_protected_targets(h):
    fid = await setup(h, chats=(-100,))
    await h.send("/fban", user_id=40, reply_to=reply_from(60))
    assert "Solo el propietario o los administradores" in h.texts()[-1]
    await h.send("/fpromote", user_id=FADMIN, reply_to=reply_from(FADMIN))  # no propietario
    assert "propietario de la federación" in h.texts()[-1]
    await h.send("/fpromote", user_id=OWNER, reply_to=reply_from(FADMIN, "Fed Admin"))
    await h.send("/fban troll", user_id=FADMIN, reply_to=reply_from(61))     # el admin federal ya puede
    assert banned_chats(h) == [-100]
    for protected in (OWNER, FADMIN, 2, 999):                                 # propietario, admin, sudo, el bot
        h.api.ban_chat_member.reset_mock()
        await h.send("/fban", user_id=OWNER, reply_to=reply_from(protected))
        h.api.ban_chat_member.assert_not_awaited()
    await h.send("/fdemote", user_id=OWNER, reply_to=reply_from(FADMIN))
    await h.send("/fban", user_id=FADMIN, reply_to=reply_from(62))
    assert "Solo el propietario o los administradores" in h.texts()[-1]


async def test_unfban_unbans_everywhere(h):
    await setup(h)
    await h.send("/fban", user_id=OWNER, reply_to=reply_from(60))
    await h.send("/unfban", user_id=OWNER, reply_to=reply_from(60))
    assert sorted(c.args[0] for c in h.api.unban_chat_member.await_args_list) == [-200, -100]
    await h.send("/unfban", user_id=OWNER, reply_to=reply_from(60))
    assert "no estaba bloqueado" in h.texts()[-1]


async def test_banned_user_is_expelled_on_join_and_on_message(h):
    await setup(h, chats=(-100,))
    await h.send("/fban estafa", user_id=OWNER, reply_to=reply_from(60, "Malo"))
    h.api.ban_chat_member.reset_mock()
    await h.service(new_chat_members=[{"id": 60, "is_bot": False, "first_name": "Malo"}])
    assert banned_chats(h) == [-100] and "bloqueado en la federación" in h.texts()[-1] and "estafa" in h.texts()[-1]
    h.api.ban_chat_member.reset_mock()
    await h.send("hola otra vez", user_id=60)
    assert banned_chats(h) == [-100]
    h.api.ban_chat_member.reset_mock()
    await h.send("hola", user_id=61)                       # otro usuario: nada
    await h.send("hola", user_id=60, chat_id=-300)         # grupo sin federación: nada
    h.api.ban_chat_member.assert_not_awaited()


async def test_leaving_the_federation_stops_enforcement_and_later_joins_are_covered(h):
    fid = await setup(h, chats=(-100,))
    await h.send("/fban", user_id=OWNER, reply_to=reply_from(60))
    h.api.ban_chat_member.reset_mock()
    await join(h, fid, -400)                                  # grupo nuevo: el bloqueo vigente se aplica al hablar
    await h.send("hola", user_id=60, chat_id=-400)
    assert banned_chats(h) == [-400]
    set_members(h, {GOWNER: member("creator")})
    with admins((GOWNER, "creator")):
        await h.send("/leavefed", user_id=GOWNER, chat_id=-400)
    h.app.bot_data["fed_cache"].clear()
    h.api.ban_chat_member.reset_mock()
    await h.send("hola", user_id=60, chat_id=-400)
    h.api.ban_chat_member.assert_not_awaited()


async def test_module_toggle_disables_enforcement(h):
    from database.repositories import chats as cr

    await setup(h, chats=(-100,))
    await h.send("/fban", user_id=OWNER, reply_to=reply_from(60))
    h.api.ban_chat_member.reset_mock()
    async with h.db.session() as s:
        await cr.set_module_enabled(s, -100, "federation", False)
    h.app.bot_data["fed_cache"].clear()
    await h.send("hola", user_id=60)
    h.api.ban_chat_member.assert_not_awaited()


async def test_lists_fedstat_and_explicit_fed_id_in_private(h):
    fid = await setup(h, chats=(-100,))
    await h.send("/fban abuso", user_id=OWNER, reply_to=reply_from(60))
    await h.send(f"/fbanlist {fid}", user_id=OWNER, chat_type="private", chat_id=OWNER)
    assert "60" in h.texts()[-1] and "abuso" in h.texts()[-1]
    await h.send(f"/fedchats {fid}", user_id=OWNER, chat_type="private", chat_id=OWNER)
    assert "-100" in h.texts()[-1]
    await h.send(f"/fedadmins {fid}", user_id=OWNER, chat_type="private", chat_id=OWNER)
    assert "propietario" in h.texts()[-1]
    await h.send("/fedstat", user_id=40, reply_to=reply_from(60))
    assert "está <b>bloqueado</b>" in h.texts()[-1] and "abuso" in h.texts()[-1]
    await h.send("/fedstat", user_id=40)
    assert "no está bloqueado" in h.texts()[-1]
    await h.send("/fbanlist", user_id=40, chat_type="private", chat_id=40)
    assert "federación" in h.texts()[-1]


async def test_big_ban_list_is_sent_as_file(h, monkeypatch):
    monkeypatch.setattr(fed, "BAN_FILE_THRESHOLD", 1)
    await setup(h, chats=(-100,))
    for uid in (60, 61):
        await h.send("/fban x", user_id=OWNER, reply_to=reply_from(uid))
    await h.send("/fbanlist", user_id=OWNER)
    doc = h.api.send_document.await_args.kwargs["document"]
    assert doc.name == "fbanlist.txt" and b"60" in doc.getvalue() and b"61" in doc.getvalue()


async def test_delfed_owner_only_cascade_and_id_required(h):
    fid = await setup(h, chats=(-100,))
    await h.send("/fban", user_id=OWNER, reply_to=reply_from(60))
    await h.send("/delfed", user_id=OWNER, chat_type="private", chat_id=OWNER)
    assert "Uso" in h.texts()[-1]
    await h.send(f"/delfed {fid}", user_id=FADMIN, chat_type="private", chat_id=FADMIN)
    assert "propietario de la federación" in h.texts()[-1]
    await h.send(f"/delfed {fid}", user_id=OWNER, chat_type="private", chat_id=OWNER)
    async with h.db.session() as s:
        for model in (Federation, FederationBan, FederationMember):
            assert (await s.execute(select(model))).scalars().all() == []
    h.api.ban_chat_member.reset_mock()
    await h.send("hola", user_id=60)
    h.api.ban_chat_member.assert_not_awaited()


async def test_rename_and_chatfed(h):
    fid = await setup(h, chats=(-100,))
    await h.send("/renamefed Nuevo nombre", user_id=OWNER)
    assert "Nuevo nombre" in h.texts()[-1]
    await h.send("/chatfed", user_id=40)
    assert "Nuevo nombre" in h.texts()[-1] and fid in h.texts()[-1]
