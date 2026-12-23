from types import SimpleNamespace as NS

from sqlalchemy import select

from database.models import ChatSettings, Note, User
from database.repositories import chats as cr
from database.repositories import stats as sr
from database.repositories import users as ur


def tg_chat(i, title="G", type_="supergroup"):
    return NS(id=i, title=title, type=type_, username=None)


async def test_upsert_user_no_duplicates(db):
    async with db.session() as s:
        await ur.upsert_user(s, NS(id=5, first_name="A", last_name=None, username="a", is_bot=False, language_code="es"))
    async with db.session() as s:
        await ur.upsert_user(s, NS(id=5, first_name="B", last_name="C", username="b", is_bot=False, language_code="es"))
    async with db.session() as s:
        rows = (await s.execute(select(User))).scalars().all()
        assert len(rows) == 1 and rows[0].first_name == "B" and rows[0].username == "b"
        assert rows[0].created_at.tzinfo is not None


async def test_present_group_count_follows_membership(db):
    async with db.session() as s:
        await cr.upsert_chat(s, tg_chat(-1), present=True)
        await cr.upsert_chat(s, tg_chat(-2), present=True)
        await cr.upsert_chat(s, tg_chat(-3), present=True)
        assert await cr.count_present_groups(s) == 3
        await cr.mark_left(s, -2, "kicked")
        assert await cr.count_present_groups(s) == 2
        await cr.upsert_chat(s, tg_chat(-2), present=True)  # vuelve a ser añadida: sin duplicar
        assert await cr.count_present_groups(s) == 3
        row = await s.get(cr.Chat, -2)
        assert row.left_at is None and row.left_reason is None


async def test_chat_creates_default_settings(db):
    async with db.session() as s:
        await cr.upsert_chat(s, tg_chat(-1))
    async with db.session() as s:
        st = await s.get(ChatSettings, -1)
        assert st is not None and st.warn_limit == 3


async def test_module_toggle_is_per_chat(db):
    async with db.session() as s:
        await cr.upsert_chat(s, tg_chat(-1))
        await cr.upsert_chat(s, tg_chat(-2))
        assert await cr.is_module_enabled(s, -1, "notes")
        await cr.set_module_enabled(s, -1, "notes", False)
        assert not await cr.is_module_enabled(s, -1, "notes")
        assert await cr.is_module_enabled(s, -2, "notes")
        await cr.set_module_enabled(s, -1, "notes", True)
        assert await cr.is_module_enabled(s, -1, "notes")


async def test_migrate_chat_moves_everything(db):
    async with db.session() as s:
        await cr.upsert_chat(s, tg_chat(-10), present=True)
        s.add(Note(chat_id=-10, name="reglas", text="hola"))
        await s.flush()
        await cr.set_module_enabled(s, -10, "notes", False)
    async with db.session() as s:
        await cr.migrate_chat(s, -10, -1000)
    async with db.session() as s:
        assert await s.get(cr.Chat, -10) is None
        assert (await s.execute(select(Note.chat_id))).scalar_one() == -1000
        assert not await cr.is_module_enabled(s, -1000, "notes")
        assert await cr.count_present_groups(s) == 1


async def test_counters_accumulate(db):
    async with db.session() as s:
        await sr.add_to_counter(s, "messages_processed", 3)
    async with db.session() as s:
        assert await sr.add_to_counter(s, "messages_processed", 2) == 5
        assert await sr.get_counter(s, "nope") == 0


async def test_foreign_keys_enforced(db):
    import pytest
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError):
        async with db.session() as s:
            s.add(Note(chat_id=-999, name="x"))
