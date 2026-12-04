// Menu Registros (somente administrador): todas as fotos tiradas e download (.zip) por turma ou de todas.
import { api, brDate, busy, button, clear, emptyState, h, handleError, icon, session, toast } from "../core.js";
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

/** Baixa as fotos atuais (uma turma ou todas) num .zip, com uma pasta por turma e a planilha alunos.csv. */
async function downloadZip(classObj, btn) {
  const qs = classObj ? `?class_id=${classObj.id}` : "";
  const items = await api(`/api/faces/manifest${qs}`);
  if (!items.length) {
    toast("Ainda não há fotos para baixar.", "error");
    return;
  }
  const files = new Array(items.length);
  let done = 0;
  const label = () => busy(btn, true, `Baixando ${done}/${items.length}...`);
  label();
  let cursor = 0;
  async function worker() {
    while (cursor < items.length) {
      const i = cursor++;
      const it = items[i];
      const folder = classObj ? "" : `${folderName(`${it.class_segment} - ${it.class_name}`)}/`;
      files[i] = { name: `${folder}${it.file_name}`, data: await fetchPhoto(it.id) };
      done++;
      label();
    }
  }
  await Promise.all(Array.from({ length: Math.min(CONCURRENCY, items.length) }, worker));
  const header = ["Segmento", "Turma", "Aluno", "Matrícula", "Data de nascimento", "Arquivo", "Foto tirada em"];
  const lines = items.map((it) => [it.class_segment, it.class_name, it.student_name, it.student_code,
    brBirth(it.birth_date), it.file_name, brDate(it.taken_at)].map(csvCell).join(";"));
  files.push({ name: "alunos.csv", data: `﻿${header.join(";")}\r\n${lines.join("\r\n")}\r\n` });
  const zip = await createZip(files);
  const today = new Date().toISOString().slice(0, 10);
  const base = classObj ? `fotos_${folderName(classObj.name).replace(/\s+/g, "_")}` : "fotos_todas_as_turmas";
  saveBlob(zip, `${base}_${today}.zip`);
  toast(`${items.length} foto(s) baixada(s).`);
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

  const paintZipLabel = () => {
    const c = classes.find((x) => String(x.id) === selected);
    zipBtn._content = [icon("download"), c ? `Baixar ${c.name} (.zip)` : "Baixar todas as turmas (.zip)"];
    clear(zipBtn, ...zipBtn._content);
  };
  zipBtn.addEventListener("click", async () => {
    const c = classes.find((x) => String(x.id) === selected) || null;
    try {
      await downloadZip(c, zipBtn);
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
        zipBtn),
      h("p", { class: "muted small" },
        "O .zip traz as fotos atuais com o nome de cada aluno (ex.: dhenison10041988.jpg), uma pasta por turma ",
        "e a planilha alunos.csv. Nenhuma foto é apagada: as anteriores continuam guardadas no banco.")),
    h("div", { class: "mt" }, gallery));
  await load();
}
