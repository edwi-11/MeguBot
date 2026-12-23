# Despliegue de Megu en un VPS Linux

Probado solo en desarrollo (Python 3.12, SQLite, Telegram simulado). Sigue la lista de comprobación del final en tu primer despliegue real.

## 1. Requisitos
- Ubuntu 22.04/24.04 (o similar), Python 3.11+, acceso `sudo`.
- Un token de [@BotFather](https://t.me/BotFather) y tu ID numérico de Telegram (`OWNER_ID`).
- PostgreSQL 14+ (recomendado en producción; SQLite sirve para pruebas).

## 2. Instalación
```bash
sudo adduser --system --group --home /opt/megu megu
sudo -u megu git clone <tu-repo> /opt/megu        # o copia/descomprime megu.zip en /opt/megu
cd /opt/megu
sudo -u megu python3 -m venv .venv
sudo -u megu .venv/bin/pip install -r requirements.txt
sudo -u megu cp .env.example .env && sudo -u megu chmod 600 .env
sudo -u megu nano .env          # BOT_TOKEN, OWNER_ID, DATABASE_URL, DEFAULT_TIMEZONE, LASTFM_API_KEY…
```

## 3. Base de datos (PostgreSQL)
```bash
sudo -u postgres psql -c "CREATE USER megu WITH PASSWORD 'cambia-esto';"
sudo -u postgres psql -c "CREATE DATABASE megu OWNER megu;"
# En .env:  DATABASE_URL=postgresql://megu:cambia-esto@localhost:5432/megu   (AUTO_CREATE_TABLES vacío = usa Alembic)
sudo -u megu .venv/bin/alembic upgrade head
```
Megu convierte la URL al driver asíncrono (`asyncpg`) por sí sola. Las migraciones se aplican también al arrancar el servicio.

## 4. Servicio systemd
```bash
sudo cp deploy/megu.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now megu
journalctl -u megu -f            # logs en vivo (además de /opt/megu/logs/megu.log, rotativo 5 MB × 5)
```
`systemctl stop megu` envía SIGTERM: Megu vuelca los contadores pendientes (mensajes, actividad) antes de salir.

## 5. Configuración en Telegram (imprescindible)
1. **@BotFather → /setprivacy → Disable.** Con la privacidad activada Telegram solo entrega comandos y menciones: triggers, anti-flood, blacklist, AFK y actividad no verían el resto de mensajes. (Alternativa: hacer administradora a Megu en cada grupo.)
2. **@BotFather → /setinline** (opcional) para el modo inline del módulo Fun.
3. **@BotFather → /setcommands** (opcional): puedes pegar la lista de `docs/COMANDOS.md`.
4. En cada grupo, nombra a Megu **administradora** con: eliminar mensajes, bloquear usuarios, fijar mensajes, invitar por enlace y cambiar información (según los módulos que uses). Sin esos permisos Megu avisa de qué le falta, no falla en silencio.
5. **Eliminación** necesita el permiso «Eliminar mensajes»; **Canal Log** necesita que Megu sea administradora del canal con permiso de publicar.
6. Para recibir avisos privados de reportes, cada administrador debe iniciar una conversación con Megu (`/start`).

## 6. Copias de seguridad
```bash
sudo -u megu /opt/megu/scripts/backup.sh /opt/megu/backups        # prueba manual
sudo -u megu crontab -e
# 0 4 * * *  /opt/megu/scripts/backup.sh /opt/megu/backups >> /opt/megu/logs/backup.log 2>&1
```
Conserva las 14 últimas. **Restaurar:** PostgreSQL → `gunzip -c megu-AAAAMMDD-HHMMSS.sql.gz | psql "$DATABASE_URL"`; SQLite → para el servicio y copia el `.db` sobre `megu.db`. Copia también `backups/` fuera del servidor.

## 7. Actualizar
```bash
cd /opt/megu && sudo -u megu git pull          # o sustituye los archivos
sudo -u megu .venv/bin/pip install -r requirements.txt
sudo -u megu scripts/backup.sh backups
sudo systemctl restart megu                     # aplica las migraciones al arrancar
```

## 8. Lista de comprobación del primer despliegue real
- [ ] `journalctl -u megu` muestra «Megu iniciada como @…» sin errores.
- [ ] En un grupo de pruebas: `/help`, `/id`, `/info`, `brb`, `/settings` (te lleva al privado).
- [ ] Con Megu como administradora: `/ban` y `/unban` sobre una cuenta de prueba, `/purge`, `/pin`.
- [ ] `/setflood 3` y escribir 3 mensajes seguidos con una cuenta no administradora.
- [ ] `/setwelcome` con una imagen y entrar con otra cuenta.
- [ ] `/anime Frieren` y, si configuraste la clave, `/setuser` + `/np`.
- [ ] Sacar a Megu del grupo y volver a añadirla: `/info` debe reflejar el número de grupos actual.
- [ ] `systemctl restart megu`: tu estado AFK, triggers y ajustes siguen ahí.

## 9. Operación
- **Límites de Telegram:** Megu es de una sola instancia con *polling*; no ejecutes dos procesos con el mismo token.
- **Rendimiento:** con las cachés calientes un mensaje normal no toca la base de datos (hay una prueba que lo comprueba); los contadores se vuelcan cada 30 s.
- **Privacidad:** de la actividad solo se guardan contadores por miembro y semana (8 semanas); nunca el texto de los mensajes.
- **Seguridad:** el token solo vive en `.env` (permisos 600) y se oculta en los logs.
