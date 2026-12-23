import pytest

from core.command_handler import parse_command


@pytest.mark.parametrize("text,name,args,prefix", [
    ("/help", "help", [], "/"),
    ("!help", "help", [], "!"),
    ("/help admin", "help", ["admin"], "/"),
    ("!HELP  admin  extra", "help", ["admin", "extra"], "!"),
    ("/settrigger \"Hola Megu\" ¡Hola!", "settrigger", ['"Hola', 'Megu"', "¡Hola!"], "/"),
    ("/ban@MeguBot spam", "ban", ["spam"], "/"),
])
def test_parse_ok(text, name, args, prefix):
    p = parse_command(text, "MeguBot")
    assert p and p.name == name and p.args == args and p.prefix == prefix


@pytest.mark.parametrize("text", ["hola", "", None, "/", "! help", "/ban@OtroBot x", "texto /help", "!!help"])
def test_parse_none(text):
    assert parse_command(text, "MeguBot") is None


def test_raw_args_keep_newlines():
    p = parse_command("/setrules línea1\nlínea2")
    assert p.raw_args == "línea1\nlínea2"
