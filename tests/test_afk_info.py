from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import select

from database.models import AFK, UserBio
from database.repositories import chats as cr
from modules.afk import module as afk
from modules.core.tracking import flush_stats

from .conftest import admins, member, reply_from, set_members


@pytest.fixture(autouse=True)
def no_notify_cooldown(monkeypatch):
    monkeypatch.setattr(afk, "NOTIFY_COOLDOWN", 0.0)


async def set_since(h, uid, minutes):
    since = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    async with h.db.session() as s:
        (await s.get(AFK, uid)).since = since
    c = h.app.bot_data["afk_cache"]
    c[uid] = (since, c[uid][1])


MENTION_U50 = [{"type": "mention", "offset": 5, "length": 4}]  # "hola @u50"


async def go_afk(h, uid=50, reason="Estoy ocupado.", minutes=25):
    await h.send(f"/brb {reason}".strip(), user_id=uid, first="Luis")
    await set_since(h, uid, minutes)


# ------------------------------------------------------------------------ AFK
async def test_brb_registers_reason_and_persists(h):
    await h.send("/brb Estoy ocupado.", user_id=50, first="Luis")
    assert "Luis" in h.texts()[-1] and "Estoy ocupado." in h.texts()[-1]
    async with h.db.session() as s:
        row = (await s.execute(select(AFK))).scalars().one()
        assert row.user_id == 50 and row.reason == "Estoy ocupado." and row.since.tzinfo is not None


async def test_mention_notifies_with_reason_and_time(h):
    await go_afk(h)
    await h.send("hola @u50", user_id=51, entities=MENTION_U50)
    assert h.texts()[-1] == "Este usuario está ausente.\nMotivo: Estoy ocupado.\nTiempo: 25 minutos."


async def test_reply_to_afk_user_notifies_without_reason(h):
    await go_afk(h, reason="", minutes=90)
    await h.send("¿estás?", user_id=51, reply_to=reply_from(50))
    assert h.texts()[-1] == "Este usuario está ausente.\nTiempo: 1 hora 30 minutos."


async def test_text_mention_notifies(h):
    await go_afk(h)
    ents = [{"type": "text_mention", "offset": 5, "length": 4, "user": {"id": 50, "is_bot": False, "first_name": "Luis"}}]
    await h.send("hola Luis", user_id=51, entities=ents)
    assert "Este usuario está ausente." in h.texts()[-1]


async def test_return_announces_duration_and_clears_state(h):
    await go_afk(h)
    await h.send("ya estoy aquí", user_id=50, first="Luis")
    assert h.texts()[-1] == "¡Luis ha vuelto!\nEstuvo ausente durante 25 minutos."
    async with h.db.session() as s:
        assert (await s.execute(select(AFK))).scalars().all() == []
    n = h.sent.call_count
    await h.send("hola @u50", user_id=51, entities=MENTION_U50)  # ya no está ausente
    await h.send("otra vez", user_id=50)                          # y no vuelve a anunciar regreso
    assert h.sent.call_count == n


async def test_brb_command_itself_is_not_a_return_and_updates_reason(h):
    await go_afk(h)
    await h.send("/afk nueva razón", user_id=50, first="Luis")
    assert "ha vuelto" not in h.texts()[-1] and "nueva razón" in h.texts()[-1]
    await h.send("hola @u50", user_id=51, entities=MENTION_U50)
    assert "nueva razón" in h.texts()[-1]


async def test_no_repeated_notifications(h, monkeypatch):
    monkeypatch.setattr(afk, "NOTIFY_COOLDOWN", 300.0)
    await go_afk(h)
    await h.send("hola @u50", user_id=51, entities=MENTION_U50)
    n = h.sent.call_count
    await h.send("hola @u50", user_id=52, entities=MENTION_U50)
    assert h.sent.call_count == n


async def test_state_survives_restart(h):
    await go_afk(h)
    h.app.bot_data.pop("afk_cache")  # simula un reinicio: la caché se reconstruye desde la BD
    await h.send("hola @u50", user_id=51, entities=MENTION_U50)
    assert "Este usuario está ausente." in h.texts()[-1]
    h.app.bot_data.pop("afk_cache")
    await h.send("vuelvo", user_id=50, first="Luis")
    assert "ha vuelto" in h.texts()[-1]


