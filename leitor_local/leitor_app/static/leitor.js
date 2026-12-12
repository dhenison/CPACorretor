/* CPA · Leitor Local de Gabaritos — painel (JS puro, sem dependências). */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const view = $("#view");
const OPTS = ["A", "B", "C", "D", "E"];
const STATUS = { ok: "OK", atencao: "Conferir", erro: "Erro", lendo: "Lendo…" };
let state = { status: null, pollTimer: null, loteFilter: "todas" };

function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function fmtScore(v) { return v == null ? "—" : String(v).replace(".", ","); }
function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}
function toast(msg, bad = false) {
  const t = $("#toast");
  t.textContent = msg; t.className = "toast" + (bad ? " bad" : ""); t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => (t.hidden = true), bad ? 7000 : 3500);
}
async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: {} };
  if (opts.json !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.json); }
  if (opts.form) init.body = opts.form;
  const r = await fetch(path, init);
  let data = null;
  try { data = await r.json(); } catch (_) { /* vazio */ }
  if (!r.ok) throw new Error((data && data.detail) || `Erro ${r.status}`);
  return data;
}

/* ------------------------------------------------------------------ conexão */
async function loadStatus() {
  try { state.status = await api("/api/status"); } catch (e) { state.status = null; }
  const s = state.status, dot = $("#connDot"), txt = $("#connText");
  if (!s || !s.connected) {
    dot.className = "dot off";
    txt.textContent = "Não conectado ao sistema web";
  } else {
    dot.className = "dot on";
    const host = (s.base_url || "").replace(/^https?:\/\//, "");
    txt.textContent = `${host}${s.teacher ? " · " + s.teacher : ""} · dados de ${fmtDate(s.last_sync)}`;
  }
  return s;
}
function openConnect() {
  const s = state.status || {};
  $("#fUrl").value = s.base_url || "";
  $("#fEmail").value = s.email || "";
  $("#connError").hidden = true;
  $("#btnDisconnect").hidden = !s.connected;
  $("#dlgConnect").showModal();
}
$("#btnConnect").onclick = openConnect;
$("#btnDisconnect").onclick = async () => {
  await api("/api/disconnect", { method: "POST" });
  $("#dlgConnect").close(); await loadStatus(); toast("Desconectado. As correções continuam salvas neste computador.");
};
$("#formConnect").addEventListener("submit", async (ev) => {
  if (ev.submitter && ev.submitter.value === "cancel") return;
  ev.preventDefault();
  const f = new FormData(ev.target), btn = $("#btnDoConnect");
  btn.disabled = true; btn.textContent = "Conectando…";
  try {
    const r = await api("/api/connect", { method: "POST", json: Object.fromEntries(f.entries()) });
    $("#dlgConnect").close();
    toast(`Conectado. Baixados: ${r.sync.exams} avaliações, ${r.sync.classes} turmas, ${r.sync.students} alunos.`);
    await loadStatus(); route();
  } catch (e) {
    const el = $("#connError"); el.textContent = e.message; el.hidden = false;
  } finally { btn.disabled = false; btn.textContent = "Conectar e baixar dados"; }
});
$("#btnSync").onclick = async () => {
  const btn = $("#btnSync"); btn.disabled = true;
  try {
    const r = await api("/api/sync", { method: "POST" });
    toast(`Dados atualizados: ${r.exams} avaliações, ${r.classes} turmas, ${r.students} alunos.`);
    await loadStatus(); route();
  } catch (e) { toast(e.message, true); if (/Conecte|Sessão/.test(e.message)) openConnect(); }
  finally { btn.disabled = false; }
};

/* ------------------------------------------------------------------ início */
async function renderHome() {
  const [exams, lotes] = await Promise.all([api("/api/exams"), api("/api/lotes")]);
  const s = state.status || {};
  const examOpts = exams.map((e) => `<option value="${e.id}">${esc(e.title)} · ${esc(e.class_name)} · ${e.question_count} questões${e.subject ? " · " + esc(e.subject) : ""}</option>`).join("");
  view.innerHTML = `
  <div class="grid2">
    <section class="card">
      <h2>Nova correção</h2>
      <p class="muted">Envie os PDFs escaneados (ou fotos) dos cartões-resposta. Cada página é um cartão.
        A avaliação e o aluno são identificados pelo QR Code do cartão.</p>
      ${!s.connected && !exams.length ? `<p class="error">Conecte-se ao sistema web para baixar os gabaritos, turmas e alunos.
        <button class="btn sm" id="goConnect" type="button">Conectar</button></p>` : ""}
      <form id="formLote">
        <label>Avaliação
          <select name="exam_id" id="selExam">
            <option value="">Identificar pelo QR Code (recomendado)</option>${examOpts}
          </select>
        </label>
        <p class="muted" style="margin:.3rem 0 0">Escolha a avaliação só se os cartões estiverem sem QR Code legível.</p>
        <div class="drop" id="drop" tabindex="0">
          <strong>Arraste os arquivos aqui ou clique para escolher</strong>
          <span class="muted">PDF (várias páginas), JPG ou PNG · vários arquivos de uma vez</span>
          <input type="file" id="fileInput" name="files" accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.bmp,.webp" multiple hidden>
        </div>
        <ul class="files" id="fileList"></ul>
        <div style="margin-top:14px"><button class="btn primary" id="btnRead" type="submit" disabled>Ler e corrigir</button></div>
      </form>
    </section>
    <section>
      <div class="card">
        <h2>Correções feitas neste computador</h2>
        ${lotes.length ? `<table><thead><tr><th>Lote</th><th>Arquivos</th><th>Folhas</th><th>Situação</th><th>Enviadas</th><th></th></tr></thead><tbody>
          ${lotes.map((l) => `<tr class="clickable" data-href="#lote/${l.id}">
            <td>#${l.id}<br><span class="muted">${fmtDate(l.created_at)}</span></td>
            <td>${esc(l.name)}</td>
            <td class="num">${l.status === "processando" ? `${l.progress_done}/${l.progress_total || "?"}` : l.counts.total}</td>
            <td>${l.status === "processando" ? `<span class="chip info">Lendo…</span>` : `
              ${l.counts.ok ? `<span class="chip ok">${l.counts.ok} OK</span>` : ""}
              ${l.counts.atencao ? `<span class="chip atencao">${l.counts.atencao} conferir</span>` : ""}
              ${l.counts.erro ? `<span class="chip erro">${l.counts.erro} erro</span>` : ""}`}</td>
            <td class="num">${l.counts.sent}/${l.counts.total}</td>
            <td><a href="#lote/${l.id}">Abrir</a></td></tr>`).join("")}
          </tbody></table>` : `<p class="empty">Nenhuma correção ainda.</p>`}
      </div>
      <div class="card">
        <h3>Como funciona</h3>
        <ol class="muted" style="margin:.2rem 0 0; padding-left:18px; line-height:1.6">
          <li><b>Conexão</b>: entre com o e-mail e a senha do sistema web (uma vez). Os gabaritos, turmas e alunos são baixados.</li>
          <li><b>Ler e corrigir</b>: a leitura e a nota são feitas aqui, sem internet.</li>
          <li><b>Conferir</b>: abra as folhas marcadas como <i>Conferir</i> ou <i>Erro</i>, compare com a imagem e ajuste.</li>
          <li><b>Enviar notas</b>: só as folhas conferidas sobem para o sistema web (Provas Corrigidas).</li>
        </ol>
      </div>
    </section>
  </div>`;
  const go = $("#goConnect"); if (go) go.onclick = openConnect;
  view.querySelectorAll("tr[data-href]").forEach((tr) => (tr.onclick = () => (location.hash = tr.dataset.href)));
  setupUpload();
}

function setupUpload() {
  const drop = $("#drop"), input = $("#fileInput"), list = $("#fileList"), btn = $("#btnRead");
  let files = [];
  const show = () => {
    list.innerHTML = files.map((f) => `<li>${esc(f.name)} · ${(f.size / 1048576).toFixed(1)} MB</li>`).join("");
    btn.disabled = !files.length;
  };
  drop.onclick = () => input.click();
  drop.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } };
  input.onchange = () => { files = [...input.files]; show(); };
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => { files = [...e.dataTransfer.files]; show(); });
  $("#formLote").onsubmit = async (e) => {
    e.preventDefault();
    if (!files.length) return;
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f, f.name));
    const ex = $("#selExam").value; if (ex) fd.append("exam_id", ex);
    btn.disabled = true; btn.textContent = "Enviando arquivos…";
    try {
      const r = await api("/api/lotes", { method: "POST", form: fd });
      location.hash = `#lote/${r.id}`;
    } catch (err) { toast(err.message, true); btn.disabled = false; btn.textContent = "Ler e corrigir"; }
  };
}

