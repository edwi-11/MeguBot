from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select, update

from database.models import AdminLog, ChatMember, Warning
from database.repositories import chats as cr
from modules.antispam import module as spam
from modules.translate import module as tr
from modules.triggers import module as trig

from .conftest import admins, member, reply_from, set_members

ADM = member("administrator", can_restrict_members=True)
STK = {"file_id": "S", "file_unique_id": "U1", "width": 1, "height": 1, "type": "regular", "is_animated": False, "is_video": False}


async def cmd(h, text, user_id=20, **kw):
    set_members(h, {20: ADM})
    with admins((20, "administrator")):
        await h.send(text, user_id=user_id, **kw)


async def deleted(h, text=None, user_id=50, chat_id=-100, **fields):
    h.api.delete_message.reset_mock()
    with admins((20, "administrator")):
        if text is not None:
            await h.send(text, user_id=user_id, chat_id=chat_id, **fields)
        else:
            await h.send_media(user_id=user_id, chat_id=chat_id, **fields)
    return h.api.delete_message.await_count == 1


async def age_member(h, uid=50, minutes=60, chat_id=-100):
    async with h.db.session() as s:
        await s.execute(update(ChatMember).where(ChatMember.chat_id == chat_id, ChatMember.user_id == uid)
                        .values(first_seen=datetime.now(timezone.utc) - timedelta(minutes=minutes)))


# ------------------------------------------------------------------ Anti-Spam
async def test_antispam_is_off_until_enabled(h):
    for _ in range(5):
        assert not await deleted(h, "compra ya mi producto")
    await cmd(h, "/antispam on")
    assert "activado" in h.texts()[-1] and "dup" in h.texts()[-1]


async def test_duplicate_messages(h):
    await cmd(h, "/antispam on")
    await age_member(h)  # ya no es «recién llegado»
    assert not await deleted(h, "compra ya mi producto") and not await deleted(h, "Compra   YA mi producto")
    assert await deleted(h, "compra ya mi producto")                    # 3.º idéntico (sin distinguir mayúsculas/espacios)
    assert not await deleted(h, "otro mensaje distinto")
    assert not await deleted(h, "hola") and not await deleted(h, "hola") and not await deleted(h, "hola")   # demasiado cortos
    await cmd(h, "/antispamset dup off")
    for _ in range(4):
        assert not await deleted(h, "compra ya mi producto", user_id=51)


async def test_mass_mentions_and_invite_links(h):
    await cmd(h, "/antispam on")
    await age_member(h)
    ments = [{"type": "mention", "offset": i * 4, "length": 3} for i in range(6)]
    assert await deleted(h, "@a1 @a2 @a3 @a4 @a5 @a6", entities=ments)
    assert not await deleted(h, "@a1 @a2 @a3", entities=ments[:3])
    for url in ("únete t.me/+AbCdEf", "mira https://t.me/joinchat/XYZ"):
        assert await deleted(h, url)
    assert not await deleted(h, "canal público t.me/micanal")
    assert await deleted(h, "pulsa aquí", entities=[{"type": "text_link", "offset": 0, "length": 5, "url": "https://t.me/+secreto"}])
    await cmd(h, "/antispamset invites off")
    assert not await deleted(h, "únete t.me/+AbCdEf")


async def test_new_member_links(h):
    await cmd(h, "/antispam on")
    url = [{"type": "url", "offset": 7, "length": 13}]
    assert await deleted(h, "visita https://x.com", user_id=60, entities=url)       # recién llegado
    await h.send("hola", user_id=61)
    await age_member(h, 61, minutes=30)
    assert not await deleted(h, "visita https://x.com", user_id=61, entities=url)    # lleva 30 min
    await cmd(h, "/antispamset newlinks 60")
    assert await deleted(h, "visita https://x.com", user_id=61, entities=url)
    await cmd(h, "/antispamset newlinks off")
    assert not await deleted(h, "visita https://x.com", user_id=62, entities=url)


async def test_exemptions_and_isolation(h):
    await cmd(h, "/antispam on")
    ments = [{"type": "mention", "offset": i * 4, "length": 3} for i in range(6)]
    text = "@a1 @a2 @a3 @a4 @a5 @a6"
    assert not await deleted(h, text, user_id=20, entities=ments)                    # administrador
    await cmd(h, "/free 50")
    assert not await deleted(h, text, user_id=50, entities=ments)                    # libre
    assert not await deleted(h, text, user_id=2, entities=ments)                     # administrador global
    assert await deleted(h, text, user_id=51, entities=ments)
    assert not await deleted(h, text, user_id=51, chat_id=-200, entities=ments)      # otro grupo, sin anti-spam
    async with h.db.session() as s:
        await cr.set_module_enabled(s, -100, "antispam", False)
    h.app.bot_data["antispam_cfg"].clear()
    assert not await deleted(h, text, user_id=51, entities=ments)


