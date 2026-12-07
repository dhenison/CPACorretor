// Menu Provas — monta a prova no sistema: cabeçalho fixo do CPA, editor estilo Word,
// 1 ou 2 colunas, questões objetivas/subjetivas, imagens, exportação .docx e PDF.
import {
  api, brDate, busy, button, clear, confirmDialog, emptyState, field, h, handleError, icon, openModal, session, toast,
} from "../core.js";

const SUBJECTS = ["Língua Portuguesa", "Matemática", "Ciências", "História", "Geografia", "Língua Inglesa", "Arte",
  "Educação Física", "Ensino Religioso", "Biologia", "Física", "Química", "Filosofia", "Sociologia", "Redação"];
const LETTERS = ["a", "b", "c", "d", "e"];
const SCHOOL = {
  name: "COLÉGIO PROFESSOR AFONSO",
  direction: "Direção: Jorge Afonso",
  coordination: "Coordenação: Suelma Karlene e Ismaene Reis",
  city: "Tucumã – PA",
};

// ------------------------------------------------------------------ limpeza do HTML
const ALLOWED_TAGS = new Set(["P", "DIV", "BR", "B", "STRONG", "I", "EM", "U", "SUB", "SUP", "FONT", "SPAN",
  "UL", "OL", "LI", "H1", "H2", "H3", "BLOCKQUOTE", "IMG", "TABLE", "THEAD", "TBODY", "TR", "TD", "TH"]);
const DROP_TAGS = new Set(["SCRIPT", "STYLE", "HEAD", "TITLE", "META", "LINK", "IFRAME", "OBJECT", "EMBED", "SVG",
  "MATH", "TEMPLATE", "NOSCRIPT", "BUTTON", "INPUT", "SELECT", "TEXTAREA", "FORM"]);
const ALLOWED_CLASSES = new Set(["align-left", "align-center", "align-right", "align-justify",
  ...[10, 20, 25, 30, 40, 50, 60, 70, 75, 80, 90, 100].map((w) => `img-w${w}`),
  "q", "q-num", "alt", "answer-line", "page-break", "doc-table"]);
const DATA_IMG = /^data:image\/(png|jpe?g|gif|webp|bmp);base64,/i;

/** Converte HTML (salvo ou colado) num fragmento seguro, só com as tags/classes do editor. */
function sanitize(html) {
  const doc = new DOMParser().parseFromString(`<body>${html || ""}</body>`, "text/html");
  const out = document.createDocumentFragment();
  const walk = (src, dst) => {
    for (const node of [...src.childNodes]) {
      if (node.nodeType === Node.TEXT_NODE) {
        dst.append(document.createTextNode(node.textContent));
        continue;
      }
      if (node.nodeType !== Node.ELEMENT_NODE) continue;
      const tag = node.tagName.toUpperCase();
      if (DROP_TAGS.has(tag)) continue;
      if (!ALLOWED_TAGS.has(tag)) { walk(node, dst); continue; }
      if (tag === "IMG") {
        const src2 = node.getAttribute("src") || "";
        if (!DATA_IMG.test(src2)) continue;
        const img = document.createElement("img");
        img.src = src2;
        img.alt = "";
        copyClasses(node, img, "img-w50");
        dst.append(img);
        continue;
      }
      const el = document.createElement(tag.toLowerCase());
      copyClasses(node, el);
      if (tag === "FONT" && /^[1-7]$/.test(node.getAttribute("size") || "")) el.setAttribute("size", node.getAttribute("size"));
      if ((tag === "TD" || tag === "TH")) {
        for (const a of ["colspan", "rowspan"]) if (/^\d+$/.test(node.getAttribute(a) || "")) el.setAttribute(a, node.getAttribute(a));
      }
      if (el.classList.contains("page-break")) el.contentEditable = "false";
      walk(node, el);
      dst.append(el);
    }
  };
  walk(doc.body, out);
  return out;
}

function copyClasses(from, to, fallback) {
  const list = [...from.classList].filter((c) => ALLOWED_CLASSES.has(c));
  if (!list.length && fallback) list.push(fallback);
  if (list.length) to.className = list.join(" ");
}

function fragmentToHtml(frag) {
  const box = document.createElement("div");
  box.append(frag);
  return box.innerHTML;
}

// ------------------------------------------------------------------ utilidades
function brDay(iso) {
  const [y, m, d] = String(iso || "").split("-");
  return d ? `${d} / ${m} / ${y}` : "___ / ___ / ______";
}
const todayIso = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const pad = (n) => String(n).padStart(2, "0");

async function saveBlob(res, fallback) {
  const disp = res.headers.get("Content-Disposition") || "";
  const match = /filename\*=UTF-8''([^;]+)/i.exec(disp);
  const name = match ? decodeURIComponent(match[1]) : fallback;
  const url = URL.createObjectURL(await res.blob());
  const a = h("a", { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

/** Lê a imagem e reduz se for grande (mantém a prova leve para salvar e exportar). */
async function imageToDataUrl(file) {
  const readAsUrl = (blob) => new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result);
    r.onerror = () => reject(new Error("Não foi possível ler a imagem."));
    r.readAsDataURL(blob);
  });
  if (file.size < 350_000 && /image\/(png|jpe?g|gif)/.test(file.type)) return readAsUrl(file);
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, 1400 / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/jpeg", 0.85);
}

// ------------------------------------------------------------------ entrada
export async function render(root, { params, navigate }) {
  const [id] = params;
  if (!id) return renderList(root, navigate);
  return renderEditor(root, id === "nova" ? null : Number(id), navigate);
}

