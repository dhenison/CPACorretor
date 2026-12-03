// Menu 2 — Alunos: cadastro individual, importação em lote, edição, transferência e exclusão.
import {
  api, busy, button, classOptions, clear, confirmDialog, emptyState, field, h, handleError, initials, openModal, session,
  toast,
} from "../core.js";

export async function render(view, { params, navigate }) {
  const classes = await api("/api/classes");
  if (!classes.length) {
    clear(view, h("div", { class: "card" }, emptyState("classes",
      session.canManage ? "Cadastre as turmas primeiro." : "Aguarde a coordenação cadastrar as turmas e os alunos.",
      session.canManage ? button("Ir para Turmas", { onclick: () => navigate("turmas") }) : null)));
    return;
  }
  let filterClass = params[0] || "";

  // --- Cadastro individual
  const name = h("input", { class: "input", placeholder: "Nome completo do aluno", maxlength: 120, required: true });
  const cls = h("select", { class: "select", required: true }, classOptions(classes, filterClass));
  const code = h("input", { class: "input", placeholder: "Automática se vazio", maxlength: 30 });
  const single = h("form", { class: "form-grid" },
    field("Nome completo", name, "st-name"), field("Escolher turma", cls, "st-class"),
    field("Matrícula (opcional)", code, "st-code"), button("Cadastrar aluno", { icon: "plus", type: "submit" }));
  single.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    try {
      await api("/api/students", { method: "POST",
        json: { full_name: name.value, class_id: Number(cls.value), student_code: code.value || null } });
      toast("Aluno cadastrado.");
      name.value = "";
      code.value = "";
      filterClass = cls.value;
      filter.value = cls.value;
      await loadList();
      name.focus();
    } catch (err) {
      handleError(err);
    }
  });

  // --- Importação em lote
  const bulkClass = h("select", { class: "select", required: true }, classOptions(classes, filterClass));
  const bulkText = h("textarea", { class: "textarea textarea--list", rows: 12, spellcheck: "false",
    placeholder: "Ana Clara Souza\nBruno Henrique Lima\nCarlos Eduardo Alves\nDaniela Ferreira Costa\n..." });
  const bulkCount = h("span", { class: "muted small" }, "0 alunos na lista");
  const listLines = () => bulkText.value.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  const updateCount = () => {
    const n = listLines().length;
    bulkCount.textContent = `${n} aluno${n === 1 ? "" : "s"} na lista`;
  };
  bulkText.addEventListener("input", updateCount);
  // Organiza nomes colados em uma linha só (separados por vírgula) em um nome por linha.
  const tidyBtn = button("Organizar um nome por linha", { variant: "ghost", size: "sm", icon: "refresh", onclick: () => {
    const names = bulkText.value.split(/\r?\n/)
      .flatMap((l) => (l.includes(";") || l.includes("\t") ? [l] : l.split(",")))
      .map((l) => l.replace(/\s+/g, " ").trim()).filter(Boolean);
    bulkText.value = names.join("\n");
    updateCount();
  } });
  const bulkBtn = button("Importar lista", { icon: "upload", variant: "accent", type: "submit" });
  const bulk = h("form", { class: "stack" },
    field("Turma", bulkClass, "bulk-class"),
    field("Nomes dos alunos (um embaixo do outro)", bulkText, "bulk-names"),
    h("p", { class: "muted small bulk-help" },
      "Digite ou cole os nomes, um por linha. Dá para copiar a coluna de nomes direto da planilha. ",
      "Se quiser informar a matrícula, use: 123; Nome do aluno."),
    h("div", { class: "bulk-tools" }, bulkCount, tidyBtn),
    bulkBtn);
  bulk.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    busy(bulkBtn, true, "Importando...");
    try {
      const res = await api("/api/students/bulk", { method: "POST",
        json: { class_id: Number(bulkClass.value), names: bulkText.value } });
      toast(`${res.created.length} alunos importados${res.skipped.length ? `, ${res.skipped.length} ignorados (repetidos/inválidos)` : ""}.`);
      bulkText.value = "";
      updateCount();
      filterClass = bulkClass.value;
      filter.value = bulkClass.value;
      await loadList();
    } catch (err) {
      handleError(err);
    } finally {
      busy(bulkBtn, false);
    }
  });

  // --- Lista
  const filter = h("select", { class: "select" }, classOptions(classes, filterClass, "Todas as turmas"));
  const search = h("input", { class: "input", type: "search", placeholder: "Buscar por nome ou matrícula" });
  const listBox = h("div");
  const counter = h("span", { class: "badge badge--green" });

  const editStudent = async (s) => {
    const n = h("input", { class: "input", value: s.full_name, maxlength: 120 });
    const c = h("select", { class: "select" }, classOptions(classes, s.class_id));
    const m = h("input", { class: "input", value: s.student_code, maxlength: 30 });
    const ok = await openModal("Editar / transferir aluno", (close) => h("form", {
      onsubmit: (ev) => { ev.preventDefault(); close(true); },
    }, h("div", { class: "stack" },
      field("Nome completo", n, "ed-name"), field("Turma (transferência)", c, "ed-class"), field("Matrícula", m, "ed-code"),
      h("p", { class: "muted small" }, "Ao transferir de turma, as notas da turma anterior deste aluno são removidas.")),
    h("div", { class: "modal__actions" },
      button("Cancelar", { variant: "ghost", onclick: () => close(false) }), button("Salvar", { type: "submit" }))));
    if (!ok) return;
    try {
      await api(`/api/students/${s.id}`, { method: "PUT",
        json: { full_name: n.value, class_id: Number(c.value), student_code: m.value } });
      toast("Aluno atualizado.");
      await loadList();
    } catch (err) {
      handleError(err);
    }
  };

  const removeStudent = async (s) => {
    if (!(await confirmDialog("Excluir aluno", `Excluir ${s.full_name}? As notas dele também serão removidas.`, "Excluir"))) return;
    try {
      await api(`/api/students/${s.id}`, { method: "DELETE" });
      toast("Aluno excluído.");
      await loadList();
    } catch (err) {
      handleError(err);
    }
  };

  async function loadList() {
    const qs = new URLSearchParams();
    if (filter.value) qs.set("class_id", filter.value);
    if (search.value.trim()) qs.set("q", search.value.trim());
    const students = await api(`/api/students?${qs}`);
    counter.textContent = `${students.length} aluno${students.length === 1 ? "" : "s"}`;
    clear(listBox, students.length
      ? h("ul", { class: "list" }, students.map((s) => h("li", { class: "list-item" },
        h("span", { class: "avatar" }, initials(s.full_name)),
        h("div", { class: "list-item__main" },
          h("div", { class: "list-item__title" }, s.full_name),
          h("div", { class: "muted small" }, `${s.class_name} · Matrícula ${s.student_code}`)),
        session.canManage ? [
          button("", { variant: "ghost", size: "sm", icon: "transfer", title: "Editar ou transferir", onclick: () => editStudent(s) }),
          button("", { variant: "danger", size: "sm", icon: "trash", title: "Excluir aluno", onclick: () => removeStudent(s) }),
        ] : null)))
      : emptyState("students", "Nenhum aluno encontrado."));
  }

  let timer;
  search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => loadList().catch(handleError), 250); });
  filter.addEventListener("change", () => loadList().catch(handleError));

  clear(view,
    session.canManage
      ? h("div", { class: "grid grid--2" },
        h("section", { class: "card" }, h("div", { class: "card__head" }, h("h2", { class: "card__title" }, "Cadastrar aluno")), single),
        h("section", { class: "card" }, h("div", { class: "card__head" }, h("h2", { class: "card__title" }, "Importação rápida em lote")), bulk))
      : h("p", { class: "alert alert--ok only-admin-note" }, "Os alunos são cadastrados pela coordenação."),
    h("section", { class: session.canManage ? "card mt" : "card mt" },
      h("div", { class: "card__head" }, h("h2", { class: "card__title" }, "Alunos cadastrados"), counter),
      h("div", { class: "form-grid" }, field("Turma", filter, "flt-class"), field("Buscar", search, "flt-q")),
      h("div", { class: "mt" }, listBox)),
  );
  await loadList();
}