async def test_antispam_modes_and_logging(h, monkeypatch):
    monkeypatch.setattr(trig, "COOLDOWN", 0.0)
    await cmd(h, "/settrigger t.me respuesta")
    await cmd(h, "/antispam on")
    await age_member(h)
    n = h.sent.call_count
    assert await deleted(h, "únete t.me/+abc")                                      # modo delete: silencioso y corta el resto
    assert h.sent.call_count == n
    await cmd(h, "/antispammode warn")
    assert await deleted(h, "únete t.me/+abc")
    assert "1/3" in h.texts()[-1] and "spam" in h.texts()[-1]
    await cmd(h, "/antispammode tmute 1h")
    assert await deleted(h, "únete t.me/+abc", user_id=51)
    assert h.api.restrict_chat_member.await_args.args[1] == 51 and "tmute" in h.texts()[-1]
    async with h.db.session() as s:
        assert len((await s.execute(select(Warning))).scalars().all()) == 1
        assert [l.details for l in (await s.execute(select(AdminLog).where(AdminLog.action == "antispam"))).scalars()][0] == "enlace de invitación a otro grupo"


async def test_antispam_config_validation(h):
    for bad, frag in (("/antispamset dup 1", "entre 2 y 50"), ("/antispamset foo 3", "Uso"), ("/antispamset newlinks 5000", "entre 1 y 1440"),
                      ("/antispamset invites quizá", "on u off"), ("/antispammode explotar", "Modos"), ("/antispammode tban", "duración"),
                      ("/antispam quizá", "Uso")):
        await cmd(h, bad)
        assert frag in h.texts()[-1], bad
    with admins((20, "administrator")):
        await h.send("/antispam on", user_id=40)
    assert "No tienes permiso" in h.texts()[-1]


# ------------------------------------------------------------------ BL-Stickers
def sticker(unique="U1", set_name="PackMalo"):
    return {"sticker": {**STK, "file_unique_id": unique, **({"set_name": set_name} if set_name else {})}}


async def test_blacklist_pack_and_single_sticker(h):
    await cmd(h, "/blsticker", reply_to=reply_from(50, **sticker("U1")))
    assert "pack «PackMalo»" in h.texts()[-1]
    assert await deleted(h, **sticker("U2"))                                         # otro sticker del mismo pack
    assert not await deleted(h, **sticker("U3", "PackBueno"))
    assert not await deleted(h, user_id=20, **sticker("U2"))                         # administrador
    await cmd(h, "/blsticker uno", reply_to=reply_from(50, **sticker("U9", "PackBueno")))
    assert "sticker individual" in h.texts()[-1]
    assert await deleted(h, **sticker("U9", "PackBueno")) and not await deleted(h, **sticker("U8", "PackBueno"))
    assert await deleted(h, **sticker("U7", None)) is False                          # sin pack y no listado
    await cmd(h, "/blstickers")
    assert "PackMalo" in h.texts()[-1] and "1 sticker(s) individuales" in h.texts()[-1]
    await cmd(h, "/unblsticker PackMalo")
    assert not await deleted(h, **sticker("U2"))


async def test_blsticker_by_name_modes_errors_and_isolation(h):
    await cmd(h, "/blsticker https://t.me/addstickers/OtroPack")
    assert "OtroPack" in h.texts()[-1]
    await cmd(h, "/blsticker OtroPack")
    assert "Ya estaba" in h.texts()[-1]
    await cmd(h, "/unblsticker Inexistente")
    assert "No estaba" in h.texts()[-1]
    await cmd(h, "/blsticker")
    assert "Responde a un sticker" in h.texts()[-1]
    assert not await deleted(h, chat_id=-200, **sticker("U1", "OtroPack"))
    await cmd(h, "/blstickermode warn")
    assert await deleted(h, **sticker("U1", "OtroPack"))
    assert "1/3" in h.texts()[-1]
    await cmd(h, "/blstickermode tmute 2h")
    assert await deleted(h, user_id=51, **sticker("U1", "OtroPack"))
    assert h.api.restrict_chat_member.await_args.args[1] == 51
    await cmd(h, "/blstickers", user_id=20)
    assert "tmute 2h" in h.texts()[-1]
    with admins((20, "administrator")):
        await h.send("/blsticker x", user_id=40)
    assert "No tienes permiso" in h.texts()[-1]