// ------------------------------------------------------------------ lista
async function renderList(root, navigate) {
  const list = await api("/api/provas");
  const newBtn = button("Criar prova", { icon: "plus", variant: "accent", onclick: () => navigate("provas", "nova") });

  const card = (p) => {
    const dup = button("", { variant: "ghost", size: "sm", icon: "transfer", title: "Duplicar prova" });
    dup.addEventListener("click", async () => {
      try {
        const copy = await api(`/api/provas/${p.id}/duplicar`, { method: "POST" });
        toast("Prova duplicada.");
        navigate("provas", copy.id);
      } catch (err) { handleError(err); }
    });
    const del = button("", { variant: "danger", size: "sm", icon: "trash", title: "Excluir prova" });
    del.addEventListener("click", async () => {
      if (!await confirmDialog("Excluir prova", `Excluir "${p.title}"? Esta ação não pode ser desfeita.`, "Excluir")) return;
      try {
        await api(`/api/provas/${p.id}`, { method: "DELETE" });
        toast("Prova excluída.");
        navigate("provas");
      } catch (err) { handleError(err); }
    });
    return h("article", { class: "card class-card" },
      h("div", { class: "class-card__top" },
        h("span", { class: "badge badge--orange" }, p.subject || "Sem componente"),
        h("div", { class: "class-card__tools" }, dup, del)),
      h("h3", { class: "class-card__name" }, p.class_label || "Turma não informada"),
      h("div", { class: "class-card__meta" },
        h("span", { class: "badge" }, p.test_date ? `Data: ${brDay(p.test_date).replace(/ /g, "")}` : "Sem data"),
        h("span", { class: "badge" }, `${p.columns} coluna${p.columns === 2 ? "s" : ""}`)),
      h("p", { class: "muted small" }, `Atualizada em ${brDate(p.updated_at)}`),
      button("Abrir e editar", { icon: "edit", variant: "ghost", size: "sm", block: true,
        onclick: () => navigate("provas", p.id) }));
  };

  clear(root,
    h("section", { class: "card" },
      h("div", { class: "card__head" },
        h("div", {}, h("h2", { class: "card__title" }, "Provas"),
          h("p", { class: "muted small" }, "Monte a prova com o cabeçalho oficial do CPA, em 1 ou 2 colunas, e exporte em Word (.docx) ou PDF.")),
        newBtn)),
    list.length
      ? h("div", { class: "grid grid--cards mt" }, list.map(card))
      : h("div", { class: "card mt" }, emptyState("doc", "Nenhuma prova criada ainda.", button("Criar a primeira prova", {
        icon: "plus", onclick: () => navigate("provas", "nova") }))));
}

