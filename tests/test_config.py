import pytest

from config import Config, ConfigError, normalize_database_url


def env(**kw):
    base = {"BOT_TOKEN": "1:abc", "OWNER_ID": "42"}
    base.update(kw)
    return base


def test_requires_token_and_owner():
    with pytest.raises(ConfigError):
        Config.from_env({"OWNER_ID": "1"}, use_dotenv=False)
    with pytest.raises(ConfigError):
        Config.from_env({"BOT_TOKEN": "x", "OWNER_ID": "abc"}, use_dotenv=False)


def test_defaults_and_lists():
    c = Config.from_env(env(SUDO_IDS="1, 2 3", NO_LOAD="Anime,music"), use_dotenv=False)
    assert c.sudo_ids == {1, 2, 3}
    assert c.no_load == ("anime", "music")
    assert c.database_url == "sqlite+aiosqlite:///megu.db" and c.auto_create_tables is True


def test_postgres_url_and_no_autocreate():
    c = Config.from_env(env(DATABASE_URL="postgres://u:p@h/db"), use_dotenv=False)
    assert c.database_url == "postgresql+asyncpg://u:p@h/db" and c.auto_create_tables is False


def test_bad_sudo_id():
    with pytest.raises(ConfigError):
        Config.from_env(env(SUDO_IDS="1,x"), use_dotenv=False)


def test_token_never_in_repr():
    c = Config.from_env(env(BOT_TOKEN="123456:SECRETSECRETSECRETSECRETSECRETSECRET"), use_dotenv=False)
    assert "SECRET" not in repr(c) and "SECRET" not in str(c)


def test_normalize_url():
    assert normalize_database_url("sqlite:///x.db") == "sqlite+aiosqlite:///x.db"
    assert normalize_database_url("sqlite+aiosqlite:///x.db") == "sqlite+aiosqlite:///x.db"
