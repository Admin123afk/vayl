# Vayl

Web en español para bajar **publicaciones públicas** de TikTok, X e Instagram, para uso personal. El tema oscuro es el de inicio; también hay tema claro. Se puede instalar en el móvil.

Pegas un enlace y Vayl reconoce la plataforma:

| Plataforma | Enlaces | Qué baja |
| --- | --- | --- |
| TikTok | `tiktok.com`, `vm.tiktok.com`, `vt.tiktok.com` | Video **sin la marca de agua**, carrusel de fotos, MP3 |
| X | `x.com` y `twitter.com` `…/status/…` | Fotos en tamaño original, video en la mejor calidad, GIF como MP4 |
| Instagram | `/p/`, `/reel/` y `/tv/` | Fotos, carruseles y reels públicos |

En cualquier plataforma, si hay fotos ves la galería, puedes bajar cada una y también un ZIP. El video, cuando lo hay, sale en un MP4. El audio, en MP3.

El historial y el tema viven en el navegador (`vayl-historial` y `vayl-tema`). Si venías de Nítido, se copian una vez desde `nitido-historial` y `nitido-tema`. No hay cuentas ni contraseña.

La primera forma de desplegarlo es **Render**. En un VPS, el mismo `Dockerfile` va detrás de Caddy.

## Cómo arrancarla en local