async def test_self_mention_and_other_groups_module_toggle(h):
    await go_afk(h)
    n = h.sent.call_count
    await h.send("hola @u50", user_id=50, first="Luis", entities=MENTION_U50)  # se menciona a sí mismo: es un regreso, no aviso
    assert h.texts()[-1].startswith("¡Luis ha vuelto!") and h.sent.call_count == n + 1
    await go_afk(h)
    async with h.db.session() as s:
        await cr.upsert_chat(s, NS(id=-100, title="G", type="supergroup", username=None))
        await cr.set_module_enabled(s, -100, "afk", False)
    n = h.sent.call_count
    await h.send("hola @u50", user_id=51, entities=MENTION_U50)
    await h.send("hola", user_id=50)
    assert h.sent.call_count == n and 50 in h.app.bot_data["afk_cache"]


async def test_reason_too_long(h):
    await h.send("/brb " + "x" * 201, user_id=50)
    assert "máximo" in h.texts()[-1]


# ----------------------------------------------------------------------- Info
async def test_info_shows_only_user_data_in_group(h):
    set_members(h, {50: member("administrator")})
    await h.send("/info", user_id=50, first="Luis")
    t = h.texts()[-1]
    for frag in ("👤 <b>Luis</b>", "@u50", "ID: <code>50</code>", "En este grupo: administrador", "Grupos en común con Megu: Grupo Test", "Descripción: —"):
        assert frag in t, frag
    for gone in ("Megu</b> v", "Tiempo activo", "Mensajes procesados", "Usuarios registrados", "Módulos activos", "AFK", "Registro", "Apellido"):
        assert gone not in t, gone


async def test_info_private_has_no_group_role(h):
    await h.send("hola", user_id=50, first="Luis")                      # Megu conoce a Luis del grupo
    await h.send("/info", user_id=50, first="Luis", chat_type="private", chat_id=50)
    t = h.texts()[-1]
    assert "En este grupo" not in t and "Grupo Test" in t and "ID: <code>50</code>" in t


async def test_info_of_replied_user_with_description(h):
    await h.send("hola", user_id=50, first="Luis")
    async with h.db.session() as s:
        s.add(UserBio(user_id=50, bio="Fan del anime <3", created_by=50))
    await h.send("/info", user_id=51, reply_to=reply_from(50, "Luis"))
    t = h.texts()[-1]
    assert "Luis" in t and "ID: <code>50</code>" in t and "Descripción: Fan del anime &lt;3" in t


async def test_info_in_forum_topic_ignores_topic_creation_reply(h):
    topic = reply_from(99, "Creador", forum_topic_created={"name": "General", "icon_color": 1})
    await h.send("/info", user_id=50, first="Luis", reply_to=topic)
    t = h.texts()[-1]
    assert "ID: <code>50</code>" in t and "Creador" not in t


async def test_info_falls_back_to_telegram_bio(h):
    h.api.get_chat.return_value = NS(permissions=None, bio="Mi bio de Telegram")
    await h.send("/info", user_id=50)
    assert "Descripción: Mi bio de Telegram" in h.texts()[-1]


async def test_info_name_without_username_and_unknown_user_by_id(h):
    await h.send("/info 777", user_id=50)
    t = h.texts()[-1]
    assert "Sin @usuario" in t and "ID: <code>777</code>" in t and "ninguno que yo conozca" in t


async def test_info_shared_groups_respect_privacy_and_membership(h):
    for cid, title in ((-100, "Público"), (-200, "Privado"), (-300, "Compartido")):
        await h.my_chat_member("member", chat_id=cid, title=title)
    names = {-100: "Público", -200: "Privado", -300: "Compartido"}
    for cid in (-100, -200, -300):
        await h.send("hola", user_id=50, chat_id=cid, title=names[cid])   # Ana(50) está en los tres
    for cid in (-100, -300):
        await h.send("hola", user_id=51, chat_id=cid, title=names[cid])   # quien consulta (51) solo en dos
    await h.send("/info", user_id=51, chat_id=-100, title="Público", reply_to=reply_from(50))
    t = h.texts()[-1]
    assert "Compartido" in t and "Privado" not in t                  # no se revela el grupo privado donde solo está ella
    await h.send("/info", user_id=2, chat_id=-100, title="Público", reply_to=reply_from(50))          # administrador global: ve todos
    assert "Privado" in h.texts()[-1]
    await h.send("/info", user_id=50, chat_id=-100, title="Público")   # ella misma: ve los tres
    assert all(x in h.texts()[-1] for x in ("Público", "Privado", "Compartido"))
    h.api.get_chat_member.side_effect = lambda chat_id, user_id, **kw: member("left" if chat_id == -300 else "member")
    await h.send("/info", user_id=50, chat_id=-100, title="Público")   # si ya salió de un grupo, no se lista
    assert "Compartido" not in h.texts()[-1] and "Privado" in h.texts()[-1]


