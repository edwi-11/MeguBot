from sqlalchemy import select
from telegram.error import BadRequest

from database.models import ChatSettings, Rule, Trigger
from database.repositories import chats as cr

from .conftest import admins, member, reply_from, set_members

ADM = member("administrator", can_restrict_members=True)


async def present(h, chat_id=-100, title="Grupo Test"):
    await h.my_chat_member("member", chat_id=chat_id, title=title)


async def press(h, data, user_id=20):
    h.api.edit_message_text.reset_mock()
    await h.callback(data, user_id=user_id)


def edited(h):
    kw = h.api.edit_message_text.await_args.kwargs
    return kw["text"], [b.callback_data for row in kw["reply_markup"].inline_keyboard for b in row]


async def settings_row(h, chat_id=-100):
    async with h.db.session() as s:
        return await s.get(ChatSettings, chat_id)


async def test_group_command_links_to_private_panel(h):
    await h.send("/settings", user_id=40)
    kb = h.sent.call_args.kwargs["reply_markup"].inline_keyboard[0][0]
    assert kb.url == "https://t.me/MeguTestBot?start=settings_-100"


async def test_private_list_only_shows_groups_where_user_is_admin(h):
    for cid, title in ((-100, "Uno"), (-200, "Dos"), (-300, "Tres")):
        await present(h, cid, title)
        await h.send("hola", user_id=20, chat_id=cid)
    set_members(h, {20: ADM})
    h.api.get_chat_member.side_effect = lambda chat_id, user_id, **kw: ADM if (user_id == 20 and chat_id != -200) else member("member")
    await h.send("/settings", user_id=20, chat_type="private", chat_id=20)
    cbs = [b.callback_data for row in h.sent.call_args.kwargs["reply_markup"].inline_keyboard for b in row]
    assert sorted(cbs) == ["st:-100:main", "st:-300:main"]
    await h.send("/settings", user_id=77, chat_type="private", chat_id=77)           # no ha hablado en ningún grupo
    assert "No encuentro grupos" in h.texts()[-1]
    await h.send("/settings", user_id=2, chat_type="private", chat_id=2)             # administrador global: ve todos
    cbs = [b.callback_data for row in h.sent.call_args.kwargs["reply_markup"].inline_keyboard for b in row]
    assert len(cbs) == 3


async def test_deep_link_requires_real_admin(h):
    await present(h)
    set_members(h, {20: ADM})
    await h.send("/start settings_-100", user_id=20, chat_type="private", chat_id=20)
    assert "Ajustes de Grupo Test" in h.texts()[-1]
    kb = [b.callback_data for row in h.sent.call_args.kwargs["reply_markup"].inline_keyboard for b in row]
    assert "st:-100:mod" in kb and "st:-100:flo" in kb
    await h.send("/start settings_-100", user_id=40, chat_type="private", chat_id=40)
    assert "Solo los administradores" in h.texts()[-1]
    await h.send("/start settings_-999", user_id=2, chat_type="private", chat_id=2)
    assert "Ya no estoy" in h.texts()[-1]


async def test_every_press_is_authorised_in_real_time(h):
    await present(h)
    set_members(h, {20: ADM})
    await press(h, "st:-100:fl:5", user_id=40)                      # no admin
    h.api.edit_message_text.assert_not_awaited()
    assert (await settings_row(h)).flood_limit == 0
    await press(h, "st:-100:fl:5", user_id=20)
    assert (await settings_row(h)).flood_limit == 5
    set_members(h, {})                                              # le quitan el cargo
    await press(h, "st:-100:fl:0", user_id=20)
    assert (await settings_row(h)).flood_limit == 5


async def test_admin_of_another_group_cannot_touch_this_one(h):
    await present(h, -100)
    await present(h, -200)
    h.api.get_chat_member.side_effect = lambda chat_id, user_id, **kw: ADM if chat_id == -200 else member("member")
    await press(h, "st:-100:fl:7", user_id=20)
    assert (await settings_row(h, -100)).flood_limit == 0
    await press(h, "st:-200:fl:7", user_id=20)
    assert (await settings_row(h, -200)).flood_limit == 7


async def test_module_toggle_takes_effect_immediately(h):
    await present(h)
    set_members(h, {20: ADM})
    await h.send("/rules", user_id=50)
    assert "aún no tiene reglas" in h.texts()[-1]
    text, cbs = (await press(h, "st:-100:mod") or edited(h))
    assert "st:-100:tm:rules" in cbs and "st:-100:tm:core" not in cbs and "st:-100:tm:settings" not in cbs
    await press(h, "st:-100:tm:rules")
    assert "⛔ Reglas" in str(h.api.edit_message_text.await_args.kwargs["reply_markup"])
    n = h.sent.call_count
    await h.send("/rules", user_id=50)
    assert h.sent.call_count == n                                   # módulo apagado: silencio
    await press(h, "st:-100:tm:rules")
    await h.send("/rules", user_id=50)
    assert h.sent.call_count == n + 1
    await press(h, "st:-100:tm:core")                               # esencial: rechazado
    h.api.edit_message_text.assert_not_awaited()


async def test_flood_settings_change_real_behaviour(h):
    await present(h)
    set_members(h, {20: ADM})
    await press(h, "st:-100:fl:3")
    await press(h, "st:-100:fm:tmute")
    st = await settings_row(h)
    assert (st.flood_limit, st.flood_mode, st.flood_duration) == (3, "tmute", "1h")
    with admins((20, "administrator")):
        for _ in range(3):
            await h.send("x", user_id=50)
    assert h.api.restrict_chat_member.await_args.args[1] == 50
    h.api.restrict_chat_member.reset_mock()
    await press(h, "st:-100:tm:antiflood")                         # apagar el módulo desde el panel
    with admins((20, "administrator")):
        for _ in range(4):
            await h.send("x", user_id=51)
    h.api.restrict_chat_member.assert_not_awaited()
    text, _ = edited(h)
    assert "Módulos" in text


