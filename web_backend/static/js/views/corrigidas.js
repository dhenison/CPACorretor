// Menu 5 — Provas Corrigidas: avaliações com notas -> alunos da turma -> Planilha .XLSX e PDF.
import { clear,
  api, brDate, brNumber, busy, button, confirmDialog, download, emptyState, h, handleError, toast,
} from "../core.js";

async function downloadWith(btn, path, name) {
  busy(btn, true, "Gerando...");
  try {
    await download(path, name);
  } catch (err) {
    handleError(err);
  } finally {
    busy(btn, false);
  }
}

function importJsonButton(onDone) {
  const input = h("input", { type: "file", accept: ".json,application/json", class: "hidden" });
  const btn = button("Importar notas do app (.JSON)", { icon: "upload", variant: "ghost", onclick: () => input.click() });
  input.addEventListener("change", async () => {
    const file = input.files?.[0];
    input.value = "";
    if (!file) return;
    const form = new FormData();
    form.append("file", file, file.name);
    busy(btn, true, "Importando...");
    try {
      const res = await api("/api/graded/import-json", { method: "POST", form });
      toast(`${res.saved} notas importadas${res.errors.length ? `, ${res.errors.length} com erro` : ""}.`,
        res.errors.length ? "error" : "ok");
      onDone();
    } catch (err) {
      handleError(err);
    } finally {
      busy(btn, false);
    }
  });
  return h("span", {}, btn, input);
}

function toNumber(text) {
  const t = String(text ?? "").trim().replace(",", ".");
  return /^\d+(\.\d{1,2})?$/.test(t) ? Number(t) : NaN;
}

