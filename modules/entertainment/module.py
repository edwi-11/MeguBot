"""Entretenimiento: dados de Telegram, azar, respuestas divertidas, interacciones sociales y modo inline.

Todos los comandos de este módulo son NUEVAS implementaciones (no están documentados como parte de la Megu original).
"""
from __future__ import annotations

import html
import random
import re

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, InlineQueryResultArticle, InputTextMessageContent, Update
from telegram.constants import ParseMode
from telegram.ext import CallbackQueryHandler, ContextTypes, InlineQueryHandler

from core.errors import MeguError
from core.modules import CommandSpec, Module
from core.permissions import Permission
from core.ratelimit import hit
from helpers.targets import mention_user, resolve_target

E = html.escape
HTML = ParseMode.HTML
COOLDOWN = 2.0
DICE = {"dado": "🎲", "dardo": "🎯", "basket": "🏀", "baloncesto": "🏀", "futbol": "⚽", "fútbol": "⚽", "bolos": "🎳",
        "slots": "🎰", "tragaperras": "🎰", "🎲": "🎲", "🎯": "🎯", "🏀": "🏀", "⚽": "⚽", "🎳": "🎳", "🎰": "🎰"}
ROLL_RE = re.compile(r"^(\d{1,2})?d(\d{1,4})([+-]\d{1,6})?$", re.I)
BALL = ["Sí, sin duda.", "Todo apunta a que sí.", "Es cierto.", "Puedes contar con ello.", "Probablemente sí.",
        "Las señales dicen que sí.", "Pregunta de nuevo más tarde.", "Mejor no decírtelo ahora.", "No puedo predecirlo.",
        "Concéntrate y vuelve a preguntar.", "No cuentes con ello.", "Mi respuesta es no.", "Mis fuentes dicen que no.",
        "Muy dudoso.", "Ni de broma."]
ACTIONS = {
    "hug": ("🤗", ["{a} abraza a {b}.", "{a} le da un abrazo enorme a {b}.", "{a} abraza fuerte a {b}."],
            ["{a} se abraza a sí mismo.", "{a} reparte abrazos para todos."]),
    "pat": ("🫳", ["{a} acaricia la cabeza de {b}.", "{a} le da palmaditas a {b}."], ["{a} se acaricia la cabeza."]),
    "slap": ("🖐️", ["{a} le da un manotazo a {b}.", "{a} le da un cojinetazo a {b}."], ["{a} se da un manotazo."]),
    "poke": ("👉", ["{a} pica a {b}.", "{a} toca el hombro de {b}."], ["{a} se pica a sí mismo."]),
    "highfive": ("🙏", ["{a} choca los cinco con {b}.", "{a} y {b} chocan los cinco."], ["{a} choca los cinco con el aire."]),
}


def roll_dice(spec: str) -> tuple[list[int], int, int, int]:
    """'2d6+3' -> (tiradas, modificador, total, caras). Lanza MeguError si es inválido."""
    m = ROLL_RE.match(spec.strip())
    if not m:
        raise MeguError("Formato: /roll NdM[+K], por ejemplo /roll 2d6+3 (máx. 20 dados de hasta 1000 caras).")
    n, sides, mod = int(m.group(1) or 1), int(m.group(2)), int(m.group(3) or 0)
    if not 1 <= n <= 20 or not 2 <= sides <= 1000:
        raise MeguError("Entre 1 y 20 dados, de 2 a 1000 caras.")
    rolls = [random.randint(1, sides) for _ in range(n)]
    return rolls, mod, sum(rolls) + mod, sides


def format_roll(spec: str) -> str:
    rolls, mod, total, _ = roll_dice(spec)
    extra = f" {'+' if mod > 0 else '-'} {abs(mod)}" if mod else ""
    return f"🎲 {spec.lower()}: {rolls}{extra} = {total}"


async def cmd_dice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    key = (context.args[0].lower() if context.args else "dado")
    if key not in DICE:
        raise MeguError("Juegos: " + ", ".join(sorted({k for k in DICE if k.isalpha()})) + ". Ejemplo: /dice dardo")
    hit(context, f"fun:{update.effective_user.id}", COOLDOWN)
    await update.effective_message.reply_dice(emoji=DICE[key])


