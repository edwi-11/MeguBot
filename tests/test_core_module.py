"""Pruebas de integración del núcleo con la Application real (red simulada)."""
from sqlalchemy import select

from core.modules import CommandSpec, Module
from core.permissions import Permission
from database.models import BotStatistic, Chat, ChatMember, User
from database.repositories import chats as cr
from modules.core.module import split_message
from modules.core.tracking import flush_stats

from .conftest import admins


async def test_help_with_slash_and_bang_in_private(h):
    await h.send("/help", chat_type="private", chat_id=10)
    await h.send("!help", chat_type="private", chat_id=10)
    texts = h.texts()
    assert len(texts) == 2 and texts[0] == texts[1]
    assert "Echa un vistazo" in texts[0] and "/start" in texts[0]


async def test_help_module_documents_every_command(h):
    await h.send("/help core", chat_type="private", chat_id=10)
    t = h.texts()[0]
    for field in ("Sintaxis", "Permisos", "Ejemplos"):
        assert field in t
    assert "/load" in t and "Alias" in t  # /modules tiene alias


async def test_help_unknown_module(h):
    await h.send("!help nada", chat_type="private", chat_id=10)
    assert "No encuentro el módulo" in h.texts()[0]


async def test_help_in_group_redirects_to_private(h):
    await h.send("/help")
    kb = h.sent.call_args.kwargs["reply_markup"]
    assert kb.inline_keyboard[0][0].url == "https://t.me/MeguTestBot?start=help"


async def test_start_deeplink_shows_help(h):
    await h.send("/start help_core", chat_type="private", chat_id=10)
    assert "Core" in h.texts()[0] and "Sintaxis" in h.texts()[0]


async def test_id_variants(h):
    await h.send("/id", user_id=77)
    t = h.texts()[0]
    assert "<code>77</code>" in t and "<code>-100</code>" in t
    reply = {"message_id": 5, "date": 1700000000, "chat": {"id": -100, "type": "supergroup", "title": "x"},
             "from": {"id": 123, "is_bot": False, "first_name": "Luis"}, "text": "hola"}
    await h.send("!id", user_id=77, reply_to=reply)
    t = h.texts()[1]
    assert "<code>123</code>" in t and "<code>5</code>" in t


async def test_users_and_groups_persist_without_duplicates(h):
    for _ in range(3):
        await h.send("hola", user_id=10, chat_id=-100)
    await h.send("hola", user_id=11, chat_id=-100)
    await h.send("hola", user_id=10, chat_id=-200)
    async with h.db.session() as s:
        assert len((await s.execute(select(User))).scalars().all()) == 2
        assert await cr.count_present_groups(s) == 2
        assert len((await s.execute(select(ChatMember))).scalars().all()) == 3


async def test_bot_added_and_removed_updates_present_count(h):
    await h.my_chat_member("member", chat_id=-1)
    await h.my_chat_member("administrator", chat_id=-2)
    async with h.db.session() as s:
        assert await cr.count_present_groups(s) == 2
    await h.my_chat_member("kicked", chat_id=-1)
    await h.my_chat_member("left", chat_id=-2)
    async with h.db.session() as s:
        assert await cr.count_present_groups(s) == 0
        assert (await s.get(Chat, -1)).left_reason == "kicked"
        assert (await s.get(Chat, -2)).left_reason == "left"
    await h.my_chat_member("member", chat_id=-1)  # vuelve
    async with h.db.session() as s:
        assert await cr.count_present_groups(s) == 1
        assert len((await s.execute(select(Chat))).scalars().all()) == 2


async def test_message_counter_persists_across_flush(h):
    for _ in range(4):
        await h.send("hola", chat_type="private", chat_id=10)
    await flush_stats(h.app)
    async with h.db.session() as s:
        assert (await s.get(BotStatistic, "messages_processed")).value == 4
    assert not h.app.bot_data["stats_buffer"]


def _admin_module(called):
    async def secret(update, context):
        called.append(update.effective_user.id)
        await update.effective_message.reply_text("ok")

    return Module("demo", "Demo", "módulo de prueba",
                  commands=(CommandSpec("secret", secret, "solo admins", permission=Permission.CHAT_ADMIN),))


async def test_permissions_come_from_telegram_not_db(h):
    called = []
    h.registry.register(_admin_module(called))
    with admins((20, "administrator"), (30, "creator")):
        await h.send("/secret", user_id=20)   # admin real
        await h.send("!secret", user_id=30)   # propietario real
        await h.send("/secret", user_id=40)   # usuario normal
    assert called == [20, 30]
    assert "No tienes permiso" in h.texts()[-1]


async def test_global_sudo_and_owner_bypass_chat_admin(h):
    called = []
    h.registry.register(_admin_module(called))
    with admins():
        await h.send("/secret", user_id=2)  # SUDO_IDS
        await h.send("/secret", user_id=1)  # OWNER_ID
    assert called == [2, 1]


