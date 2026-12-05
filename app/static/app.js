const $ = (id) => document.getElementById(id);

const estado = $("estado");
const aviso = $("aviso");
const resultados = $("resultados");
const historial = $("historial");
const form = $("form");
const enlace = $("enlace");
const lote = $("lote");
const preparar = $("preparar");
const pegar = $("pegar");
const temaBtn = $("tema");
const borrarHistorial = $("borrar-historial");
const modoUno = $("modo-uno");
const modoLote = $("modo-lote");
const etiqueta = $("etiqueta");
const pista = $("pista");

const HISTORIA = "vayl-historial";
const TEMA = "vayl-tema";
let modo = "uno";
let turnstileKey = "";

try {
  if (!localStorage.getItem(HISTORIA) && localStorage.getItem("nitido-historial")) {
    localStorage.setItem(HISTORIA, localStorage.getItem("nitido-historial"));
  }
  if (!localStorage.getItem(TEMA) && localStorage.getItem("nitido-tema")) {
    localStorage.setItem(TEMA, localStorage.getItem("nitido-tema"));
  }
} catch (e) {}

function temaActual() {
  return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
}

function pintarTema(tema) {
  document.documentElement.dataset.theme = tema;
  const oscuro = tema === "dark";
  temaBtn.setAttribute("aria-pressed", oscuro ? "true" : "false");
  temaBtn.querySelector(".theme-label").textContent = oscuro ? "Tema claro" : "Tema oscuro";
  try { localStorage.setItem(TEMA, tema); } catch (e) {}
}

function recortar(texto, maximo) {
  const limpio = texto.replace(/\s+/g, " ").trim();
  if (limpio.length <= maximo) return limpio;
  const corte = limpio.slice(0, maximo);
  const espacio = corte.lastIndexOf(" ");
  return `${(espacio > 40 ? corte.slice(0, espacio) : corte).trim()}…`;
}

function leerHistoria() {
  try {
    const data = JSON.parse(localStorage.getItem(HISTORIA) || "[]");
    return Array.isArray(data) ? data : [];
  } catch (e) {
    return [];
  }
}

function guardarHistoria(item) {
  const lista = leerHistoria().filter((row) => row.url !== item.url);
  lista.unshift({
    url: item.url,
    kind: item.kind,
    platform: item.platform || "",
    username: item.author?.username || "",
    nickname: item.author?.nickname || "",
    caption: recortar(item.caption || "", 140),
    at: Date.now(),
  });
  try { localStorage.setItem(HISTORIA, JSON.stringify(lista.slice(0, 24))); } catch (e) {}
  pintarHistoria();
}

function pintarHistoria() {
  const lista = leerHistoria();
  historial.replaceChildren();
  borrarHistorial.hidden = lista.length === 0;
  if (!lista.length) {
    const p = document.createElement("p");
    p.className = "empty";
    p.textContent = "Cuando prepares un enlace, quedará apuntado aquí. Solo en este navegador, sin cuentas.";
    historial.append(p);
    return;
  }
  const ul = document.createElement("ul");
  ul.className = "history-list";
  for (const row of lista) {
    const li = document.createElement("li");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "history-item";
    const pill = document.createElement("span");
    pill.className = "pill";
    const tipo = row.kind === "photo" ? "Fotos" : row.kind === "mixed" ? "Media" : "Video";
    pill.textContent = row.platform ? `${nombrePlataforma(row.platform)} · ${tipo}` : tipo;
    const strong = document.createElement("strong");
    strong.textContent = row.username ? `@${row.username}` : (row.nickname || "Publicación");
    const span = document.createElement("span");
    span.textContent = row.caption || "Sin descripción";
    btn.append(pill, strong, span);
    btn.addEventListener("click", () => {
      modo = "uno";
      aplicarModo();
      enlace.value = row.url;
      form.requestSubmit();
    });
    li.append(btn);
    ul.append(li);
  }
  historial.append(ul);
}