async def cmd_roll(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    hit(context, f"fun:{update.effective_user.id}", COOLDOWN)
    await update.effective_message.reply_text(format_roll(context.args[0] if context.args else "1d6"))


async def cmd_flip(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    hit(context, f"fun:{update.effective_user.id}", COOLDOWN)
    await update.effective_message.reply_text(f"🪙 {random.choice(['Cara', 'Cruz'])}")


async def cmd_8ball(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.raw_args.strip():
        raise MeguError("Hazme una pregunta: /8ball ¿Hoy será un buen día?")
    hit(context, f"fun:{update.effective_user.id}", COOLDOWN)
    await update.effective_message.reply_text(f"🎱 {random.choice(BALL)}")


def _options(raw: str) -> list[str]:
    parts = re.split(r"\s*\|\s*|\s*,\s*|\s+o\s+", raw.strip())
    return [p for p in (x.strip() for x in parts) if p]


async def cmd_choose(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    opts = _options(context.raw_args)
    if len(opts) < 2:
        raise MeguError("Dame al menos dos opciones: /choose pizza | sushi | tacos")
    hit(context, f"fun:{update.effective_user.id}", COOLDOWN)
    await update.effective_message.reply_text(f"🤔 Elijo: <b>{E(random.choice(opts))}</b>", parse_mode=HTML)


def _make_action(name: str):
    emoji, with_target, alone = ACTIONS[name]

    async def cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        me = update.effective_user
        hit(context, f"fun:{me.id}", COOLDOWN)
        a = mention_user(me)
        if update.effective_message.reply_to_message is not None or context.args:
            target, _ = await resolve_target(update, context)
            if target.id == me.id:
                line = random.choice(alone).format(a=a)
            else:
                line = random.choice(with_target).format(a=a, b=target.mention)
        else:
            line = random.choice(alone).format(a=a)
        await update.effective_message.reply_text(f"{emoji} {line}", parse_mode=HTML)

    return cmd


RPS = {"r": ("🪨", "piedra"), "p": ("📄", "papel"), "s": ("✂️", "tijera")}
BEATS = {"r": "s", "p": "r", "s": "p"}


async def cmd_rps(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    hit(context, f"fun:{uid}", COOLDOWN)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(f"{e} {n.capitalize()}", callback_data=f"rps:{uid}:{k}") for k, (e, n) in RPS.items()]])
    await update.effective_message.reply_text("Piedra, papel o tijera: elige. ✊", reply_markup=kb)


async def on_rps(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    _, uid, mine = q.data.split(":")
    if q.from_user.id != int(uid):
        await q.answer("Esta partida es de otra persona. Inicia la tuya con /rps.", show_alert=True)
        return
    theirs = random.choice(list(RPS))
    if mine == theirs:
        result = "¡Empate!"
    elif BEATS[mine] == theirs:
        result = "¡Ganaste! 🎉"
    else:
        result = "¡Gané yo! 😎"
    await q.edit_message_text(f"Tú: {RPS[mine][0]} {RPS[mine][1]} — Yo: {RPS[theirs][0]} {RPS[theirs][1]}\n{result}")
    await q.answer()


async def on_inline(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (update.inline_query.query or "").strip()
    results = [
        InlineQueryResultArticle("dice", "🎲 Lanzar un dado", input_message_content=InputTextMessageContent(f"🎲 {random.randint(1, 6)}"),
                                 description="Número del 1 al 6"),
        InlineQueryResultArticle("coin", "🪙 Lanzar una moneda",
                                 input_message_content=InputTextMessageContent(f"🪙 {random.choice(['Cara', 'Cruz'])}")),
        InlineQueryResultArticle("8ball", "🎱 Bola 8 mágica", input_message_content=InputTextMessageContent(f"🎱 {random.choice(BALL)}")),
    ]
    if ROLL_RE.match(text):
        results.insert(0, InlineQueryResultArticle("roll", f"🎲 Tirar {text.lower()}", input_message_content=InputTextMessageContent(format_roll(text))))
    opts = _options(text) if ("|" in text or "," in text) else []
    if len(opts) >= 2:
        results.insert(0, InlineQueryResultArticle("choose", "🤔 Elegir una opción",
                                                   input_message_content=InputTextMessageContent(f"🤔 Elijo: {random.choice(opts)}"),
                                                   description=" | ".join(opts)[:60]))
    await update.inline_query.answer(results, cache_time=0, is_personal=True)


def _handlers(app):
    return [(CallbackQueryHandler(on_rps, pattern=r"^rps:\d+:[rps]$"), 0), (InlineQueryHandler(on_inline), 0)]


U = Permission.USER
MODULE = Module(
    name="entertainment",
    title="Diversión",
    description="Juegos y diversión (implementaciones NUEVAS, no son comandos documentados de la Megu original): dados de "
                "Telegram, azar, interacciones sociales y modo inline (@bot dado, @bot 2d6, @bot pizza | sushi; requiere "
                "activar el modo inline en @BotFather). Pausa de 2 s por usuario.",
    handlers=_handlers,
    commands=(
        CommandSpec("dice", cmd_dice, "Lanza un dado animado de Telegram (dado, dardo, basket, futbol, bolos, slots).",
                    "/dice [juego]", U, ("/dice", "/dice dardo", "/dice slots"), aliases=("dado",)),
        CommandSpec("roll", cmd_roll, "Tira dados de rol.", "/roll [NdM[+K]]", U, ("/roll 2d6+3", "/roll d20")),
        CommandSpec("flip", cmd_flip, "Lanza una moneda.", "/flip", U, aliases=("moneda",)),
        CommandSpec("8ball", cmd_8ball, "La bola 8 mágica responde.", "/8ball <pregunta>", U, ("/8ball ¿Lloverá?",)),
        CommandSpec("choose", cmd_choose, "Elige entre varias opciones.", "/choose a | b | c", U, ("/choose pizza | sushi",),
                    aliases=("elegir",)),
        CommandSpec("rps", cmd_rps, "Piedra, papel o tijera contra Megu.", "/rps", U),
        CommandSpec("hug", _make_action("hug"), "Abraza a alguien.", "/hug [usuario]", U, ("responde y /hug",)),
        CommandSpec("pat", _make_action("pat"), "Acaricia a alguien.", "/pat [usuario]", U),
        CommandSpec("slap", _make_action("slap"), "Da un manotazo (de broma).", "/slap [usuario]", U),
        CommandSpec("poke", _make_action("poke"), "Pica a alguien.", "/poke [usuario]", U),
        CommandSpec("highfive", _make_action("highfive"), "Choca los cinco.", "/highfive [usuario]", U),
    ),
)