Hace falta Python 3.12 y ffmpeg. Redis es opcional: sin `REDIS_URL` la caché, el cupo y las tareas viven en el proceso.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# Debian/Ubuntu: sudo apt install ffmpeg
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Abre [http://127.0.0.1:8000](http://127.0.0.1:8000). `/healthz` responde aunque Redis no esté.

Con Redis en la misma máquina:

```bash
# REDIS_URL=redis://127.0.0.1:6379/0 uvicorn app.main:app --host 127.0.0.1 --port 8000
```

`VAYL_QUEUE` por defecto es `inline`: el proceso web hace la lectura y la descarga en un hilo, y la página pregunta el estado. `rq` solo tiene sentido si hay un worker aparte (`python -m app.worker`) y Redis responde. Si pides `rq` y Redis no está, el trabajo se hace igual en el proceso.

## Render

El archivo `render.yaml` es un Blueprint:

- un **Web Service** Docker en el plan gratis, health check en `/healthz`, que lee `PORT`;
- un **Key Value** (Redis) en el plan gratis, conectado con `REDIS_URL`;
- `VAYL_QUEUE=inline` y `WEB_CONCURRENCY=1`, para que las tareas corran en ese único proceso.

El plan gratis de Render no incluye un worker de fondo, así que el Blueprint no declara uno. Caddy tampoco: Render ya termina HTTPS.

1. Sube este repo a GitHub.
2. En Render: **New** → **Blueprint** y elige el repo. Render lee `render.yaml`.
3. Confirma el servicio `vayl` y la base `vayl-redis`. `VAYL_SECRET` se genera sola.
4. Cuando el deploy termine, abre la URL `*.onrender.com`. `/healthz` debe decir `"ok": true`. Si Redis respondió, `"redis": true`.

Opcional, en el panel del servicio web:

| Variable | Para qué |
| --- | --- |
| `CONTACT_EMAIL` | Sale en Términos, Privacidad y Retirar un contenido. |
| `PROXY_URL` | Proxy de salida para yt-dlp, gallery-dl y las peticiones HTTP. |
| `TURNSTILE_SITE_KEY` y `TURNSTILE_SECRET` | Los dos juntos muestran el reto de Cloudflare. Con uno solo, no. |
| `TIKTOK_COOKIEFILE`, `X_COOKIEFILE`, `INSTAGRAM_COOKIEFILE` | Opcionales. En Render un archivo de cookies implica un disco; no hace falta para lo público. |

El plan gratis se duerme si nadie entra. La primera visita tarda unos segundos en despertar.

Si más adelante pagas un worker, añade otro servicio en el Blueprint (no hace falta para que funcione):

```yaml
  - type: worker
    name: vayl-worker
    runtime: docker
    plan: starter
    dockerCommand: python -m app.worker
    envVars:
      - key: VAYL_QUEUE
        value: rq
      - key: REDIS_URL
        fromService:
          type: keyvalue
          name: vayl-redis
          property: connectionString
```

Y en el servicio web cambia `VAYL_QUEUE` a `rq`. Sin ese worker, deja `inline`.

Sin el Key Value la web también arranca: la caché y el cupo quedan en memoria y se pierden al reiniciar. En el Blueprint el Key Value va incluido.

## Un VPS (Hetzner, DigitalOcean u otro Ubuntu)

Caddy solo entra aquí, y solo si `DOMAIN` tiene valor. Render no lo usa.

1. Crea un servidor Ubuntu y anota su IPv4.
2. En tu DNS, un registro **A** de `descargas.ejemplo.com` (o el nombre que quieras) hacia esa IP.
3. Entra por SSH y clona el repo:

```bash
sudo apt update && sudo apt install -y git
git clone <este-repo> vayl && cd vayl
chmod +x deploy.sh
./deploy.sh
```

`deploy.sh` instala Docker si falta, copia `.env.example` a `.env` la primera vez y se detiene para que lo edites. La segunda vez levanta la pila.

4. Edita `.env`:

```bash
DOMAIN=descargas.ejemplo.com
VAYL_SECRET=una-cadena-larga-que-inventes
CONTACT_EMAIL=tu@correo.com
```

5. Otra vez `./deploy.sh`. Con `DOMAIN` puesto, arranca también Caddy y pide el certificado cuando el DNS ya apunte aquí.
6. Abre `https://descargas.ejemplo.com`. El puerto 8000 queda publicado para probar; cuando HTTPS responda, ciérralo en el firewall (`ufw deny 8000` o el equivalente).

A mano, es lo mismo:

```bash
cp .env.example .env
# edita DOMAIN y VAYL_SECRET
docker compose up -d --build
docker compose --profile https up -d
```

La pila es Redis, la web (gunicorn), un worker RQ, un actualizador diario y, con el perfil `https`, Caddy. La web y el worker comparten la carpeta temporal: el archivo se crea en una y se envía en la otra, y se borra al terminar. El actualizador instala yt-dlp y gallery-dl nuevos en un volumen, hace una prueba de humo y, al ver el sello, la web y el worker se reinician para cargarlos.

`docker-compose.yml` fija `VAYL_QUEUE=rq` y `REDIS_URL=redis://redis:6379/0`. Esas dos ganan a lo que pongas en `.env`.

## De dónde sale cada archivo

### TikTok, sin la marca

TikTok publica dos familias de archivo. La de **reproducción** (`play` / `bitrateInfo`) es la que se ve en la app. La de **descarga** (`download` / `download_addr`) es la que lleva el logo y el usuario quemados.

Vayl pide la de reproducción con [yt-dlp](https://github.com/yt-dlp/yt-dlp) y **descarta** cualquier formato cuya nota diga `watermarked` o cuyo id empiece por `download`. Si solo existe la copia marcada, no la bajamos y lo decimos.

Los carruseles (`/photo/`) no los cubre yt-dlp. Esas fotos las lee [gallery-dl](https://github.com/mikf/gallery-dl), que saca cada imagen y el audio. El MP3 lo genera ffmpeg.

### X

gallery-dl pide las fotos con `name=orig` (el archivo original, no la vista de 1200 px) y el video o el GIF en el MP4 de más bitrate que publica X. Un post con varias fotos, o con foto y video, enseña la galería y el video.

### Instagram

Las fotos y los carruseles salen de la misma consulta pública que usa la web sin sesión. Los reels los baja yt-dlp en la mejor calidad y junta el audio. Si Instagram responde con la página de login —pasa a menudo desde la IP de un centro de datos— la interfaz lo dice en español. No hay forma escondida de saltarse una cuenta privada.

El archivo llega al navegador con un nombre del estilo `vayl_usuario_id.mp4`.

## Variables

La lista completa está en `.env.example`. Las que más se usan:

| Variable | Para qué |
| --- | --- |
| `PORT` | Puerto HTTP. Por defecto `8000`. Render lo inyecta. |
| `VAYL_SECRET` | Firma las vistas previas. También vale `NITIDO_SECRET`. Si no hay ninguna, se inventa al arrancar. |
| `REDIS_URL` | Redis o Render Key Value. Vacío = todo en memoria. También se lee `REDIS_TLS_URL`. |
| `VAYL_QUEUE` | `inline` (defecto) o `rq`. |
| `WEB_CONCURRENCY` | Procesos de gunicorn. En Render gratis, `1`. |
| `GUNICORN_TIMEOUT` | Segundos para enviar un archivo grande. Por defecto 300. |
| `VAYL_RATE_PER_MIN` | Tareas y análisis por minuto y por IP. Por defecto 24. Consultar una tarea no cuenta. |
| `VAYL_MAX_BODY` | Tamaño máximo del JSON. Por defecto 32 KB. |
| `PROXY_URL` | Proxy de salida opcional. |
| `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET` | Reto de Cloudflare, solo si están las dos. |
| `CONTACT_EMAIL` | Pie de las páginas legales. |
| `TIKTOK_COOKIEFILE`, `X_COOKIEFILE`, `INSTAGRAM_COOKIEFILE`, `VAYL_COOKIEFILE` | Cookies opcionales. Nunca obligatorias. |

No pegues la cookie en la web: es la sesión de tu cuenta. No la compartas y no la metas en la imagen de Docker.

## Cuando una plataforma cambie

Las dependencias van con versión mínima, no clavadas:

```bash
pip install -U yt-dlp gallery-dl curl-cffi
```

En el VPS el servicio `updater` lo hace solo una vez al día y prueba un enlace público de cada plataforma. Si la prueba falla, queda en el registro. En Render no hay ese servicio: vuelve a desplegar para traer librerías nuevas, o sube `yt-dlp` y `gallery-dl` en un build.

A mano, dentro del contenedor del VPS:

```bash
docker compose build --no-cache && docker compose up -d
```

## Límites

- Contenido privado, de amigos o de cuentas cerradas: error, no se fuerza.
- Directos de TikTok: no. Un enlace de perfil tampoco: hay que copiar el de la publicación.
- Los enlaces cortos de TikTok caducados no resuelven.
- Si una plataforma limita el ritmo, hay que esperar un minuto. El servidor también frena las tareas nuevas. Mirar el estado de una tarea o una miniatura no cuenta en ese tope.
- En TikTok, H.265 es a menudo la mejor calidad. Algunos reproductores de escritorio no lo abren: para eso está el botón H.264. Los textos que forman parte del video siguen ahí; no son la marca de agua.
- En X, «original» es el archivo que guarda X, no una ampliación. Un GIF se entrega como MP4.
- Instagram, desde un servidor, puede pedir login aunque el post sea público en un navegador de casa. El aviso lo dice. Un `cookies.txt` es opcional.
- Historias, destacados y mensajes privados no entran.
- Un video de más de 800 MB no se baja. El archivo temporal se borra al enviarlo o al pasar el plazo (`VAYL_FILE_TTL`, 15 minutos).
- Es para uso personal. Quien publicó el archivo sigue teniendo los derechos. Términos, privacidad y retiro están en `/terminos`, `/privacidad` y `/retiro`.

## Probar en local

```bash
pip install pytest
pytest
```

Eso no llama a las plataformas. Contra publicaciones públicas reales, con el servidor en marcha:

```bash
curl -s -X POST localhost:8000/api/jobs \
  -H 'content-type: application/json' \
  -d '{"op":"resolve","url":"https://www.tiktok.com/@usuario/video/ID"}'
```

La respuesta trae un `id`. `GET /api/jobs/<id>` dice `queued`, `running`, `done` o `error`. `/api/resolve` y `/api/download` siguen ahí para un curl directo.

La prueba de humo, sin actualizar librerías:

```bash
python -m app.smoke
```

## Aviso

Vayl no pide contraseña y no intenta ver lo que una cuenta marcó como privado. Las cookies y el proxy, si los pones, son tuyos y opcionales.