async function renderDetail(view, examId, navigate) {
  const { exam, students } = await api(`/api/graded/exams/${examId}`);
  const hasSubj = Number(exam.subjective_count) > 0;
  const subjMax = Number(exam.subjective_max || 0);

  const xlsxBtn = button("Baixar Planilha (.XLSX)", { icon: "sheet", variant: "primary" });
  xlsxBtn.addEventListener("click", () => downloadWith(xlsxBtn, `/api/graded/exams/${exam.id}/report.xlsx`, "notas.xlsx"));
  const pdfBtn = button("Baixar PDF (.PDF)", { icon: "pdf", variant: "accent" });
  pdfBtn.addEventListener("click", () => downloadWith(pdfBtn, `/api/graded/exams/${exam.id}/report.pdf`, "relatorio.pdf"));

  const removeGrade = async (s) => {
    if (!(await confirmDialog("Remover correção", `Remover a nota de ${s.full_name}?`, "Remover"))) return;
    try {
      await api(`/api/graded/${s.graded_id}`, { method: "DELETE" });
      toast("Correção removida.");
      navigate("corrigidas", exam.id);
    } catch (err) {
      handleError(err);
    }
  };

  // Resumo (atualizado sempre que uma nota subjetiva muda)
  const statGraded = h("strong", {});
  const statAvg = h("strong", {});
  const statMax = h("strong", {});
  const statMin = h("strong", {});
  const finalOf = (s) => (Number(s.objective_score) || 0) + (Number(s.subjective_score) || 0);
  function refreshStats() {
    const graded = students.filter((s) => s.graded_id);
    const scores = graded.map(finalOf);
    statGraded.textContent = `${graded.length}/${students.length}`;
    statAvg.textContent = scores.length ? brNumber(scores.reduce((a, b) => a + b, 0) / scores.length) : "—";
    statMax.textContent = scores.length ? brNumber(Math.max(...scores)) : "—";
    statMin.textContent = scores.length ? brNumber(Math.min(...scores)) : "—";
  }

  function finalCell(s) {
    return s.graded_id ? h("span", { class: "score" }, brNumber(finalOf(s)))
      : h("span", { class: "badge badge--orange" }, "Pendente");
  }

  function subjectiveInput(s, finalTd) {
    const input = h("input", {
      class: "input input--sm subj-input", inputmode: "decimal", placeholder: "—",
      "aria-label": `Nota subjetiva de ${s.full_name}`,
      value: s.subjective_score == null ? "" : String(s.subjective_score).replace(".", ","),
    });
    let saved = input.value;
    const save = async () => {
      const raw = input.value.trim();
      if (raw === saved) return;
      if (raw !== "") {
        const v = toNumber(raw);
        if (Number.isNaN(v)) { toast("Nota subjetiva inválida (ex.: 2,5).", "error"); input.value = saved; return; }
        if (v > subjMax) {
          toast(`A nota subjetiva vai até ${brNumber(subjMax)}.`, "error"); input.value = saved; return;
        }
      }
      input.classList.add("is-saving");
      try {
        const res = await api(`/api/graded/exams/${exam.id}/subjective/${s.student_id}`,
          { method: "PUT", json: { score: raw === "" ? null : raw.replace(",", ".") } });
        s.subjective_score = res.subjective_score;
        saved = input.value = res.subjective_score == null ? "" : String(res.subjective_score).replace(".", ",");
        clear(finalTd, finalCell(s));
        refreshStats();
        input.classList.add("is-saved");
        setTimeout(() => input.classList.remove("is-saved"), 1200);
      } catch (err) {
        input.value = saved;
        handleError(err);
      } finally {
        input.classList.remove("is-saving");
      }
    };
    input.addEventListener("change", save);
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") { ev.preventDefault(); input.blur(); }
    });
    return input;
  }

  const headers = ["Nº", "Aluno", "Matrícula", "Acertos", "Erros"];
  if (hasSubj) headers.push("Objetiva", `Subjetiva (até ${brNumber(subjMax)})`, "Nota final");
  else headers.push("Nota");
  headers.push("Corrigida em", "");

  const rowsEls = students.map((s, i) => {
    const finalTd = h("td", { class: "num" }, finalCell(s));
    const cells = [
      h("td", { class: "num" }, String(i + 1)),
      h("td", { class: "wrap" }, s.full_name),
      h("td", {}, s.student_code),
      h("td", { class: "num" }, s.graded_id ? String(s.correct_count) : "—"),
      h("td", { class: "num" }, s.graded_id ? String(s.wrong_count) : "—"),
    ];
    if (hasSubj) {
      cells.push(h("td", { class: "num" }, s.graded_id ? brNumber(s.objective_score) : "—"));
      cells.push(h("td", { class: "num" }, subjectiveInput(s, finalTd)));
    }
    cells.push(finalTd,
      h("td", {}, s.graded_id ? brDate(s.graded_at) : ""),
      h("td", {}, s.graded_id ? button("", { variant: "danger", size: "sm", icon: "trash", title: "Remover correção",
        onclick: () => removeGrade(s) }) : null));
    return h("tr", {}, cells);
  });

  const valueText = hasSubj
    ? `valor ${brNumber(exam.exam_total)} pts (objetiva ${brNumber(exam.objective_points)} + subjetiva ${brNumber(subjMax)})`
    : `valor ${brNumber(exam.total_points)} pts`;

  clear(view,
    h("section", { class: "card" },
      h("div", { class: "card__head" },
        h("div", {}, h("h2", { class: "card__title" }, exam.title),
          h("p", { class: "muted small" },
            `${exam.class_name} · ${exam.question_count} objetivas${hasSubj ? ` + ${exam.subjective_count} subjetivas` : ""} · ${valueText}`)),
        button("Voltar", { variant: "ghost", onclick: () => navigate("corrigidas") })),
      h("div", { class: "grid grid--stats" },
        h("div", { class: "card card--soft stat" }, h("span", { class: "muted small" }, "Corrigidas"), statGraded),
        h("div", { class: "card card--soft stat" }, h("span", { class: "muted small" }, "Média da turma"), statAvg),
        h("div", { class: "card card--soft stat" }, h("span", { class: "muted small" }, "Maior nota"), statMax),
        h("div", { class: "card card--soft stat" }, h("span", { class: "muted small" }, "Menor nota"), statMin)),
      hasSubj ? h("p", { class: "alert alert--ok mt" },
        "Digite a nota subjetiva de cada aluno na coluna Subjetiva e tecle Enter. A nota final soma a objetiva com a subjetiva e é salva na hora.")
        : null,
      h("div", { class: "btn-row mt" }, xlsxBtn, pdfBtn,
        button("Corrigir mais provas", { icon: "scan", variant: "ghost", onclick: () => navigate("correcao") }))),
    h("div", { class: "table-wrap mt" },
      h("table", { class: "table" },
        h("thead", {}, h("tr", {}, headers.map((t) => h("th", {}, t)))),
        h("tbody", {}, rowsEls))),
  );
  refreshStats();
}

export async function render(view, { params, navigate }) {
  if (params[0]) return renderDetail(view, params[0], navigate);
  const exams = await api("/api/graded/exams");
  const list = h("div", { class: "grid grid--cards" }, exams.map((e) => h("article", { class: "card class-card" },
    h("span", { class: "badge badge--orange" }, e.class_name),
    h("h3", { class: "class-card__name" }, e.title),
    h("div", { class: "class-card__meta" },
      h("span", { class: "badge badge--green" }, `${e.graded_count}/${e.student_count} corrigidas`),
      h("span", { class: "badge" },
        `${brNumber(Number(e.total_points) + Number(e.subjective_count || 0) * Number(e.subjective_points || 0))} pts`)),
    h("span", { class: "muted small" }, `Última correção: ${brDate(e.last_graded_at)}`),
    h("div", { class: "class-card__actions" },
      button("Ver notas", { icon: "graded", size: "sm", onclick: () => navigate("corrigidas", e.id) })))));

  clear(view, 
    h("section", { class: "card" },
      h("div", { class: "card__head" },
        h("div", {}, h("h2", { class: "card__title" }, "Avaliações corrigidas"),
          h("p", { class: "muted small" }, "Escolha uma avaliação para ver as notas e baixar a planilha ou o PDF.")),
        importJsonButton(() => navigate("corrigidas")))),
    h("div", { class: "mt" }, exams.length ? list
      : h("div", { class: "card" }, emptyState("graded", "Nenhuma prova corrigida ainda.",
        button("Ir para Correção de Prova", { onclick: () => navigate("correcao") })))),
  );
}
