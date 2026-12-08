// Menu Registros (somente administrador): todas as fotos tiradas e download (.zip) por turma ou de todas.
import { api, brDate, busy, button, clear, download, emptyState, h, handleError, icon, session, toast } from "../core.js";
import { brBirth, createZip, formatBytes, saveBlob } from "../faces.js";

const CONCURRENCY = 4;

function csvCell(v) {
  const s = String(v ?? "");
  return /[;"\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

function folderName(text) {
  return String(text || "Turma").replace(/[\\/:*?"<>|]+/g, "-").trim() || "Turma";
}

async function fetchPhoto(id) {
  const res = await api(`/api/faces/photos/${id}`, { blob: true });
  return new Uint8Array(await res.arrayBuffer());
}

async function fetchSheet(classId) {
  const res = await api(`/api/faces/planilha?class_id=${classId}`, { blob: true });
  return new Uint8Array(await res.arrayBuffer());
}

/**
 * Baixa um .zip com as fotos atuais (uma turma ou todas). Cada foto leva o código do aluno
 * (ex.: dhenisoncarlos10041988.jpg) e cada turma traz a planilha alunos.xlsx (Nome Completo, Foto e Código).
 */
async function downloadZip(classObj, classes, btn) {
  const qs = classObj ? `?class_id=${classObj.id}` : "";
  const items = await api(`/api/faces/manifest${qs}`);
  if (!items.length) {
    toast("Ainda não há fotos para baixar.", "error");
    return;
  }
  const folderOf = (segment, name) => (classObj ? "" : `${folderName(`${segment} - ${name}`)}/`);
  const sheets = classObj ? [classObj] : classes.filter((c) => items.some((it) => it.class_id === c.id));
  const total = items.length + sheets.length;
  const files = new Array(items.length);
  let done = 0;
  const label = () => busy(btn, true, `Baixando ${done}/${total}...`);
  label();
  let cursor = 0;
  async function worker() {
    while (cursor < items.length) {
      const i = cursor++;
      const it = items[i];
      const name = `${it.code || it.file_name.replace(/\.jpg$/i, "")}.jpg`;
      files[i] = { name: `${folderOf(it.class_segment, it.class_name)}${name}`, data: await fetchPhoto(it.id) };
      done++;
      label();
    }
  }
  await Promise.all(Array.from({ length: Math.min(CONCURRENCY, items.length) }, worker));
  for (const c of sheets) {
    files.push({ name: `${folderOf(c.segment, c.name)}alunos.xlsx`, data: await fetchSheet(c.id) });
    done++;
    label();
  }
  const header = ["Segmento", "Turma", "Nome Completo", "Código do aluno", "Data de nascimento", "Arquivo da foto",
    "Matrícula", "Foto tirada em"];
  const lines = items.map((it) => [it.class_segment, it.class_name, it.full_name || it.student_name, it.code,
    brBirth(it.birth_date), `${it.code}.jpg`, it.student_code, brDate(it.taken_at)].map(csvCell).join(";"));
  files.push({ name: "alunos.csv", data: `\ufeff${header.join(";")}\r\n${lines.join("\r\n")}\r\n` });
  const zip = await createZip(files);
  const today = new Date().toISOString().slice(0, 10);
  const base = classObj ? `fotos_${folderName(classObj.name).replace(/\s+/g, "_")}` : "fotos_todas_as_turmas";
  saveBlob(zip, `${base}_${today}.zip`);
  toast(`${items.length} foto(s) e ${sheets.length} planilha(s) baixada(s).`);
}

export async function render(view) {
  if (!session.canManage) {
    clear(view, emptyState("graded", "Somente o administrador acessa os Registros."));
    return;
  }
  const [classes, resumo] = await Promise.all([api("/api/faces/classes"), api("/api/faces/registros/resumo")]);
  let selected = "";          // "" = todas as turmas
  let history = false;
  let token = 0;

  const gallery = h("div", { class: "stack" });
  const select = h("select", { class: "select", "aria-label": "Turma" },
    h("option", { value: "" }, "Todas as turmas"),
    classes.map((c) => h("option", { value: c.id }, `${c.name} (${c.photo_count}/${c.student_count})`)));
  const histToggle = h("input", { type: "checkbox", id: "reg-history" });
  const zipBtn = button("Baixar todas as turmas (.zip)", { icon: "download", variant: "accent" });
  const xlsxBtn = button("Planilha de todas as turmas (.xlsx)", { icon: "download" });

  const paintZipLabel = () => {
    const c = classes.find((x) => String(x.id) === selected);
    zipBtn._content = [icon("download"), c ? `Baixar ${c.name} (.zip)` : "Baixar todas as turmas (.zip)"];
    clear(zipBtn, ...zipBtn._content);
    xlsxBtn._content = [icon("download"), c ? `Planilha ${c.name} (.xlsx)` : "Planilha de todas as turmas (.xlsx)"];
    clear(xlsxBtn, ...xlsxBtn._content);
  };
  xlsxBtn.addEventListener("click", async () => {
    busy(xlsxBtn, true, "Gerando planilha...");
    try {
      await download(`/api/faces/planilha${selected ? `?class_id=${selected}` : ""}`, "alunos.xlsx");
    } catch (err) {
      handleError(err);
    } finally {
      busy(xlsxBtn, false);
    }
  });
  zipBtn.addEventListener("click", async () => {
    const c = classes.find((x) => String(x.id) === selected) || null;
    try {
      await downloadZip(c, classes, zipBtn);
    } catch (err) {
      handleError(err);
    } finally {
      busy(zipBtn, false);
    }
  });

  function photoCard(p) {
    const dl = button("", { icon: "download", variant: "ghost", size: "sm", title: `Baixar ${p.file_name}` });
    dl.addEventListener("click", async () => {
      busy(dl, true, "");
      try {
        saveBlob(new Blob([await fetchPhoto(p.id)], { type: "image/jpeg" }), p.file_name);
      } catch (err) {
        handleError(err);
      } finally {
        busy(dl, false);
      }
    });
    return h("article", { class: `reg-card${p.is_current ? "" : " is-old"}` },
      h("div", { class: "reg-card__img" },
        p.thumb ? h("img", { src: p.thumb, alt: `Foto de ${p.student_name}`, loading: "lazy" }) : icon("camera"),
        h("span", { class: `badge ${p.is_current ? "badge--green" : ""}` }, p.is_current ? "Atual" : "Anterior")),
      h("div", { class: "reg-card__body" },
        h("strong", { class: "reg-card__name" }, p.student_name),
        h("span", { class: "reg-card__file" }, p.file_name),
        h("span", { class: "muted small" }, `Nasc. ${brBirth(p.birth_date)} · ${brDate(p.taken_at)}`),
        h("span", { class: "muted small" }, `${p.width}×${p.height} · ${formatBytes(p.size_bytes)}`
          + (p.taken_by ? ` · ${p.taken_by}` : ""))),
      dl);
  }

  function section(title, subtitle, photos) {
    return h("section", { class: "card" },
      h("div", { class: "card__head" }, h("h2", { class: "card__title" }, title),
        h("span", { class: "muted small" }, subtitle)),
      photos.length ? h("div", { class: "reg-grid" }, photos.map(photoCard))
        : h("p", { class: "muted small" }, "Nenhuma foto tirada nesta turma ainda."));
  }

  async function load() {
    const my = ++token;
    clear(gallery, h("div", { class: "empty" }, h("div", { class: "spinner spinner--dark" })));
    const list = selected ? classes.filter((c) => String(c.id) === selected) : classes.filter((c) => c.photo_count);
    const qsHist = history ? "" : "&history=false";
    const out = [];
    try {
      for (const c of list) {
        const photos = await api(`/api/faces/registros?class_id=${c.id}${qsHist}`);
        if (my !== token) return;
        out.push(section(`${c.name}`, `${c.segment} · ${c.photo_count} de ${c.student_count} com foto`, photos));
        clear(gallery, ...out, h("div", { class: "empty" }, h("div", { class: "spinner spinner--dark" })));
      }
      if (!selected && resumo.sem_aluno) {
        const photos = await api(`/api/faces/registros?orphans=true${qsHist}`);
        if (my !== token) return;
        out.push(section("Alunos excluídos", "Fotos guardadas de alunos que saíram do cadastro", photos));
      }
      clear(gallery, out.length ? out : emptyState("camera", "Nenhuma foto tirada ainda. Use o menu Cadastro Facial."));
    } catch (err) {
      if (my === token) clear(gallery, h("div", { class: "alert alert--error" }, err.message));
    }
  }

  select.addEventListener("change", () => { selected = select.value; paintZipLabel(); load(); });
  histToggle.addEventListener("change", () => { history = histToggle.checked; load(); });

  const stat = (label, value) => h("div", { class: "card stat" }, h("span", { class: "muted small" }, label), h("strong", {}, value));
  clear(view,
    h("div", { class: "grid grid--stats" },
      stat("Alunos com foto", String(resumo.atuais)),
      stat("Fotos guardadas (com histórico)", String(resumo.total)),
      stat("Espaço usado no banco", formatBytes(resumo.bytes))),
    h("section", { class: "card mt" },
      h("div", { class: "reg-toolbar" },
        select,
        h("label", { class: "check", for: "reg-history" }, histToggle, "Mostrar fotos anteriores"),
        xlsxBtn,
        zipBtn),
      h("p", { class: "muted small" },
        "A planilha .xlsx traz Nome Completo, Foto e Código do aluno (primeiro + segundo nome + data de nascimento, ",
        "ex.: dhenisoncarlos10041988). O .zip traz a planilha e as fotos em tamanho original, cada uma com o ",
        "código do aluno no nome do arquivo, uma pasta por turma. Nenhuma foto é apagada: as anteriores continuam ",
        "guardadas no banco.")),
    h("div", { class: "mt" }, gallery));
  await load();
}
