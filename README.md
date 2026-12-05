# Nítido

Web para bajar **videos y carruseles de fotos públicos de TikTok sin la marca de agua**, para uso personal. La interfaz está en español.

Pegas un enlace (el largo de `tiktok.com` o el corto de `vm.tiktok.com` / `vt.tiktok.com`), ves la portada, el autor, el texto y la duración, y descargas:

- el video en la mejor calidad que no lleva la marca de agua;
- una copia H.264 más compatible, cuando TikTok la ofrece y la mejor es H.265;
- solo el audio, en MP3;
- cada foto de un carrusel, o todas en un ZIP, y el audio del carrusel si lo hay.

El historial, el tema claro/oscuro y el botón de pegar viven en el navegador (`localStorage`). No hay cuentas.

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

## Cómo se quita la marca

TikTok publica dos familias de archivo. La de **reproducción** (`play` / `bitrateInfo`) es la que se ve en la app. La de **descarga** (`download` / `download_addr`) es la que lleva el logo y el usuario quemados.

Nítido pide la de reproducción con [yt-dlp](https://github.com/yt-dlp/yt-dlp) y **descarta** cualquier formato cuya nota diga `watermarked` o cuyo id empiece por `download`. Si solo existe la copia marcada, no la bajamos y lo decimos.

Los carruseles (`/photo/`) no los cubre yt-dlp. Esas fotos las lee [gallery-dl](https://github.com/mikf/gallery-dl), que saca cada imagen y el audio. El MP3 lo genera ffmpeg a partir de esa pista (en videos, a partir del audio del propio video, no de una música distinta).

El servidor reenvía el archivo al navegador con un nombre del estilo `nitido_usuario_id.mp4`.

## Cuando TikTok cambie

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
| `TIKTOK_COOKIEFILE` | Ruta opcional a un `cookies.txt` en formato Netscape, por si TikTok pide sesión en un video público con límite de edad. No pegues la cookie en la web: es la sesión de tu cuenta. No la compartas. |

## Desplegar

El contenedor escucha en `PORT` y no guarda los videos en disco más que el tiempo de la descarga.

TikTok a veces **bloquea la IP de un centro de datos**. En un ordenador de casa suele ir bien. En un hosting gratis puede responder que no entrega la publicación: el mensaje lo dice en la interfaz. No hay un truco escondido para saltarse un video privado.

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

- Videos privados, de amigos o de cuentas cerradas: error, no se fuerzan.
- Directos: no.
- Un enlace de perfil no es una publicación: hay que copiar el del video o el del carrusel.
- Los enlaces cortos caducados no resuelven.
- Si TikTok limita el ritmo, hay que esperar un minuto. El servidor también frena a 24 análisis por minuto y por IP.
- H.265 es la mejor calidad en muchos videos. Algunos reproductores de escritorio no lo abren: para eso está el botón de la versión H.264.
- Los subtítulos o rótulos que forman parte del video siguen ahí. No son la marca de agua de TikTok.
- Las fotos y el audio salen de lo que TikTok entrega hoy. Mañana el extractor puede necesitar una actualización.
- Es para uso personal. Quien publicó el video sigue teniendo los derechos. No lo republices como si fuera tuyo.

## Probar en local

```bash
pip install pytest
pytest
```

Eso no llama a TikTok. Contra publicaciones públicas reales, con el servidor en marcha:

```bash
curl -s -X POST localhost:8000/api/resolve \
  -H 'content-type: application/json' \
  -d '{"url":"https://www.tiktok.com/@usuario/video/ID"}'
```

## Aviso

Nítido no inicia sesión en TikTok, no pide contraseña y no intenta ver lo que la cuenta marcó como privado.
