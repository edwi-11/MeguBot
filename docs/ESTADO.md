# Estado del proyecto

## Etapa 1 — Investigación: hecha (con límites, ver INVENTARIO.md)
## Etapa 2 — Estructura y núcleo: hecha
## Etapa 3 — Admin, permisos, Anti-Flood, Welcome/Goodbye: hecha

- **Admin**: admins, admincache/reload, promote, demote, title, pin, unpin, unpinall, setchattitle, setchatphoto, link,
  delacc, purge, ban, unban, kick, mute, unmute. Derechos reales del autor comprobados en Telegram (`can_restrict_members`, ...),
  protección de administradores/bot/sudo, registro en `admin_logs`, errores de Telegram traducidos.
- **Anti-Flood**: /flood, /setflood, /setfloodmode (ban, kick, mute, tban, tmute + duración 5m/6h/3d/1w); ignora bots y
  administradores; configuración por grupo con caché de 60 s.
- **Welcome/Goodbye**: texto, Markdown, formato nativo de Telegram, botones (http/https, t.me, tg://, `:same`), imagen, GIF,
  vídeo, sticker, nota de voz, variables, limpieza de bienvenidas y de mensajes de servicio, silencio con botón.
- Utilidades reutilizables para Etapa 4: `helpers/formatting.py` y `helpers/media.py` (guardar/enviar contenido).

Pruebas: `python -m pytest` → 100 pruebas.

## Etapa 4 — Triggers, Notes, Rules, Warns, Blacklist: hecha

- **Triggers**: frases entre comillas o palabras, coincidencia por palabra completa sin distinguir mayúsculas, un solo trigger
  por mensaje (el de la frase más larga), pausa de 5 s por trigger, nunca responde a bots, texto/Markdown/botones/variables y
  cualquier multimedia; máx. 200 por grupo; `/rmalltriggers` solo propietario y con confirmación.
- **Notes**: `/save /get /notes /clear /clearall`, atajo `#nombre`, `noformat`, multimedia y botones; máx. 500 por grupo.
- **Rules**: `/rules /setrules /clearrules`, también por privado con `?start=rules_<id>`.
- **Warns**: `/warn /unwarn /warns /resetwarns /setwarnlimit` (+ `/setwarnmode`), botón de retirar advertencia solo para admins.
  Si la acción de sanción falla, la advertencia no se guarda.
- **Blacklist**: `/blacklist /addblacklist /unblacklist` (+ `/blacklistmode`: delete, warn, ban, kick, mute, tban, tmute);
  revisa también mensajes editados; admins exentos; un mensaje borrado no activa triggers ni notas.

Pruebas: `python -m pytest` → 142 pruebas.

## Etapa 5 — AFK, Info, estadísticas, Reports, Biografías: hecha

- **AFK**: `/brb` (alias `/afk`), estado global guardado en BD y recargado tras reinicios, aviso al mencionar o responder
  (motivo y tiempo, textos del encargo), sin repetir el aviso del mismo ausente durante 5 min por chat, anuncio de regreso con
  la duración, los comandos (p. ej. `/info @usuario`) no avisan.
- **Info**: usuario (nombre, apellido, usuario, ID, AFK, fecha de registro, rol en el grupo, bio), grupo (nombre, ID, miembros,
  estado de Megu) y Megu (versión, tiempo activo, grupos **actuales**, usuarios, mensajes procesados, módulos activos).
  Los contadores se vuelcan a la BD cada 30 s y al apagar; `/info` suma lo aún no volcado.
- **Reports**: `/report` y `@admin` (respondiendo), aviso en el grupo con menciones ocultas a los admins, mensaje privado a los
  admins que ya hablaron con Megu, enlace al mensaje, botones Resuelto/Descartar/Borrar mensaje (permisos reales), `/reports`
  (lista o on/off), anti-abuso (1 reporte por mensaje y usuario cada 24 h, máx. 5/hora, no a administradores).
- **Bio**: `/usebio [texto]` (alias `/bio`) guarda/consulta, `/clearbio`; se guarda quién la creó y cuándo; la de otra persona
  solo la escriben o borran administradores.

Pruebas: `python -m pytest` → 171 pruebas.

## Etapa 6 — Federations, Entretenimiento, Stickers, Anime, Música: hecha

- **Federations**: `/newfed /delfed /renamefed /fedinfo /joinfed /leavefed /chatfed /fpromote /fdemote /fedadmins /fedchats /fban
  /unfban /fbanlist /fedstat`. Los bloqueos se aplican **solo** en grupos unidos con `/joinfed` (propietario del grupo) y también
  al entrar o escribir un usuario bloqueado. Propietario: crea, renombra, borra, nombra admins; admins federales: bloquean.
  Protegidos: propietario, admins federales, administradores globales y Megu. Lista como archivo si hay más de 40.
- **Entretenimiento (NUEVO)**: `/dice` (dados de Telegram: dado, dardo, basket, fútbol, bolos, slots), `/roll NdM+K`, `/flip`, `/8ball`,
  `/choose`, `/rps` con botones, `/hug /pat /slap /poke /highfive`, y modo inline (`@bot dado`, `@bot 2d6`, `@bot a | b`).
- **Stickers**: `/stickerid`, `/getsticker`, `/stickerpack`, `/sticker <pack> [emoji|n]`.
- **Anime**: AniList (GraphQL, sin clave, sin contenido adulto): `/anime /manga /character /airing /season`; trace.moe: `/whatanime`
  (umbral de similitud 87 %, nunca muestra imagen de contenido adulto). Caché de 10 min, pausa de 3 s por usuario.
- **Music**: Last.fm de solo lectura (`/setuser /unsetuser /np /recent /topartists /toptracks /topalbums /scrobbles /track /artist
  /album`); tabla nueva `lastfm_links` (migración `0002`). La clave va en `LASTFM_API_KEY`.

Pruebas: `python -m pytest` → 234 pruebas (las APIs externas se simulan con `httpx.MockTransport`).

### APIs externas: qué verifiqué y qué no
- Verificado contra documentación y clientes públicos: AniList (`graphql.anilist.co`, consultas `Media`, `Character`, `Page`),
  trace.moe (`POST /search?anilistInfo`, campo `image`, `similarity`, `isAdult`) y Last.fm (`ws.audioscrobbler.com/2.0`, `format=json`,
  métodos `user.*`, códigos de error 6/10/26/29).
- **No pude llamar a ninguna de ellas en vivo** (el entorno de desarrollo no tiene salida a esos dominios). Los campos usados
  vienen de la documentación; hace falta una prueba real con tu clave de Last.fm antes de darlo por bueno.
- **Jikan (MyAnimeList) descartado**: una comparativa reciente indica que `api.jikan.moe` estaba rechazando conexiones; AniList cubre lo mismo.
- Last.fm: su API es gratuita solo para uso no comercial.
- Bot API de Telegram: **no existe búsqueda de packs de stickers** ni de GIFs; por eso `/sticker` trabaja con packs de nombre conocido.

## Etapa 7 — Settings, resumen semanal, pruebas integrales, optimización y despliegue: hecha

- **Resumen semanal de mensajes por miembro (pedido durante el desarrollo)**: módulo `activity`. Cuenta mensajes por miembro y semana
  (solo contadores; los comandos y los bots no cuentan; semana lunes-domingo en la zona del grupo), publica cada lunes (09:00 por
  defecto) el ranking de la semana anterior, con recuperación si el bot estuvo apagado, y conserva 8 semanas.
  `/activity [last]` (ver ahora), `/weeklysummary [on|off|tz <zona>|hour <h>]` (configurar). **Activado por defecto** en todos los grupos.
- **Settings**: `/settings` en un grupo lleva a un panel privado con botones; en privado lista los grupos donde eres administrador.
  Cada pulsación comprueba en Telegram que sigues siendo administrador de ese grupo. Cubre módulos, bienvenida/despedida, anti-flood,
  warns, blacklist, resumen semanal y reglas. Las cachés se invalidan al instante.
- **Pruebas integrales**: reinicio sobre una base de datos real en disco (grupos, ajustes, triggers, warns, bio, AFK, estadísticas y
  actividad sobreviven), independencia entre grupos, y un mensaje normal con cachés calientes **no hace ninguna consulta a la BD**.
- **Optimización**: cachés con TTL por grupo (flood, blacklist, triggers, federación, actividad), contadores en memoria con volcado cada 30 s
  y al apagar, límites de uso por usuario en comandos con APIs externas.
- **Despliegue**: `docs/DEPLOY.md`, `deploy/megu.service`, `scripts/backup.sh` (probado con SQLite; retención de 14 copias verificada).
- Corregido durante la etapa: un botón antiguo pulsado ya no marca como «presente» a un grupo del que Megu fue expulsada.

## Etapa 8 — módulos de la Megu original que faltaban (hecha, salvo Extras y NSFW)

- **Libres** (`/free`, `/unfree`, `/frees`): usuarios exentos de anti-flood, lista negra y bloqueos; tabla `free_users` (migración `0004`).
- **Bloqueos** (`/block`, `/unblock`, `/blocks`): 15 tipos de contenido (sticker, gif, foto, vídeo, voz, audio, archivo, vídeo circular, enlace,
  reenviado, contacto, ubicación, encuesta, juego, inline) con nombres en español e inglés; borra también ediciones; exentos admins y libres;
  los reenvíos automáticos del canal vinculado nunca se borran.
- **Desactivados** (`/disable /enable /disabled /disabledel`): apaga comandos concretos para usuarios (admins exentos); acepta alias; no se pueden
  desactivar `/start /help /about /settings` ni los propios comandos de gestión; opción de borrar el mensaje.
- **Conexiones** (`/connect /disconnect /connection`): el administrador se conecta a un grupo y sus comandos de grupo escritos en privado se ejecutan
  sobre él (los permisos se comprueban en Telegram en cada comando; las respuestas van al privado). En privado no se puede «responder» a mensajes:
  hay que señalar a las personas con ID o @usuario. `/warn`, `/report`, `/clearall` y `/rmalltriggers` no son conectables (usan botones o respuestas).
- **Canal Log** (`/setlog /unsetlog /logchannel`): copia a un canal el registro de acciones (`admin_logs`), agrupado cada 30 s; solo el propietario del grupo
  lo vincula y debe ser administrador del canal; solo envía lo posterior al vínculo; si pierde acceso al canal lo desvincula y avisa.
- **Cleaner** (`/cleaner /cleancommands /cleanbluetext /cleanignore /cleanunignore`): borra comandos de Megu tras ejecutarlos y, opcionalmente, «texto azul»
  (comandos `/xxx` desconocidos de usuarios no administradores, con lista de ignorados por si hay otros bots).
- **Eliminación** (`/autodelete <tiempo> [todo|multimedia] | off`): borra los mensajes pasados 5 min–46 h. **Límite de Telegram verificado en su documentación:**
  solo se pueden borrar mensajes de menos de 48 h. Se guarda solo ID y hora (tabla `tracked_messages`, migración `0005`); se conserva el mensaje fijado
  (que sale de la cola y ya no se borra aunque se desfije); no borra los mensajes que envía Megu.
- Corregido en esta etapa: en modo conectado, `/rules`, notas, vista previa de bienvenida y aviso de `/purge` se enviaban al grupo en vez de al privado.
- **Anti-Spam** (`/antispam /antispamset /antispammode`): apagado hasta `/antispam on`; detecta mensajes idénticos repetidos (60 s), menciones masivas,
  enlaces de invitación a otros grupos y enlaces de recién llegados (según `ChatMember.first_seen`, es decir, desde que Megu vio al miembro por primera vez);
  borra y, según el modo, advierte o sanciona; admins y Libres exentos.
- **BL-Stickers** (`/blsticker /unblsticker /blstickers /blstickermode`): lista negra de packs (o stickers sueltos) con las mismas acciones que Anti-Spam.
- **Traductor** (`/tr`, alias `/translate`, `/trlangs`): MyMemory (gratis; documentado: ~5.000 caracteres/día anónimo, ~50.000 con `TRANSLATE_EMAIL`, máx. 500 bytes por consulta,
  por eso se trocea) o, si defines `LIBRETRANSLATE_URL`, tu propio servidor LibreTranslate (formato de petición de su documentación; **no probado en vivo**).
  Máx. 1000 caracteres por petición, pausa de 5 s por usuario, caché de 10 min.
- Faltan por definir: **Extras** y **NSFW** (el nombre no dice qué hacían).
- Ninguno de los módulos de esta etapa tiene pantalla en `/settings` (se configuran por comandos).

Pruebas: `python -m pytest` → 319 pruebas.

## Etapa 9 — Nombres y menú como la Megu original

- Títulos de módulo en español como en el original (Saludos, Advertencias, Lista Negra, Reportes, Reglas, Notas, Diversión, Last.FM…) y orden alfabético
  estricto (el mismo orden relativo de la captura; hay una prueba que lo comprueba). `/help <módulo>` sigue aceptando el nombre en inglés, el título y sin acentos.
- El texto de `/help` repite el de la captura: «Echa un vistazo…», «Principales comandos disponibles:», «Todos los comandos pueden usarse con / o !.», «Módulos:».
  Core y Settings no son botones (como en el original); sus comandos salen en «Principales comandos» y en `/help core`.
- Diferencia que se mantiene: el original separa **Bans** y **Muteo** en módulos propios; aquí `/ban /unban /kick /mute /unmute` están dentro de **Admin**.

### Corrección de `/info`

- `/info` ahora muestra **solo datos del usuario**: nombre, @usuario, ID, rol en el grupo, grupos en común con Megu y descripción (la de `/usebio` o, si no hay,
  la de Telegram cuando está disponible: solo si la persona ya habló con Megu en privado). Antes mezclaba datos del bot y del grupo.
- Privacidad: para no revelar la pertenencia a grupos privados, quien consulta solo ve los grupos en los que también está él (los administradores globales ven todos);
  se confirma en Telegram que la persona sigue dentro.
- Las estadísticas globales (tiempo activo, grupos donde está ahora, usuarios, mensajes, módulos) pasaron a **`/stats`** (alias `/botinfo`).

## Limitaciones conocidas
- **Nada de esto se ha probado contra Telegram real**: faltan la prueba de permisos de administrador reales, los límites de tasa de Telegram y
  las APIs externas en vivo. `docs/DEPLOY.md` incluye la lista de comprobación del primer despliegue.
- `/settings` en privado solo lista grupos donde Megu ha visto escribir al usuario (la API no permite saber en qué grupos eres admin);
  desde el grupo, el botón «Abrir ajustes» funciona siempre.
- El panel no edita textos (bienvenida, triggers, notas, reglas): eso sigue siendo por comandos, por ser contenido libre.
- La copia de seguridad con PostgreSQL (`pg_dump`) no se pudo probar en este entorno.
- Federaciones: máx. 5 por propietario (límite propio, no verificado en la original). Los bloqueos nuevos se propagan a la caché de
  cada grupo en ≤ 60 s si el cambio ocurre en otro proceso; en el mismo proceso es inmediato.
- `/whatanime` solo acepta fotos respondidas (no captions de imagen ni vídeos).
- **Biografías**: el encargo solo nombra `/usebio` y `/clearbio`; interpreté `/usebio` como guardar/consultar. Si en la Megu
  original tenía otro significado, hay que ajustarlo.
- AFK es global (un solo estado por usuario en todos los grupos) y cada grupo puede apagar el módulo.
- Los avisos privados de reportes solo llegan a administradores que hayan iniciado a Megu en privado.
- Todo probado con Telegram simulado; falta una prueba en un grupo real (permisos de administrador reales, límites de Telegram).
- `/delacc` solo revisa miembros que Megu ha visto escribir (la API de bots no lista miembros).
- `/welcomemute`: sin expulsión automática si no pulsan el botón.
- Anti-flood cuenta mensajes consecutivos sin ventana de tiempo (como la Megu/Marie clásica, no verificado en la original).
- «Activación individual» de triggers (spec) se interpretó como crear/actualizar/eliminar cada uno; no hay interruptor por trigger.
- Los usuarios "autorizados" exentos del anti-flood son hoy administradores del grupo y del bot; no hay lista de aprobados.
- Sin `/settings` todavía: los módulos se activan por grupo vía repositorio, pero falta el comando (Etapa 7).
- Solo polling (no webhook).

