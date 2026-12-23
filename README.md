# Megu 💥

Bot modular de Telegram para administrar grupos y divertirse en ellos: reconstrucción desde cero, inspirada en la Megu clásica.
Python 3.11+ · python-telegram-bot 22.x · SQLAlchemy 2 (asíncrono) · PostgreSQL / SQLite · systemd.

- **30 módulos, 149 comandos** — referencia completa en [`docs/COMANDOS.md`](docs/COMANDOS.md) (generada del código).
- Qué se confirmó, qué se infirió y qué es nuevo: [`docs/INVENTARIO.md`](docs/INVENTARIO.md). Estado y límites conocidos: [`docs/ESTADO.md`](docs/ESTADO.md).
- Despliegue en VPS: [`docs/DEPLOY.md`](docs/DEPLOY.md).

Módulos (nombres y orden del menú de la Megu original, en español): AFK, Admin, Actividad, Advertencias, Anime, Anti-Flood, Anti-Spam,
BL-Stickers, Biografías, Bloqueos, Canal Log, Cleaner, Conexiones, Desactivados, Diversión, Eliminación, Federaciones, Info, Last.FM, Libres,
Lista Negra, Notas, Reglas, Reportes, Saludos, Stickers, Traductor y Triggers; Core y Settings aparecen como «Principales comandos».
Todos los comandos admiten `/` y `!`, y cada módulo se activa o desactiva por grupo desde `/settings`.

## Desarrollo
```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # rellena BOT_TOKEN y OWNER_ID
python main.py                # SQLite por defecto; crea las tablas solo
python -m pytest              # ~320 pruebas, sin red (Telegram y APIs simulados)
python scripts/gen_docs.py    # regenera docs/COMANDOS.md
```

## Estructura
```
main.py  config.py            punto de entrada y configuración por entorno
core/                         permisos reales, handler de comandos (/ y !), registro de módulos, errores, logs, límites
database/                     modelos SQLAlchemy, repositorios, migraciones Alembic
modules/<nombre>/             cada módulo: MODULE = Module(...) con sus comandos documentados
services/ helpers/            clientes de APIs (AniList, trace.moe, Last.fm), formato, multimedia, moderación
tests/ docs/ deploy/ scripts/ pruebas, documentación, unidad systemd, copias de seguridad
```

## Crear un módulo
Crea `modules/<nombre>/__init__.py` que exporte `MODULE = Module(...)` con sus `CommandSpec` (descripción, sintaxis, permiso,
ejemplos, alias). `/help`, el control de permisos reales, la activación por grupo y `docs/COMANDOS.md` salen solos.
Los módulos se pueden cargar y descargar en caliente con `/load` y `/unload` (propietario del bot).

## Licencia y créditos
Código propio, escrito desde cero (no se copió código de proyectos GPL; ver `docs/INVENTARIO.md`). Dependencias: python-telegram-bot (LGPL-3.0),
SQLAlchemy y Alembic (MIT), httpx (BSD). Datos de AniList, trace.moe y Last.fm sujetos a sus condiciones (Last.fm: uso no comercial).
