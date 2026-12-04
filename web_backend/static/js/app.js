// Inicialização, login por PIN, layout (sidebar retrátil + bottom tab bar) e rotas.
import { api, clear, h, handleError, icon, session } from "./core.js";
import * as inicio from "./views/inicio.js";
import * as turmas from "./views/turmas.js";
import * as alunos from "./views/alunos.js";
import * as gabarito from "./views/gabarito.js";
import * as correcao from "./views/correcao.js";
import * as corrigidas from "./views/corrigidas.js";
import * as provas from "./views/provas.js";
import * as facial from "./views/facial.js";
import * as registros from "./views/registros.js";

const ROUTES = {
  inicio: { title: "Início", icon: "home", view: inicio, tab: false },
  turmas: { title: "Turmas", short: "Turmas", icon: "classes", view: turmas },
  alunos: { title: "Alunos", short: "Alunos", icon: "students", view: alunos },
  gabarito: { title: "Cadastrar Gabarito & Imprimir Cartões", short: "Gabarito", icon: "key", view: gabarito },
  correcao: { title: "Correção de Prova", short: "Corrigir", icon: "scan", view: correcao },
  corrigidas: { title: "Provas Corrigidas", short: "Corrigidas", icon: "graded", view: corrigidas },
  provas: { title: "Provas", short: "Provas", icon: "doc", view: provas },
  facial: { title: "Cadastro Facial", short: "Facial", icon: "face", view: facial, admin: true },
  registros: { title: "Registros de Fotos", short: "Registros", icon: "gallery", view: registros, admin: true },
};

/** Menus visíveis para quem entrou (Cadastro Facial e Registros: só o administrador). */
const allowed = () => Object.entries(ROUTES).filter(([, r]) => !r.admin || session.canManage);

const $ = (id) => document.getElementById(id);
let currentCleanup = null;

function routeFromHash() {
  const [name, ...rest] = location.hash.replace(/^#\/?/, "").split("/");
  const ok = ROUTES[name] && (!ROUTES[name].admin || session.canManage);
  return { name: ok ? name : "inicio", params: rest.map(decodeURIComponent) };
}

export function navigate(name, ...params) {
  const target = `#/${[name, ...params.map(encodeURIComponent)].join("/")}`;
  if (location.hash === target) render();
  else location.hash = target;
}

function buildNav() {
  const side = $("side-nav");
  const tabs = $("tab-nav");
  clear(side, allowed().map(([key, r]) =>
    h("button", { class: "nav-item", type: "button", dataset: { route: key }, title: r.title },
      icon(r.icon), h("span", { class: "label" }, r.short || r.title))));
  clear(tabs, allowed().filter(([, r]) => r.tab !== false).map(([key, r]) =>
    h("button", { class: "tab", type: "button", dataset: { route: key } }, icon(r.icon), r.short)));
  [side, tabs].forEach((box) => box.querySelectorAll("[data-route]").forEach((el) =>
    el.addEventListener("click", () => navigate(el.dataset.route))));
}

function setTheme(dark) {
  document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
  localStorage.setItem("cpa-theme", dark ? "dark" : "light");
  paintThemeButtons();
}

function paintThemeButtons() {
  const dark = document.documentElement.getAttribute("data-theme") === "dark";
  clear($("theme-toggle"), icon(dark ? "sun" : "moon"));
  clear($("theme-toggle-side"), icon(dark ? "sun" : "moon"),
    h("span", { class: "label" }, dark ? "Modo claro" : "Modo escuro"));
}

function setupChrome() {
  buildNav();
  // Logotipos (fora do menu) levam ao Início; os botões do menu ganham o clique em buildNav().
  document.querySelectorAll(".sidebar__brand[data-route], .topbar__logo[data-route]").forEach((el) =>
    el.addEventListener("click", () => navigate(el.dataset.route)));
  paintThemeButtons();
  const toggle = () => setTheme(document.documentElement.getAttribute("data-theme") !== "dark");
  $("theme-toggle").addEventListener("click", toggle);
  $("theme-toggle-side").addEventListener("click", toggle);

  const app = $("app");
  if (localStorage.getItem("cpa-sidebar") === "collapsed") app.classList.add("is-collapsed");
  clear($("collapse"), icon("chevron"), h("span", { class: "label" }, "Recolher menu"));
  $("collapse").addEventListener("click", () => {
    app.classList.toggle("is-collapsed");
    localStorage.setItem("cpa-sidebar", app.classList.contains("is-collapsed") ? "collapsed" : "open");
  });

  clear($("logout"), icon("logout"));
  $("logout").addEventListener("click", () => {
    session.clear();
    showLogin();
  });
}

async function render() {
  const { name, params } = routeFromHash();
  const route = ROUTES[name];
  document.title = `${route.title} · CPA Gabarito`;
  $("page-title").textContent = route.title;
  document.querySelectorAll("[data-route]").forEach((el) => {
    if (el.dataset.route === name) el.setAttribute("aria-current", "page");
    else el.removeAttribute("aria-current");
  });
  document.querySelector(".tab[aria-current]")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  if (typeof currentCleanup === "function") currentCleanup();
  currentCleanup = null;
  const view = $("view");
  clear(view, h("div", { class: "empty" }, h("div", { class: "spinner spinner--dark" })));
  try {
    currentCleanup = await route.view.render(view, { params, navigate });
  } catch (err) {
    clear(view, h("div", { class: "alert alert--error" }, err.message || String(err)));
    handleError(err);
  }
  view.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

const AUTH_FORMS = ["login-form", "signin-form", "register-form", "profile-form"];

function showForm(id) {
  AUTH_FORMS.forEach((f) => $(f).classList.toggle("hidden", f !== id));
  const first = $(id).querySelector("input:not([type=checkbox])");
  if (id === "login-form") {
    $("pin").value = "";
    $("teacher-name").value = session.teacherName;
    (session.teacherName ? $("pin") : $("teacher-name")).focus();
  } else if (first) {
    first.focus();
  }
}

function setError(message) {
  const err = $("login-error");
  err.classList.toggle("hidden", !message);
  err.textContent = message || "";
}

function showLogin(message, form) {
  $("app").classList.add("hidden");
  $("login").classList.remove("hidden");
  setError(message);
  showForm(form || (session.mode === "cloud" ? "signin-form" : "login-form"));
}

async function showApp() {
  buildNav();
  $("login").classList.add("hidden");
  $("app").classList.remove("hidden");
  await render();
}

async function tryLogin(pin, remember) {
  const res = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pin }),
  });
  if (!res.ok) throw new Error("PIN incorreto. Confira o PIN exibido no terminal do servidor.");
  session.save(pin, remember);
}

