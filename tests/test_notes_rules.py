from .conftest import admins, member, reply_from, set_members

MOD = member("administrator")
PHOTO = {"photo": [{"file_id": "P1", "file_unique_id": "u", "width": 1, "height": 1}]}


async def cmd(h, text, user_id=20, **kw):
    set_members(h, {20: MOD, 30: member("creator")})
    with admins((20, "administrator"), (30, "creator")):
        await h.send(text, user_id=user_id, **kw)


# ----------------------------------------------------------------------- notas
async def test_save_get_and_hashtag(h):
    await cmd(h, "/save reglas *No* spam, {first}")
    assert "guardada" in h.texts()[-1]
    await h.send("/get reglas", user_id=50, first="Eva")
    assert h.sent.call_args.args[1] == "<b>No</b> spam, Eva"
    await h.send("#reglas por favor", user_id=50, first="Eva")
    assert h.sent.call_args.args[1] == "<b>No</b> spam, Eva"


async def test_unknown_note(h):
    await h.send("/get nada", user_id=50)
    assert "No encuentro la nota" in h.texts()[-1]
    n = h.sent.call_count
    await h.send("#nada", user_id=50)  # el hashtag desconocido se ignora
    assert h.sent.call_count == n


async def test_media_note_buttons_and_noformat(h):
    await cmd(h, "/save logo Nuestro logo [Web](buttonurl://https://a.com)", reply_to=reply_from(20, **PHOTO))
    await h.send("/get logo", user_id=50)
    kw = h.api.send_photo.await_args.kwargs
    assert kw["photo"] == "P1" and kw["caption"] == "Nuestro logo" and kw["reply_markup"].inline_keyboard[0][0].url == "https://a.com"
    await h.send("/get logo noformat", user_id=50)
    assert "photo" in h.texts()[-1] and "https://a.com" in h.texts()[-1]


async def test_save_from_replied_text_and_overwrite(h):
    await cmd(h, "/save faq", reply_to=reply_from(20, text="Contenido respondido"))
    await h.send("/get faq", user_id=50)
    assert h.sent.call_args.args[1] == "Contenido respondido"
    await cmd(h, "/save faq nuevo")
    assert "actualizada" in h.texts()[-1]


async def test_list_clear_and_permissions(h):
    await cmd(h, "/save a uno")
    await cmd(h, "/save b dos")
    await h.send("/notes", user_id=50)
    assert "#a" in h.texts()[-1] and "#b" in h.texts()[-1]
    with admins((20, "administrator")):
        await h.send("/save x y", user_id=40)
    assert "No tienes permiso" in h.texts()[-1]
    await cmd(h, "/clear a")
    assert "eliminada" in h.texts()[-1]
    await cmd(h, "/clear a")
    assert "No existe" in h.texts()[-1]
    await cmd(h, "/save mal*nombre x")
    assert "nombre de la nota" in h.texts()[-1]


async def test_clearall_owner_confirmation(h):
    await cmd(h, "/save a uno")
    await cmd(h, "/clearall")
    assert "No tienes permiso" in h.texts()[-1]
    await cmd(h, "/clearall", user_id=30)
    set_members(h, {30: member("creator")})
    await h.callback("cf:clearnotes:yes", user_id=30)
    assert "Se eliminaron 1" in h.api.edit_message_text.await_args.kwargs["text"]
    await h.send("/notes", user_id=50)
    assert "No hay notas" in h.texts()[-1]


async def test_notes_are_per_group(h):
    await cmd(h, "/save a uno")
    await h.send("/get a", user_id=50, chat_id=-300)
    assert "No encuentro" in h.texts()[-1]


# ----------------------------------------------------------------------- reglas
async def test_rules_flow(h):
    await h.send("/rules", user_id=50)
    assert "aún no tiene reglas" in h.texts()[-1]
    await cmd(h, "/setrules 1. *Respeto*\n2. Sin spam\n[Canal](buttonurl://t.me/canal)")
    await h.send("!rules", user_id=50)
    call = h.sent.call_args
    assert call.args[1] == "1. <b>Respeto</b>\n2. Sin spam" and call.kwargs["reply_markup"].inline_keyboard[0][0].url == "https://t.me/canal"
    await cmd(h, "/clearrules")
    await h.send("/rules", user_id=50)
    assert "aún no tiene reglas" in h.texts()[-1]


async def test_rules_admin_only_text_only_and_independent(h):
    with admins((20, "administrator")):
        await h.send("/setrules hola", user_id=40)
    assert "No tienes permiso" in h.texts()[-1]
    await cmd(h, "/setrules x", reply_to=reply_from(20, **PHOTO))
    assert "solo admiten texto" in h.texts()[-1]
    await cmd(h, "/setrules solo aquí")
    await h.send("/rules", user_id=50, chat_id=-300)
    assert "aún no tiene reglas" in h.texts()[-1]


async def test_rules_deeplink_in_private(h):
    await cmd(h, "/setrules Reglas del grupo")
    await h.send("/start rules_-100", user_id=50, chat_type="private", chat_id=50)
    assert h.sent.call_args.args[1] == "Reglas del grupo" and h.sent.call_args.args[0] == 50
    await h.send("/start rules_-999", user_id=50, chat_type="private", chat_id=50)
    assert "no tiene reglas" in h.texts()[-1]
