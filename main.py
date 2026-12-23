"""Punto de entrada de Megu."""
from config import Config, ConfigError
from core.bot import run
from core.logging import setup_logging


def main() -> None:
    try:
        config = Config.from_env()
    except ConfigError as exc:
        raise SystemExit(f"Error de configuración: {exc}")
    setup_logging(config.log_dir, config.log_level)
    run(config)


if __name__ == "__main__":
    main()