function aplicarModo() {
  const loteOn = modo === "lote";
  modoUno.classList.toggle("is-on", !loteOn);
  modoLote.classList.toggle("is-on", loteOn);
  modoUno.setAttribute("aria-selected", loteOn ? "false" : "true");
  modoLote.setAttribute("aria-selected", loteOn ? "true" : "false");
  enlace.hidden = loteOn;
  lote.hidden = !loteOn;
  etiqueta.textContent = loteOn ? "Enlaces, uno por línea" : "Enlace de TikTok, X o Instagram";
  etiqueta.htmlFor = loteOn ? "lote" : "enlace";
  pista.textContent = loteOn
    ? "Un enlace por línea. Máximo 8. Los que fallen no tiran al resto."
    : "Sirven TikTok, X (x.com o twitter.com) e Instagram.";
}

function nombrePlataforma(platform) {
  if (platform === "x") return "X";
  if (platform === "instagram") return "Instagram";
  if (platform === "tiktok") return "TikTok";
  return "";
}

function mensaje(texto) {
  aviso.replaceChildren();
  if (!texto) return;
  const p = document.createElement("p");
  p.className = "banner";
  p.textContent = texto;
  aviso.append(p);
}

function ocupado(activo, texto) {
  preparar.disabled = activo;
  preparar.textContent = activo ? "Preparando…" : "Preparar";
  estado.textContent = texto || "";
}

function numero(valor) {
  if (valor == null || Number.isNaN(Number(valor))) return null;
  return new Intl.NumberFormat("es").format(Number(valor));
}

function duracion(segundos) {
  if (segundos == null || Number.isNaN(Number(segundos))) return null;
  const total = Math.max(0, Math.round(Number(segundos)));
  const min = Math.floor(total / 60);
  const seg = String(total % 60).padStart(2, "0");
  return `${min}:${seg}`;
}

function nombreDe(header, fallback) {
  if (!header) return fallback;
  const star = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (star) {
    try { return decodeURIComponent(star[1]); } catch (e) { return star[1]; }
  }
  const plain = /filename="([^"]+)"/i.exec(header);
  return plain ? plain[1] : fallback;
}

function tokenTurnstile() {
  if (!turnstileKey || !window.turnstile) return "";
  const nodo = document.querySelector("[name=cf-turnstile-response]");
  return nodo ? nodo.value : "";
}

async function crearTrabajo(cuerpo) {
  const respuesta = await fetch("/api/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...cuerpo, turnstile: tokenTurnstile() }),
  });
  const data = await respuesta.json().catch(() => ({}));
  if (!respuesta.ok || !data.id) {
    throw new Error(data.error || "No se pudo empezar.");
  }
  return data.id;
}

async function esperar(id) {
  const limite = Date.now() + 15 * 60 * 1000;
  while (Date.now() < limite) {
    const respuesta = await fetch(`/api/jobs/${encodeURIComponent(id)}`);
    const data = await respuesta.json().catch(() => ({}));
    if (!respuesta.ok) throw new Error(data.error || "No se pudo consultar la tarea.");
    if (data.status === "done" || data.status === "error") return data;
    await new Promise((resolver) => setTimeout(resolver, 800));
  }
  throw new Error("La tarea tardó demasiado. Inténtalo de nuevo.");
}

const JPEG_MINI = new Uint8Array([0xff, 0xd8, 0xff, 0xd9]);
const MP4_MINI = new Uint8Array([
  0x00, 0x00, 0x00, 0x18, 0x66, 0x74, 0x79, 0x70,
  0x6d, 0x70, 0x34, 0x32, 0x00, 0x00, 0x00, 0x00,
]);
const PISTA_FOTOS = "Pulsa “Guardar vídeo” o “Guardar imagen” para que vaya a Fotos.";
let compartirFotos = null;
let compartirVarios = null;

function esAndroid() {
  return /Android/i.test(navigator.userAgent || "");
}

function esIOS() {
  const ua = navigator.userAgent || "";
  if (/iPad|iPhone|iPod/i.test(ua)) return true;
  const tactilMac = navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1;
  if (!tactilMac || !window.matchMedia) return false;
  return window.matchMedia("(pointer: coarse)").matches;
}

function esMovil() {
  if (esIOS() || esAndroid()) return true;
  const ua = navigator.userAgent || "";
  if (/Mobi|webOS|BlackBerry|IEMobile|Opera Mini/i.test(ua)) return true;
  if (!window.matchMedia) return false;
  return window.matchMedia("(pointer: coarse)").matches && window.matchMedia("(hover: none)").matches;
}

