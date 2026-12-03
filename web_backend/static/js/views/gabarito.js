// Menu 3 — Cadastrar Gabarito & Imprimir Cartões-Resposta (PDF A4, 1 cartão por aluno).
import {
  api, brDate, brNumber, busy, button, classOptions, clear, confirmDialog, download, emptyState, field, h, handleError,
  toast,
} from "../core.js";

const OPTIONS = ["A", "B", "C", "D", "E"];
const MAX_Q = 60;
const SUBJECTS = ["Língua Portuguesa", "Matemática", "Ciências", "História", "Geografia", "Língua Inglesa", "Arte",
  "Educação Física", "Ensino Religioso", "Biologia", "Física", "Química", "Filosofia", "Sociologia", "Redação"];

/** Converte "0,5" / "1.25" em centavos inteiros (soma exata, sem erro de ponto flutuante). */
function toCents(text) {
  const t = String(text ?? "").trim().replace(",", ".");
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return NaN;
  const [int, dec = ""] = t.split(".");
  return Number(int) * 100 + Number(dec.padEnd(2, "0"));
}

/** "2026-12-10" → "10/12/2026" (sem passar por Date, para não mudar o dia pelo fuso). */
function brDay(iso) {
  const [y, m, d] = String(iso || "").split("-");
  return d ? `${d}/${m}/${y}` : "—";
}