async def test_anonymous_admin_counts_as_admin(h):
    called = []
    h.registry.register(_admin_module(called))
    with admins():
        await h.send("/secret", user_id=10, sender_chat={"id": -100, "type": "supergroup", "title": "Grupo Test"})
    assert called == [10]


async def test_module_can_be_disabled_per_group(h):
    called = []
    h.registry.register(_admin_module(called))
    async with h.db.session() as s:
        await cr.upsert_chat(s, type("C", (), dict(id=-100, title="g", type="supergroup", username=None)))
        await cr.set_module_enabled(s, -100, "demo", False)
    with admins((20, "administrator")):
        await h.send("/secret", user_id=20, chat_id=-100)  # apagado aquí: silencio
        await h.send("/secret", user_id=20, chat_id=-200)  # otro grupo: funciona
    assert called == [20]


async def test_core_cannot_be_disabled_or_unloaded(h):
    async with h.db.session() as s:
        await cr.upsert_chat(s, type("C", (), dict(id=-100, title="g", type="supergroup", username=None)))
        await cr.set_module_enabled(s, -100, "core", False)
    await h.send("/id", chat_id=-100)
    assert h.sent.call_count == 1
    await h.send("/unload core", user_id=1, chat_type="private", chat_id=1)
    assert "esencial" in h.texts()[-1]


async def test_hot_load_and_unload_by_owner_only(h):
    called = []
    h.registry.register(_admin_module(called))
    await h.send("/unload demo", user_id=2, chat_type="private", chat_id=2)  # sudo no basta
    assert "No tienes permiso" in h.texts()[-1] and "demo" in h.registry.loaded_names()
    await h.send("/unload demo", user_id=1, chat_type="private", chat_id=1)
    assert "demo" not in h.registry.loaded_names()
    with admins((20, "administrator")):
        await h.send("/secret", user_id=20)  # sin handler: ya no responde
    assert called == []


async def test_modules_listing_requires_sudo(h):
    await h.send("/modules", user_id=99, chat_type="private", chat_id=99)
    assert "No tienes permiso" in h.texts()[-1]
    await h.send("!listmodules", user_id=2, chat_type="private", chat_id=2)
    assert "core" in h.texts()[-1]


async def test_command_for_other_bot_is_ignored(h):
    await h.send("/id@OtroBot", chat_type="private", chat_id=10)
    assert h.sent.call_count == 0


def test_split_message_respects_limit():
    text = "\n\n".join("x" * 900 for _ in range(10))
    parts = split_message(text, 4000)
    assert all(len(p) <= 4000 for p in parts) and "".join(parts).count("x") == 9000
    assert len(split_message("a" * 9000, 4000)) >= 1


# ------------------------------------------------- menú de ayuda como la Megu original
async def test_help_menu_text_and_order_follow_the_original(h):
    await h.send("/help", chat_type="private", chat_id=10)
    text = h.texts()[0]
    for frag in ("Echa un vistazo para ver algunas de las cosas con las que puedo ayudarte.", "Principales comandos disponibles:",
                 "• /about: Información sobre mí.", "En un grupo: Te redirigirá al privado con todos los ajustes establecidos de ese chat.",
                 "Todos los comandos pueden usarse con / o !.", "Módulos:"):
        assert frag in text, frag
    labels = [b.text for row in h.sent.call_args.kwargs["reply_markup"].inline_keyboard for b in row]
    assert labels == sorted(labels)                                  # orden alfabético estricto, como en el original
    assert "Saludos" in labels and "Lista Negra" in labels and "Advertencias" in labels and "Diversión" in labels
    assert "Core" not in labels and "Settings" not in labels         # el original no los muestra como módulos
    original = ["AFK", "Admin", "Advertencias", "Anime", "Anti-Flood", "Anti-Spam", "BL-Stickers", "Bloqueos", "Canal Log", "Cleaner",
                "Conexiones", "Desactivados", "Diversión", "Info", "Last.FM", "Libres", "Lista Negra", "Notas", "Reglas", "Reportes",
                "Saludos", "Stickers", "Traductor", "Triggers"]
    assert [l for l in labels if l in original] == original         # mismo orden relativo que en la captura


async def test_help_still_finds_modules_by_old_english_name_and_new_title(h):
    cases = (("welcome", "/setwelcome"), ("saludos", "/setwelcome"), ("lista negra", "/addblacklist"), ("blacklist", "/addblacklist"),
             ("core", "/modules"), ("anti-flood", "/setflood"), ("last.fm", "/setuser"), ("entertainment", "/dice"),
             ("diversion", "/dice"), ("Diversión", "/dice"), ("eliminacion", "/autodelete"), ("warnings", "/setwarnlimit"))
    for query, command in cases:
        await h.send(f"/help {query}", chat_type="private", chat_id=10)
        assert command in h.texts()[-1], query
