from telegram.error import BadRequest

from .conftest import admins, member, reply_from, set_members

MOD = member("administrator", can_restrict_members=True, can_delete_messages=True)
NEW = {"new_chat_members": [{"id": 60, "is_bot": False, "first_name": "Nuevo", "username": "nuevo"}]}


async def admin_cmd(h, text, **kw):
    set_members(h, {20: MOD})
    with admins((20, "administrator")):
        await h.send(text, user_id=20, **kw)


async def test_default_welcome_on_join(h):
    await h.service(**NEW)
    t = h.texts()[-1]
    assert "Nuevo" in t and "tg://user?id=60" in t and "Grupo Test" in t


async def test_custom_text_variables_and_buttons(h):
    await admin_cmd(h, "/setwelcome Hola {first} ({username}), somos {count} en {chatname}\n"
                       "[Reglas](buttonurl://https://a.com) [Canal](buttonurl://t.me/canal:same)")
    assert "actualizada" in h.texts()[-1] and "2 botones" in h.texts()[-1]
    await h.service(**NEW)
    call = h.sent.call_args
    assert call.args[1] == "Hola Nuevo (@nuevo), somos 42 en Grupo Test" or "Hola Nuevo (@nuevo), somos 42" in call.args[1]
    row = call.kwargs["reply_markup"].inline_keyboard
    assert len(row) == 1 and [b.text for b in row[0]] == ["Reglas", "Canal"] and row[0][1].url == "https://t.me/canal"


async def test_native_formatting_is_respected(h):
    ents = [{"type": "bold", "offset": 12, "length": 4}]
    await admin_cmd(h, "/setwelcome Hola {first} Todo", entities=ents)
    await h.service(**NEW)
    assert "<b>" in h.sent.call_args.args[1]


async def test_welcome_with_photo_reply(h):
    photo = {"photo": [{"file_id": "F1", "file_unique_id": "u", "width": 1, "height": 1}]}
    await admin_cmd(h, "/setwelcome Bienvenido {first}", reply_to=reply_from(20, **photo))
    assert "photo" in h.texts()[-1]
    await h.service(**NEW)
    kw = h.api.send_photo.await_args.kwargs
    assert kw["photo"] == "F1" and kw["caption"] == "Bienvenido Nuevo"


async def test_sticker_and_voice_and_gif_content_types(h):
    cases = [({"sticker": {"file_id": "S", "file_unique_id": "u", "width": 1, "height": 1, "type": "regular",
                           "is_animated": False, "is_video": False}}, "send_sticker"),
             ({"voice": {"file_id": "V", "file_unique_id": "u", "duration": 1}}, "send_voice"),
             ({"animation": {"file_id": "A", "file_unique_id": "u", "width": 1, "height": 1, "duration": 1},
               "document": {"file_id": "A", "file_unique_id": "u"}}, "send_animation")]
    for media, method in cases:
        await admin_cmd(h, "/setwelcome Hola {first}", reply_to=reply_from(20, **media))
        await h.service(**NEW)
        getattr(h.api, method).assert_awaited()
    # El sticker no admite pie: el texto va en un mensaje aparte.
    await admin_cmd(h, "/setwelcome Hola", reply_to=reply_from(20, **cases[0][0]))
    h.sent.reset_mock()
    await h.service(**NEW)
    assert h.sent.call_args.args[1] == "Hola"


async def test_welcome_off_on_and_reset(h):
    await admin_cmd(h, "/welcome off")
    await h.service(**NEW)
    assert "Bienvenido" not in (h.texts()[-1] or "")
    n = h.sent.call_count
    await admin_cmd(h, "/welcome on")
    await admin_cmd(h, "/setwelcome Personal {first}")
    await admin_cmd(h, "/resetwelcome")
    await h.service(**NEW)
    assert "Bienvenido/a" in h.sent.call_args.args[1] and h.sent.call_count > n


async def test_goodbye_off_by_default_then_on(h):
    left = {"left_chat_member": {"id": 60, "is_bot": False, "first_name": "Nuevo"}}
    await h.service(**left)
    assert h.sent.call_count == 0
    await admin_cmd(h, "/goodbye on")
    await admin_cmd(h, "/setgoodbye Adiós {first}")
    await h.service(**left)
    assert h.sent.call_args.args[1] == "Adiós Nuevo"


async def test_bot_itself_is_not_greeted(h):
    await h.service(new_chat_members=[{"id": 999, "is_bot": True, "first_name": "Megu"}])
    assert h.sent.call_count == 0


async def test_cleanwelcome_deletes_previous(h):
    await admin_cmd(h, "/cleanwelcome on")
    await h.service(**NEW)
    h.api.delete_message.assert_not_awaited()
    await h.service(**NEW)
    assert h.api.delete_message.await_args.args[:2] == (-100, 777)


async def test_cleanservice_removes_service_messages(h):
    await h.service(**NEW)
    h.api.delete_message.assert_not_awaited()
    await admin_cmd(h, "/cleanservice on")
    await h.service(**NEW)
    h.api.delete_message.assert_awaited()


async def test_only_admins_configure(h):
    with admins((20, "administrator")):
        await h.send("/setwelcome hola", user_id=40)
    assert "No tienes permiso" in h.texts()[-1]


async def test_welcome_noformat_and_help_commands(h):
    await admin_cmd(h, "/setwelcome Hola *mundo*")
    await admin_cmd(h, "/welcome noformat")
    assert "Hola" in h.texts()[-1]
    await h.send("/welcomehelp", user_id=40)
    assert "{first}" in h.texts()[-1] and "buttonurl" in h.texts()[-1]
    await h.send("/welcomemutehelp", user_id=40)
    assert "Soy humano" in h.texts()[-1]


async def test_welcomemute_button_flow(h):
    await admin_cmd(h, "/welcomemute button")
    await h.service(**NEW)
    assert h.api.restrict_chat_member.await_args.args[1] == 60
    btn = h.sent.call_args.kwargs["reply_markup"].inline_keyboard[-1][0]
    assert btn.callback_data == "wm:-100:60"
    h.api.restrict_chat_member.reset_mock()
    await h.callback("wm:-100:60", user_id=99)  # otra persona
    h.api.restrict_chat_member.assert_not_awaited()
    await h.callback("wm:-100:60", user_id=60)
    assert h.api.restrict_chat_member.await_args.args[1] == 60


async def test_invalid_button_is_rejected(h):
    await admin_cmd(h, "/setwelcome Hola [X](buttonurl://javascript:alert(1))")
    assert "no válido" in h.texts()[-1]


async def test_settings_are_independent_per_group(h):
    await admin_cmd(h, "/setwelcome Solo aquí {first}")
    await h.service(**NEW)
    assert "Solo aquí" in h.sent.call_args.args[1]
    msg = {"message_id": 9000, "date": 1700000000, "chat": {"id": -200, "type": "supergroup", "title": "Otro"},
           "from": {"id": 10, "is_bot": False, "first_name": "Ana"}, **NEW}
    from telegram import Update
    await h.app.process_update(Update.de_json({"update_id": 9000, "message": msg}, h.app.bot))
    assert "Bienvenido/a" in h.sent.call_args.args[1]
