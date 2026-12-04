// Núcleo do painel: API com PIN, criação segura de elementos, ícones, toast e modal.
// Todo texto vindo do servidor entra no DOM por textContent (proteção contra XSS).

const PIN_KEY = "cpa-pin";
const NAME_KEY = "cpa-teacher-name";
const AUTH_KEY = "cpa-auth";          // modo nuvem: tokens do professor
const ROLE_KEY = "cpa-role";

function store(remember) { return remember ? localStorage : sessionStorage; }

export const session = {
  mode: "local",                        // "local" (PIN) ou "cloud" (e-mail e senha)
  get pin() {
    return sessionStorage.getItem(PIN_KEY) || localStorage.getItem(PIN_KEY);
  },
  save(pin, remember) {
    sessionStorage.setItem(PIN_KEY, pin);
    if (remember) localStorage.setItem(PIN_KEY, pin);
    else localStorage.removeItem(PIN_KEY);
  },
  get auth() {
    try {
      return JSON.parse(sessionStorage.getItem(AUTH_KEY) || localStorage.getItem(AUTH_KEY) || "null");
    } catch {
      return null;
    }
  },
  saveAuth(tokens, remember = true) {
    const data = JSON.stringify({ access_token: tokens.access_token, refresh_token: tokens.refresh_token });
    sessionStorage.removeItem(AUTH_KEY);
    localStorage.removeItem(AUTH_KEY);
    store(remember).setItem(AUTH_KEY, data);
  },
  get loggedIn() {
    return this.mode === "cloud" ? Boolean(this.auth?.access_token) : Boolean(this.pin);
  },
  clear() {
    for (const k of [PIN_KEY, AUTH_KEY, ROLE_KEY]) {
      sessionStorage.removeItem(k);
      localStorage.removeItem(k);
    }
  },
  /** Nome do professor (fica salvo neste aparelho para já vir preenchido no próximo acesso). */
  get teacherName() {
    return (localStorage.getItem(NAME_KEY) || "").trim();
  },
  set teacherName(name) {
    localStorage.setItem(NAME_KEY, String(name || "").replace(/\s+/g, " ").trim().slice(0, 60));
  },
  set role(value) {
    localStorage.setItem(ROLE_KEY, value || "");
  },
  /** Pode cadastrar turmas e alunos? (computador local: sim; nuvem: só o administrador) */
  get canManage() {
    return this.mode !== "cloud" || localStorage.getItem(ROLE_KEY) === "admin";
  },
};

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

function errorMessage(data, status) {
  if (data && typeof data.detail === "string") return data.detail;
  if (data && Array.isArray(data.detail)) {
    return data.detail.map((d) => d.msg || "Dado inválido").join(" · ");
  }
  return `Erro ${status} ao comunicar com o servidor.`;
}

let refreshing = null;

/** Modo nuvem: renova o token vencido uma vez (sem pedir a senha de novo). */
async function refreshToken() {
  const auth = session.auth;
  if (!auth?.refresh_token) return false;
  refreshing ||= fetch("/api/auth/refresh", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: auth.refresh_token }),
  }).then(async (res) => {
    if (!res.ok) return false;
    const remember = Boolean(localStorage.getItem("cpa-auth"));
    session.saveAuth(await res.json(), remember);
    return true;
  }).catch(() => false).finally(() => { setTimeout(() => { refreshing = null; }, 0); });
  return refreshing;
}

export async function api(path, { method = "GET", json, form, blob = false, retry = true } = {}) {
  const headers = {};
  if (session.mode === "cloud") {
    const token = session.auth?.access_token;
    if (token) headers.Authorization = `Bearer ${token}`;
  } else {
    headers["X-CPA-Pin"] = session.pin || "";
  }
  let body;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  } else if (form) {
    body = form;
  }
  let res;
  try {
    res = await fetch(path, { method, headers, body });
  } catch {
    throw new ApiError(session.mode === "cloud"
      ? "Sem conexão com a internet. Tente novamente."
      : "Servidor indisponível. Verifique se o run.py está em execução.", 0);
  }
  if (res.status === 401 && session.mode === "cloud" && retry && await refreshToken()) {
    return api(path, { method, json, form, blob, retry: false });
  }
  if (res.status === 401) {
    session.clear();
    window.dispatchEvent(new CustomEvent("cpa:logout"));
  }
  if (!res.ok) {
    let data = null;
    try { data = await res.json(); } catch { data = null; }
    throw new ApiError(errorMessage(data, res.status), res.status);
  }
  if (blob) return res;
  return res.json();
}