function sonda(tipo, nombre) {
  const bytes = tipo.startsWith("video/") ? MP4_MINI : JPEG_MINI;
  return new File([bytes], nombre, { type: tipo });
}

function puedeCompartirArchivos(files) {
  if (typeof navigator.canShare !== "function" || typeof navigator.share !== "function") return false;
  if (!files || !files.length) return false;
  try {
    return navigator.canShare({ files });
  } catch (e) {
    return false;
  }
}

function puedeCompartirAlguno() {
  if (compartirFotos !== null) return compartirFotos;
  compartirFotos = !esAndroid() && esMovil() && (
    puedeCompartirArchivos([sonda("image/jpeg", "vayl.jpg")])
    || puedeCompartirArchivos([sonda("video/mp4", "vayl.mp4")])
  );
  return compartirFotos;
}

function puedeCompartirVarios() {
  if (compartirVarios !== null) return compartirVarios;
  compartirVarios = puedeCompartirAlguno() && (
    puedeCompartirArchivos([sonda("image/jpeg", "vayl-1.jpg"), sonda("image/jpeg", "vayl-2.jpg")])
    || puedeCompartirArchivos([sonda("video/mp4", "vayl-1.mp4"), sonda("video/mp4", "vayl-2.mp4")])
  );
  return compartirVarios;
}

function tipoPorNombre(nombre) {
  const ext = ((nombre || "").split(".").pop() || "").toLowerCase();
  if (ext === "mp4" || ext === "m4v") return "video/mp4";
  if (ext === "jpg" || ext === "jpeg") return "image/jpeg";
  if (ext === "png") return "image/png";
  if (ext === "gif") return "image/gif";
  if (ext === "webp") return "image/webp";
  if (ext === "mp3") return "audio/mpeg";
  if (ext === "zip") return "application/zip";
  return "";
}