/* ------------------------------------------------------------------ lote */
async function renderLote(id) {
  const data = await api(`/api/lotes/${id}`);
  const { lote, sheets, counts } = data;
  const processing = lote.status === "processando";
  const filters = {
    todas: () => true,
    conferir: (s) => s.status !== "ok",
    erro: (s) => s.status === "erro",
    pendentes: (s) => !s.confirmed,
    naoenviadas: (s) => !s.sent_at,
  };
  const f = filters[state.loteFilter] ? state.loteFilter : "todas";
  const shown = sheets.filter(filters[f]);
  const readyToSend = sheets.filter((s) => s.confirmed && s.status !== "erro" && !s.sent_at).length;
  const pct = lote.progress_total ? Math.round((100 * lote.progress_done) / lote.progress_total) : 0;
  view.innerHTML = `
  <div class="lote-head">
    <div>
      <a href="#inicio">← Início</a>
      <h1>Lote #${lote.id}</h1>
      <div class="muted">${esc(lote.name)} · ${fmtDate(lote.created_at)}</div>
    </div>
    <div class="actions">
      <button class="btn" id="btnConfirmOk" ${processing || !counts.ok ? "disabled" : ""}>Marcar as folhas OK como conferidas</button>
      <a class="btn" href="/api/lotes/${lote.id}/notas.xlsx">Planilha (.xlsx)</a>
      <button class="btn primary" id="btnSend" ${processing || !readyToSend ? "disabled" : ""}>Enviar ${readyToSend || ""} nota${readyToSend === 1 ? "" : "s"} para o sistema web</button>
      <button class="btn danger-ghost" id="btnDel" ${processing ? "disabled" : ""}>Excluir lote</button>
    </div>
  </div>
  ${processing ? `<div class="card"><b>${esc(lote.message || "Lendo as folhas…")}</b> ${lote.progress_done}/${lote.progress_total || "?"}
      <div class="progress"><div style="width:${pct}%"></div></div><span class="muted">Você já pode abrir as folhas lidas.</span></div>` : ""}
  ${!processing && lote.message ? `<p class="error">${esc(lote.message)}</p>` : ""}
  <div class="stats">
    <div class="stat"><b>${counts.total}</b><span>folhas</span></div>
    <div class="stat"><b style="color:var(--ok)">${counts.ok}</b><span>OK</span></div>
    <div class="stat"><b style="color:var(--warn)">${counts.atencao}</b><span>para conferir</span></div>
    <div class="stat"><b style="color:var(--err)">${counts.erro}</b><span>com erro</span></div>
    <div class="stat"><b>${counts.confirmed}</b><span>conferidas</span></div>
    <div class="stat"><b>${counts.sent}</b><span>enviadas</span></div>
  </div>
  <div class="tabs">
    ${[["todas", "Todas"], ["conferir", "Conferir / erro"], ["erro", "Só erros"], ["pendentes", "Não conferidas"], ["naoenviadas", "Não enviadas"]]
      .map(([k, t]) => `<button class="tab ${k === f ? "on" : ""}" data-f="${k}">${t}</button>`).join("")}
  </div>
  <div class="card" style="padding:6px 10px">
    ${shown.length ? `<table><thead><tr><th>Folha</th><th>Aluno</th><th>Avaliação</th><th>Acertos</th><th>Nota</th><th>Situação</th><th>Conferida</th><th>Sistema web</th></tr></thead><tbody>
      ${shown.map((s) => `<tr class="clickable" data-id="${s.id}">
        <td>${s.seq}<br><span class="muted">${esc(s.source_name)} p.${s.page_no}</span></td>
        <td>${s.student ? esc(s.student.full_name) : `<span class="muted">—</span>`}</td>
        <td>${s.exam ? `${esc(s.exam.title)}<br><span class="muted">${esc(s.exam.class_name)}</span>` : "—"}</td>
        <td class="num">${s.result ? `${s.result.correct}/${s.exam.question_count}` : "—"}</td>
        <td class="num"><b>${s.result ? fmtScore(s.result.score) : "—"}</b></td>
        <td><span class="chip ${s.status}" title="${esc([...s.problems, ...s.attention].join(" · "))}">${STATUS[s.status]}</span>
            <div class="muted" style="font-size:.8rem;max-width:280px">${esc([...s.problems, ...s.attention].join(" · "))}</div></td>
        <td>${s.confirmed ? `<span class="chip ok">✓ Sim</span>` : `<span class="chip neutral">Não</span>`}</td>
        <td>${s.sent_at ? `<span class="chip ok">Enviada</span>` : s.send_error ? `<span class="chip erro" title="${esc(s.send_error)}">Falhou</span>`
             : s.web_grade ? `<span class="chip info" title="Já existe nota no sistema web; enviar substitui">Tem nota: ${fmtScore(s.web_grade.final_score)}</span>` : `<span class="muted">—</span>`}</td>
      </tr>`).join("")}</tbody></table>` : `<p class="empty">${processing ? "Aguardando as primeiras folhas…" : "Nenhuma folha neste filtro."}</p>`}
  </div>`;
  view.querySelectorAll(".tab").forEach((b) => (b.onclick = () => { state.loteFilter = b.dataset.f; renderLote(id); }));
  view.querySelectorAll("tr[data-id]").forEach((tr) => (tr.onclick = () => (location.hash = `#folha/${tr.dataset.id}`)));
  $("#btnConfirmOk").onclick = async () => {
    const r = await api(`/api/lotes/${id}/confirm-ok`, { method: "POST" });
    toast(`${r.confirmed} folha(s) marcadas como conferidas.`); renderLote(id);
  };
  $("#btnSend").onclick = async () => {
    const withGrade = sheets.filter((s) => s.confirmed && s.status !== "erro" && !s.sent_at && s.web_grade).length;
    let msg = `Enviar ${readyToSend} nota(s) objetiva(s) conferida(s) para o sistema web?`;
    if (withGrade) msg += `\n\n${withGrade} aluno(s) já têm nota desta avaliação no sistema web: a nota será substituída.`;
    if (!confirm(msg)) return;
    const btn = $("#btnSend"); btn.disabled = true; btn.textContent = "Enviando…";
    try {
      const r = await api(`/api/lotes/${id}/send`, { method: "POST" });
      toast(`${r.sent} nota(s) enviada(s) para o sistema web.${r.failed ? ` ${r.failed} com erro (veja a coluna Sistema web).` : ""}`, r.failed > 0);
    } catch (e) { toast(e.message, true); }
    renderLote(id);
  };
  $("#btnDel").onclick = async () => {
    if (!confirm("Excluir este lote deste computador? As notas já enviadas continuam no sistema web.")) return;
    await api(`/api/lotes/${id}`, { method: "DELETE" }); location.hash = "#inicio";
  };
  clearTimeout(state.pollTimer);
  if (processing) state.pollTimer = setTimeout(() => { if (location.hash === `#lote/${id}`) renderLote(id); }, 1500);
}