function centsLabel(cents) {
  return (cents / 100).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

async function printCards(exam, btn) {
  busy(btn, true, "Gerando PDF...");
  try {
    await download(`/api/exams/${exam.id}/answer-sheets.pdf`, `Cartoes_${exam.title}.pdf`);
    toast("PDF dos Cartões-Resposta gerado. Imprima em A4, escala 100%.");
  } catch (err) {
    handleError(err);
  } finally {
    busy(btn, false);
  }
}

function examForm(classes, exam, presetClass, navigate) {
  const editing = Boolean(exam);
  const questions = new Map((exam?.questions || []).map((q) => [q.question_number, { ...q }]));

  const cls = h("select", { class: "select", required: true }, classOptions(classes, exam?.class_id || presetClass));
  const title = h("input", { class: "input", maxlength: 100, required: true, placeholder: "Ex.: Avaliação 4º Bimestre",
    value: exam?.title || "" });
  const teacher = h("input", { class: "input", maxlength: 80, required: true, placeholder: "Ex.: Maria Silva",
    value: exam?.teacher_name || "" });
  const subject = h("input", { class: "input", maxlength: 60, required: true, placeholder: "Ex.: Matemática",
    value: exam?.subject || "", list: "cpa-subjects" });
  const subjects = h("datalist", { id: "cpa-subjects" }, SUBJECTS.map((s) => h("option", { value: s })));
  const examDate = h("input", { class: "input", type: "date", required: true,
    value: exam?.exam_date || new Date().toLocaleDateString("sv-SE") });
  const count = h("input", { class: "input", type: "number", min: 1, max: MAX_Q, required: true,
    value: exam?.question_count || 10 });
  const subjCount = h("input", { class: "input", type: "number", min: 0, max: 30,
    value: exam?.subjective_count || 0 });
  const subjPts = h("input", { class: "input", inputmode: "decimal", placeholder: "Ex.: 2,5",
    value: exam && Number(exam.subjective_count) ? String(exam.subjective_points).replace(".", ",") : "" });
  const subjHint = h("p", { class: "muted small" },
    "As subjetivas não vão para o cartão-resposta. A nota delas é lançada depois em Provas Corrigidas.");
  const defaultPts = h("input", { class: "input", inputmode: "decimal", value: exam ? "" : "1,00",
    placeholder: "Ex.: 0,5" });
  const applyBtn = button("Aplicar a todas", { variant: "ghost", size: "sm" });
  const grid = h("div", { class: "answer-grid" });
  const totalValue = h("strong", {}, "0,00");
  const totalInfo = h("span", { class: "muted small" });
  const saveBtn = button(editing ? "Salvar alterações" : "Salvar Gabarito", { icon: "save", variant: "accent", type: "submit" });
  const printBtn = button("Imprimir Cartões-Resposta", { icon: "print", variant: "primary" });
  printBtn.classList.toggle("hidden", !editing);
  let saved = exam;
  printBtn.addEventListener("click", () => printCards(saved, printBtn));

  const n = () => Math.min(MAX_Q, Math.max(1, parseInt(count.value, 10) || 1));
  const subjN = () => Math.min(30, Math.max(0, parseInt(subjCount.value, 10) || 0));
  const syncSubj = () => {
    subjPts.disabled = subjN() === 0;
    subjPts.required = subjN() > 0;
    recalc();
  };
  subjCount.addEventListener("input", syncSubj);
  subjPts.addEventListener("input", recalc);

  function recalc() {
    let total = 0;
    let marked = 0;
    let invalid = false;
    for (let q = 1; q <= n(); q++) {
      const item = questions.get(q);
      const cents = toCents(item?.points);
      if (Number.isNaN(cents)) invalid = true; else total += cents;
      if (item?.correct_option) marked += 1;
    }
    const sc = subjN();
    const sp = sc ? toCents(subjPts.value) : 0;
    const subjInvalid = sc > 0 && (Number.isNaN(sp) || sp <= 0);
    const subjTotal = subjInvalid ? 0 : sc * sp;
    totalValue.textContent = invalid || subjInvalid ? "—" : `${centsLabel(total + subjTotal)} pts`;
    const parts = [`${marked} de ${n()} questões marcadas`];
    if (sc) parts.push(subjInvalid ? "informe o valor de cada subjetiva"
      : `objetiva ${centsLabel(total)} + subjetiva ${centsLabel(subjTotal)} (${sc} × ${centsLabel(sp)})`);
    if (invalid) parts.push("corrija as notas inválidas");
    totalInfo.textContent = parts.join(" · ");
  }

  function row(q) {
    if (!questions.has(q)) {
      questions.set(q, { question_number: q, correct_option: null, points: defaultPts.value || "1,00" });
    }
    const item = questions.get(q);
    const buttons = OPTIONS.map((opt) => h("button", {
      class: "opt", type: "button", "aria-pressed": String(item.correct_option === opt),
      "aria-label": `Questão ${q}, alternativa ${opt}`,
    }, opt));
    const wrap = h("div", { class: `q-row${item.correct_option ? "" : " is-missing"}` });
    buttons.forEach((b, i) => b.addEventListener("click", () => {
      item.correct_option = OPTIONS[i];
      buttons.forEach((x, j) => x.setAttribute("aria-pressed", String(i === j)));
      wrap.classList.remove("is-missing");
      recalc();
    }));
    const pts = h("input", { class: "input q-row__pts", inputmode: "decimal", value: String(item.points).replace(".", ","),
      "aria-label": `Nota da questão ${q}` });
    pts.addEventListener("input", () => { item.points = pts.value; recalc(); });
    clear(wrap, h("span", { class: "q-row__num" }, String(q).padStart(2, "0")), h("div", { class: "opts" }, buttons), pts);
    return wrap;
  }

  function buildGrid() {
    clear(grid, Array.from({ length: n() }, (_, i) => row(i + 1)));
    recalc();
  }

  count.addEventListener("change", buildGrid);
  applyBtn.addEventListener("click", () => {
    if (Number.isNaN(toCents(defaultPts.value))) return toast("Informe uma nota válida (ex.: 0,5).", "error");
    for (let q = 1; q <= n(); q++) {
      const item = questions.get(q) || { question_number: q, correct_option: null };
      item.points = defaultPts.value;
      questions.set(q, item);
    }
    buildGrid();
  });

  const form = h("form", {},
    h("div", { class: "form-grid" },
      field("Escolher turma", cls, "ex-class"), field("Nome da avaliação", title, "ex-title"),
      field("Professor(a)", teacher, "ex-teacher"), field("Componente curricular", subject, "ex-subject"),
      field("Data da avaliação", examDate, "ex-date"),
      field("Quantas questões objetivas (1–60)", count, "ex-count"),
      h("div", { class: "field" }, h("label", { for: "ex-pts" }, "Nota de cada questão"),
        h("div", { class: "btn-row" }, Object.assign(defaultPts, { id: "ex-pts" }), applyBtn)),
      field("Questões subjetivas (quantidade)", subjCount, "ex-subj-count"),
      field("Valor de cada subjetiva", subjPts, "ex-subj-pts")),
    subjHint,
    h("p", { class: "muted small mt" }, "Toque na alternativa correta de cada questão. A nota pode ser ajustada individualmente."),
    subjects,
    grid,
    h("div", { class: "total-bar" },
      h("div", {}, h("div", { class: "muted small" }, "Valor total da avaliação"), totalValue, h("div", {}, totalInfo)),
      h("div", { class: "btn-row" }, saveBtn, printBtn)));

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const list = [];
    const missing = [];
    for (let q = 1; q <= n(); q++) {
      const item = questions.get(q);
      if (!item?.correct_option) missing.push(q);
      if (Number.isNaN(toCents(item?.points))) return toast(`Nota inválida na questão ${q}.`, "error");
      list.push({ question_number: q, correct_option: item?.correct_option, points: String(item.points).replace(",", ".") });
    }
    if (!cls.value) return toast("Escolha a turma.", "error");
    if (teacher.value.trim().length < 2) return toast("Informe o nome do professor.", "error");
    if (subject.value.trim().length < 2) return toast("Informe o componente curricular.", "error");
    if (!examDate.value) return toast("Informe a data da avaliação.", "error");
    if (subjN() > 0 && !(toCents(subjPts.value) > 0)) return toast("Informe o valor de cada questão subjetiva.", "error");
    if (missing.length) return toast(`Marque a alternativa correta das questões: ${missing.join(", ")}.`, "error");
    busy(saveBtn, true, "Salvando...");
    try {
      const body = {
        class_id: Number(cls.value), title: title.value, teacher_name: teacher.value, subject: subject.value,
        exam_date: examDate.value, question_count: n(), questions: list,
        subjective_count: subjN(), subjective_points: subjN() ? String(subjPts.value).replace(",", ".") : "0",
      };
      saved = editing
        ? await api(`/api/exams/${exam.id}`, { method: "PUT", json: body })
        : await api("/api/exams", { method: "POST", json: body });
      toast(editing && saved.regraded ? `Gabarito salvo. ${saved.regraded} notas recalculadas.` : "Gabarito salvo!");
      if (!editing) navigate("gabarito", "editar", saved.id);
      else printBtn.classList.remove("hidden");
    } catch (err) {
      handleError(err);
    } finally {
      busy(saveBtn, false);
    }
  });

  buildGrid();
  syncSubj();
  return form;
}

