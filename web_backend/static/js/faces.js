// Cadastro Facial: avatar do aluno, câmera, tratamento da foto e gerador de .zip.
// Base: o projeto "CPA Carômetro OS" (câmera, pipeline em canvas e zip sem compressão).
import { h, icon, initials } from "./core.js";

/* ------------------------------ avatar ------------------------------ */
function hash(str) {
  let x = 0;
  for (let i = 0; i < str.length; i++) x = (x * 31 + str.charCodeAt(i)) >>> 0;
  return x;
}

/** Avatar redondo: foto do aluno ou iniciais com um tom tirado do escudo do CPA. */
export function avatar(name, thumb, size = "md") {
  const el = h("span", { class: `face-avatar face-avatar--${size} tint-${hash(String(name || "")) % 6}` });
  if (thumb) el.append(h("img", { src: thumb, alt: "", loading: "lazy", decoding: "async" }));
  else el.append(h("span", { class: "face-avatar__initials", "aria-hidden": "true" }, initials(name || "?")));
  return el;
}

/* ------------------------------ nomes ------------------------------ */
const PARTICLES = new Set(["de", "da", "do", "das", "dos", "e", "di", "du", "del", "van", "von"]);
const slugWord = (w) => w.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z]/g, "");

/** Primeiro nome + último sobrenome (igual ao servidor): "Dhenison Carlos Souza Lima" -> "dhenisonlima". */
export function nameSlug(fullName) {
  const words = String(fullName || "").split(/\s+/).map(slugWord).filter(Boolean);
  if (!words.length) return "aluno";
  const last = words.slice(1).reverse().find((w) => !PARTICLES.has(w)) || "";
  return words[0] + last;
}

/** "2012-04-10" -> "10042012" */
export function ddmmyyyy(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
  return m ? `${m[3]}${m[2]}${m[1]}` : "";
}

export function brBirth(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
  return m ? `${m[3]}/${m[2]}/${m[1]}` : "";
}

/** Prévia do nome do arquivo (o servidor confirma e resolve nomes repetidos com _2, _3...). */
export function previewFileName(fullName, birthIso) {
  const d = ddmmyyyy(birthIso);
  return d ? `${nameSlug(fullName)}${d}.jpg` : "";
}