/** Baixa um arquivo autenticado (planilha/PDF) mantendo o nome enviado pelo servidor. */
export async function download(path, fallbackName) {
  const res = await api(path, { blob: true });
  const disp = res.headers.get("Content-Disposition") || "";
  const match = /filename\*=UTF-8''([^;]+)/i.exec(disp) || /filename="([^"]+)"/i.exec(disp);
  const name = match ? decodeURIComponent(match[1]) : fallbackName;
  const url = URL.createObjectURL(await res.blob());
  const a = h("a", { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

/** Cria elementos com segurança: h("div", {class: "x", onclick}, "texto", filho). */
export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "dataset") Object.assign(el.dataset, value);
    else if (key.startsWith("on") && typeof value === "function") el.addEventListener(key.slice(2), value);
    else if (key === "value") el.value = value;
    else if (key === "checked" || key === "selected" || key === "disabled") el[key] = Boolean(value);
    else el.setAttribute(key, value === true ? "" : String(value));
  }
  append(el, children);
  return el;
}

function append(el, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
}

export function clear(el, ...children) {
  el.replaceChildren();
  append(el, children);
  return el;
}

// Ícones (SVG fixos do próprio sistema, sem dados do usuário).
const ICONS = {
  doc: '<path d="M6 3h9l5 5v13H6z"/><path d="M14 3v6h6"/><path d="M9 12h7M9 16h5"/>',
  undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
  redo: '<path d="m15 14 5-5-5-5"/><path d="M20 9H10a6 6 0 0 0 0 12h3"/>',
  alignLeft: '<path d="M4 6h16M4 10h10M4 14h16M4 18h10"/>',
  alignCenter: '<path d="M4 6h16M7 10h10M4 14h16M7 18h10"/>',
  alignRight: '<path d="M4 6h16M10 10h10M4 14h16M10 18h10"/>',
  alignJustify: '<path d="M4 6h16M4 10h16M4 14h16M4 18h16"/>',
  listBullet: '<circle cx="5" cy="7" r="1"/><circle cx="5" cy="12" r="1"/><circle cx="5" cy="17" r="1"/><path d="M9 7h11M9 12h11M9 17h11"/>',
  listNumber: '<path d="M4 5h1.5v4M4 9h3M4 14.5a1.5 1.5 0 0 1 3 0c0 1-3 2-3 3.5h3"/><path d="M10 7h10M10 12h10M10 17h10"/>',
  image: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="m21 16-5-5-9 9"/>',
  table: '<rect x="3" y="4" width="18" height="16" rx="1.5"/><path d="M3 10h18M3 15h18M9 4v16M15 4v16"/>',
  lines: '<path d="M4 8h16M4 12h16M4 16h16M4 20h16"/>',
  pageBreak: '<path d="M6 3v5h12V3M6 21v-5h12v5"/><path d="M3 12h3M9 12h2M13 12h2M18 12h3"/>',
  eraser: '<path d="m7 21-4-4 10-10 6 6-8 8z"/><path d="M11 21h10"/>',
  home: '<path d="M3 11.5 12 4l9 7.5"/><path d="M5 10v10h14V10"/><path d="M10 20v-6h4v6"/>',
  classes: '<rect x="3" y="4" width="18" height="14" rx="2"/><path d="M7 21h10M9 8h6M9 12h4"/>',
  students: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.6 3.4-5.5 6.5-5.5s5.7 1.9 6.5 5.5"/><circle cx="17.5" cy="9" r="2.5"/><path d="M16 14.6c2.6.2 4.6 1.9 5.3 4.9"/>',
  key: '<rect x="4" y="3" width="16" height="18" rx="2"/><circle cx="9" cy="8" r="1.4"/><circle cx="9" cy="12.5" r="1.4"/><circle cx="9" cy="17" r="1.4"/><path d="M13 8h4M13 12.5h4M13 17h4"/>',
  scan: '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><path d="M4 12h16"/>',
  graded: '<path d="M9 4h6l1 2h3v15H5V6h3z"/><path d="m8.5 13 2.5 2.5 4.5-5"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
  chevron: '<path d="m15 6-6 6 6 6"/>',
  logout: '<path d="M15 4h4v16h-4"/><path d="M10 8l-4 4 4 4M6 12h10"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  print: '<path d="M7 9V3h10v6"/><rect x="3" y="9" width="18" height="8" rx="2"/><path d="M7 14h10v7H7z"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/>',
  trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
  camera: '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>',
  upload: '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v4h16v-4"/>',
  download: '<path d="M12 4v12M7 11l5 5 5-5"/><path d="M4 20h16"/>',
  sheet: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M4 9h16M4 15h16M10 3v18"/>',
  pdf: '<path d="M6 3h9l5 5v13H6z"/><path d="M14 3v6h6"/><path d="M9 14h6M9 17h4"/>',
  refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
  save: '<path d="M5 3h11l3 3v15H5z"/><path d="M8 3v6h8V3M8 21v-7h8v7"/>',
  wifi: '<path d="M2 9a15 15 0 0 1 20 0M5 12.5a10 10 0 0 1 14 0M8.5 16a5 5 0 0 1 7 0"/><circle cx="12" cy="19.5" r="1"/>',
  transfer: '<path d="M4 8h13l-3-3M20 16H7l3 3"/>',
  file: '<path d="M6 3h9l5 5v13H6z"/><path d="M14 3v6h6"/>',
  face: '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><circle cx="12" cy="10" r="3"/><path d="M7.5 17c.9-2 2.6-3 4.5-3s3.6 1 4.5 3"/>',
  gallery: '<rect x="3" y="3" width="8" height="8" rx="1.5"/><rect x="13" y="3" width="8" height="8" rx="1.5"/><rect x="3" y="13" width="8" height="8" rx="1.5"/><rect x="13" y="13" width="8" height="8" rx="1.5"/>',
  close: '<path d="M6 6l12 12M18 6 6 18"/>',
};