async def test_welcome_screen_toggles(h):
    await present(h)
    set_members(h, {20: ADM})
    NEW = {"new_chat_members": [{"id": 60, "is_bot": False, "first_name": "Nuevo"}]}
    LEFT = {"left_chat_member": {"id": 60, "is_bot": False, "first_name": "Nuevo"}}
    await press(h, "st:-100:wt:goodbye")                            # la despedida venía apagada: ahora se enciende
    await h.service(**LEFT)
    assert "Hasta luego" in h.texts()[-1]
    await press(h, "st:-100:wt:welcome")                            # la bienvenida venía encendida: se apaga
    n = h.sent.call_count
    await h.service(**NEW)
    assert h.sent.call_count == n
    await press(h, "st:-100:wt:welcome")
    await h.service(**NEW)
    assert h.sent.call_count == n + 1
    for opt in ("clean", "service", "mute"):
        await press(h, f"st:-100:wt:{opt}")
    st = await settings_row(h)
    assert st.clean_service is True and st.extra["welcome_mute"] == "button"
    text, _ = edited(h)
    assert "✅ Silenciar" in str(h.api.edit_message_text.await_args.kwargs["reply_markup"])
    await press(h, "st:-100:wt:mute")
    assert (await settings_row(h)).extra["welcome_mute"] == "off"


async def test_warn_and_blacklist_screens(h):
    await present(h)
    set_members(h, {20: ADM})
    await press(h, "st:-100:wl:1")
    await press(h, "st:-100:wl:1")
    assert (await settings_row(h)).warn_limit == 5
    for _ in range(10):
        await press(h, "st:-100:wl:-1")
    assert (await settings_row(h)).warn_limit == 2                  # mínimo 2
    await press(h, "st:-100:wa:tmute")
    st = await settings_row(h)
    assert st.warn_action == "tmute" and st.extra["warn_duration"] == "1d"
    await press(h, "st:-100:bm:warn")
    assert (await settings_row(h)).extra["bl_mode"] == "warn"
    text, _ = edited(h)
    assert "warn" in text and "/addblacklist" in text


async def test_summary_screen(h):
    await present(h)
    set_members(h, {20: ADM})
    await press(h, "st:-100:su:t")
    assert (await settings_row(h)).extra["weekly_summary"] is False
    await press(h, "st:-100:su:t")
    assert (await settings_row(h)).extra["weekly_summary"] is True
    for _ in range(10):
        await press(h, "st:-100:su:h+1")
    assert (await settings_row(h)).extra["summary_hour"] == 19
    for _ in range(20):
        await press(h, "st:-100:su:h-1")
    assert (await settings_row(h)).extra["summary_hour"] == 23      # da la vuelta a medianoche


async def test_content_screen_and_clear_rules(h):
    await present(h)
    set_members(h, {20: ADM, 30: member("creator")})
    with admins((20, "administrator"), (30, "creator")):
        await h.send("/settrigger hola x", user_id=30)
        await h.send("/save a uno", user_id=30)
        await h.send("/setrules Las reglas", user_id=30)
    await press(h, "st:-100:con")
    text, cbs = edited(h)
    assert "Triggers: <b>1</b>" in text and "hola" in text and "Notas: <b>1</b>" in text and "definidas" in text
    assert "st:-100:ru:clear" in cbs
    await press(h, "st:-100:ru:clear")
    async with h.db.session() as s:
        assert await s.get(Rule, -100) is None
        assert len((await s.execute(select(Trigger))).scalars().all()) == 1     # solo se borran las reglas
    assert "st:-100:ru:clear" not in edited(h)[1]


async def test_robust_against_forged_or_stale_buttons(h):
    await present(h)
    set_members(h, {20: ADM})
    for data in ("st:abc:main", "st:-100", "st:-100:nada", "st:-100:fl:4", "st:-100:fl:x", "st:-100:fm:explotar",
                 "st:-100:bm:ban2", "st:-100:wa:x", "st:-100:su:zz", "st:-100:tm:noexiste", "st:-100:ru:otro", "st:-100:wt:?"):
        await press(h, data)
        h.api.edit_message_text.assert_not_awaited()
    st = await settings_row(h)
    assert (st.flood_limit, st.warn_limit, st.warn_action) == (0, 3, "ban")
    await press(h, "st:-999:main")                                  # grupo que no conozco
    h.api.edit_message_text.assert_not_awaited()


async def test_left_group_and_unmodified_message(h):
    await present(h)
    set_members(h, {20: ADM})
    h.api.edit_message_text.side_effect = BadRequest("Message is not modified")
    await press(h, "st:-100:main")                                   # no debe fallar
    h.api.edit_message_text.side_effect = None
    await h.my_chat_member("kicked", chat_id=-100)
    await press(h, "st:-100:main")
    h.api.edit_message_text.assert_not_awaited()


async def test_main_screen_summarises_current_configuration(h):
    await present(h)
    set_members(h, {20: ADM})
    await press(h, "st:-100:fl:5")
    await press(h, "st:-100:tm:notes")
    await press(h, "st:-100:main")
    text, cbs = edited(h)
    assert "Ajustes de Grupo Test" in text and "5 mensajes → mute" in text and "Notas" in text
    assert {"st:-100:mod", "st:-100:wel", "st:-100:flo", "st:-100:war", "st:-100:bla", "st:-100:sum", "st:-100:con"} <= set(cbs)