export async function render(view, { params, navigate }) {
  const [mode, id] = params;
  const classes = await api("/api/classes");
  if (!classes.length) {
    clear(view, h("div", { class: "card" }, emptyState("classes", "Cadastre as turmas primeiro.",
      button("Ir para Turmas", { onclick: () => navigate("turmas") }))));
    return;
  }

  if (mode === "editar" && id) {
    const exam = await api(`/api/exams/${id}`);
    clear(view, h("section", { class: "card" },
      h("div", { class: "card__head" },
        h("div", {}, h("h2", { class: "card__title" }, exam.title),
          h("p", { class: "muted small" }, [exam.class_name, exam.exam_date && brDay(exam.exam_date), exam.subject, exam.teacher_name && `Prof. ${exam.teacher_name}`,
            `${exam.student_count} alunos`, `${exam.graded_count} corrigidas`].filter(Boolean).join(" · "))),
        button("Voltar", { variant: "ghost", onclick: () => navigate("gabarito") })),
      exam.graded_count ? h("p", { class: "alert alert--warn" },
        "Esta avaliação já tem notas. Alterar o gabarito recalcula automaticamente as notas salvas.") : null,
      examForm(classes, exam, null, navigate)));
    return;
  }

  const exams = await api("/api/exams");
  const removeExam = async (e) => {
    if (!(await confirmDialog("Excluir avaliação", `Excluir "${e.title}" e todas as notas corrigidas dela?`, "Excluir"))) return;
    try {
      await api(`/api/exams/${e.id}`, { method: "DELETE" });
      toast("Avaliação excluída.");
      navigate("gabarito");
    } catch (err) {
      handleError(err);
    }
  };
  const examCard = (e) => {
    const print = button("Imprimir Cartões-Resposta", { icon: "print", size: "sm" });
    print.addEventListener("click", () => printCards(e, print));
    return h("article", { class: "card class-card" },
      h("span", { class: "badge badge--orange" }, e.class_name),
      h("h3", { class: "class-card__name" }, e.title),
      h("div", { class: "class-card__meta" },
        h("span", { class: "badge" }, `${e.question_count} objetivas`),
        Number(e.subjective_count) ? h("span", { class: "badge" }, `${e.subjective_count} subjetivas`) : null,
        h("span", { class: "badge badge--green" },
          `${brNumber(Number(e.total_points) + Number(e.subjective_count || 0) * Number(e.subjective_points || 0))} pts`),
        h("span", { class: "badge" }, `${e.graded_count}/${e.student_count} corrigidas`)),
      e.subject || e.teacher_name
        ? h("span", { class: "small" }, [e.subject, e.teacher_name && `Prof. ${e.teacher_name}`].filter(Boolean).join(" · "))
        : h("span", { class: "muted small" }, "Sem professor e componente: edite para completar."),
      h("span", { class: "muted small" }, e.exam_date ? `Aplicação em ${brDay(e.exam_date)}` : `Criada em ${brDate(e.created_at)}`),
      h("div", { class: "class-card__actions btn-row" }, print,
        button("", { variant: "ghost", size: "sm", icon: "edit", title: "Editar gabarito",
          onclick: () => navigate("gabarito", "editar", e.id) }),
        button("", { variant: "danger", size: "sm", icon: "trash", title: "Excluir avaliação", onclick: () => removeExam(e) })));
  };

  clear(view, 
    h("section", { class: "card" },
      h("div", { class: "card__head" }, h("h2", { class: "card__title" }, "Novo gabarito")),
      examForm(classes, null, mode === "nova" ? id : "", navigate)),
    h("h2", { class: "section-title" }, "Gabaritos cadastrados"),
    exams.length ? h("div", { class: "grid grid--cards" }, exams.map(examCard))
      : h("div", { class: "card" }, emptyState("key", "Nenhum gabarito cadastrado ainda.")),
  );
}