function archivoDe(blob, nombre, header, kind) {
  let tipo = (header || "").split(";")[0].trim().toLowerCase();
  if (tipo === "image/jpg") tipo = "image/jpeg";
  if (!tipo || tipo === "application/octet-stream" || tipo === "binary/octet-stream") {
    const delBlob = (blob && blob.type ? blob.type.split(";")[0].trim().toLowerCase() : "");
    tipo = (delBlob && delBlob !== "application/octet-stream" ? delBlob : "") || tipoPorNombre(nombre);
  }
  if (kind === "video") tipo = "video/mp4";
  if (kind === "image" && (!tipo || !tipo.startsWith("image/"))) tipo = tipoPorNombre(nombre) || "image/jpeg";
  if (kind === "audio") tipo = "audio/mpeg";
  if (kind === "zip") tipo = "application/zip";
  const ext = {
    "video/mp4": "mp4",
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/webp": "webp",
    "audio/mpeg": "mp3",
    "application/zip": "zip",
  }[tipo];
  let limpio = (nombre || "vayl").replace(/[\\/:*?"<>|\u0000-\u001f]+/g, "_").trim() || "vayl";
  if (ext) limpio = `${limpio.replace(/\.[A-Za-z0-9]{1,8}$/, "")}.${ext}`;
  return new File([blob], limpio, { type: tipo || "application/octet-stream" });
}

function descargarArchivo(file) {
  const ancla = document.createElement("a");
  const href = URL.createObjectURL(file);
  ancla.href = href;
  ancla.download = file.name;
  document.body.append(ancla);
  ancla.click();
  ancla.remove();
  setTimeout(() => URL.revokeObjectURL(href), 1500);
}

function descargarArchivos(files) {
  if (files.length <= 1) {
    if (files[0]) descargarArchivo(files[0]);
    return;
  }
  files.forEach((file, indice) => {
    setTimeout(() => descargarArchivo(file), indice * 400);
  });
}

function filaDe(button) {
  const card = button.closest("article");
  if (!card) return button.parentElement;
  let fila = card.querySelector(".btn-row");
  if (!fila) {
    fila = document.createElement("div");
    fila.className = "btn-row";
    const cuerpo = card.querySelector(":scope > div") || card;
    cuerpo.append(fila);
  }
  return fila;
}

function leerZip(buffer) {
  const bytes = new Uint8Array(buffer);
  const view = new DataView(buffer);
  const files = [];
  let offset = 0;
  while (offset + 30 <= bytes.length) {
    if (view.getUint32(offset, true) !== 0x04034b50) break;
    const flags = view.getUint16(offset + 6, true);
    const method = view.getUint16(offset + 8, true);
    const size = view.getUint32(offset + 18, true);
    const nameLen = view.getUint16(offset + 26, true);
    const extraLen = view.getUint16(offset + 28, true);
    if (flags & 0x8) throw new Error("zip");
    const nameStart = offset + 30;
    const dataStart = nameStart + nameLen + extraLen;
    if (dataStart + size > bytes.length) throw new Error("zip");
    const nombre = new TextDecoder("utf-8").decode(bytes.subarray(nameStart, nameStart + nameLen)).split("/").pop();
    if (method !== 0) throw new Error("zip");
    if (nombre && !nombre.endsWith("/")) {
      const trozo = bytes.subarray(dataStart, dataStart + size);
      files.push(archivoDe(new Blob([trozo]), nombre, "", "image"));
    }
    offset = dataStart + size;
  }
  if (!files.length) throw new Error("zip");
  return files;
}

async function pedirArchivo(url, kind, extra) {
  const id = await crearTrabajo({
    op: "download",
    url,
    kind,
    index: extra?.index ?? 0,
    variant: extra?.variant || "best",
  });
  const tarea = await esperar(id);
  if (tarea.status === "error") throw new Error(tarea.error || "No se pudo descargar.");
  const respuesta = await fetch(`/api/jobs/${encodeURIComponent(id)}/file`);
  const tipo = respuesta.headers.get("content-type") || "";
  if (!respuesta.ok || tipo.includes("application/json")) {
    const data = await respuesta.json().catch(() => ({}));
    throw new Error(data.error || "No se pudo descargar.");
  }
  const blob = await respuesta.blob();
  const nombre = nombreDe(respuesta.headers.get("content-disposition"), extra?.nombre || "vayl");
  return archivoDe(blob, nombre, tipo, kind);
}

function mostrarGuardarEnFotos(ancla, files) {
  const fila = filaDe(ancla);
  if (!fila) return;
  const previo = fila.querySelector(".js-guardar-fotos");
  if (previo) previo.remove();
  const btn = boton(
    "Guardar en Fotos",
    files.length > 1 ? `${files.length} archivos` : "",
    "btn-primary js-guardar-fotos",
    (pulsado) => compartirYa(pulsado, files),
  );
  if (ancla.parentElement === fila) ancla.insertAdjacentElement("afterend", btn);
  else fila.append(btn);
  btn.focus();
}

function compartirYa(button, files) {
  const original = [...button.childNodes].map((node) => node.cloneNode(true));
  let promesa;
  try {
    promesa = navigator.share({ files });
  } catch (e) {
    descargarArchivos(files);
    estado.textContent = files.length > 1 ? "Listo." : `Listo: ${files[0].name}`;
    return;
  }
  button.disabled = true;
  mensaje("");
  Promise.resolve(promesa).then(() => {
    estado.textContent = files.length > 1 ? "Listo para Fotos." : `Listo: ${files[0].name}`;
    button.remove();
  }).catch((error) => {
    const nombre = error && error.name;
    if (nombre === "AbortError") return;
    if (nombre === "NotAllowedError") {
      estado.textContent = "Pulsa Guardar en Fotos otra vez.";
      return;
    }
    descargarArchivos(files);
    estado.textContent = files.length > 1 ? "Listo." : `Listo: ${files[0].name}`;
  }).finally(() => {
    if (button.isConnected) {
      button.disabled = false;
      button.replaceChildren(...original);
    }
  });
}

function nombresUnicos(files) {
  const vistos = new Map();
  return files.map((file) => {
    const usado = vistos.get(file.name) || 0;
    vistos.set(file.name, usado + 1);
    if (!usado) return file;
    const punto = file.name.lastIndexOf(".");
    const nombre = punto > 0
      ? `${file.name.slice(0, punto)}-${usado + 1}${file.name.slice(punto)}`
      : `${file.name}-${usado + 1}`;
    return new File([file], nombre, { type: file.type });
  });
}

async function intentarCompartir(ancla, files) {
  const utiles = files.filter((file) => file.type.startsWith("image/") || file.type === "video/mp4");
  if (!utiles.length || esAndroid() || !esMovil() || !puedeCompartirArchivos(utiles)) return "download";
  try {
    await navigator.share({ files: utiles });
    return "shared";
  } catch (error) {
    const nombre = error && error.name;
    if (nombre === "AbortError") return "cancel";
    if (nombre === "NotAllowedError") {
      mostrarGuardarEnFotos(ancla, utiles);
      return "pending";
    }
    return "download";
  }
}

async function bajar(button, url, kind, extra) {
  const original = [...button.childNodes].map((node) => node.cloneNode(true));
  button.disabled = true;
  button.textContent = "Descargando…";
  mensaje("");
  try {
    const file = await pedirArchivo(url, kind, extra);
    if (kind === "video" || kind === "image") {
      const resultado = await intentarCompartir(button, [file]);
      if (resultado === "shared") {
        estado.textContent = `Listo: ${file.name}`;
        return;
      }
      if (resultado === "cancel" || resultado === "pending") {
        if (resultado === "pending") estado.textContent = "Pulsa Guardar en Fotos.";
        return;
      }
    }
    descargarArchivo(file);
    estado.textContent = `Listo: ${file.name}`;
  } catch (error) {
    mensaje(error.message || "No se pudo descargar.");
  } finally {
    button.disabled = false;
    button.replaceChildren(...original);
  }
}

function etiquetaCarrusel(item, clips) {
  const fotos = item.images?.length || 0;
  const videos = clips.length;
  if (fotos && videos) return `${fotos + videos} archivos`;
  if (fotos) return `${fotos} fotos`;
  return `${videos} videos`;
}

async function guardarTodo(button, item, clips) {
  const original = [...button.childNodes].map((node) => node.cloneNode(true));
  button.disabled = true;
  button.textContent = "Descargando…";
  mensaje("");
  try {
    const files = [];
    const imagenes = item.images || [];
    if (imagenes.length) {
      estado.textContent = "Preparando las fotos…";
      const zip = await pedirArchivo(item.url, "zip", { nombre: `${item.filename}_fotos.zip` });
      try {
        files.push(...leerZip(await zip.arrayBuffer()));
      } catch (e) {
        for (let i = 0; i < imagenes.length; i += 1) {
          const image = imagenes[i];
          estado.textContent = `Foto ${i + 1} de ${imagenes.length}…`;
          files.push(await pedirArchivo(item.url, "image", {
            index: image.index ?? i,
            nombre: `${item.filename}_${String((image.index ?? i) + 1).padStart(2, "0")}.jpg`,
          }));
        }
      }
    }
    const incluirVideos = clips.length > 1 || (clips.length >= 1 && imagenes.length > 0);
    if (incluirVideos) {
      for (let i = 0; i < clips.length; i += 1) {
        estado.textContent = `Video ${i + 1} de ${clips.length}…`;
        files.push(await pedirArchivo(item.url, "video", {
          index: clips[i].index ?? i,
          variant: "best",
          nombre: `${item.filename}${clips.length > 1 ? `_${i + 1}` : ""}.mp4`,
        }));
      }
    }
    if (!files.length) throw new Error("No hay archivos para guardar.");
    const resultado = await intentarCompartir(button, nombresUnicos(files));
    if (resultado === "shared") {
      estado.textContent = "Listo para Fotos.";
      return;
    }
    if (resultado === "cancel" || resultado === "pending") {
      if (resultado === "pending") estado.textContent = "Pulsa Guardar en Fotos.";
      return;
    }
    descargarArchivos(files);
    estado.textContent = "Listo.";
  } catch (error) {
    mensaje(error.message || "No se pudo descargar.");
  } finally {
    button.disabled = false;
    button.replaceChildren(...original);
  }
}

function boton(texto, sub, clase, onClick) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = `btn ${clase}`;
  btn.textContent = texto;
  if (sub) {
    const small = document.createElement("span");
    small.className = "sub";
    small.textContent = sub;
    btn.append(small);
  }
  btn.addEventListener("click", () => onClick(btn));
  return btn;
}

function calidad(fmt, platform) {
  if (!fmt) return "";
  const p = fmt.quality ? `${fmt.quality}p` : (fmt.height ? `${fmt.width}×${fmt.height}` : "video");
  const codec = fmt.vcodec ? ` · ${fmt.vcodec}` : "";
  if (fmt.gif) return "GIF en MP4";
  if (platform === "tiktok") return `${p}${codec} · sin marca`;
  return `${p}${codec}`;
}

function metaLista(item) {
  const ul = document.createElement("ul");
  ul.className = "meta";
  const bits = [];
  const stats = item.stats || {};
  const vistas = numero(stats.views);
  const likes = numero(stats.likes);
  const comentarios = numero(stats.comments);
  if (vistas) bits.push(`${vistas} reproducciones`);
  if (likes) bits.push(`${likes} me gusta`);
  if (comentarios) bits.push(`${comentarios} comentarios`);
  if (item.imageCount) bits.push(`${item.imageCount} fotos`);
  if (item.gif) bits.push("GIF");
  if (item.music?.title) {
    const autor = item.music.author ? ` · ${item.music.author}` : "";
    bits.push(`Sonido: ${item.music.title}${autor}`);
  }
  for (const bit of bits) {
    const li = document.createElement("li");
    li.textContent = bit;
    ul.append(li);
  }
  return ul;
}

function marco(item) {
  const frame = document.createElement("div");
  frame.className = "frame";
  if (item.thumbnail) {
    const img = document.createElement("img");
    img.alt = "";
    img.referrerPolicy = "no-referrer";
    img.src = item.thumbnail;
    img.addEventListener("error", () => {
      const hueco = document.createElement("div");
      hueco.className = "placeholder";
      hueco.textContent = item.kind === "photo" ? "Fotos" : "Video";
      frame.replaceChildren(hueco);
    });
    frame.append(img);
  } else {
    const hueco = document.createElement("div");
    hueco.className = "placeholder";
    hueco.textContent = item.kind === "photo" ? "Fotos" : "Video";
    frame.append(hueco);
  }
  const tiempo = duracion(item.duration);
  if (tiempo) {
    const badge = document.createElement("span");
    badge.className = "badge";
    badge.textContent = item.kind === "photo" ? `audio ${tiempo}` : tiempo;
    frame.append(badge);
  }
  return frame;
}

function ficha(item) {
  const card = document.createElement("article");
  card.className = "card";
  const frame = marco(item);
  const body = document.createElement("div");

  const who = document.createElement("div");
  who.className = "who";
  if (item.author?.avatar) {
    const avatar = document.createElement("img");
    avatar.className = "avatar";
    avatar.alt = "";
    avatar.referrerPolicy = "no-referrer";
    avatar.src = item.author.avatar;
    avatar.addEventListener("error", () => avatar.remove());
    who.append(avatar);
  } else {
    const fallback = document.createElement("div");
    fallback.className = "avatar-fallback";
    const letra = (item.author?.username || item.author?.nickname || "?").slice(0, 1).toUpperCase();
    fallback.textContent = letra;
    who.append(fallback);
  }
  const names = document.createElement("div");
  names.className = "who-text";
  const handle = document.createElement("p");
  handle.className = "handle";
  handle.textContent = item.author?.username ? `@${item.author.username}` : (nombrePlataforma(item.platform) || "Publicación");
  const nick = document.createElement("p");
  nick.className = "nick";
  nick.textContent = item.author?.nickname || "";
  names.append(handle, nick);
  const plataforma = nombrePlataforma(item.platform);
  if (plataforma) {
    const plat = document.createElement("span");
    plat.className = `plat plat-${item.platform || "tiktok"}`;
    plat.textContent = plataforma;
    names.append(plat);
  }
  who.append(names);

  const caption = document.createElement("p");
  caption.className = "caption is-clamped";
  caption.textContent = item.caption || "Sin descripción";
  if ((item.caption || "").length > 180) {
    const mas = document.createElement("button");
    mas.type = "button";
    mas.className = "text-btn";
    mas.textContent = "Ver más";
    mas.addEventListener("click", () => {
      const abierto = caption.classList.toggle("is-clamped");
      mas.textContent = abierto ? "Ver más" : "Ver menos";
    });
    caption.append(document.createTextNode(" "));
    body.append(who, caption, mas);
  } else {
    body.append(who, caption);
  }
  body.append(metaLista(item));

  const row = document.createElement("div");
  row.className = "btn-row";
  const clips = item.clips?.length
    ? item.clips
    : (item.video ? [{ ...item.video, index: 0 }] : []);
  clips.forEach((clip, posicion) => {
    const titulo = clip.gif
      ? "Descargar GIF"
      : (clips.length > 1 ? `Video ${posicion + 1}` : "Descargar video");
    const clase = posicion === 0 ? "btn-primary" : "btn-ghost";
    row.append(boton(titulo, calidad(clip, item.platform), clase, (btn) => {
      bajar(btn, item.url, "video", {
        index: clip.index ?? posicion,
        variant: "best",
        nombre: `${item.filename}.mp4`,
      });
    }));
  });
  if (item.compat) {
    row.append(boton("Versión compatible", calidad(item.compat, item.platform), "btn-ghost", (btn) => {
      bajar(btn, item.url, "video", { variant: "compat", nombre: `${item.filename}.mp4` });
    }));
  }
  const totalMedios = (item.images?.length || 0) + clips.length;
  if (totalMedios > 1 && puedeCompartirVarios()) {
    row.append(boton("Guardar todo en Fotos", etiquetaCarrusel(item, clips), "btn-good", (btn) => {
      guardarTodo(btn, item, clips);
    }));
  }
  if (item.images?.length) {
    row.append(boton("Todas las fotos (ZIP)", `${item.imageCount} archivos`, clips.length ? "btn-ghost" : "btn-primary", (btn) => {
      bajar(btn, item.url, "zip", { nombre: `${item.filename}_fotos.zip` });
    }));
  }
  if (item.hasAudio) {
    row.append(boton("Solo audio (MP3)", item.music?.title || "La pista", "btn-good", (btn) => {
      bajar(btn, item.url, "audio", { nombre: `${item.filename}.mp3` });
    }));
  }
  if (row.childNodes.length) body.append(row);
  if (esIOS() && puedeCompartirAlguno() && (clips.length || item.images?.length)) {
    const pistaFotos = document.createElement("p");
    pistaFotos.className = "note";
    pistaFotos.textContent = PISTA_FOTOS;
    body.append(pistaFotos);
  }
  if (item.platform === "tiktok" && item.video) {
    const note = document.createElement("p");
    note.className = "note";
    note.textContent = item.video.vcodec === "H.265"
      ? "La mejor copia es H.265: se ve más nítida y pesa menos. El móvil y VLC la abren. Si tu programa no puede, usa la versión compatible."
      : "Esta es la copia de reproducción, sin la marca de agua que TikTok añade al botón de descarga oficial.";
    body.append(note);
  } else if (item.platform === "x" && item.images?.length) {
    const note = document.createElement("p");
    note.className = "note";
    note.textContent = "Las fotos se bajan en el tamaño original que guarda X.";
    body.append(note);
  }

  card.append(frame, body);

  if (item.images?.length) {
    const gallery = document.createElement("div");
    gallery.className = "gallery";
    item.images.forEach((image, i) => {
      const figure = document.createElement("figure");
      figure.className = "shot";
      const img = document.createElement("img");
      img.alt = `Foto ${i + 1} de ${item.images.length}`;
      img.referrerPolicy = "no-referrer";
      img.src = image.src;
      const mini = document.createElement("button");
      mini.type = "button";
      mini.className = "mini";
      mini.textContent = "Bajar";
      mini.addEventListener("click", () => bajar(mini, item.url, "image", {
        index: image.index,
        nombre: `${item.filename}_${String(i + 1).padStart(2, "0")}.jpg`,
      }));
      figure.append(img, mini);
      gallery.append(figure);
    });
    card.append(gallery);
  }
  return card;
}

function fichaError(url, texto) {
  const card = document.createElement("article");
  card.className = "fail";
  const h = document.createElement("h2");
  h.textContent = "No se pudo preparar";
  const p = document.createElement("p");
  p.textContent = texto;
  const code = document.createElement("code");
  code.textContent = url;
  card.append(h, p, code);
  return card;
}

async function prepararEnlaces(lineas) {
  mensaje("");
  resultados.replaceChildren();
  ocupado(true, lineas.length > 1 ? `Leyendo ${lineas.length} enlaces…` : "Leyendo la publicación…");
  try {
    const id = await crearTrabajo(lineas.length === 1 ? { op: "resolve", url: lineas[0] } : { op: "resolve", urls: lineas });
    const tarea = await esperar(id);
    if (tarea.status === "error") {
      mensaje(tarea.error || "No se pudo preparar el enlace.");
      estado.textContent = "";
      return;
    }
    const data = tarea.result || {};
    const lista = data.results || [];
    let bien = 0;
    for (const row of lista) {
      if (row.ok && row.item) {
        bien += 1;
        resultados.append(ficha(row.item));
        guardarHistoria(row.item);
      } else {
        resultados.append(fichaError(row.url || "", row.error || "No se pudo leer ese enlace."));
      }
    }
    if (!lista.length) mensaje("No hubo respuesta. Inténtalo de nuevo.");
    estado.textContent = bien
      ? (bien === 1 ? "Listo para descargar." : `${bien} publicaciones listas.`)
      : "";
  } catch (error) {
    const texto = error && error.message && error.message !== "Failed to fetch"
      ? error.message
      : "No hay conexión con Vayl.";
    mensaje(texto);
    estado.textContent = "";
  } finally {
    ocupado(false);
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const texto = modo === "lote" ? lote.value : enlace.value;
  const lineas = texto.split(/\n+/).map((line) => line.trim()).filter(Boolean);
  if (!lineas.length) {
    mensaje("Pega un enlace para empezar.");
    return;
  }
  if (lineas.length > 8) {
    mensaje("Puedes preparar hasta 8 enlaces a la vez.");
    return;
  }
  prepararEnlaces(lineas);
});

modoUno.addEventListener("click", () => { modo = "uno"; aplicarModo(); });
modoLote.addEventListener("click", () => { modo = "lote"; aplicarModo(); enlace.value = ""; });

pegar.addEventListener("click", async () => {
  mensaje("");
  try {
    const texto = await navigator.clipboard.readText();
    if (!texto) {
      mensaje("El portapapeles está vacío.");
      return;
    }
    if (modo === "lote") {
      lote.value = lote.value ? `${lote.value.replace(/\s+$/, "")}\n${texto.trim()}` : texto.trim();
      lote.focus();
    } else {
      enlace.value = texto.trim();
      enlace.focus();
    }
    estado.textContent = "Enlace pegado.";
  } catch (e) {
    mensaje("El navegador no dejó leer el portapapeles. Pega con Ctrl+V o mantén pulsado el campo.");
  }
});

temaBtn.addEventListener("click", () => {
  pintarTema(temaActual() === "dark" ? "light" : "dark");
});

borrarHistorial.addEventListener("click", () => {
  try { localStorage.removeItem(HISTORIA); } catch (e) {}
  pintarHistoria();
});

lote.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    form.requestSubmit();
  }
});

function montarTurnstile() {
  const caja = $("turnstile");
  if (!caja || !turnstileKey) return;
  caja.hidden = false;
  const pintar = () => window.turnstile.render(caja, { sitekey: turnstileKey, theme: temaActual() });
  if (window.turnstile) {
    pintar();
    return;
  }
  const script = document.createElement("script");
  script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
  script.async = true;
  script.onload = pintar;
  document.head.append(script);
}

async function cargarConfig() {
  try {
    const data = await fetch("/api/config").then((respuesta) => respuesta.json());
    turnstileKey = data.turnstileSiteKey || "";
    if (turnstileKey) montarTurnstile();
  } catch (e) {}
}

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/static/sw.js").catch(() => {});
}

pintarTema(document.documentElement.dataset.theme === "light" ? "light" : "dark");
aplicarModo();
pintarHistoria();
cargarConfig();