export function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.8");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  svg.innerHTML = ICONS[name] || "";
  return svg;
}

export function toast(message, type = "ok") {
  const el = h("div", { class: `toast${type === "error" ? " toast--error" : ""}` }, message);
  document.getElementById("toasts").append(el);
  setTimeout(() => el.remove(), type === "error" ? 6000 : 3500);
}

export function handleError(err) {
  toast(err instanceof Error ? err.message : String(err), "error");
}

/** Abre o modal com conteúdo construído por `build(close)`. Retorna Promise do resultado. */
export function openModal(title, build) {
  const dialog = document.getElementById("modal");
  const body = document.getElementById("modal-body");
  return new Promise((resolve) => {
    const close = (result) => {
      dialog.close();
      resolve(result);
    };
    clear(body, h("h2", {}, title), build(close));
    dialog.onclose = () => resolve(undefined);
    dialog.showModal();
  });
}

export function confirmDialog(title, message, confirmLabel = "Confirmar", danger = true) {
  return openModal(title, (close) => h("div", {},
    h("p", { class: "muted" }, message),
    h("div", { class: "modal__actions" },
      h("button", { class: "btn btn--ghost", type: "button", onclick: () => close(false) }, "Cancelar"),
      h("button", { class: `btn ${danger ? "btn--danger" : "btn--primary"}`, type: "button", onclick: () => close(true) },
        confirmLabel))));
}

export function busy(button, isBusy, label) {
  if (!button) return;
  if (isBusy) {
    button.dataset.label = button.dataset.label || button.textContent;
    button.disabled = true;
    clear(button, h("span", { class: "spinner" }), label || "Aguarde...");
  } else {
    button.disabled = false;
    if (button._content) clear(button, ...button._content);
  }
}

/** Botão com ícone; guarda o conteúdo original para o estado "busy". */
export function button(label, { icon: iconName, variant = "primary", onclick, type = "button", size, block, title } = {}) {
  const content = [iconName ? icon(iconName) : null, label].filter(Boolean);
  const cls = ["btn", `btn--${variant}`, size ? `btn--${size}` : "", block ? "btn--block" : "",
    !label ? "btn--icon" : ""].filter(Boolean).join(" ");
  const el = h("button", { class: cls, type, onclick, title, "aria-label": title }, content);
  el._content = content;
  return el;
}

export function field(label, control, id) {
  if (id) control.id = id;
  return h("div", { class: "field" }, h("label", { for: control.id || undefined }, label), control);
}

export function emptyState(iconName, text, action) {
  return h("div", { class: "empty" }, icon(iconName), h("p", {}, text), action || null);
}

export function initials(name) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join("");
}

export function brNumber(value) {
  if (value === null || value === undefined || value === "") return "—";
  return Number(value).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function brDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}

export function classOptions(classes, selectedId, placeholder = "Escolha a turma") {
  const groups = {};
  for (const c of classes) (groups[c.segment] ||= []).push(c);
  return [
    h("option", { value: "" }, placeholder),
    ...Object.entries(groups).map(([seg, list]) => h("optgroup", { label: seg },
      list.map((c) => h("option", { value: c.id, selected: String(c.id) === String(selectedId) }, c.name)))),
  ];
}
