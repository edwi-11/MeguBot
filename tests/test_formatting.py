import pytest
from types import SimpleNamespace as N

from core.errors import MeguError
from helpers.duration import format_duration, is_duration, parse_duration
from helpers.formatting import md_to_html, normalize_url, parse_buttons, render


def test_markdown_basics_and_escaping():
    out = md_to_html("*negrita* _cursiva_ `cod` <b>x</b> & snake_case_word")
    assert "<b>negrita</b>" in out and "<i>cursiva</i>" in out and "<code>cod</code>" in out
    assert "&lt;b&gt;x&lt;/b&gt;" in out and "&amp;" in out and "snake_case_word" in out


def test_links_keep_underscores_and_reject_bad_schemes():
    assert 'href="https://a.com/x_y_z"' in md_to_html("[web](https://a.com/x_y_z)")
    assert "<a" not in md_to_html("[x](javascript:alert(1))")


def test_buttons_same_row_and_internal_links():
    text, rows = parse_buttons(
        "Hola [A](buttonurl://https://a.com) [B](buttonurl://t.me/canal:same) [C](buttonurl://tg://user?id=5)")
    assert text == "Hola"
    assert rows == [[{"text": "A", "url": "https://a.com"}, {"text": "B", "url": "https://t.me/canal"}],
                    [{"text": "C", "url": "tg://user?id=5"}]]


def test_buttons_survive_markdown_conversion():
    text, rows = parse_buttons(md_to_html("*Hola* [Ir](buttonurl://https://a.com/p_q_r)"))
    assert text == "<b>Hola</b>" and rows[0][0]["url"] == "https://a.com/p_q_r"


def test_dangerous_button_url_rejected():
    with pytest.raises(MeguError):
        normalize_url("javascript:alert(1)")


def test_render_variables_are_escaped():
    u = N(first_name="Ana<b>", last_name="L", username="ana", id=5)
    out = render("{first}|{last}|{fullname}|{username}|{id}|{count}|{chatname}|{mention}", u, N(title="G&"), 9)
    assert "Ana&lt;b&gt;" in out and "@ana" in out and "|9|" in out and "G&amp;" in out
    assert 'tg://user?id=5' in out


def test_username_falls_back_to_mention():
    assert "tg://user?id=5" in render("{username}", N(first_name="A", last_name=None, username=None, id=5), N(title="g"), 1)


def test_durations():
    assert parse_duration("5m").total_seconds() == 300
    assert parse_duration("1w").days == 7
    assert is_duration("6h") and not is_duration("6x") and not is_duration("hola")
    assert format_duration("1w") == "1 semana" and format_duration("3d") == "3 días" and format_duration("6h") == "6 horas"
    for bad in ("0m", "9999d", "abc"):
        with pytest.raises(MeguError):
            parse_duration(bad)