async def test_free_users_skip_sticker_blacklist(h):
    await cmd(h, "/blsticker PackMalo")
    await cmd(h, "/free 50")
    assert not await deleted(h, **sticker("U1"))


# ------------------------------------------------------------------ Traductor
@pytest.fixture(autouse=True)
def no_tr_cooldown(monkeypatch):
    monkeypatch.setattr(tr, "COOLDOWN", 0.0)


def mymemory(text="hello world", status=200, details=""):
    def handler(request):
        assert request.url.host == "api.mymemory.translated.net"
        return httpx.Response(200, json={"responseData": {"translatedText": text}, "responseStatus": status, "responseDetails": details})
    return handler


async def test_translate_text_with_language_code_and_name(h):
    h.use_http(mymemory("hello world"))
    await h.send("/tr en hola mundo", user_id=50)
    assert h.texts()[-1] == "🌐 <b>inglés</b>\nhello world"
    p = h.requests[-1].url.params
    assert p["q"] == "hola mundo" and p["langpair"] == "Autodetect|en" and "de" not in p
    h.use_http(mymemory("bonjour"))
    await h.send("/translate francés hello", user_id=51)
    assert h.requests[-1].url.params["langpair"] == "Autodetect|fr" and "francés" in h.texts()[-1]


async def test_default_language_reply_and_email(h):
    h.set_config(translate_email="yo@correo.com", translate_default="pt")
    h.use_http(mymemory("olá"))
    await h.send("/tr hello", user_id=50)
    assert h.requests[-1].url.params["langpair"] == "Autodetect|pt" and h.requests[-1].url.params["de"] == "yo@correo.com"
    await h.send("/tr", user_id=51, reply_to=reply_from(60, text="good morning"))
    assert h.requests[-1].url.params["q"] == "good morning"
    await h.send("/tr es", user_id=52, reply_to=reply_from(60, text="good evening"))
    assert h.requests[-1].url.params["langpair"] == "Autodetect|es"


async def test_translate_validation_cache_and_long_text(h):
    await h.send("/tr", user_id=50)
    assert "Uso" in h.texts()[-1]
    await h.send("/tr en " + "x" * 1001, user_id=50)
    assert "demasiado largo" in h.texts()[-1]
    h.use_http(mymemory("hi"))
    await h.send("/tr en hola", user_id=50)
    await h.send("/tr en hola", user_id=51)                       # misma petición: caché
    assert len(h.requests) == 1
    h.use_http(mymemory("x"))
    await h.send("/tr en " + "Esta es una frase de prueba. " * 30, user_id=52)   # > 450 bytes: varios trozos
    assert len(h.requests) >= 2 and all(len(r.url.params["q"].encode()) <= 450 for r in h.requests)


async def test_translate_errors_and_escaping(h):
    h.use_http(mymemory("MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS FOR TODAY", status=429))
    await h.send("/tr en uno", user_id=50)
    assert "cuota diaria" in h.texts()[-1]
    h.use_http(mymemory("", status=403, details="PLEASE SELECT TWO DISTINCT LANGUAGES"))
    await h.send("/tr en dos", user_id=51)
    assert "ya está en ese idioma" in h.texts()[-1]
    h.use_http(mymemory("<b>hola</b> & adiós"))
    await h.send("/tr es tres", user_id=52)
    assert "&lt;b&gt;hola&lt;/b&gt; &amp; adiós" in h.texts()[-1]

    def boom(request):
        raise httpx.ReadTimeout("t")
    h.use_http(boom)
    await h.send("/tr en cuatro", user_id=53)
    assert "tardó demasiado" in h.texts()[-1]


async def test_libretranslate_backend_and_languages_list(h):
    import json

    h.set_config(libretranslate_url="http://localhost:5000", libretranslate_key="K")

    def handler(request):
        body = json.loads(request.content)
        assert request.url.path == "/translate" and body == {"q": "hola", "source": "auto", "target": "en", "format": "text", "api_key": "K"}
        return httpx.Response(200, json={"translatedText": "hello"})
    h.use_http(handler)
    await h.send("/tr en hola", user_id=50)
    assert "hello" in h.texts()[-1]
    h.use_http(lambda r: httpx.Response(429, json={}))
    await h.send("/tr en adiós", user_id=51)
    assert "limitando" in h.texts()[-1]
    await h.send("/trlangs", user_id=50)
    assert "<code>es</code> español" in h.texts()[-1] and "<code>ja</code>" in h.texts()[-1]
