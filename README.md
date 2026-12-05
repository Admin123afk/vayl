# Nítido

Web en español para bajar **publicaciones públicas** de TikTok, X y Instagram, para uso personal. El tema oscuro es el de inicio; también hay tema claro.

Pegas un enlace y Nítido reconoce la plataforma:

| Plataforma | Enlaces | Qué baja |
| --- | --- | --- |
| TikTok | `tiktok.com`, `vm.tiktok.com`, `vt.tiktok.com` | Video **sin la marca de agua**, carrusel de fotos, MP3 |
| X | `x.com` y `twitter.com` `…/status/…` | Fotos en tamaño original, video en la mejor calidad, GIF como MP4 |
| Instagram | `/p/`, `/reel/` y `/tv/` | Fotos, carruseles y reels públicos |

En cualquier plataforma, si hay fotos ves la galería, puedes bajar cada una y también un ZIP. El video, cuando lo hay, sale en un MP4. El audio, en MP3.

El historial y el tema viven en el navegador (`localStorage`). No hay cuentas ni contraseña.

## Cómo arrancarla

Hace falta Docker, o Python 3.12 y ffmpeg.

### Un comando con Docker

```bash
docker compose up --build
```

Abre [http://localhost:8000](http://localhost:8000).

### Sin Docker

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# Debian/Ubuntu: sudo apt install ffmpeg
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## De dónde sale cada archivo

### TikTok, sin la marca

TikTok publica dos familias de archivo. La de **reproducción** (`play` / `bitrateInfo`) es la que se ve en la app. La de **descarga** (`download` / `download_addr`) es la que lleva el logo y el usuario quemados.

Nítido pide la de reproducción con [yt-dlp](https://github.com/yt-dlp/yt-dlp) y **descarta** cualquier formato cuya nota diga `watermarked` o cuyo id empiece por `download`. Si solo existe la copia marcada, no la bajamos y lo decimos.

Los carruseles (`/photo/`) no los cubre yt-dlp. Esas fotos las lee [gallery-dl](https://github.com/mikf/gallery-dl), que saca cada imagen y el audio. El MP3 lo genera ffmpeg.

### X

gallery-dl pide las fotos con `name=orig` (el archivo original, no la vista de 1200 px) y el video o el GIF en el MP4 de más bitrate que publica X. Un post con varias fotos, o con foto y video, enseña la galería y el video.

### Instagram

Las fotos y los carruseles salen de la misma consulta pública que usa la web sin sesión. Los reels los baja yt-dlp en la mejor calidad y junta el audio. Si Instagram responde con la página de login —pasa a menudo desde la IP de un centro de datos— la interfaz lo dice en español. No hay forma escondida de saltarse una cuenta privada.

El servidor reenvía el archivo al navegador con un nombre del estilo `nitido_usuario_id.mp4`.

## Cuando una plataforma cambie

Las dependencias van con versión mínima, no clavadas, para poder subirlas:

```bash
pip install -U yt-dlp gallery-dl curl-cffi
```

Con Docker, vuelve a construir sin caché:

```bash
docker compose build --no-cache && docker compose up
```

Conviene hacerlo cuando una publicación pública que antes funcionaba empiece a fallar.

## Variables

| Variable | Para qué |
| --- | --- |
| `PORT` | Puerto HTTP. Por defecto `8000`. Render y Railway lo inyectan solos. |
| `NITIDO_SECRET` | Firma las vistas previas. Si no la pones, cambia en cada arranque y las miniaturas viejas caducan. |
| `NITIDO_MAX_BATCH` | Enlaces por tanda. Por defecto 8, máximo 20. |
| `TIKTOK_COOKIEFILE` | Opcional. `cookies.txt` de Netscape si TikTok pide sesión en un video público con límite de edad. |
| `X_COOKIEFILE` | Opcional. Lo mismo para un post de X que pida sesión. El contenido público no lo necesita. |
| `INSTAGRAM_COOKIEFILE` | Opcional. Lo mismo para Instagram cuando la IP del servidor no puede ver el post. |
| `NITIDO_COOKIEFILE` | Opcional. Sirve para las tres si no has puesto la variable de esa plataforma. |

No pegues la cookie en la web: es la sesión de tu cuenta. No la compartas y no la metas en la imagen de Docker. Ejemplo:

```bash
export INSTAGRAM_COOKIEFILE=/ruta/cookies.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Con Docker, monta el archivo y descomenta la variable en `docker-compose.yml`.

## Desplegar

El contenedor escucha en `PORT` y no guarda los videos en disco más que el tiempo de la descarga.

TikTok e Instagram a veces **bloquean la IP de un centro de datos**. En un ordenador de casa suele ir bien. En un hosting gratis la interfaz dice que no entrega la publicación. No hay un truco escondido para saltarse un video privado.

### Render

1. Nuevo **Web Service**, entorno **Docker**, conectado a este repo.
2. Render define `PORT`. No hace falta más.
3. El health check puede apuntar a `/api/health`.

### Railway

1. Nuevo proyecto desde el repo. Detecta el `Dockerfile`.
2. Railway asigna el puerto. La imagen usa `$PORT`.

### Fly.io

```bash
fly launch --no-deploy
fly deploy
```

En `fly.toml`, el servicio interno tiene que ser el puerto **8000** (o el `PORT` que exportes).

### Un VPS

```bash
git clone <este-repo> nitido && cd nitido
docker compose up -d --build
```

Pon un proxy (Caddy o nginx) delante si quieres HTTPS.

## Límites

- Contenido privado, de amigos o de cuentas cerradas: error, no se fuerza.
- Directos de TikTok: no. Un enlace de perfil tampoco: hay que copiar el de la publicación.
- Los enlaces cortos de TikTok caducados no resuelven.
- Si una plataforma limita el ritmo, hay que esperar un minuto. El servidor también frena a 24 análisis por minuto y por IP. Las descargas de fotos no cuentan en ese tope.
- En TikTok, H.265 es a menudo la mejor calidad. Algunos reproductores de escritorio no lo abren: para eso está el botón H.264. Los textos que forman parte del video siguen ahí; no son la marca de agua.
- En X, «original» es el archivo que guarda X, no una ampliación. Un GIF se entrega como MP4.
- Instagram, desde un servidor, puede pedir login aunque el post sea público en un navegador de casa. El aviso lo dice. Un `cookies.txt` es opcional.
- Historias, destacados y mensajes privados no entran.
- Un video de más de 800 MB no se baja.
- Es para uso personal. Quien publicó el archivo sigue teniendo los derechos.

## Probar en local

```bash
pip install pytest
pytest
```

Eso no llama a las plataformas. Contra publicaciones públicas reales, con el servidor en marcha:

```bash
curl -s -X POST localhost:8000/api/resolve \
  -H 'content-type: application/json' \
  -d '{"url":"https://www.tiktok.com/@usuario/video/ID"}'
```

## Aviso

Nítido no pide contraseña y no intenta ver lo que una cuenta marcó como privado. Las cookies, si las pones, son tuyas y opcionales.
