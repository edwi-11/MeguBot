import pytest

from modules.triggers import module as trig

from .conftest import admins, member, reply_from, set_members

MOD = member("administrator")
PHOTO = {"photo": [{"file_id": "P1", "file_unique_id": "u", "width": 1, "height": 1}]}


@pytest.fixture(autouse=True)
def no_cooldown(monkeypatch):
    monkeypatch.setattr(trig, "COOLDOWN", 0.0)


async def cmd(h, text, **kw):
    kw.setdefault("user_id", 20)
    set_members(h, {20: MOD, 30: member("creator")})
    with admins((20, "administrator"), (30, "creator")):
        await h.send(text, **kw)


async def test_phrase_trigger_with_variables_and_reply_target(h):
    await cmd(h, '/settrigger "Hola Megu" ¡Hola {first}! ¿Cómo estás?')
    assert "creado" in h.texts()[-1]
    await h.send("buenas, HOLA   megu !!", user_id=50, first="Luis")
    call = h.sent.call_args
    assert call.args[1] == "¡Hola Luis! ¿Cómo estás?"
    assert call.kwargs["reply_parameters"].message_id > 0


async def test_matches_whole_words_only(h):
    await cmd(h, '/settrigger "hola megu" hey')
    n = h.sent.call_count
    await h.send("hola megux", user_id=50)
    await h.send("holamegu", user_id=50)
    assert h.sent.call_count == n


async def test_longest_phrase_wins_and_single_reply(h):
    await cmd(h, "/settrigger hola corto")
    await cmd(h, '/settrigger "hola megu" largo')
    await h.send("hola megu", user_id=50)
    assert h.sent.call_args.args[1] == "largo"
    n = h.sent.call_count
    await h.send("hola megu hola", user_id=50)
    assert h.sent.call_count == n + 1


async def test_cooldown_prevents_spam(h, monkeypatch):
    monkeypatch.setattr(trig, "COOLDOWN", 60.0)
    await cmd(h, "/settrigger risa jaja")
    n = h.sent.call_count
    await h.send("risa", user_id=50)
    await h.send("risa", user_id=51)
    assert h.sent.call_count == n + 1


async def test_ignores_bots_and_other_groups(h):
    await cmd(h, "/settrigger hola x")
    n = h.sent.call_count
    await h.send("hola", user_id=77, is_bot=True)
    await h.send("hola", user_id=50, chat_id=-200)
    assert h.sent.call_count == n


async def test_media_trigger_replies_with_same_media(h):
    await cmd(h, "/settrigger foto Mira {first}", reply_to=reply_from(20, **PHOTO))
    assert "photo" in h.texts()[-1]
    await h.send("foto", user_id=50, first="Eva")
    kw = h.api.send_photo.await_args.kwargs
    assert kw["photo"] == "P1" and kw["caption"] == "Mira Eva"
    sticker = {"sticker": {"file_id": "S", "file_unique_id": "u", "width": 1, "height": 1, "type": "regular",
                           "is_animated": False, "is_video": False}}
    await cmd(h, "/settrigger pegatina", reply_to=reply_from(20, **sticker))
    await h.send("pegatina", user_id=50)
    h.api.send_sticker.assert_awaited()


async def test_buttons_in_trigger(h):
    await cmd(h, "/settrigger web Visita [Sitio](buttonurl://https://a.com)")
    await h.send("web", user_id=50)
    kb = h.sent.call_args.kwargs["reply_markup"].inline_keyboard
    assert kb[0][0].url == "https://a.com" and h.sent.call_args.args[1] == "Visita"


async def test_list_update_delete(h):
    await cmd(h, "/settrigger uno 1")
    await cmd(h, "/settrigger uno 2")
    assert "actualizado" in h.texts()[-1]
    await cmd(h, '/settrigger "dos palabras" 2')
    await h.send("/triggers", user_id=50)
    t = h.texts()[-1]
    assert "uno" in t and "dos palabras" in t and "(2)" in t
    await cmd(h, "/deltrigger uno")
    assert "eliminado" in h.texts()[-1]
    n = h.sent.call_count
    await h.send("uno", user_id=50)
    assert h.sent.call_count == n
    await cmd(h, "/deltrigger noexiste")
    assert "No existe" in h.texts()[-1]


async def test_only_admins_can_set_and_errors(h):
    with admins((20, "administrator")):
        await h.send("/settrigger a b", user_id=40)
    assert "No tienes permiso" in h.texts()[-1]
    await cmd(h, '/settrigger "sin cerrar')
    assert "comillas" in h.texts()[-1]
    await cmd(h, "/settrigger soloclave")
    assert "Escribe el contenido" in h.texts()[-1]


async def test_limit_per_group(h, monkeypatch):
    from database.repositories import content

    monkeypatch.setattr(content, "MAX_TRIGGERS", 2)
    monkeypatch.setattr(trig.repo, "MAX_TRIGGERS", 2)
    for k in ("a", "b", "c"):
        await cmd(h, f"/settrigger {k} x")
    assert "máximo" in h.texts()[-1]


async def test_isolated_per_group(h):
    await cmd(h, "/settrigger hola aquí")
    n = h.sent.call_count
    await h.send("hola", user_id=50, chat_id=-300)
    assert h.sent.call_count == n


async def test_rmalltriggers_needs_owner_and_confirmation(h):
    await cmd(h, "/settrigger hola x")
    await cmd(h, "/rmalltriggers")  # admin normal
    assert "No tienes permiso" in h.texts()[-1]
    await cmd(h, "/rmalltriggers", user_id=30)
    assert h.sent.call_args.kwargs["reply_markup"].inline_keyboard[0][0].callback_data == "cf:rmtriggers:yes"
    set_members(h, {20: MOD, 30: member("creator")})
    await h.callback("cf:rmtriggers:yes", user_id=20)  # admin no propietario: rechazado
    h.api.edit_message_text.assert_not_awaited()
    await h.callback("cf:rmtriggers:yes", user_id=30)
    assert "Se eliminaron 1" in h.api.edit_message_text.await_args.kwargs["text"]
    n = h.sent.call_count
    await h.send("hola", user_id=50)
    assert h.sent.call_count == n


async def test_count_variable(h):
    await cmd(h, "/settrigger quien Somos {count}")
    await h.send("quien", user_id=50)
    assert h.sent.call_args.args[1] == "Somos 42"
