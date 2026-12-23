# Megu — Inventario técnico (Etapa 1)

Clasificación usada en todo el proyecto:

- **CONFIRMADA**: verificada en una fuente que pude leer durante la investigación.
- **INFERIDA**: no pude verificarla directamente; se deduce del linaje del código (SaitamaRobot/Marie) o del encargo.
- **NUEVA**: implementación propia sin respaldo documentado de la Megu original.

## 1. Fuentes e identidad de «Megu»

| Hallazgo | Estado |
|---|---|
| Existe `AzazelOnni777/MeguBot`: «bot modular de Telegram en Python **en español**, con base de datos **SQLAlchemy**», tema anime, **fork de SaitamaRobot**, licencia **GPL-3.0**, bot público `@MeguABR_Bot`, soporte `@MeguSupport`. | CONFIRMADA (README) |
| Configuración de esa Megu: `config.py` o variables de entorno `TOKEN`, `OWNER_ID`, `OWNER_USERNAME`, `DATABASE_URL`, `MESSAGE_DUMP`, `LOAD`, `NO_LOAD`, `WEBHOOK`, `URL`, `SUDO_USERS`; mecanismo `LOAD`/`NO_LOAD` de módulos. | CONFIRMADA (README) |
| Su README indica que los forks deben ser de código abierto y enlazar al repositorio en la respuesta de `/start`. | CONFIRMADA (README) |
| «CrimsonMeguBot» como nombre/repositorio concreto. | **NO ENCONTRADO**. Las búsquedas devolvieron proyectos no relacionados (p. ej. «Crimson bot» de gitbook.io, estilo Rose, con captchas/referidos/`/ai`). No lo tomo como fuente. |
| Lista exacta de módulos y comandos de la Megu original. | **NO VERIFICADA**: GitHub bloquea la lectura automatizada del árbol de `MeguBot/modules` (robots). |

**Consecuencia:** el inventario de comandos por módulo (sección 3) sale del encargo y del linaje SaitamaRobot/Marie, por lo que está marcado INFERIDO. Para pasar cosas a CONFIRMADA hace falta que me pases el contenido de `MeguBot/modules/` (zip o lista de archivos) o la salida de `/help` del bot original.

### 1.1 Menú de ayuda de la Megu original — CONFIRMADO (captura aportada por el usuario, 2 may 2025)

Textos visibles: «Principales comandos disponibles» (incluye `/about`: «Información sobre mí»), `/settings` («En un grupo: te redirigirá
al privado con todos los ajustes establecidos de ese chat»), «Todos los comandos pueden usarse con / o !», y 30 botones de módulos
en 3 columnas por orden alfabético. También se lee: «El antiflood le permite tomar medidas sobre los usuarios que envíen más de x cantidad de mensajes».

| Módulo original (botón) | Estado en esta reconstrucción |
|---|---|
| AFK · Admin · Advertencias · Anime · Anti-Flood · Info · Last.FM · Lista Negra · Notas · Reglas · Reportes · Saludos · Stickers · Triggers · Diversión | Cubiertos (con otros nombres en algunos casos: Saludos=Welcome, Advertencias=Warns, Lista Negra=Blacklist, Reportes=Reports, Diversión=Fun) |
| Libres (`/free`) · Bloqueos (`/block`) | **Implementados**. Los nombres de comando los confirmó el usuario (la Megu original ya no funciona; solo se conserva la captura del menú); el comportamiento es INFERIDO (Libres = exentos de anti-flood, lista negra y bloqueos; Bloqueos = impedir tipos de contenido) |
| Bans · Muteo | Existen dentro de **Admin** (`/ban /mute…`); el original los separa en módulos propios |
| Desactivados · Conexiones · Canal Log · Cleaner · Eliminacion | **Implementados** (Etapa 8). Solo se conocen los nombres de los botones: el comportamiento es INFERIDO (ver ESTADO.md) |
| Anti-Spam · BL-Stickers · Traductor | **Implementados** (Etapa 8, comportamiento INFERIDO) |
| Extras · NSFW | **Faltan** (el contenido de cada uno es INFERIDO por su nombre: ver ESTADO.md) |
| Federations · Bio · Activity | **No aparecen** en el menú original: Federations y Bio vienen del encargo; Activity es el resumen semanal pedido después |

## 2. Licencias

