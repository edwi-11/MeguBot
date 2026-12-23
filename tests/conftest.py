from __future__ import annotations

import itertools
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Update, User
from telegram.ext import ExtBot

import config
from core.bot import build_application
from core.database import Database

BOT = User(id=999, first_name="Megu", is_bot=True, username="MeguTestBot")
_ids = itertools.count(1)


def make_config(**over):
    env = {"BOT_TOKEN": "999:" + "A" * 35, "OWNER_ID": "1", "SUDO_IDS": "2", "DATABASE_URL": "sqlite:///:memory:"}
    env.update(over)
    return config.Config.from_env(env, use_dotenv=False)


@pytest.fixture
async def db():
    d = Database("sqlite+aiosqlite:///:memory:")
    await d.create_all()
    yield d
    await d.dispose()


class Harness:
    """Application real de Megu con la red de Telegram simulada."""

    def __init__(self, app, sent, api=None):
        self.app, self.sent, self.api = app, sent, api

    @property
    def registry(self):
        return self.app.bot_data["registry"]

    @property
    def db(self):
        return self.app.bot_data["db"]

    def texts(self):
        return [c.kwargs.get("text") or (c.args[1] if len(c.args) > 1 else None) for c in self.sent.call_args_list]

    async def send(self, text, *, user_id=10, chat_id=-100, chat_type="supergroup", first="Ana", reply_to=None,
                   sender_chat=None, is_bot=False, entities=None, title="Grupo Test"):
        chat = {"id": chat_id, "type": chat_type}
        if chat_type != "private":
            chat["title"] = title
        msg = {"message_id": next(_ids), "date": 1700000000, "chat": chat, "text": text,
               "from": {"id": user_id, "is_bot": is_bot, "first_name": first, "username": f"u{user_id}"}}
        if text.startswith("/"):
            msg["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
        if entities:
            msg["entities"] = msg.get("entities", []) + entities
        if reply_to:
            msg["reply_to_message"] = reply_to
        if sender_chat:
            msg["sender_chat"] = sender_chat
        upd = Update.de_json({"update_id": next(_ids), "message": msg}, self.app.bot)
        await self.app.process_update(upd)

    async def send_media(self, *, user_id=10, chat_id=-100, first="Ana", edited=False, **fields):
        """Mensaje con contenido arbitrario (sticker, photo, forward_origin, via_bot…)."""
        msg = {"message_id": next(_ids), "date": 1700000000, "chat": {"id": chat_id, "type": "supergroup", "title": "Grupo Test"},
               "from": {"id": user_id, "is_bot": False, "first_name": first, "username": f"u{user_id}"}, **fields}
        if edited:
            msg["edit_date"] = 1700000100
        key = "edited_message" if edited else "message"
        await self.app.process_update(Update.de_json({"update_id": next(_ids), key: msg}, self.app.bot))

    async def inline(self, query, *, user_id=10):
        iq = {"id": str(next(_ids)), "from": {"id": user_id, "is_bot": False, "first_name": "Ana"}, "query": query, "offset": ""}
        await self.app.process_update(Update.de_json({"update_id": next(_ids), "inline_query": iq}, self.app.bot))

    def use_http(self, handler):
        """Sustituye el cliente HTTP compartido por uno con transporte simulado (sin red)."""
        import httpx

        self.requests = []

        def wrapped(request):
            self.requests.append(request)
            return handler(request)

        self.app.bot_data["http"] = httpx.AsyncClient(transport=httpx.MockTransport(wrapped))

    def set_config(self, **changes):
        import dataclasses

        self.app.bot_data["config"] = dataclasses.replace(self.app.bot_data["config"], **changes)

    async def edit(self, text, *, user_id=10, chat_id=-100):
        msg = {"message_id": next(_ids), "date": 1700000000, "edit_date": 1700000100,
               "chat": {"id": chat_id, "type": "supergroup", "title": "Grupo Test"}, "text": text,
               "from": {"id": user_id, "is_bot": False, "first_name": "Ana", "username": f"u{user_id}"}}
        await self.app.process_update(Update.de_json({"update_id": next(_ids), "edited_message": msg}, self.app.bot))

    async def service(self, chat_id=-100, **fields):
        """Mensaje de servicio (new_chat_members, left_chat_member, ...)."""
        msg = {"message_id": next(_ids), "date": 1700000000, "chat": {"id": chat_id, "type": "supergroup", "title": "Grupo Test"},
               "from": {"id": 10, "is_bot": False, "first_name": "Ana"}, **fields}
        await self.app.process_update(Update.de_json({"update_id": next(_ids), "message": msg}, self.app.bot))

    async def callback(self, data, *, user_id):
        q = {"id": str(next(_ids)), "chat_instance": "x", "data": data,
             "from": {"id": user_id, "is_bot": False, "first_name": "Ana"},
             "message": {"message_id": 1, "date": 1700000000, "chat": {"id": -100, "type": "supergroup", "title": "Grupo Test"},
                         "text": "hola"}}
        await self.app.process_update(Update.de_json({"update_id": next(_ids), "callback_query": q}, self.app.bot))

    async def my_chat_member(self, new_status, *, chat_id=-100, title="Grupo Test"):
        old = "left" if new_status in ("member", "administrator") else "member"
        def cm(status):
            d = {"status": status, "user": {"id": BOT.id, "is_bot": True, "first_name": "Megu", "username": BOT.username}}
            if status == "kicked":
                d["until_date"] = 0
            if status == "administrator":
                d.update(can_be_edited=False, is_anonymous=False, can_manage_chat=True, can_delete_messages=True,
                         can_manage_video_chats=False, can_restrict_members=True, can_promote_members=False,
                         can_change_info=True, can_invite_users=True, can_post_stories=False, can_edit_stories=False,
                         can_delete_stories=False)
            return d
        data = {"update_id": next(_ids), "my_chat_member": {
            "chat": {"id": chat_id, "type": "supergroup", "title": title}, "date": 1700000000,
            "from": {"id": 10, "is_bot": False, "first_name": "Ana"},
            "old_chat_member": cm(old), "new_chat_member": cm(new_status)}}
        await self.app.process_update(Update.de_json(data, self.app.bot))


API_METHODS = ["ban_chat_member", "unban_chat_member", "restrict_chat_member", "promote_chat_member", "delete_messages",
               "delete_message", "pin_chat_message", "unpin_chat_message", "unpin_all_chat_messages", "set_chat_title",
               "set_chat_photo", "export_chat_invite_link", "set_chat_administrator_custom_title", "get_chat_member_count",
               "answer_callback_query", "edit_message_reply_markup", "edit_message_text", "send_photo", "send_animation", "send_sticker",
               "send_video", "send_voice", "get_file", "send_dice", "answer_inline_query", "send_document",
               "get_sticker_set"]


def member(status="member", **rights):
    return SimpleNamespace(status=status, user=SimpleNamespace(id=0, first_name="X", full_name="X", is_bot=False),
                           **rights)


@asynccontextmanager
async def open_harness(db_url: str = "sqlite+aiosqlite:///:memory:", **config_overrides):
    """Application real de Megu con Telegram simulado. Reutilizable para simular reinicios sobre la misma base de datos."""
    cfg = make_config(**config_overrides)
    sent = AsyncMock(return_value=MagicMock(message_id=777))
    api = SimpleNamespace(**{n: AsyncMock(return_value=True) for n in API_METHODS})
    api.get_chat_member = AsyncMock(side_effect=lambda chat_id, user_id, **kw: member("member"))
    api.get_chat = AsyncMock(return_value=SimpleNamespace(permissions=None))
    api.get_chat_member_count = AsyncMock(return_value=42)
    patches = [patch.object(ExtBot, "get_me", AsyncMock(return_value=BOT)), patch.object(ExtBot, "send_message", sent)]
    patches += [patch.object(ExtBot, n, getattr(api, n)) for n in vars(api)]
    for p_ in patches:
        p_.start()
    try:
        app = build_application(cfg, Database(db_url))
        app.bot._bot_user = BOT  # get_me está simulado: fijar el usuario del bot
        await app.initialize()
        await app.post_init(app)  # igual que run_polling: crea tablas y programa tareas
        yield Harness(app, sent, api)
        await app.post_shutdown(app)  # volcado final de contadores + cierre de la BD, como al parar el servicio
        await app.shutdown()
    finally:
        for p_ in patches:
            p_.stop()


@pytest.fixture
async def h():
    async with open_harness() as harness:
        yield harness


def admins(*pairs):
    """Parchea Chat.get_administrators con [(user_id, status), ...]."""
    members = [SimpleNamespace(user=SimpleNamespace(id=u), status=st) for u, st in pairs]
    return patch("telegram.Chat.get_administrators", AsyncMock(return_value=members))


def reply_from(uid, name="Objetivo", **extra):
    return {"message_id": 5, "date": 1700000000, "chat": {"id": -100, "type": "supergroup", "title": "Grupo Test"},
            "from": {"id": uid, "is_bot": False, "first_name": name}, "text": "hola", **extra}


def set_members(h, mapping):
    """Derechos reales por usuario para get_chat_member: {user_id: member(...)}; el resto son 'member'."""
    h.api.get_chat_member.side_effect = lambda chat_id, user_id, **kw: mapping.get(user_id, member("member"))


ADMIN_ALL = dict(can_restrict_members=True, can_delete_messages=True, can_pin_messages=True, can_promote_members=True,
                 can_change_info=True, can_invite_users=True, can_manage_video_chats=True)
