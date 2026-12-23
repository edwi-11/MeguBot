# Megu 0.1.0 — referencia de comandos

30 módulos · 151 comandos. Todos admiten `/` y `!` (p. ej. `/help` y `!help`).
Generado automáticamente con `python scripts/gen_docs.py`; no lo edites a mano.

## Índice

- [AFK](#afk) — 1 comandos
- [Actividad](#actividad) — 2 comandos
- [Admin](#admin) — 18 comandos
- [Advertencias](#advertencias) — 6 comandos
- [Anime](#anime) — 6 comandos
- [Anti-Flood](#anti-flood) — 3 comandos
- [Anti-Spam](#anti-spam) — 3 comandos
- [BL-Stickers](#bl-stickers) — 4 comandos
- [Biografías](#biografías) — 2 comandos
- [Bloqueos](#bloqueos) — 3 comandos
- [Canal Log](#canal-log) — 3 comandos
- [Cleaner](#cleaner) — 5 comandos
- [Conexiones](#conexiones) — 3 comandos
- [Core](#core) — 7 comandos
- [Desactivados](#desactivados) — 4 comandos
- [Diversión](#diversión) — 11 comandos
- [Eliminación](#eliminación) — 1 comandos
- [Federaciones](#federaciones) — 15 comandos
- [Info](#info) — 2 comandos
- [Last.FM](#last.fm) — 11 comandos
- [Libres](#libres) — 3 comandos
- [Lista Negra](#lista-negra) — 4 comandos
- [Notas](#notas) — 5 comandos
- [Reglas](#reglas) — 3 comandos
- [Reportes](#reportes) — 2 comandos
- [Saludos](#saludos) — 11 comandos
- [Settings](#settings) — 1 comandos
- [Stickers](#stickers) — 6 comandos
- [Traductor](#traductor) — 2 comandos
- [Triggers](#triggers) — 4 comandos

## AFK

Marca tu ausencia con /brb (o escribiendo simplemente brb o afk al inicio del mensaje). Si alguien te menciona o responde mientras estás fuera, Megu avisa (motivo y tiempo, sin repetirse); cuando vuelvas a escribir, anuncia tu regreso y cuánto estuviste ausente. El estado se guarda y sobrevive a reinicios.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/brb` (alias: /afk) | Te marca como ausente (motivo opcional). | Todos los usuarios | `/brb [motivo] · brb [motivo]`<br>`/brb Estoy ocupado.`<br>`!afk comiendo`<br>`brb comiendo` |

## Actividad

Cuenta los mensajes de cada miembro por semana (solo contadores, nunca el contenido; los comandos no cuentan) y publica cada lunes el resumen de la semana anterior con el ranking de miembros. Semana = lunes a domingo en la zona horaria del grupo. Activado por defecto; los administradores pueden apagarlo o cambiar zona y hora. Se conservan 8 semanas.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/activity` (alias: /weekly) | Mensajes por miembro: semana en curso (o la anterior con «last»). | Todos los usuarios · solo grupos | `/activity [last]`<br>`/activity`<br>`/activity last` |
| `/weeklysummary` | Configura el resumen semanal automático (lunes por la mañana). | Administradores del grupo · solo grupos | `/weeklysummary [on|off | tz <zona> | hour <0-23>]`<br>`/weeklysummary off`<br>`/weeklysummary tz America/Managua`<br>`/weeklysummary hour 20` |

## Admin

Herramientas de administración: administradores, mensajes fijados, ajustes del grupo y sanciones. Se comprueban los permisos reales del autor en Telegram. Los comandos de sanción aceptan respuesta, ID, @usuario (si lo conozco) o mención.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/admins` | Lista los administradores del grupo. | Todos los usuarios · solo grupos | `/admins` |
| `/admincache` (alias: /reload) | Actualiza la lista de administradores en caché. | Administradores del grupo · solo grupos | `/admincache` |
| `/promote` | Promociona a un usuario (solo con los derechos que yo tengo). | Administradores del grupo · solo grupos | `/promote [usuario] [título]`<br>`/promote @ana Moderadora`<br>`responde y /promote` |
| `/demote` | Degrada a un administrador que yo promoví. | Administradores del grupo · solo grupos | `/demote [usuario]`<br>`responde y /demote` |
| `/title` | Pone un título personalizado a un administrador. | Administradores del grupo · solo grupos | `/title [usuario] título`<br>`responde y /title Jefa` |
| `/pin` | Fija el mensaje al que respondes (añade «loud» para notificar). | Administradores del grupo · solo grupos | `/pin [loud]`<br>`responde y /pin`<br>`responde y /pin loud` |
| `/unpin` | Desfija el mensaje respondido o el último fijado. | Administradores del grupo · solo grupos | `/unpin` |
| `/unpinall` | Elimina todos los mensajes fijados. | Propietario del grupo · solo grupos | `/unpinall` |
| `/setchattitle` | Cambia el título del grupo. | Administradores del grupo · solo grupos | `/setchattitle título`<br>`/setchattitle Club Megu` |
| `/setchatphoto` | Cambia la foto del grupo (respondiendo a una imagen). | Administradores del grupo · solo grupos | `/setchatphoto`<br>`responde a una foto y /setchatphoto` |
| `/link` | Obtiene el enlace de invitación. | Administradores del grupo · solo grupos | `/link` |
| `/delacc` | Busca (y con «clean» expulsa) cuentas eliminadas entre los miembros que he visto. | Administradores del grupo · solo grupos | `/delacc [clean]`<br>`/delacc`<br>`/delacc clean` |
| `/purge` | Borra mensajes desde el respondido hasta el comando, o los últimos N. | Administradores del grupo · solo grupos | `/purge | /purge N`<br>`responde y /purge`<br>`/purge 20` |
| `/ban` | Bloquea a un usuario (con duración opcional: 5m, 6h, 3d, 1w). | Administradores del grupo · solo grupos | `/ban [usuario] [duración] [motivo]`<br>`responde y /ban spam`<br>`/ban 123456 3d flood` |
| `/unban` | Desbloquea a un usuario. | Administradores del grupo · solo grupos | `/unban [usuario]` |
| `/kick` | Expulsa a un usuario (puede volver a entrar). | Administradores del grupo · solo grupos | `/kick [usuario] [motivo]` |
| `/mute` | Silencia a un usuario (con duración opcional). | Administradores del grupo · solo grupos | `/mute [usuario] [duración] [motivo]`<br>`responde y /mute 1h` |
| `/unmute` | Quita las restricciones a un usuario. | Administradores del grupo · solo grupos | `/unmute [usuario]` |

## Advertencias

Sistema de advertencias por usuario. Al alcanzar el límite (3 por defecto) se aplica la acción configurada y el contador se reinicia. Cada grupo tiene su propia configuración y las acciones quedan registradas.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/warn` | Advierte a un usuario. | Administradores del grupo · solo grupos | `/warn [usuario] [motivo]`<br>`responde y /warn spam`<br>`/warn 123456 insultos` |
| `/unwarn` | Quita la última advertencia de un usuario. | Administradores del grupo · solo grupos | `/unwarn [usuario]` |
| `/warns` (alias: /warnings) | Muestra las advertencias (las tuyas, o las de otro si eres admin). | Todos los usuarios · solo grupos | `/warns [usuario]` |
| `/resetwarns` | Reinicia las advertencias de un usuario. | Administradores del grupo · solo grupos | `/resetwarns [usuario]` |
| `/setwarnlimit` | Fija el límite de advertencias (2-100). | Administradores del grupo · solo grupos | `/setwarnlimit N`<br>`/setwarnlimit 5` |
| `/setwarnmode` | Acción al alcanzar el límite: ban, kick, mute, tban, tmute. | Administradores del grupo · solo grupos | `/setwarnmode <modo> [duración]`<br>`/setwarnmode tmute 1d` |

## Anime

Anime y manga con datos de AniList (sin contenido adulto): búsqueda, personajes, temporadas, emisión actual y próximos episodios. /whatanime identifica el anime de una captura con trace.moe. Las consultas se guardan 10 min en caché y hay una pausa de 3 s entre consultas por usuario.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/anime` (alias: /ani) | Busca un anime. | Todos los usuarios | `/anime <nombre>`<br>`/anime Frieren` |
| `/manga` | Busca un manga. | Todos los usuarios | `/manga <nombre>`<br>`/manga Berserk` |
| `/character` (alias: /char) | Busca un personaje. | Todos los usuarios | `/character <nombre>`<br>`/character Megumin` |
| `/airing` | Anime en emisión, o el próximo episodio de uno concreto. | Todos los usuarios | `/airing [nombre]`<br>`/airing`<br>`/airing One Piece` |
| `/season` | Anime de una temporada (por defecto, la actual). | Todos los usuarios | `/season [invierno|primavera|verano|otoño] [año]`<br>`/season`<br>`/season otoño 2024` |
| `/whatanime` (alias: /trace) | Identifica el anime de una captura (responde a una foto). | Todos los usuarios | `/whatanime`<br>`responde a una captura y /whatanime` |

## Anti-Flood

Sanciona automáticamente a quien envía demasiados mensajes seguidos. Ignora a otros bots y exime a administradores y administradores globales.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/flood` | Muestra la configuración anti-flood. | Todos los usuarios · solo grupos | `/flood` |
| `/setflood` | Fija cuántos mensajes seguidos activan la acción (0/off desactiva). | Administradores del grupo · solo grupos | `/setflood N | off`<br>`/setflood 7`<br>`/setflood off` |
| `/setfloodmode` | Elige la acción: ban, kick, mute, tban o tmute (con duración). | Administradores del grupo · solo grupos | `/setfloodmode <modo> [duración]`<br>`/setfloodmode mute`<br>`/setfloodmode tban 3d` |

## Anti-Spam

Detecta spam típico y borra el mensaje (opcionalmente también advierte o sanciona): mensajes idénticos repetidos en 60 s, menciones masivas, enlaces de invitación a otros grupos y enlaces de miembros recién llegados. Apagado hasta que un administrador usa /antispam on. Administradores y usuarios Libres están exentos. (Nombre tomado de la Megu original; comportamiento INFERIDO.)

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/antispam` | Muestra o activa/desactiva el anti-spam. | Administradores del grupo · solo grupos | `/antispam [on|off]`<br>`/antispam on` |
| `/antispamset` | Ajusta una detección (dup, mentions, newlinks, invites). | Administradores del grupo · solo grupos | `/antispamset <opción> <valor|off>`<br>`/antispamset dup 4`<br>`/antispamset newlinks 30`<br>`/antispamset invites off` |
| `/antispammode` | Acción ante spam: delete, warn, kick, mute, ban, tmute, tban. | Administradores del grupo · solo grupos | `/antispammode <modo> [duración]`<br>`/antispammode delete`<br>`/antispammode tmute 1h` |

## BL-Stickers

Lista negra de stickers: responde a un sticker con /blsticker para prohibir todo su pack (o «uno» para solo ese sticker). Los mensajes con stickers prohibidos se borran y opcionalmente se advierte o sanciona. Administradores y usuarios Libres están exentos. (Nombre tomado de la Megu original; comportamiento INFERIDO.)

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/blsticker` | Prohíbe un pack de stickers (o un sticker concreto). | Administradores del grupo · solo grupos | `/blsticker [uno] | /blsticker <pack>`<br>`responde a un sticker y /blsticker`<br>`responde y /blsticker uno`<br>`/blsticker HotCherry` |
| `/unblsticker` | Quita un pack o sticker de la lista negra. | Administradores del grupo · solo grupos | `/unblsticker [uno] | /unblsticker <pack>` |
| `/blstickers` | Lista los stickers prohibidos. | Todos los usuarios · solo grupos | `/blstickers` |
| `/blstickermode` | Acción ante un sticker prohibido. | Administradores del grupo · solo grupos | `/blstickermode <modo> [duración]`<br>`/blstickermode warn`<br>`/blstickermode tmute 1h` |

## Biografías

Biografía corta (máx. 300 caracteres) asociada a un usuario. Se guarda quién la creó y cuándo. Cualquiera escribe la suya; escribir o borrar la de otra persona requiere ser administrador. También aparece en /info.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/usebio` (alias: /bio) | Guarda tu biografía; sin texto, muestra la tuya o la del usuario respondido. | Todos los usuarios | `/usebio [texto] (respondiendo: la de ese usuario)`<br>`/usebio Fan del anime y del café`<br>`responde a alguien y /usebio` |
| `/clearbio` | Borra tu biografía (o la del usuario respondido, si eres admin). | Todos los usuarios | `/clearbio`<br>`/clearbio`<br>`responde y /clearbio` |

## Bloqueos

Impide tipos de contenido en el grupo: stickers, GIF, fotos, vídeos, notas de voz, audios, archivos, vídeos circulares, enlaces, reenviados, contactos, ubicaciones, encuestas, juegos y mensajes inline. Los mensajes bloqueados se borran (también si se editan para añadirlo). Administradores y usuarios Libres están exentos. (Nombre y /block tomados de la Megu original; comportamiento exacto INFERIDO.)

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/block` | Bloquea uno o varios tipos de contenido. | Administradores del grupo · solo grupos | `/block <tipo>…`<br>`/block sticker gif`<br>`/block enlaces reenviados` |
| `/unblock` | Desbloquea tipos de contenido (o «todo»). | Administradores del grupo · solo grupos | `/unblock <tipo>… | todo`<br>`/unblock sticker`<br>`/unblock todo` |
| `/blocks` (alias: /blocklist) | Muestra qué tipos de contenido están bloqueados. | Todos los usuarios · solo grupos | `/blocks` |

## Canal Log

Envía a un canal el registro de acciones de moderación del grupo (bans, silencios, advertencias, borrados por lista negra y bloqueos, cambios de ajustes…) agrupadas cada 30 s. Solo el propietario del grupo vincula el canal y quien lo vincula debe ser administrador del canal. Solo se envía lo ocurrido después de vincularlo. (Nombre tomado de la Megu original; comportamiento INFERIDO.)

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/setlog` | Vincula un canal como registro del grupo. | Propietario del grupo · solo grupos | `/setlog <ID o @canal> | responde a un reenvío del canal`<br>`/setlog -1001234567890`<br>`responde a un mensaje reenviado del canal y /setlog` |
| `/unsetlog` | Desvincula el canal de registro. | Propietario del grupo · solo grupos | `/unsetlog` |
| `/logchannel` | Muestra el canal de registro. | Administradores del grupo · solo grupos | `/logchannel` |

## Cleaner

Mantiene limpio el grupo: /cleancommands borra los mensajes de comandos de Megu después de ejecutarlos y /cleanbluetext borra comandos desconocidos («texto azul») de usuarios no administradores, salvo los de la lista de ignorados (por si hay otros bots). Para los mensajes de servicio existe /cleanservice. (Nombre tomado de la Megu original; comportamiento INFERIDO.)

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/cleaner` | Estado de la limpieza automática. | Administradores del grupo · solo grupos | `/cleaner` |
| `/cleancommands` | Borra los comandos de Megu tras ejecutarlos. | Administradores del grupo · solo grupos | `/cleancommands [on|off]`<br>`/cleancommands on` |
| `/cleanbluetext` | Borra comandos desconocidos de usuarios. | Administradores del grupo · solo grupos | `/cleanbluetext [on|off]`<br>`/cleanbluetext on` |
| `/cleanignore` | Excluye comandos de la limpieza de texto azul. | Administradores del grupo · solo grupos | `/cleanignore <comando>…`<br>`/cleanignore rank` |
| `/cleanunignore` | Quita comandos de la lista de ignorados. | Administradores del grupo · solo grupos | `/cleanunignore <comando>…` |

## Conexiones

Administra un grupo desde tu chat privado con Megu: conéctate con /connect y tus comandos de grupo (/addblacklist, /setrules, /free, /block, /settrigger…) se aplicarán allí; las respuestas llegan a tu privado. Los permisos se comprueban en Telegram en cada comando. Para señalar personas usa su ID o @usuario. (Nombre tomado de la Megu original; comportamiento INFERIDO.)

_Módulo esencial: no se puede desactivar por grupo._

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/connect` | Te conecta a un grupo para administrarlo desde el privado. | Todos los usuarios | `/connect [ID o @grupo]`<br>`/connect (en el grupo)`<br>`/connect -1001234567890 (en privado)` |
| `/disconnect` | Termina tu conexión. | Todos los usuarios · solo privado | `/disconnect` |
| `/connection` | Muestra a qué grupo estás conectado. | Todos los usuarios · solo privado | `/connection` |

## Core

Núcleo de Megu: inicio, ayuda, información y gestión de módulos.

_Módulo esencial: no se puede desactivar por grupo._

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/start` | Mensaje de bienvenida e información inicial. | Todos los usuarios | `/start`<br>`/start` |
| `/help` | Ayuda general o documentación de un módulo. | Todos los usuarios | `/help [módulo]`<br>`/help`<br>`/help admin`<br>`!help notes` |
| `/about` | Información sobre Megu, versión y enlaces. | Todos los usuarios | `/about`<br>`/about` |
| `/id` | Muestra los IDs de usuario, chat y mensaje. | Todos los usuarios | `/id (respondiendo a un mensaje: su autor)`<br>`/id`<br>`responde a un mensaje con /id` |
| `/modules` (alias: /listmodules) | Lista los módulos disponibles y cuáles están cargados. | Administradores globales del bot | `/modules`<br>`/modules` |
| `/load` | Carga un módulo en caliente. | Propietario del bot | `/load módulo`<br>`/load anime` |
| `/unload` | Descarga un módulo en caliente. | Propietario del bot | `/unload módulo`<br>`/unload anime` |

## Desactivados

Apaga comandos concretos en un grupo para los usuarios normales (los administradores siguen pudiendo usarlos). Sirve para evitar spam de comandos como /hug o /anime. Opcionalmente se borra el mensaje del comando. No se pueden desactivar /start, /help, /about, /settings ni los propios comandos de gestión. (Nombre tomado de la Megu original; comportamiento INFERIDO.)

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/disable` | Desactiva comandos para los usuarios del grupo. | Administradores del grupo · solo grupos | `/disable <comando>…`<br>`/disable hug slap` |
| `/enable` | Vuelve a activar comandos (o «todo»). | Administradores del grupo · solo grupos | `/enable <comando>… | todo` |
| `/disabled` | Lista los comandos desactivados. | Administradores del grupo · solo grupos | `/disabled` |
| `/disabledel` | Borrar o no el mensaje cuando alguien usa un comando desactivado. | Administradores del grupo · solo grupos | `/disabledel on|off` |

## Diversión

Juegos y diversión (implementaciones NUEVAS, no son comandos documentados de la Megu original): dados de Telegram, azar, interacciones sociales y modo inline (@bot dado, @bot 2d6, @bot pizza | sushi; requiere activar el modo inline en @BotFather). Pausa de 2 s por usuario.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/dice` (alias: /dado) | Lanza un dado animado de Telegram (dado, dardo, basket, futbol, bolos, slots). | Todos los usuarios | `/dice [juego]`<br>`/dice`<br>`/dice dardo`<br>`/dice slots` |
| `/roll` | Tira dados de rol. | Todos los usuarios | `/roll [NdM[+K]]`<br>`/roll 2d6+3`<br>`/roll d20` |
| `/flip` (alias: /moneda) | Lanza una moneda. | Todos los usuarios | `/flip` |
| `/8ball` | La bola 8 mágica responde. | Todos los usuarios | `/8ball <pregunta>`<br>`/8ball ¿Lloverá?` |
| `/choose` (alias: /elegir) | Elige entre varias opciones. | Todos los usuarios | `/choose a | b | c`<br>`/choose pizza | sushi` |
| `/rps` | Piedra, papel o tijera contra Megu. | Todos los usuarios | `/rps` |
| `/hug` | Abraza a alguien. | Todos los usuarios | `/hug [usuario]`<br>`responde y /hug` |
| `/pat` | Acaricia a alguien. | Todos los usuarios | `/pat [usuario]` |
| `/slap` | Da un manotazo (de broma). | Todos los usuarios | `/slap [usuario]` |
| `/poke` | Pica a alguien. | Todos los usuarios | `/poke [usuario]` |
| `/highfive` | Choca los cinco. | Todos los usuarios | `/highfive [usuario]` |

## Eliminación

Borra automáticamente los mensajes del grupo pasado un tiempo (de 5 min a 46 h; Telegram no permite borrar mensajes de 48 h o más), con opción de borrar solo multimedia. Se conserva el mensaje fijado. Solo se guardan el ID y la hora de cada mensaje, nunca su contenido, y solo mientras esperan su turno. Megu necesita el permiso «Eliminar mensajes». Los mensajes que Megu envía no se borran. (Nombre tomado de la Megu original; comportamiento INFERIDO.)

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/autodelete` | Activa, consulta o apaga el borrado automático. | Administradores del grupo · solo grupos | `/autodelete [<tiempo> [todo|multimedia] | off]`<br>`/autodelete`<br>`/autodelete 24h`<br>`/autodelete 6h multimedia`<br>`/autodelete off` |

## Federaciones

Una federación es una lista de bloqueos compartida: su propietario y administradores bloquean a un usuario una vez y se aplica en todos los grupos que **aceptaron** unirse (el propietario de cada grupo usa /joinfed). Los bloqueos nunca se aplican en grupos que no pertenezcan a la federación. Quien esté bloqueado y entre o hable en un grupo federado es expulsado. Los comandos admiten el ID de la federación como primer argumento; en un grupo federado se usa la federación del grupo.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/newfed` | Crea una federación (máx. 5 por persona). | Todos los usuarios | `/newfed <nombre>`<br>`/newfed Anime ES` |
| `/delfed` | Elimina una federación (solo su propietario). | Todos los usuarios | `/delfed <ID>` |
| `/renamefed` | Cambia el nombre de la federación. | Todos los usuarios | `/renamefed [ID] <nombre>` |
| `/fedinfo` | Datos de una federación. | Todos los usuarios | `/fedinfo [ID]` |
| `/joinfed` | Une este grupo a una federación. | Propietario del grupo · solo grupos | `/joinfed <ID>` |
| `/leavefed` | Saca este grupo de su federación. | Propietario del grupo · solo grupos | `/leavefed` |
| `/chatfed` | Muestra la federación de este grupo. | Todos los usuarios · solo grupos | `/chatfed` |
| `/fpromote` | Nombra administrador de la federación (solo propietario). | Todos los usuarios | `/fpromote [ID] <usuario>`<br>`responde y /fpromote` |
| `/fdemote` | Quita a un administrador de la federación. | Todos los usuarios | `/fdemote [ID] <usuario>` |
| `/fedadmins` | Lista los administradores de la federación. | Todos los usuarios | `/fedadmins [ID]` |
| `/fedchats` | Lista los grupos de la federación. | Todos los usuarios | `/fedchats [ID]` |
| `/fban` (alias: /fedban) | Bloquea a un usuario en todos los grupos de la federación. | Todos los usuarios | `/fban [ID] <usuario> [motivo]`<br>`responde y /fban spam masivo` |
| `/unfban` (alias: /unfedban) | Desbloquea a un usuario de la federación. | Todos los usuarios | `/unfban [ID] <usuario>` |
| `/fbanlist` | Lista los usuarios bloqueados (como archivo si son muchos). | Todos los usuarios | `/fbanlist [ID]` |
| `/fedstat` | Consulta si un usuario está bloqueado en la federación de este grupo. | Todos los usuarios · solo grupos | `/fedstat [usuario]` |

## Info

/info muestra los datos de una persona (la tuya, o la del mensaje al que respondes / ID indicado): nombre, @usuario, ID, su rol en el grupo, la cantidad de grupos donde está junto a Megu y su descripción (la biografía de /usebio o, si no hay, la de Telegram cuando está disponible). /stats muestra las estadísticas globales de Megu: tiempo activo, grupos donde está ahora, usuarios, mensajes y módulos; se guardan y no se pierden al reiniciar.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/info` | Información de un usuario. | Todos los usuarios | `/info [usuario]`<br>`/info`<br>`responde a alguien y /info`<br>`/info 123456` |
| `/stats` (alias: /botinfo) | Estadísticas globales de Megu. | Todos los usuarios | `/stats` |

## Last.FM

Consultas de Last.fm (solo lectura; Megu no registra scrobbles por ti): vincula tu cuenta con /setuser y consulta lo que escuchas, tus tops, tus scrobbles y datos de canciones, artistas y álbumes. Con respuesta a otra persona, usa la cuenta que ella haya vinculado. Periodos: 7d, 1m, 3m, 6m, 1y, total. Requiere que el administrador del bot configure LASTFM_API_KEY.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/setuser` (alias: /lfmuser) | Vincula tu cuenta de Last.fm. | Todos los usuarios | `/setuser <usuario>`<br>`/setuser rj` |
| `/unsetuser` | Desvincula tu cuenta de Last.fm. | Todos los usuarios | `/unsetuser` |
| `/np` (alias: /nowplaying, /lastfm) | Lo que estás escuchando (o la última canción). | Todos los usuarios | `/np`<br>`/np`<br>`responde a alguien y /np` |
| `/recent` | Tus últimas 10 canciones. | Todos los usuarios | `/recent` |
| `/topartists` | Tus artistas más escuchados. | Todos los usuarios | `/topartists [periodo]`<br>`/topartists 1m` |
| `/toptracks` | Tus canciones más escuchadas. | Todos los usuarios | `/toptracks [periodo]` |
| `/topalbums` | Tus álbumes más escuchados. | Todos los usuarios | `/topalbums [periodo]` |
| `/scrobbles` | Total de scrobbles de tu cuenta. | Todos los usuarios | `/scrobbles` |
| `/track` | Información de una canción. | Todos los usuarios | `/track artista - canción`<br>`/track Daft Punk - One More Time` |
| `/artist` | Información de un artista. | Todos los usuarios | `/artist nombre`<br>`/artist Daft Punk` |
| `/album` | Información de un álbum. | Todos los usuarios | `/album artista - álbum`<br>`/album Daft Punk - Discovery` |

## Libres

Lista de usuarios de confianza por grupo. Un usuario libre queda exento de Anti-Flood, Lista Negra y Bloqueos (los administradores ya lo están siempre). No impide sanciones manuales como /ban o /warn. Máx. 200 por grupo. (Nombre del módulo y de /free tomados de la Megu original; el comportamiento exacto es INFERIDO.)

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/free` | Hace libre a un usuario (exento de las restricciones automáticas). | Administradores del grupo · solo grupos | `/free [usuario]`<br>`responde y /free`<br>`/free 123456` |
| `/unfree` | Quita a un usuario de la lista de libres. | Administradores del grupo · solo grupos | `/unfree [usuario]` |
| `/frees` (alias: /freelist) | Lista los usuarios libres del grupo. | Administradores del grupo · solo grupos | `/frees` |

## Lista Negra

Palabras y frases prohibidas. El mensaje se borra (también si se edita) y opcionalmente se advierte o sanciona al autor. Los administradores están exentos y cada acción queda registrada.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/blacklist` | Lista las palabras prohibidas y la acción configurada. | Todos los usuarios · solo grupos | `/blacklist` |
| `/addblacklist` | Añade palabras o frases (entre comillas) a la blacklist. | Administradores del grupo · solo grupos | `/addblacklist palabra "frase completa" ...`<br>`/addblacklist spam "compra ya"` |
| `/unblacklist` (alias: /rmblacklist) | Quita palabras o frases de la blacklist. | Administradores del grupo · solo grupos | `/unblacklist palabra "frase completa" ...`<br>`/unblacklist spam` |
| `/blacklistmode` | Acción ante una coincidencia: delete, warn, ban, kick, mute, tban, tmute. | Administradores del grupo · solo grupos | `/blacklistmode <modo> [duración]`<br>`/blacklistmode warn`<br>`/blacklistmode tmute 1h` |

## Notas

Notas y mensajes guardados por grupo: texto, Markdown, botones, imágenes, GIF, vídeos, stickers y notas de voz. Se recuperan con /get nombre o escribiendo #nombre.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/save` (alias: /note) | Guarda una nota (texto o mensaje respondido). | Administradores del grupo · solo grupos | `/save <nombre> <contenido>`<br>`/save reglas No spam.`<br>`responde a una imagen y /save logo` |
| `/get` | Muestra una nota («noformat» enseña el texto sin formato). | Todos los usuarios · solo grupos | `/get <nombre> [noformat]`<br>`/get reglas`<br>`#reglas` |
| `/notes` (alias: /saved) | Lista las notas del grupo. | Todos los usuarios · solo grupos | `/notes` |
| `/clear` | Elimina una nota. | Administradores del grupo · solo grupos | `/clear <nombre>`<br>`/clear reglas` |
| `/clearall` | Elimina todas las notas (pide confirmación). | Propietario del grupo · solo grupos | `/clearall` |

## Reglas

Reglas del grupo con Markdown, enlaces y botones. Cada grupo tiene las suyas; solo los administradores pueden cambiarlas. También se abren por privado con el enlace t.me/<bot>?start=rules_<id del grupo>.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/rules` | Muestra las reglas del grupo. | Todos los usuarios · solo grupos | `/rules` |
| `/setrules` | Define las reglas (texto o mensaje respondido). | Administradores del grupo · solo grupos | `/setrules <texto>`<br>`/setrules 1. Respeto 2. Sin spam [Canal](buttonurl://t.me/micanal)` |
| `/clearrules` | Elimina las reglas. | Administradores del grupo · solo grupos | `/clearrules` |

## Reportes

Avisa a los administradores de un mensaje o usuario problemático: responde al mensaje con /report (o escribe @admin). Se avisa en el grupo, por privado a los administradores que ya hablaron con Megu y se incluye enlace al mensaje. Los administradores gestionan cada reporte con botones. Anti-abuso: un reporte por mensaje y usuario cada 24 h, máx. 5 por hora; no se puede reportar a administradores.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/report` | Reporta el mensaje al que respondes. | Todos los usuarios · solo grupos | `/report [motivo]`<br>`responde y /report spam`<br>`responde y @admin publicidad` |
| `/reports` | Lista los reportes abiertos o activa/desactiva el sistema. | Administradores del grupo · solo grupos | `/reports [on|off]`<br>`/reports`<br>`/reports off` |

## Saludos

Bienvenida y despedida personalizables (texto, Markdown, botones, imágenes, GIF, vídeos, stickers y notas de voz), limpieza de mensajes y silencio de nuevos miembros. Configuración independiente por grupo.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/welcome` | Muestra o activa/desactiva la bienvenida. | Administradores del grupo · solo grupos | `/welcome [on|off|noformat]`<br>`/welcome`<br>`/welcome off` |
| `/goodbye` | Muestra o activa/desactiva la despedida (desactivada por defecto). | Administradores del grupo · solo grupos | `/goodbye [on|off|noformat]`<br>`/goodbye on` |
| `/setwelcome` | Define la bienvenida (texto o multimedia respondida). | Administradores del grupo · solo grupos | `/setwelcome <texto> | respondiendo a un mensaje`<br>`/setwelcome ¡Hola {first}!`<br>`responde a un GIF y /setwelcome Hola {mention}` |
| `/setgoodbye` | Define la despedida. | Administradores del grupo · solo grupos | `/setgoodbye <texto> | respondiendo`<br>`/setgoodbye Adiós {first}` |
| `/resetwelcome` | Restablece la bienvenida por defecto. | Administradores del grupo · solo grupos | `/resetwelcome` |
| `/resetgoodbye` | Restablece la despedida por defecto. | Administradores del grupo · solo grupos | `/resetgoodbye` |
| `/cleanwelcome` | Borra la bienvenida anterior al enviar una nueva. | Administradores del grupo · solo grupos | `/cleanwelcome [on|off]`<br>`/cleanwelcome on` |
| `/cleanservice` | Borra mensajes de servicio (entradas, salidas, cambios de título/foto, fijados). | Administradores del grupo · solo grupos | `/cleanservice [on|off]`<br>`/cleanservice on` |
| `/welcomemute` | Silencia a los nuevos miembros hasta que pulsen un botón. | Administradores del grupo · solo grupos | `/welcomemute [off|button]`<br>`/welcomemute button` |
| `/welcomehelp` | Ayuda sobre variables, formato y botones. | Todos los usuarios | `/welcomehelp` |
| `/welcomemutehelp` | Ayuda sobre el silencio de nuevos miembros. | Todos los usuarios | `/welcomemutehelp` |

## Settings

Panel de ajustes con botones. En un grupo, /settings te lleva a tu chat privado con Megu; en privado lista los grupos donde eres administrador. Permite activar/desactivar módulos y configurar bienvenida y despedida, anti-flood, advertencias, blacklist, resumen semanal y reglas. Cada pulsación comprueba en Telegram que sigues siendo administrador de ese grupo.

_Módulo esencial: no se puede desactivar por grupo._

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/settings` | Ajustes de los módulos. En un grupo te redirige al privado con los ajustes de ese chat; en privado lista tus grupos. | Todos los usuarios | `/settings`<br>`/settings` |

## Stickers

Herramientas de stickers. Aviso: Telegram no permite a los bots buscar packs por tema, así que se usan packs de nombre conocido (el de un sticker respondido o un enlace t.me/addstickers/…). Búsqueda por emoji dentro de un pack incluida.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/kang` | Guarda un sticker en tu kang pack (respondiendo a él). | Todos los usuarios | `/kang [emoji]`<br>`responde a un sticker y /kang`<br>`responde a un sticker y /kang 🔥` |
| `/steal` | Guarda un sticker en tu steal pack (respondiendo a él). | Todos los usuarios | `/steal [emoji]`<br>`responde a un sticker y /steal` |
| `/stickerid` | ID, emoji y pack de un sticker (respondiendo a él). | Todos los usuarios | `/stickerid`<br>`responde a un sticker y /stickerid` |
| `/getsticker` | Descarga el archivo original de un sticker. | Todos los usuarios | `/getsticker`<br>`responde a un sticker y /getsticker` |
| `/stickerpack` | Información de un pack. | Todos los usuarios | `/stickerpack [pack]`<br>`/stickerpack HotCherry`<br>`responde a un sticker y /stickerpack` |
| `/sticker` | Envía un sticker de un pack (aleatorio, por emoji o por número). | Todos los usuarios | `/sticker <pack> [emoji|n]`<br>`/sticker HotCherry`<br>`/sticker HotCherry 😂`<br>`/sticker HotCherry 3` |

## Traductor

Traduce texto a otro idioma detectando el idioma de origen. Escribe /tr es hello world, o responde a un mensaje con /tr en. Sin idioma usa el predeterminado del bot. Usa MyMemory (gratis, cuota diaria) o tu propio servidor LibreTranslate; máx. 1000 caracteres y una pausa de 5 s por usuario. (Nombre tomado de la Megu original; comportamiento INFERIDO.)

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/tr` (alias: /translate) | Traduce un texto o el mensaje respondido. | Todos los usuarios | `/tr [idioma] <texto> | responde y /tr [idioma]`<br>`/tr en hola, ¿cómo estás?`<br>`responde a un mensaje y /tr español` |
| `/trlangs` | Lista los idiomas disponibles. | Todos los usuarios | `/trlangs` |

## Triggers

Respuestas automáticas a palabras o frases. Soportan Markdown, botones, variables y cualquier multimedia (imagen, GIF, vídeo, sticker, nota de voz). Máx. 1 respuesta por mensaje y pausa de 5 s por trigger para evitar spam; nunca responden a bots.

| Comando | Descripción | Permisos | Sintaxis / ejemplos |
|---|---|---|---|
| `/triggers` | Lista los triggers activos del grupo. | Todos los usuarios · solo grupos | `/triggers` |
| `/settrigger` | Crea o actualiza un trigger (texto o multimedia respondida). | Administradores del grupo · solo grupos | `/settrigger <palabra | "frase"> <respuesta>`<br>`/settrigger "Hola Megu" ¡Hola {first}! ¿Cómo estás?`<br>`responde a un GIF y /settrigger risa` |
| `/deltrigger` | Elimina un trigger. | Administradores del grupo · solo grupos | `/deltrigger <palabra | "frase">`<br>`/deltrigger "Hola Megu"` |
| `/rmalltriggers` | Elimina todos los triggers (pide confirmación). | Propietario del grupo · solo grupos | `/rmalltriggers` |