- `AzazelOnni777/MeguBot` y SaitamaRobot son **GPL-3.0**. **No se ha copiado ni adaptado ningún código** de ellos: Megu se escribe desde cero. Si en algún momento se reutiliza código, el proyecto resultante tendría que distribuirse bajo GPL-3.0 con aviso de copyright, y se anotaría aquí archivo por archivo.
- Dependencias: python-telegram-bot (LGPL-3.0), SQLAlchemy (MIT), Alembic (MIT), python-dotenv (BSD).
- Nombres, imagen y personaje «Megumin» pertenecen a sus titulares; aquí solo se usa el nombre «Megu» y la frase «Explosions!» como guiño.

## 3. Inventario por módulo y estado de implementación

| # | Módulo | Origen | Estado |
|---|---|---|---|
| 1 | Core (`/start /help /about /id`, registro de usuarios/grupos, errores, logs, carga/descarga) | INFERIDA (Marie/Saitama) + encargo | **Implementado (Etapa 2)** |
| 2 | Admin (18 comandos; `/reload` alias de `/admincache`) | INFERIDA | **Implementado (Etapa 3)** |
| 3 | Welcome/Goodbye (+ `/welcomemute`) | INFERIDA | **Implementado (Etapa 3)** |
| 4 | Triggers | INFERIDA (≈ *filters*) | **Implementado (Etapa 4)** |
| 5 | Anti-Flood | INFERIDA | **Implementado (Etapa 3)** |
| 6 | Rules | INFERIDA | **Implementado (Etapa 4)** |
| 7 | Warns / Blacklist (+ `/setwarnmode`, `/blacklistmode`) | INFERIDA | **Implementado (Etapa 4)** |
| 8 | Notes (+ atajo `#nombre`) | INFERIDA | **Implementado (Etapa 4)** |
| 9 | AFK / BRB | INFERIDA (`/afk` clásico; `/brb` y textos de retorno vienen del encargo) | **Implementado (Etapa 5)** |
| 10 | Info y estadísticas | INFERIDA + encargo (conteo de grupos *presentes*) | **Implementado (Etapa 5)** |
| 11 | Reports (+ atajo `@admin`) | INFERIDA | **Implementado (Etapa 5)** |
| 12 | Federations | INFERIDA (`/newfed /joinfed /fban…`; comandos extra `/fedstat /chatfed /renamefed`) | **Implementado (Etapa 6)** |
| 13 | Biografías (`/usebio`, `/clearbio`) | Encargo (comportamiento exacto no documentado: ver ESTADO.md) | **Implementado (Etapa 5)** |
| 14 | Entretenimiento (dados de Telegram, `/roll /flip /8ball /choose /rps`, interacciones, inline) y Stickers (`/stickerid /getsticker /stickerpack /sticker`) | **NUEVA** (todo declarado como nueva implementación) | **Implementado (Etapa 6)** |
| 15 | Anime/Manga (`/anime /manga /character /airing /season /whatanime`) | INFERIDA | **Implementado (Etapa 6)** con AniList + trace.moe (Jikan descartado, ver ESTADO.md) |
| 16 | Música (Last.fm: `/setuser /np /recent /top* /scrobbles /track /artist /album`) | INFERIDA | **Implementado (Etapa 6)**, solo lectura |
| 17 | Settings (panel con botones en privado) | Encargo | **Implementado (Etapa 7)** |
| 18 | Activity (mensajes por miembro y resumen semanal) | Encargo posterior (ver ESTADO.md) | **Implementado (Etapa 7)** |

Reglas de honestidad: `/settings`, `/info` y el resto de comandos **no están registrados todavía** a propósito (no hay comandos vacíos); `/help` solo lista módulos cargados.

## 4. Nuevas implementaciones respecto a la Megu clásica (declaradas)

- Prefijo `!` además de `/` (pedido en el encargo).
- Módulos activables por grupo con control de acceso unificado por comando (`core/modules.py`).
- Carga y descarga en caliente (`/load`, `/unload`, `/modules`).
- Registro de presencia del bot en grupos (`chats.is_present`, `left_reason`) y migración de grupo→supergrupo.
- Duración opcional en `/ban` y `/mute` (`/ban 3d motivo`), `/welcomemute button` (botón «Soy humano»), `/delacc clean`, `/purge N`.
- `/setwarnmode`, `/blacklistmode`, atajo `#nota`, botón «Quitar advertencia», enlace `t.me/<bot>?start=rules_<id>`, confirmación con botones en `/rmalltriggers` y `/clearall`.
- Contadores globales con búfer en memoria y volcado periódico.