/** POST sem autenticação (telas de acesso da versão online). */
async function postJson(path, json, token) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  let res;
  try {
    res = await fetch(path, { method: "POST", headers, body: JSON.stringify(json) });
  } catch {
    throw new Error("Sem conexão com a internet. Tente novamente.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = data.detail;
    throw new Error(typeof d === "string" ? d : Array.isArray(d) ? "Confira os campos preenchidos." : "Não foi possível entrar.");
  }
  return data;
}

function applyTeacher(teacher) {
  session.teacherName = teacher.full_name;
  session.role = teacher.role;
  document.body.classList.toggle("is-admin", teacher.role === "admin");
}

function busyForm(form, on) {
  const btn = form.querySelector("button[type=submit]");
  btn.disabled = on;
  if (on) { btn.dataset.label = btn.textContent; btn.textContent = "Aguarde..."; }
  else if (btn.dataset.label) btn.textContent = btn.dataset.label;
}

function setupCloudForms() {
  document.querySelectorAll("[data-auth]").forEach((b) => b.addEventListener("click", () => {
    setError("");
    showForm(`${b.dataset.auth}-form`);
  }));
  let remember = true;

  $("signin-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    busyForm(ev.target, true);
    try {
      remember = $("si-remember").checked;
      const data = await postJson("/api/auth/signin", { email: $("si-email").value, password: $("si-pass").value });
      session.saveAuth(data, remember);
      $("si-pass").value = "";
      if (data.needs_profile) {
        setError("");
        return showForm("profile-form");
      }
      applyTeacher(data.teacher);
      await showApp();
    } catch (err) {
      setError(err.message);
    } finally {
      busyForm(ev.target, false);
    }
  });

  $("register-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if ($("rg-pass").value !== $("rg-pass2").value) return setError("As senhas não conferem.");
    busyForm(ev.target, true);
    try {
      const data = await postJson("/api/auth/register", {
        full_name: $("rg-name").value, email: $("rg-email").value,
        password: $("rg-pass").value, school_code: $("rg-code").value,
      });
      session.saveAuth(data, true);
      ["rg-pass", "rg-pass2", "rg-code"].forEach((id) => { $(id).value = ""; });
      applyTeacher(data.teacher);
      await showApp();
    } catch (err) {
      setError(err.message);
    } finally {
      busyForm(ev.target, false);
    }
  });

  $("profile-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    busyForm(ev.target, true);
    try {
      const data = await postJson("/api/auth/profile",
        { full_name: $("pf-name").value, school_code: $("pf-code").value }, session.auth?.access_token);
      applyTeacher(data.teacher);
      await showApp();
    } catch (err) {
      setError(err.message);
    } finally {
      busyForm(ev.target, false);
    }
  });
}

async function boot() {
  setupChrome();
  try {
    const health = await fetch("/api/health").then((r) => r.json());
    session.mode = health.mode === "cloud" ? "cloud" : "local";
  } catch {
    session.mode = "local";
  }
  document.body.classList.toggle("is-cloud", session.mode === "cloud");
  window.addEventListener("hashchange", render);
  window.addEventListener("cpa:logout", () => showLogin(session.mode === "cloud"
    ? "Sessão expirada. Entre novamente." : "Sessão expirada. Informe o PIN novamente."));
  $("login-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    try {
      const name = $("teacher-name").value.trim();
      if (name.length < 2) throw new Error("Informe seu nome.");
      await tryLogin($("pin").value.trim(), $("remember").checked);
      session.teacherName = name;
      await showApp();
    } catch (err) {
      showLogin(err.message);
    }
  });
  setupCloudForms();

  if (session.mode === "cloud") {
    if (!session.auth?.access_token) return showLogin();
    try {
      applyTeacher(await api("/api/auth/me"));
      await showApp();
    } catch (err) {
      if (err.status === 403) return showLogin("", "profile-form");
      showLogin();
    }
    return;
  }

  if (!session.pin || !session.teacherName) return showLogin();
  try {
    await api("/api/stats");
    await showApp();
  } catch {
    showLogin();
  }
}

boot();