// ------------------------------------------------------------------ editor
async function renderEditor(root, provaId, navigate) {
  let prova = provaId ? await api(`/api/provas/${provaId}`) : null;
  const classes = await api("/api/classes").catch(() => []);

  // ---- campos do cabeçalho (os únicos que mudam no cabeçalho oficial)
  const fTeacher = h("input", { class: "input", maxlength: 80, value: prova?.teacher_name ?? session.teacherName ?? "",
    placeholder: "Nome do professor(a)" });
  const fClass = h("input", { class: "input", maxlength: 80, list: "prova-turmas", value: prova?.class_label ?? "",
    placeholder: "Ex.: 1ª Série / 101 / Ensino Médio" });
  const turmasList = h("datalist", { id: "prova-turmas" },
    classes.map((c) => h("option", { value: `${c.name} / ${c.segment}` })));
  const fDate = h("input", { class: "input", type: "date", value: prova ? (prova.test_date || "") : todayIso() });
  const fSubject = h("input", { class: "input", maxlength: 60, list: "prova-componentes", value: prova?.subject ?? "",
    placeholder: "Ex.: Física" });
  const subjectsList = h("datalist", { id: "prova-componentes" }, SUBJECTS.map((s) => h("option", { value: s })));
  const fValue = h("input", { class: "input", maxlength: 12, inputmode: "decimal", value: prova?.total_value ?? "",
    placeholder: "Ex.: 7,0" });
  let columns = prova?.columns === 2 ? 2 : 1;
  // ---- espaçamento das folhas (mm). Página 1 tem o cabeçalho; as demais só o conteúdo.
  const SPACING_DEFAULT = { p1_top: 12.7, p1_gap: 5, p1_bottom: 12.7, pn_top: 12.7, pn_bottom: 12.7 };
  const SPACING_LIMITS = { p1_top: [5, 40], p1_gap: [0, 30], p1_bottom: [5, 40], pn_top: [5, 40], pn_bottom: [5, 40] };
  const spacing = { ...SPACING_DEFAULT, ...(prova?.spacing || {}) };
  const spacingInputs = {};
  for (const key of Object.keys(SPACING_DEFAULT)) {
    const [min, max] = SPACING_LIMITS[key];
    spacingInputs[key] = h("input", { class: "input", type: "number", min, max, step: "0.5", inputmode: "decimal",
      value: String(spacing[key]) });
  }
  const colBtns = [1, 2].map((n) => h("button", { class: "seg__btn", type: "button", "aria-pressed": String(columns === n) },
    n === 1 ? "1 coluna" : "2 colunas"));

  // ---- cabeçalho na folha (somente leitura, igual ao modelo)
  const hValue = h("td", { class: "ph-center", colspan: "1" });
  const hClass = h("td", {});
  const hDate = h("td", {});
  const hTeacher = h("td", {});
  const hSubject = h("td", { class: "ph-center ph-bold", colspan: "2" });
  const hCity = h("td", { class: "ph-center" });
  const head = h("table", { class: "prova-head" },
    h("colgroup", {}, h("col", { class: "ph-c1" }), h("col", { class: "ph-c2" }), h("col", { class: "ph-c3" })),
    h("tbody", {},
      h("tr", {}, h("td", { class: "ph-logos", colspan: "3" },
        h("img", { src: "/static/img/prova/logos-cabecalho.jpg", alt: "Logos do CPA e parceiros" }))),
      h("tr", {}, h("td", { class: "ph-bold", colspan: "2" }, SCHOOL.name), hValue),
      h("tr", {}, h("td", { colspan: "2" }, h("span", { class: "ph-line" }, "Aluno (a):", h("span", { class: "ph-fill" }),
        "Nº.", h("span", { class: "ph-fill ph-fill--sm" }), ".")), h("td", { class: "ph-nota", rowspan: "4" }, "NOTA:")),
      h("tr", {}, hClass, hDate),
      h("tr", {}, hTeacher, h("td", {}, SCHOOL.direction)),
      h("tr", {}, h("td", { colspan: "2" }, SCHOOL.coordination)),
      h("tr", {}, hSubject, hCity)));

  function paintHeader() {
    const value = fValue.value.trim();
    hValue.textContent = value ? `Valor: ${value} pontos.` : "Valor: ______ pontos.";
    hClass.textContent = fClass.value.trim() || "Série / Turma / Modalidade";
    hDate.textContent = `Data: ${brDay(fDate.value)}.`;
    hTeacher.textContent = `Professor: ${fTeacher.value.trim()}`;
    hSubject.textContent = `AVALIAÇÃO DE ${fSubject.value.trim().toUpperCase()}`;
    hCity.textContent = `${SCHOOL.city} ${(fDate.value || todayIso()).slice(0, 4)}`;
  }

  // ---- corpo editável
  // O conteúdo fica em "folhas" (section.prova-sheet), uma por página A4. Ao passar do fim da página,
  // o paginador leva os blocos para a folha seguinte. O cabeçalho só existe na primeira página.
  const body = h("div", { class: "prova-body", contenteditable: "true", spellcheck: "true", lang: "pt-BR",
    role: "textbox", "aria-multiline": "true", "aria-label": "Conteúdo da prova" });
  const newSheet = () => h("section", { class: "prova-sheet" });
  const isSheet = (n) => n && n.nodeType === 1 && n.classList.contains("prova-sheet");
  const sheetsOf = () => [...body.children].filter(isSheet);
  const lastSheet = () => sheetsOf().pop() || body.appendChild(newSheet());
  {
    const first = newSheet();
    first.append(sanitize(prova?.content_html || ""));
    if (!first.textContent.trim() && !first.querySelector("img")) clear(first, h("p", {}, h("br")));
    body.append(first);
  }
  const page = h("div", { class: "prova-page" }, head, body);
  function applySpacing() {
    for (const [key, val] of Object.entries(spacing)) page.style.setProperty(`--${key.replace("_", "-")}`, `${val}mm`);
  }
  applySpacing();
  const setColumns = (n) => {
    columns = n;
    body.classList.toggle("cols-2", n === 2);
    colBtns.forEach((b, i) => b.setAttribute("aria-pressed", String(i + 1 === n)));
    schedulePaginate(0);
  };

  // ---- paginação automática
  const MM = 96 / 25.4;                 // px por milímetro (CSS)
  const PAGE_MM = 297;                  // altura da folha A4
  const SLACK_MM = 1;                   // folga para a impressão nunca empurrar 1 linha para outra página
  const INLINE = /^(#text|B|STRONG|I|EM|U|SUB|SUP|FONT|SPAN|BR|IMG|A)$/i;
  let paginateTimer = null;
  function schedulePaginate(delay = 250) {
    clearTimeout(paginateTimer);
    paginateTimer = setTimeout(paginate, delay);
  }
  function normalizeSheets() {
    // Tudo dentro de folhas; texto solto vira parágrafo; folhas vazias somem (menos a primeira).
    let prev = null;
    for (const node of [...body.childNodes]) {
      if (isSheet(node)) { prev = node; continue; }
      if (node.nodeType === 3 && !node.textContent.trim()) { node.remove(); continue; }
      if (!prev) { prev = newSheet(); body.insertBefore(prev, node); }
      prev.append(node);
    }
    if (!sheetsOf().length) body.append(newSheet());
    for (const sheet of sheetsOf()) {
      let wrap = null;
      for (const node of [...sheet.childNodes]) {
        const inline = node.nodeType === 3 || (node.nodeType === 1 && INLINE.test(node.tagName));
        if (!inline) { wrap = null; continue; }
        if (node.nodeType === 3 && !node.textContent.trim() && !wrap) { node.remove(); continue; }
        if (!wrap) { wrap = document.createElement("p"); sheet.insertBefore(wrap, node); }
        wrap.append(node);
      }
    }
    const all = sheetsOf();
    all.slice(1).forEach((sh) => { if (!sh.firstChild) sh.remove(); });
    const first = sheetsOf()[0];
    if (!first.firstChild) first.append(h("p", {}, h("br")));
  }
  function sheetHeightPx(index) {
    const usefulMm = index === 0
      ? PAGE_MM - spacing.p1_top - spacing.p1_bottom - spacing.p1_gap
      : PAGE_MM - spacing.pn_top - spacing.pn_bottom;
    const headPx = index === 0 ? head.getBoundingClientRect().height : 0;
    return Math.max(30 * MM, (usefulMm - SLACK_MM) * MM - headPx);
  }
  // Um bloco "transborda" quando cai numa coluna extra, à direita da folha (column-fill: auto + altura fixa).
  const overflows = (sheet, el) => {
    const right = sheet.getBoundingClientRect().right;
    return [...el.getClientRects()].some((r) => r.width > 0 && r.left >= right - 1);
  };
  const endsWithBreak = (sheet) => sheet.lastElementChild?.classList.contains("page-break");
  function paginate() {
    if (!body.isConnected) return;
    const sel = document.getSelection();
    const keep = sel.rangeCount && body.contains(sel.anchorNode)
      ? [sel.anchorNode, sel.anchorOffset, sel.focusNode, sel.focusOffset] : null;
    normalizeSheets();
    let sheets = sheetsOf();
    for (let i = 0; i < sheets.length; i++) {
      const sheet = sheets[i];
      sheet.scrollLeft = 0;
      sheet.style.height = `${sheetHeightPx(i)}px`;
      let next = sheets[i + 1];
      // 1) puxa blocos da folha seguinte enquanto couberem
      while (next && next.firstElementChild && !endsWithBreak(sheet)) {
        const el = next.firstElementChild;
        sheet.append(el);
        if (overflows(sheet, el)) { next.prepend(el); break; }
      }
      if (next && !next.firstChild) { next.remove(); sheets = sheetsOf(); next = sheets[i + 1]; }
      // 2) empurra para a folha seguinte o que passou do fim da página (ou vem depois de uma quebra manual)
      const kids = [...sheet.children];
      let cut = kids.findIndex((el, k) => (k > 0 && overflows(sheet, el)) || (k > 0 && kids[k - 1].classList.contains("page-break")));
      if (cut > 0) {
        if (!next) { next = newSheet(); sheet.after(next); sheets = sheetsOf(); }
        next.prepend(...kids.slice(cut));
      }
    }
    sheetsOf().forEach((sh, i) => { sh.dataset.page = `Página ${i + 1} de ${sheetsOf().length}`; });
    if (keep && keep[0].isConnected && keep[2].isConnected) {
      try { sel.setBaseAndExtent(keep[0], keep[1], keep[2], keep[3]); } catch { /* seleção mudou */ }
    }
    if (selectedImage) placeImgBar();
  }
  body.addEventListener("load", () => schedulePaginate(50), true);   // imagem terminou de carregar
  // O logo do cabeçalho carrega depois da 1ª paginação: sem isto a página 1 ficava alta demais e o texto passava do fim.
  head.querySelector("img").addEventListener("load", () => schedulePaginate(0));
  let headHeight = 0;
  const headObserver = typeof ResizeObserver === "function" ? new ResizeObserver(() => {
    const hh = Math.round(head.getBoundingClientRect().height);
    if (hh !== headHeight) { headHeight = hh; schedulePaginate(0); }
  }) : null;
  headObserver?.observe(head);

  setColumns(columns);
  colBtns.forEach((b, i) => b.addEventListener("click", () => { setColumns(i + 1); changed(); }));

  // ---- seleção (para os botões da barra não perderem o cursor)
  let savedRange = null;
  const onSelection = () => {
    const sel = document.getSelection();
    if (sel.rangeCount && body.contains(sel.getRangeAt(0).commonAncestorContainer)) savedRange = sel.getRangeAt(0).cloneRange();
  };
  document.addEventListener("selectionchange", onSelection);
  function restoreSelection() {
    body.focus({ preventScroll: true });
    const sel = document.getSelection();
    if (savedRange && body.contains(savedRange.commonAncestorContainer)) {
      sel.removeAllRanges();
      sel.addRange(savedRange);
    } else {
      const r = document.createRange();
      r.selectNodeContents(body);
      r.collapse(false);
      sel.removeAllRanges();
      sel.addRange(r);
    }
  }
  const exec = (cmd, value = null) => {
    restoreSelection();
    document.execCommand(cmd, false, value);
    onSelection();
    changed();
  };
  const insertHtml = (html) => exec("insertHTML", html);
  /** Insere blocos (questões, imagens, tabelas...) depois do parágrafo onde está o cursor. */
  function insertBlocks(html) {
    restoreSelection();
    const tpl = document.createElement("template");
    tpl.innerHTML = html;
    const nodes = [...tpl.content.childNodes];
    const sel = document.getSelection();
    let anchor = sel.rangeCount ? sel.getRangeAt(0).startContainer : null;
    while (anchor && !isSheet(anchor.parentNode)) anchor = anchor.parentNode;
    const isEmpty = (el) => el && el.nodeType === 1 && el.tagName === "P" && !el.textContent.trim() && !el.querySelector("img");
    if (anchor && isEmpty(anchor)) {
      anchor.replaceWith(...nodes);
    } else if (anchor) {
      anchor.after(...nodes);
    } else {
      lastSheet().append(...nodes);
    }
    const last = nodes[nodes.length - 1];
    const r = document.createRange();
    r.selectNodeContents(last.nodeType === 1 ? last : body);
    r.collapse(false);
    sel.removeAllRanges();
    sel.addRange(r);
    savedRange = r.cloneRange();
    changed();
  }
  try { document.execCommand("defaultParagraphSeparator", false, "p"); } catch { /* navegador antigo */ }

  // ---- alinhamento por classe (CSP não permite estilos inline)
  const BLOCK_SEL = "p, div:not(.page-break), li, h1, h2, h3, td, th, blockquote";
  function selectedBlocks(retry = true) {
    restoreSelection();
    const sel = document.getSelection();
    if (!sel.rangeCount) return [];
    const range = sel.getRangeAt(0);
    const leafs = [...body.querySelectorAll(BLOCK_SEL)].filter((b) => !b.querySelector(BLOCK_SEL) && range.intersectsNode(b));
    if (leafs.length) return leafs;
    let node = range.startContainer.nodeType === 1 ? range.startContainer : range.startContainer.parentElement;
    while (node && node !== body && !node.matches(BLOCK_SEL)) node = node.parentElement;
    if (node && node !== body) return [node];
    // texto solto direto no corpo: envolve num parágrafo
    if (!retry) return [];
    document.execCommand("formatBlock", false, "p");
    return selectedBlocks(false);
  }
  function align(kind) {
    const blocks = selectedImage ? [selectedImage.closest(BLOCK_SEL) || selectedImage.parentElement] : selectedBlocks();
    for (const b of blocks) {
      if (!b || b === body) continue;
      b.classList.remove("align-left", "align-center", "align-right", "align-justify");
      if (kind !== "left") b.classList.add(`align-${kind}`);
    }
    changed();
  }

  // ---- imagens: clique na imagem -> barra flutuante (tamanho, alinhar, excluir) + alça para arrastar
  const IMG_STEPS = [10, 20, 25, 30, 40, 50, 60, 70, 75, 80, 90, 100];
  const IMG_CLASSES = IMG_STEPS.map((w) => `img-w${w}`);
  let selectedImage = null;
  const setImgWidth = (img, w) => {
    img.classList.remove(...IMG_CLASSES);
    img.classList.add(`img-w${w}`);
  };
  const imgWidthOf = (img) => Number((IMG_CLASSES.find((c) => img.classList.contains(c)) || "img-w50").slice(5));
  const imgLabel = h("span", { class: "img-bar__size" });
  const imgBtn = (label, title, action, cls = "") => {
    const b = h("button", { class: `img-bar__btn ${cls}`.trim(), type: "button", title, "aria-label": title },
      label.startsWith("@") ? icon(label.slice(1)) : label);
    b.addEventListener("mousedown", (ev) => ev.preventDefault());
    b.addEventListener("click", (ev) => { ev.stopPropagation(); action(); });
    return b;
  };
  function stepImg(dir) {
    if (!selectedImage) return;
    const i = IMG_STEPS.indexOf(imgWidthOf(selectedImage));
    const next = IMG_STEPS[Math.max(0, Math.min(IMG_STEPS.length - 1, (i < 0 ? 5 : i) + dir))];
    setImgWidth(selectedImage, next);
    changed();
    placeImgBar();
  }
  function alignImg(kind) {
    const p = selectedImage?.closest("p, div");
    if (!p || p === body) return;
    p.classList.remove("align-left", "align-center", "align-right", "align-justify");
    if (kind !== "left") p.classList.add(`align-${kind}`);
    changed();
    placeImgBar();
  }
  function deleteImage() {
    const img = selectedImage;
    if (!img) return;
    const p = img.closest("p, div");
    selectImage(null);
    img.remove();
    if (p && p !== body && !p.textContent.trim() && !p.querySelector("img")) {
      if (p.nextElementSibling || p.previousElementSibling) p.remove();
      else clear(p, h("br"));
    }
    if (!body.querySelector("p, li, td, img, table")) clear(body, h("p", {}, h("br")));
    changed();
    toast("Imagem excluída.");
  }
  const imgBar = h("div", { class: "img-bar hidden", contenteditable: "false" },
    imgBtn("−", "Diminuir a imagem", () => stepImg(-1)), imgLabel, imgBtn("+", "Aumentar a imagem", () => stepImg(1)),
    h("span", { class: "img-bar__sep" }),
    ...[25, 50, 75, 100].map((w) => imgBtn(`${w}%`, `Largura ${w}% da coluna`, () => {
      setImgWidth(selectedImage, w); changed(); placeImgBar();
    })),
    h("span", { class: "img-bar__sep" }),
    imgBtn("@alignLeft", "Imagem à esquerda", () => alignImg("left")),
    imgBtn("@alignCenter", "Imagem centralizada", () => alignImg("center")),
    imgBtn("@alignRight", "Imagem à direita", () => alignImg("right")),
    h("span", { class: "img-bar__sep" }),
    imgBtn("@trash", "Excluir imagem (tecla Delete)", deleteImage, "img-bar__btn--danger"));
  const imgHandle = h("span", { class: "img-handle hidden", title: "Arraste para redimensionar", contenteditable: "false" });

  function placeImgBar() {
    if (!selectedImage || !selectedImage.isConnected) { selectImage(null); return; }
    const pr = page.getBoundingClientRect();
    const r = selectedImage.getBoundingClientRect();
    imgLabel.textContent = `${imgWidthOf(selectedImage)}%`;
    const barW = imgBar.offsetWidth || 420;
    let left = r.left - pr.left + r.width / 2 - barW / 2;
    left = Math.max(4, Math.min(pr.width - barW - 4, left));
    // Acima da imagem; se a barra de ferramentas fixa cobriria, vai para baixo da imagem.
    const tb = document.querySelector(".prova-toolbar")?.getBoundingClientRect();
    const barH = imgBar.offsetHeight || 42;
    const fitsAbove = r.top - barH - 8 > Math.max(tb ? tb.bottom : 0, 0);
    imgBar.style.left = `${left}px`;
    imgBar.style.top = `${fitsAbove ? r.top - pr.top - barH - 8 : r.bottom - pr.top + 10}px`;
    imgHandle.style.left = `${r.right - pr.left - 7}px`;
    imgHandle.style.top = `${r.bottom - pr.top - 7}px`;
  }
  function selectImage(img) {
    body.querySelectorAll("img.is-selected").forEach((i) => i.classList.remove("is-selected"));
    selectedImage = img;
    if (img) img.classList.add("is-selected");
    imgBar.classList.toggle("hidden", !img);
    imgHandle.classList.toggle("hidden", !img);
    if (img) placeImgBar();
  }
  // Arrastar a alça: a largura acompanha o mouse/dedo e encaixa em 10%, 20%, 25%... 100% da coluna.
  imgHandle.addEventListener("pointerdown", (ev) => {
    if (!selectedImage) return;
    ev.preventDefault();
    imgHandle.setPointerCapture(ev.pointerId);
    const img = selectedImage;
    const colW = (img.closest("p, div, td") || body).getBoundingClientRect().width || 1;
    const startX = ev.clientX;
    const startW = img.getBoundingClientRect().width;
    const centered = img.closest(".align-center") ? 2 : 1;
    const move = (e) => {
      const pct = ((startW + (e.clientX - startX) * centered) / colW) * 100;
      const snap = IMG_STEPS.reduce((a, b) => (Math.abs(b - pct) < Math.abs(a - pct) ? b : a));
      if (snap !== imgWidthOf(img)) { setImgWidth(img, snap); placeImgBar(); }
    };
    const up = () => {
      imgHandle.removeEventListener("pointermove", move);
      imgHandle.removeEventListener("pointerup", up);
      imgHandle.removeEventListener("pointercancel", up);
      changed();
    };
    imgHandle.addEventListener("pointermove", move);
    imgHandle.addEventListener("pointerup", up);
    imgHandle.addEventListener("pointercancel", up);
  });
  body.addEventListener("keydown", (ev) => {
    if (selectedImage && (ev.key === "Delete" || ev.key === "Backspace")) {
      ev.preventDefault();
      deleteImage();
    } else if (selectedImage && ev.key === "Escape") {
      selectImage(null);
    } else if (selectedImage && !ev.ctrlKey && !ev.metaKey && ev.key.length === 1) {
      selectImage(null);
    }
  });
  window.addEventListener("resize", placeImgBar);
  window.addEventListener("scroll", placeImgBar, { passive: true });
  body.addEventListener("input", () => { if (selectedImage) placeImgBar(); });
  const imgTools = h("span", { class: "hidden" });   // (barra antiga substituída pela barra flutuante)
  page.append(imgBar, imgHandle);
  const PLACEHOLDER = "Digite o enunciado da questão.";
  body.addEventListener("click", (ev) => {
    selectImage(ev.target.tagName === "IMG" ? ev.target : null);
    // clicar no enunciado de exemplo seleciona o texto: é só digitar por cima
    const q = ev.target.closest?.(".q");
    if (!q) return;
    const walker = document.createTreeWalker(q, NodeFilter.SHOW_TEXT);
    for (let t = walker.nextNode(); t; t = walker.nextNode()) {
      const i = t.textContent.indexOf(PLACEHOLDER);
      if (i >= 0) {
        const r = document.createRange();
        r.setStart(t, i);
        r.setEnd(t, i + PLACEHOLDER.length);
        const sel = document.getSelection();
        sel.removeAllRanges();
        sel.addRange(r);
        break;
      }
    }
  });
  async function insertImages(files) {
    for (const file of files) {
      if (!file.type.startsWith("image/")) continue;
      try {
        const url = await imageToDataUrl(file);
        insertBlocks(`<p class="align-center"><img class="img-w50" src="${url}" alt=""></p><p><br></p>`);
      } catch (err) { handleError(err); }
    }
  }
  const fileInput = h("input", { type: "file", accept: "image/*", multiple: true, class: "hidden" });
  fileInput.addEventListener("change", () => { insertImages([...fileInput.files]); fileInput.value = ""; });

  // ---- colar / arrastar
  body.addEventListener("paste", (ev) => {
    const data = ev.clipboardData;
    if (!data) return;
    onSelection();
    const files = [...data.files].filter((f) => f.type.startsWith("image/"));
    const html = data.getData("text/html");
    ev.preventDefault();
    if (files.length && !html) { insertImages(files); return; }
    if (html) {
      const clean = fragmentToHtml(sanitize(html.replace(/<!--[\s\S]*?-->/g, "")));
      if (clean.trim()) { insertHtml(clean); return; }
      if (files.length) { insertImages(files); return; }
    }
    const text = data.getData("text/plain");
    if (text) exec("insertText", text);
  });
  body.addEventListener("drop", (ev) => {
    const files = [...(ev.dataTransfer?.files || [])].filter((f) => f.type.startsWith("image/"));
    if (!files.length) return;
    ev.preventDefault();
    const range = document.caretRangeFromPoint?.(ev.clientX, ev.clientY);
    if (range) savedRange = range;
    insertImages(files);
  });

  // ---- questões
  const nextNumber = () => body.querySelectorAll(".q-num").length + 1;
  const objectiveHtml = (n, alts) => `<p class="q"><b class="q-num">${pad(n)}-</b> ${PLACEHOLDER}</p>`
    + LETTERS.slice(0, alts).map((l) => `<p class="alt">${l})&nbsp;</p>`).join("");
  const subjectiveHtml = (n, lines) => `<p class="q"><b class="q-num">${pad(n)}-</b> ${PLACEHOLDER}</p>`
    + `<p class="answer-line"><br></p>`.repeat(lines);
  function renumber() {
    body.querySelectorAll(".q-num").forEach((el, i) => { el.textContent = `${pad(i + 1)}-`; });
    changed();
  }
  const qObj = h("input", { class: "input", type: "number", min: 0, max: 60, value: 10 });
  const qAlts = h("select", { class: "select" }, h("option", { value: 5 }, "a) a e)"), h("option", { value: 4 }, "a) a d)"));
  const qSubj = h("input", { class: "input", type: "number", min: 0, max: 30, value: 0 });
  const qLines = h("input", { class: "input", type: "number", min: 1, max: 30, value: 5 });
  const qBtn = button("Inserir questões", { icon: "plus", variant: "accent", block: true, onclick: () => {
    const nObj = Math.max(0, Math.min(60, Number(qObj.value) || 0));
    const nSubj = Math.max(0, Math.min(30, Number(qSubj.value) || 0));
    if (!nObj && !nSubj) { toast("Informe a quantidade de questões.", "error"); return; }
    let n = nextNumber();
    let html = "";
    for (let i = 0; i < nObj; i++) html += objectiveHtml(n++, Number(qAlts.value));
    for (let i = 0; i < nSubj; i++) html += subjectiveHtml(n++, Math.max(1, Math.min(30, Number(qLines.value) || 5)));
    // se o corpo está vazio, substitui; senão insere ao final
    if (!body.textContent.trim() && !body.querySelector("img")) clear(body, newSheet());
    const range = document.createRange();
    range.selectNodeContents(lastSheet().lastElementChild || lastSheet());
    range.collapse(false);
    savedRange = range;
    insertBlocks(`${html}<p><br></p>`);
    toast(`${nObj + nSubj} questões inseridas. Clique no texto para editar os enunciados.`);
  } });

  // ---- barra de ferramentas
  function tbBtn(label, title, action, cls = "") {
    const content = label.startsWith("@") ? icon(label.slice(1)) : label;
    const b = h("button", { class: `tb-btn ${cls}`.trim(), type: "button", title, "aria-label": title }, content);
    b.addEventListener("mousedown", (ev) => ev.preventDefault());
    b.addEventListener("click", action);
    return b;
  }
  const sizeSel = h("select", { class: "select tb-select", title: "Tamanho da letra", "aria-label": "Tamanho da letra" },
    h("option", { value: "" }, "Tamanho"), h("option", { value: "2" }, "Pequena (10)"), h("option", { value: "3" }, "Normal (12)"),
    h("option", { value: "4" }, "Média (14)"), h("option", { value: "5" }, "Grande (18)"), h("option", { value: "6" }, "Título (24)"));
  sizeSel.addEventListener("change", () => { if (sizeSel.value) exec("fontSize", sizeSel.value); sizeSel.value = ""; });

  async function insertTable() {
    const rowsIn = h("input", { class: "input", type: "number", min: 1, max: 30, value: 3 });
    const colsIn = h("input", { class: "input", type: "number", min: 1, max: 8, value: 2 });
    const ok = await openModal("Inserir tabela", (close) => h("div", { class: "stack" },
      h("div", { class: "grid grid--2" }, field("Linhas", rowsIn, "tb-rows"), field("Colunas", colsIn, "tb-cols")),
      h("div", { class: "modal__actions" },
        button("Cancelar", { variant: "ghost", onclick: () => close(false) }),
        button("Inserir", { onclick: () => close(true) }))));
    if (!ok) return;
    const r = Math.max(1, Math.min(30, Number(rowsIn.value) || 1));
    const c = Math.max(1, Math.min(8, Number(colsIn.value) || 1));
    const row = `<tr>${"<td><br></td>".repeat(c)}</tr>`;
    insertBlocks(`<table class="doc-table"><tbody>${row.repeat(r)}</tbody></table><p><br></p>`);
  }
  async function insertLines() {
    const linesIn = h("input", { class: "input", type: "number", min: 1, max: 40, value: 5 });
    const ok = await openModal("Linhas de resposta", (close) => h("div", { class: "stack" },
      field("Quantidade de linhas", linesIn, "tb-lines"),
      h("div", { class: "modal__actions" },
        button("Cancelar", { variant: "ghost", onclick: () => close(false) }),
        button("Inserir", { onclick: () => close(true) }))));
    if (ok) insertBlocks(`${`<p class="answer-line"><br></p>`.repeat(Math.max(1, Math.min(40, Number(linesIn.value) || 1)))}<p><br></p>`);
  }

  const toolbar = h("div", { class: "prova-toolbar", role: "toolbar", "aria-label": "Formatação" },
    h("div", { class: "tb-group" },
      tbBtn("@undo", "Desfazer (Ctrl+Z)", () => exec("undo")), tbBtn("@redo", "Refazer (Ctrl+Y)", () => exec("redo"))),
    h("div", { class: "tb-group" },
      tbBtn("B", "Negrito (Ctrl+B)", () => exec("bold"), "tb-b"), tbBtn("I", "Itálico (Ctrl+I)", () => exec("italic"), "tb-i"),
      tbBtn("U", "Sublinhado (Ctrl+U)", () => exec("underline"), "tb-u"),
      tbBtn("x²", "Sobrescrito", () => exec("superscript")), tbBtn("x₂", "Subscrito", () => exec("subscript")),
      sizeSel, tbBtn("@eraser", "Limpar formatação", () => exec("removeFormat"))),
    h("div", { class: "tb-group" },
      tbBtn("@alignLeft", "Alinhar à esquerda", () => align("left")), tbBtn("@alignCenter", "Centralizar", () => align("center")),
      tbBtn("@alignRight", "Alinhar à direita", () => align("right")), tbBtn("@alignJustify", "Justificar", () => align("justify"))),
    h("div", { class: "tb-group" },
      tbBtn("@listBullet", "Lista com marcadores", () => exec("insertUnorderedList")),
      tbBtn("@listNumber", "Lista numerada", () => exec("insertOrderedList"))),
    h("div", { class: "tb-group" },
      tbBtn("@image", "Inserir imagem (também dá para colar com Ctrl+V)", () => { onSelection(); fileInput.click(); }),
      tbBtn("@table", "Inserir tabela", insertTable)),
    h("div", { class: "tb-group" },
      tbBtn("+ Objetiva", "Inserir questão objetiva aqui", () => { insertBlocks(objectiveHtml(nextNumber(), Number(qAlts.value))); renumber(); }),
      tbBtn("+ Subjetiva", "Inserir questão subjetiva aqui", () => { insertBlocks(subjectiveHtml(nextNumber(), Number(qLines.value) || 5)); renumber(); }),
      tbBtn("@lines", "Inserir linhas de resposta", insertLines),
      tbBtn("@pageBreak", "Quebra de página", () => insertBlocks('<div class="page-break" contenteditable="false"></div><p><br></p>')),
      tbBtn("Renumerar", "Renumerar as questões em ordem", renumber)),
    imgTools, fileInput);

  // ---- salvar automaticamente
  const status = h("span", { class: "muted small prova-status" }, provaId ? "Salvo" : "Ainda não salvo");
  let dirty = false;
  let timer = null;
  let saving = null;
  function payload() {
    const clone = body.cloneNode(true);
    clone.querySelectorAll(".is-selected").forEach((el) => el.classList.remove("is-selected"));
    clone.querySelectorAll(".prova-sheet").forEach((sh) => sh.replaceWith(...sh.childNodes));
    return {
      teacher_name: fTeacher.value, class_label: fClass.value, subject: fSubject.value,
      test_date: fDate.value || null, total_value: fValue.value, columns, content_html: clone.innerHTML,
      spacing: { ...spacing },
    };
  }
  function changed() {
    paintHeader();
    schedulePaginate();
    dirty = true;
    status.textContent = "Alterações não salvas...";
    clearTimeout(timer);
    timer = setTimeout(save, 2000);
  }
  async function save() {
    clearTimeout(timer);
    if (saving) await saving;
    if (!dirty) return;
    dirty = false;
    status.textContent = "Salvando...";
    saving = (async () => {
      try {
        prova = prova
          ? await api(`/api/provas/${prova.id}`, { method: "PUT", json: payload() })
          : await api("/api/provas", { method: "POST", json: payload() });
        history.replaceState(null, "", `#/provas/${prova.id}`);
        const t = new Date();
        status.textContent = `Salvo às ${pad(t.getHours())}:${pad(t.getMinutes())}`;
      } catch (err) {
        dirty = true;
        status.textContent = "Erro ao salvar";
        handleError(err);
      }
    })();
    await saving;
    saving = null;
  }
  body.addEventListener("input", changed);
  [fTeacher, fClass, fDate, fSubject, fValue].forEach((el) => el.addEventListener("input", changed));
  for (const [key, input] of Object.entries(spacingInputs)) {
    const read = (commit) => {
      const [min, max] = SPACING_LIMITS[key];
      const raw = parseFloat(String(input.value).replace(",", "."));
      if (Number.isNaN(raw)) { if (commit) input.value = String(spacing[key]); return; }
      const val = Math.min(max, Math.max(min, Math.round(raw * 10) / 10));
      if (commit) input.value = String(val);
      if (val === spacing[key]) return;
      spacing[key] = val;
      applySpacing();
      changed();
    };
    input.addEventListener("input", () => read(false));
    input.addEventListener("change", () => read(true));
  }
  const spacingReset = button("Restaurar padrão", { icon: "refresh", variant: "ghost", onclick: () => {
    Object.assign(spacing, SPACING_DEFAULT);
    for (const [key, input] of Object.entries(spacingInputs)) input.value = String(spacing[key]);
    applySpacing();
    changed();
  } });

  // ---- exportar
  const docxBtn = button("Word (.docx)", { icon: "download", variant: "ghost" });
  docxBtn.addEventListener("click", async () => {
    busy(docxBtn, true, "Gerando...");
    try {
      const res = await api("/api/provas/exportar/docx", { method: "POST", json: payload(), blob: true });
      await saveBlob(res, "Prova_CPA.docx");
      toast("Arquivo Word gerado.");
    } catch (err) { handleError(err); } finally { busy(docxBtn, false); }
  });
  const pdfBtn = button("PDF", { icon: "pdf", variant: "ghost" });
  pdfBtn.addEventListener("click", () => {
    selectImage(null);
    toast('Na janela de impressão, escolha "Salvar como PDF" (papel A4, margens padrão).');
    document.body.classList.add("print-prova");
    setTimeout(() => window.print(), 50);
  });
  const afterPrint = () => document.body.classList.remove("print-prova");
  window.addEventListener("afterprint", afterPrint);
  const saveBtn = button("Salvar", { icon: "save", onclick: () => { dirty = true; save(); } });

  const side = h("aside", { class: "prova-side" },
    h("section", { class: "card stack" },
      h("h2", { class: "card__title" }, "Cabeçalho da prova"),
      h("p", { class: "muted small" }, "O cabeçalho segue o modelo oficial do CPA. Só estes campos mudam; o nome do aluno fica em branco para ele preencher."),
      field("Professor(a)", fTeacher, "pv-teacher"),
      field("Turma / Série / Modalidade", fClass, "pv-class"), turmasList,
      field("Data da avaliação", fDate, "pv-date"),
      field("Componente (Avaliação de...)", fSubject, "pv-subject"), subjectsList,
      field("Valor (pontos)", fValue, "pv-value"),
      h("div", { class: "field" }, h("label", {}, "Diagramação"), h("div", { class: "seg" }, colBtns))),
    h("section", { class: "card stack mt" },
      h("h2", { class: "card__title" }, "Espaçamento das páginas"),
      h("p", { class: "muted small" }, "Medidas em milímetros. Diminua as margens para caber mais conteúdo; aumente se a impressora cortar o texto."),
      h("h3", { class: "prova-side__sub" }, "Página 1 (com cabeçalho)"),
      h("div", { class: "grid grid--2" }, field("Margem superior", spacingInputs.p1_top, "pv-p1-top"),
        field("Margem inferior", spacingInputs.p1_bottom, "pv-p1-bottom")),
      field("Espaço depois do cabeçalho", spacingInputs.p1_gap, "pv-p1-gap"),
      h("h3", { class: "prova-side__sub" }, "Demais páginas"),
      h("div", { class: "grid grid--2" }, field("Margem superior", spacingInputs.pn_top, "pv-pn-top"),
        field("Margem inferior", spacingInputs.pn_bottom, "pv-pn-bottom")),
      spacingReset),
    h("section", { class: "card stack mt" },
      h("h2", { class: "card__title" }, "Gerar questões"),
      h("div", { class: "grid grid--2" }, field("Objetivas", qObj, "pv-qobj"), field("Alternativas", qAlts, "pv-qalts")),
      h("div", { class: "grid grid--2" }, field("Subjetivas", qSubj, "pv-qsubj"), field("Linhas por subjetiva", qLines, "pv-qlines")),
      qBtn,
      h("p", { class: "muted small" }, "As questões entram no fim da prova, numeradas. Depois é só clicar e digitar, colar textos ou imagens.")));

  const bar = h("div", { class: "prova-bar" },
    button("Provas", { icon: "chevron", variant: "ghost", onclick: () => navigate("provas") }),
    status, h("div", { class: "prova-bar__actions" }, saveBtn, docxBtn, pdfBtn));

  paintHeader();
  clear(root, h("div", { class: "prova-editor" }, bar,
    h("div", { class: "prova-layout" }, side,
      h("div", { class: "prova-main" }, toolbar, h("div", { class: "prova-scroll" }, page)))));
  if (!provaId) { dirty = true; }
  paginate();
  if (document.fonts?.ready) document.fonts.ready.then(() => schedulePaginate(0));

  const beforeUnload = (ev) => { if (dirty) { ev.preventDefault(); ev.returnValue = ""; } };
  window.addEventListener("beforeunload", beforeUnload);
  return () => {
    document.removeEventListener("selectionchange", onSelection);
    window.removeEventListener("afterprint", afterPrint);
    window.removeEventListener("beforeunload", beforeUnload);
    window.removeEventListener("resize", placeImgBar);
    window.removeEventListener("scroll", placeImgBar);
    clearTimeout(paginateTimer);
    headObserver?.disconnect();
    if (dirty && (prova || body.textContent.trim())) save();
  };
}