export function formatBytes(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`;
  return `${(n / 1024 / 1024).toFixed(1).replace(".", ",")} MB`;
}

/* ------------------------------ câmera ------------------------------ */
let stream = null;

export const liveCameraSupported = () => Boolean(navigator.mediaDevices?.getUserMedia) && window.isSecureContext;

function explain(err) {
  switch (err && err.name) {
    case "NotAllowedError":
    case "SecurityError":
      return "O acesso à câmera foi bloqueado. Permita a câmera nas configurações do navegador.";
    case "NotFoundError":
    case "OverconstrainedError":
      return "Nenhuma câmera foi encontrada.";
    case "NotReadableError":
      return "A câmera está em uso por outro aplicativo. Feche-o e tente de novo.";
    default:
      return "Não foi possível abrir a câmera. Use \"Câmera do celular\".";
  }
}

/** Abre a câmera no <video>. facing: "user" (frontal) ou "environment" (traseira). */
export async function startCamera(video, facing = "environment") {
  stopCamera();
  const size = { width: { ideal: 1920 }, height: { ideal: 1080 } };
  const attempts = [{ facingMode: { exact: facing }, ...size }, { facingMode: facing, ...size }, size];
  let lastErr = null;
  for (const constraints of attempts) {
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: constraints });
      break;
    } catch (err) {
      lastErr = err;
      if (err.name !== "OverconstrainedError" && err.name !== "NotFoundError") break;
    }
  }
  if (!stream) throw new Error(explain(lastErr));
  video.srcObject = stream;
  video.setAttribute("playsinline", "");
  video.muted = true;
  await video.play().catch(() => {});
  if (!video.videoWidth) {
    await Promise.race([
      new Promise((r) => video.addEventListener("loadedmetadata", r, { once: true })),
      new Promise((r) => setTimeout(r, 3000)),
    ]);
  }
}

export function stopCamera() {
  if (stream) stream.getTracks().forEach((t) => t.stop());
  stream = null;
}
window.addEventListener("pagehide", stopCamera);

/* --------------------------- tratamento da foto --------------------------- */
// Alta qualidade para o identificador facial: retrato 3:4, até 1280 px de altura, JPEG 0,92.
// Miniatura (avatar): 320 x 320, JPEG 0,82.
const HQ_MAX_HEIGHT = 1280;
const HQ_QUALITY = 0.92;
const THUMB = 320;

function canvas(w, hgt) {
  const c = document.createElement("canvas");
  c.width = Math.round(w);
  c.height = Math.round(hgt);
  const ctx = c.getContext("2d");
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, c.width, c.height);
  return { c, ctx };
}

const toBlob = (c, q) => new Promise((resolve, reject) =>
  c.toBlob((b) => (b ? resolve(b) : reject(new Error("Não foi possível gerar a imagem."))), "image/jpeg", q));

async function build(source, srcW, srcH, mirror) {
  const ch = Math.min(srcH, (srcW * 4) / 3);
  const cw = (ch * 3) / 4;
  const sx = (srcW - cw) / 2;
  const sy = (srcH - ch) / 2;
  const scale = Math.min(1, HQ_MAX_HEIGHT / ch);
  const hq = canvas(cw * scale, ch * scale);
  if (mirror) { hq.ctx.translate(hq.c.width, 0); hq.ctx.scale(-1, 1); }
  hq.ctx.drawImage(source, sx, sy, cw, ch, 0, 0, hq.c.width, hq.c.height);
  const side = Math.min(hq.c.width, hq.c.height);
  const th = canvas(THUMB, THUMB);
  // Quadrado puxado para cima: o rosto fica no terço superior do retrato.
  th.ctx.drawImage(hq.c, (hq.c.width - side) / 2, Math.max(0, (hq.c.height - side) * 0.3), side, side, 0, 0, THUMB, THUMB);
  return {
    blob: await toBlob(hq.c, HQ_QUALITY),
    thumb: await toBlob(th.c, 0.82),
    width: hq.c.width,
    height: hq.c.height,
  };
}

export function photoFromVideo(video, mirror = false) {
  if (!video.videoWidth) return Promise.reject(new Error("A câmera ainda não está pronta."));
  return build(video, video.videoWidth, video.videoHeight, mirror);
}

export async function photoFromFile(file) {
  if (!file) throw new Error("Nenhuma foto escolhida.");
  if (!/^image\//.test(file.type)) throw new Error("Escolha uma imagem (JPG ou PNG).");
  if (file.size > 25 * 1024 * 1024) throw new Error("A imagem passa de 25 MB.");
  let bitmap = null;
  try {
    // imageOrientation: a foto do celular vem na posição certa (EXIF).
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
    return await build(bitmap, bitmap.width, bitmap.height, false);
  } catch (err) {
    if (bitmap) throw err;
    const url = URL.createObjectURL(file);
    try {
      const img = await new Promise((resolve, reject) => {
        const i = new Image();
        i.onload = () => resolve(i);
        i.onerror = () => reject(new Error("Este formato de imagem não abriu. Tente JPG ou PNG."));
        i.src = url;
      });
      return await build(img, img.naturalWidth, img.naturalHeight, false);
    } finally {
      URL.revokeObjectURL(url);
    }
  } finally {
    if (bitmap) bitmap.close();
  }
}

/* ------------------------------ zip ------------------------------ */
const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

function crc32(bytes) {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

/** .zip sem compressão (JPEG já é comprimido). files: [{ name, data: Uint8Array | Blob | string }] */
export async function createZip(files) {
  const enc = new TextEncoder();
  const parts = [];
  const central = [];
  let offset = 0;
  const now = new Date();
  const time = (now.getHours() << 11) | (now.getMinutes() << 5) | Math.floor(now.getSeconds() / 2);
  const date = ((now.getFullYear() - 1980) << 9) | ((now.getMonth() + 1) << 5) | now.getDate();
  for (const f of files) {
    const name = enc.encode(f.name);
    const data = typeof f.data === "string" ? enc.encode(f.data)
      : f.data instanceof Uint8Array ? f.data : new Uint8Array(await f.data.arrayBuffer());
    const crc = crc32(data);
    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true);
    local.setUint16(4, 20, true);
    local.setUint16(6, 0x0800, true);
    local.setUint16(10, time, true);
    local.setUint16(12, date, true);
    local.setUint32(14, crc, true);
    local.setUint32(18, data.length, true);
    local.setUint32(22, data.length, true);
    local.setUint16(26, name.length, true);
    parts.push(local.buffer, name, data);
    const cd = new DataView(new ArrayBuffer(46));
    cd.setUint32(0, 0x02014b50, true);
    cd.setUint16(4, 20, true);
    cd.setUint16(6, 20, true);
    cd.setUint16(8, 0x0800, true);
    cd.setUint16(12, time, true);
    cd.setUint16(14, date, true);
    cd.setUint32(16, crc, true);
    cd.setUint32(20, data.length, true);
    cd.setUint32(24, data.length, true);
    cd.setUint16(28, name.length, true);
    cd.setUint32(42, offset, true);
    central.push(cd.buffer, name);
    offset += 30 + name.length + data.length;
  }
  const cdSize = central.reduce((n, p) => n + (p.byteLength ?? p.length), 0);
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true);
  end.setUint16(8, files.length, true);
  end.setUint16(10, files.length, true);
  end.setUint32(12, cdSize, true);
  end.setUint32(16, offset, true);
  return new Blob([...parts, ...central, end.buffer], { type: "application/zip" });
}

export function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = h("a", { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

export const cameraIcon = () => icon("camera");
