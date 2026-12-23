"""Genera docs/COMANDOS.md a partir de los metadatos de los módulos (así la documentación nunca se desfasa).

Uso:  python scripts/gen_docs.py
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BOT_TOKEN", "1:" + "A" * 35)
os.environ.setdefault("OWNER_ID", "1")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from config import VERSION, Config  # noqa: E402
from core.bot import build_application  # noqa: E402
from core.permissions import LABELS  # noqa: E402


def main() -> None:
    app = build_application(Config.from_env(use_dotenv=False))
    mods = app.bot_data["registry"].all()
    total = sum(len(m.commands) for m in mods)
    out = [f"# Megu {VERSION} — referencia de comandos", "",
           f"{len(mods)} módulos · {total} comandos. Todos admiten `/` y `!` (p. ej. `/help` y `!help`).",
           "Generado automáticamente con `python scripts/gen_docs.py`; no lo edites a mano.", "", "## Índice", ""]
    out += [f"- [{m.title}](#{m.title.lower().replace(' ', '-')}) — {len(m.commands)} comandos" for m in mods]
    for m in mods:
        out += ["", f"## {m.title}", "", m.description, ""]
        if not m.can_disable:
            out += ["_Módulo esencial: no se puede desactivar por grupo._", ""]
        out += ["| Comando | Descripción | Permisos | Sintaxis / ejemplos |", "|---|---|---|---|"]
        for c in m.commands:
            alias = f" (alias: {', '.join('/' + a for a in c.aliases)})" if c.aliases else ""
            where = {"group": " · solo grupos", "private": " · solo privado"}.get(c.scope, "")
            ex = "".join(f"<br>`{e}`" for e in c.examples)
            out.append(f"| `/{c.name}`{alias} | {c.description} | {LABELS[c.permission]}{where} | `{c.syntax}`{ex} |".replace("\n", " "))
    (ROOT / "docs" / "COMANDOS.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"docs/COMANDOS.md: {len(mods)} módulos, {total} comandos")


if __name__ == "__main__":
    main()
