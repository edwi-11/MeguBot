import pytest

from core.errors import MeguError
from helpers.text import compile_terms, parse_terms, split_keyword


def test_split_keyword_variants():
    assert split_keyword('"Hola  Megu" ¡Hola!') == ("hola megu", "¡Hola!", '"Hola  Megu"')
    assert split_keyword("Risa jajaja") == ("risa", "jajaja", "Risa")
    assert split_keyword("solo")[1] == ""
    for bad in ("", '"sin cerrar texto'):
        with pytest.raises(MeguError):
            split_keyword(bad)


def test_parse_terms_dedup_and_quotes():
    assert parse_terms('Spam "compra  ya" spam otra') == ["spam", "compra ya", "otra"]


def test_compile_terms_whole_words_only():
    p = compile_terms(["spam", "compra ya"])
    assert p.search("esto es SPAM!") and p.search("Compra   YA ahora")
    assert not p.search("spammer") and not p.search("antispam") and compile_terms([]) is None