/* ------------------------------------------------------------------ conferência da folha */
async function renderSheet(id) {
  const s = await api(`/api/sheets/${id}`);
  drawSheet(s);
}

function drawSheet(s) {
  const answers = s.answers || {};
  const keyOf = s.correct_options || {};
  const doubt = new Set((s.doubtful || []).map(String));
  const edited = new Set((s.edited || []).map(String));
  const qnums = Object.keys(answers).map(Number).sort((a, b) => a - b);
  const alerts = [
    ...s.problems.map((t) => ["erro", t]),
    ...s.attention.map((t) => ["atencao", t]),
    ...(s.web_grade && !s.sent_at ? [["info", `Este aluno já tem nota ${fmtScore(s.web_grade.final_score)} nesta avaliação no sistema web; enviar substitui.`]] : []),
    ...(s.sent_at ? [["info", `Enviada ao sistema web em ${fmtDate(s.sent_at)} (nota ${fmtScore(s.sent_score)}).`]] : []),
    ...(s.send_error ? [["erro", `Falha no envio: ${s.send_error}`]] : []),
  ];
  const studentOpts = (s.students || []).map((st) => `<option value="${st.id}" ${s.student && s.student.id === st.id ? "selected" : ""}>${esc(st.full_name)}${st.student_code ? " · " + esc(st.student_code) : ""}</option>`).join("");
  view.innerHTML = `
  <div class="lote-head">
    <div><a href="#lote/${s.lote_id}">← Lote #${s.lote_id}</a>
      <h1>Folha ${s.seq} <span class="chip ${s.status}" style="vertical-align:middle">${STATUS[s.status]}</span></h1>
      <div class="muted">${esc(s.source_name)} · página ${s.page_no}${s.qr ? " · QR Code lido" : " · sem QR Code"}</div></div>
    <div class="actions">
      <button class="btn" id="btnPrev" ${s.prev_id ? "" : "disabled"}>← Anterior</button>
      <button class="btn" id="btnNext" ${s.next_id ? "" : "disabled"}>Próxima →</button>
    </div>
  </div>
  <div class="review">
    <div>
      <div class="sheet-wrap" id="sheetWrap" title="Clique numa bolha para escolher a resposta · duplo clique fora para ampliar">
        <div class="sheet-inner"><img id="sheetImg" src="/api/sheets/${s.id}/image" alt="Imagem do cartão-resposta"><svg id="ov"></svg></div>
      </div>
      <div class="legend"><span><i style="background:#18A058"></i>marcada e certa</span><span><i style="background:#D93025"></i>marcada e errada</span>
        <span><i style="border:2px dashed #1F5FA8"></i>gabarito</span><span><i style="border:3px solid #E87A1E"></i>conferir</span>
        <span>Duplo clique na imagem para ampliar.</span></div>
    </div>
    <aside class="side">
      <div class="card">
        <label style="margin-top:0">Avaliação
          <select id="selExam"></select></label>
        <label>Aluno
          <select id="selStudent" ${s.exam ? "" : "disabled"}><option value="">— escolha o aluno —</option>${studentOpts}</select></label>
        ${s.result ? `<div class="score" style="margin-top:12px"><span class="big">${fmtScore(s.result.score)}</span>
          <span class="muted">de ${fmtScore(s.result.total)} · ${s.result.correct} acertos · ${s.result.wrong} erros · ${s.result.blank} em branco</span></div>` : ""}
        <ul class="alerts">${alerts.map(([c, t]) => `<li class="${c}">${esc(t)}</li>`).join("")}</ul>
      </div>
      <div class="card">
        <h3>Respostas lidas <span class="muted" style="font-weight:400">(clique para corrigir)</span></h3>
        <div class="qgrid" style="grid-template-rows:repeat(${Math.ceil(qnums.length / 2)}, auto);grid-auto-flow:column">${qnums.map((q) => {
          const a = answers[q], k = keyOf[q];
          const ok = a && a === k;
          return `<div class="qrow ${doubt.has(String(q)) && !edited.has(String(q)) ? "doubt" : ""}" data-q="${q}">
            <span class="n">${q}</span>
            ${OPTS.map((o) => `<button class="opt ${a === o ? "sel " + (ok ? "ok" : "bad") : ""} ${k === o && !ok ? "key" : ""}" data-q="${q}" data-o="${o}" title="Questão ${q}: ${o}">${o}</button>`).join("")}
            <button class="opt clear" data-q="${q}" data-o="" title="Em branco">–</button>
            <span class="res ${ok ? "ok" : "bad"}">${k ? (ok ? "✓" : a === "*" ? "M" : "✗") : ""}</span>
          </div>`;
        }).join("")}</div>
        <div class="nav">
          <button class="btn" id="btnReread">Ler novamente</button>
          ${s.confirmed ? `<button class="btn" id="btnUnconfirm">Desmarcar conferida</button>` : ""}
          <button class="btn green" id="btnConfirm" ${s.status === "erro" ? "disabled" : ""}>${s.confirmed ? "✓ Conferida · próxima" : "Conferida ✓ e próxima"}</button>
        </div>
        <div class="kbd">Atalhos: <b>Enter</b> confere e vai para a próxima · <b>←/→</b> navega entre as folhas.</div>
      </div>
    </aside>
  </div>`;

  api("/api/exams").then((exams) => {
    const sel = $("#selExam");
    if (!sel) return;
    sel.innerHTML = `<option value="">— escolha a avaliação —</option>` + exams.map((e) => `<option value="${e.id}" ${s.exam_id === e.id ? "selected" : ""}>${esc(e.title)} · ${esc(e.class_name)} · ${e.question_count} q.</option>`).join("");
    if (s.exam_id && !exams.some((e) => e.id === s.exam_id)) sel.insertAdjacentHTML("beforeend", `<option value="${s.exam_id}" selected>Avaliação nº ${s.exam_id} (não baixada)</option>`);
    sel.onchange = async () => {
      const exam_id = sel.value ? Number(sel.value) : null;
      try {
        const upd = await api(`/api/sheets/${s.id}`, { method: "PUT", json: { exam_id } });
        // trocou a avaliação: relê com o nº de questões dela
        drawSheet(exam_id && (!s.read_ok || upd.problems.some((p) => /Ler novamente|não lida|QR Code não lido/.test(p)))
          ? await api(`/api/sheets/${s.id}/reread`, { method: "POST", json: { exam_id } }) : upd);
      } catch (e) { toast(e.message, true); }
    };
  });

  const img = $("#sheetImg");
  const paint = () => drawOverlay(s, img.naturalWidth, img.naturalHeight);
  if (img.complete && img.naturalWidth) paint(); else img.onload = paint;
  $("#sheetWrap").ondblclick = (e) => { if (!e.target.classList.contains("bub")) $("#sheetWrap").classList.toggle("zoom"); };

  const setAnswer = async (q, o) => {
    try { drawSheet(await api(`/api/sheets/${s.id}`, { method: "PUT", json: { answers: { [q]: o || null } } })); }
    catch (e) { toast(e.message, true); }
  };
  view.querySelectorAll(".opt").forEach((b) => (b.onclick = () => setAnswer(b.dataset.q, b.dataset.o)));
  $("#ov").addEventListener("click", (e) => { const t = e.target; if (t.dataset && t.dataset.q) setAnswer(t.dataset.q, t.dataset.o); });
  $("#selStudent").onchange = async (e) => {
    try { drawSheet(await api(`/api/sheets/${s.id}`, { method: "PUT", json: { student_id: e.target.value ? Number(e.target.value) : null } })); }
    catch (err) { toast(err.message, true); }
  };
  $("#btnPrev").onclick = () => s.prev_id && (location.hash = `#folha/${s.prev_id}`);
  $("#btnNext").onclick = () => s.next_id && (location.hash = `#folha/${s.next_id}`);
  $("#btnReread").onclick = async () => {
    const b = $("#btnReread"); b.disabled = true; b.textContent = "Lendo…";
    try { drawSheet(await api(`/api/sheets/${s.id}/reread`, { method: "POST", json: { exam_id: s.exam_id } })); toast("Folha lida novamente (ajustes manuais descartados)."); }
    catch (e) { toast(e.message, true); b.disabled = false; b.textContent = "Ler novamente"; }
  };
  const unc = $("#btnUnconfirm");
  if (unc) unc.onclick = async () => drawSheet(await api(`/api/sheets/${s.id}`, { method: "PUT", json: { confirmed: false } }));
  const confirmNext = async () => {
    if (s.status === "erro") { toast("Resolva os erros da folha antes de conferir.", true); return; }
    try {
      await api(`/api/sheets/${s.id}`, { method: "PUT", json: { confirmed: true } });
      if (s.next_id) location.hash = `#folha/${s.next_id}`;
      else { toast("Última folha conferida. Volte ao lote para enviar as notas."); location.hash = `#lote/${s.lote_id}`; }
    } catch (e) { toast(e.message, true); }
  };
  $("#btnConfirm").onclick = confirmNext;
  document.onkeydown = (e) => {
    if (!location.hash.startsWith("#folha/") || /SELECT|INPUT|TEXTAREA/.test(document.activeElement.tagName)) return;
    if (e.key === "Enter") { e.preventDefault(); confirmNext(); }
    else if (e.key === "ArrowRight" && s.next_id) location.hash = `#folha/${s.next_id}`;
    else if (e.key === "ArrowLeft" && s.prev_id) location.hash = `#folha/${s.prev_id}`;
  };
}