async def test_info_skips_groups_megu_has_left(h):
    await h.my_chat_member("member", chat_id=-400, title="Viejo")
    await h.send("hola", user_id=50, chat_id=-400, title="Viejo")
    await h.my_chat_member("kicked", chat_id=-400)
    await h.send("/info", user_id=50)
    assert "Viejo" not in h.texts()[-1]


# ----------------------------------------------------------------------- Stats
async def test_stats_global_numbers(h):
    for cid in (-1, -2, -3):
        await h.my_chat_member("member", chat_id=cid)
    await h.my_chat_member("kicked", chat_id=-1)
    await h.send("a", user_id=50)
    await h.send("b", user_id=51)
    await h.send("c", user_id=77, is_bot=True)
    await h.send("/stats", user_id=50)
    t = h.texts()[-1]
    assert "v0.1.0" in t and "Tiempo activo" in t and "Módulos activos" in t
    assert "Grupos donde estoy: 3" in t                              # -2, -3 y el grupo de las pruebas (-100); el expulsado no cuenta
    assert "Usuarios registrados: 2" in t                            # los bots no cuentan
    await h.send("!botinfo", user_id=50)
    assert "Grupos donde estoy" in h.texts()[-1]


async def test_message_counter_includes_unflushed_and_survives_flush(h):
    for _ in range(5):
        await h.send("hola", user_id=50)
    await h.send("/stats", user_id=50)
    first = int(h.texts()[-1].split("Mensajes procesados: ")[1].split("\n")[0])
    assert first >= 6
    await flush_stats(h.app)
    await h.send("/stats", user_id=50)
    second = int(h.texts()[-1].split("Mensajes procesados: ")[1].split("\n")[0])
    assert second == first + 1                                       # el valor guardado en la BD no se perdió al volcarlo


# ------------------------------------------------------- brb sin barra
@pytest.mark.parametrize("text,reason", [("brb comiendo", "comiendo"), ("BRB", None), ("Brb: vuelvo en 5", "vuelvo en 5"),
                                         ("afk - reunión", "reunión"), ("  brb.", None)])
async def test_plain_brb_without_slash(h, text, reason):
    await h.send(text, user_id=50, first="Luis")
    assert "ahora está ausente" in h.texts()[-1]
    async with h.db.session() as s:
        row = await s.get(AFK, 50)
        assert row is not None and row.reason == reason


@pytest.mark.parametrize("text", ["brbtest", "ya brb", "ubrb", "afkable", "hola brb"])
async def test_plain_brb_only_as_first_word(h, text):
    await h.send(text, user_id=50)
    async with h.db.session() as s:
        assert await s.get(AFK, 50) is None


async def test_plain_brb_then_return_and_mention_flow(h):
    await h.send("brb Estoy ocupado.", user_id=50, first="Luis")
    await set_since(h, 50, 25)
    await h.send("hola @u50", user_id=51, entities=MENTION_U50)
    assert h.texts()[-1] == "Este usuario está ausente.\nMotivo: Estoy ocupado.\nTiempo: 25 minutos."
    await h.send("ya volví", user_id=50, first="Luis")
    assert h.texts()[-1] == "¡Luis ha vuelto!\nEstuvo ausente durante 25 minutos."


async def test_plain_brb_while_already_afk_updates_reason_without_return(h):
    await h.send("brb uno", user_id=50, first="Luis")
    await h.send("brb dos", user_id=50, first="Luis")
    assert "ha vuelto" not in h.texts()[-1] and "dos" in h.texts()[-1]


async def test_plain_brb_respects_module_toggle(h):
    async with h.db.session() as s:
        await cr.upsert_chat(s, NS(id=-100, title="G", type="supergroup", username=None))
        await cr.set_module_enabled(s, -100, "afk", False)
    await h.send("brb", user_id=50)
    async with h.db.session() as s:
        assert await s.get(AFK, 50) is None