function drawOverlay(s, w, h) {
  const svg = $("#ov");
  if (!svg || !s.bubbles) return;
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  svg.setAttribute("preserveAspectRatio", "none");
  const r = (s.bubble_radius || 20) * 1.15;
  const doubt = new Set((s.doubtful || []).map(String));
  const edited = new Set((s.edited || []).map(String));
  let out = "";
  for (const [q, pts] of Object.entries(s.bubbles)) {
    const a = (s.answers || {})[q], k = (s.correct_options || {})[q];
    pts.forEach(([x, y], i) => {
      const o = OPTS[i];
      let cls = "bub";
      if (a === o || (a === "*" && (s.darkness[q - 1] || [])[i] >= 0.15)) cls += a === k ? " mark-ok" : " mark-bad";
      else if (k === o && a !== k) cls += " key";
      if (doubt.has(q) && !edited.has(q) && i === 0) {
        const [x4, y4] = pts[4];
        out += `<rect x="${x - r * 1.5}" y="${y - r * 1.5}" width="${x4 - x + r * 3}" height="${r * 3}" rx="${r}" fill="none" stroke="#E87A1E" stroke-width="5"/>`;
      }
      out += `<circle class="${cls}" cx="${x}" cy="${y}" r="${r}" data-q="${q}" data-o="${o}"><title>Questão ${q}: ${o}</title></circle>`;
    });
  }
  svg.innerHTML = out;
}

/* ------------------------------------------------------------------ rotas */
async function route() {
  clearTimeout(state.pollTimer);
  document.onkeydown = null;
  const h = location.hash || "#inicio";
  try {
    let m;
    if ((m = h.match(/^#lote\/(\d+)/))) await renderLote(Number(m[1]));
    else if ((m = h.match(/^#folha\/(\d+)/))) await renderSheet(Number(m[1]));
    else await renderHome();
    window.scrollTo(0, 0);
  } catch (e) {
    view.innerHTML = `<div class="card"><p class="error">${esc(e.message)}</p><a href="#inicio">Voltar ao início</a></div>`;
  }
}
window.addEventListener("hashchange", route);
loadStatus().then((s) => { route(); if (s && !s.connected && !s.counts.exams) openConnect(); });
