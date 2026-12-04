// Menu 1 — Turmas: carga padrão CPA (1 clique), cadastro individual e cards.
import {
  clear, api, busy, button, confirmDialog, emptyState, field, h, handleError, openModal, session, toast,
} from "../core.js";

const SEGMENTS = ["Educação Infantil", "Ensino Fundamental I", "Ensino Fundamental II", "Ensino Médio"];

function segmentSelect(selected) {
  return h("select", { class: "select" },
    SEGMENTS.map((s) => h("option", { value: s, selected: s === selected }, s)));
}

export async function render(view, { navigate }) {
  const classes = await api("/api/classes");

  const seedBtn = button("Carregar Turmas Padrão CPA", { icon: "refresh", variant: "accent" });
  seedBtn.addEventListener("click", async () => {
    busy(seedBtn, true, "Carregando...");
    try {
      const res = await api("/api/classes/seed-default", { method: "POST" });
      toast(res.created ? `${res.created} turmas cadastradas.` : "As turmas padrão já estavam cadastradas.");
      navigate("turmas");
    } catch (err) {
      handleError(err);
    } finally {
      busy(seedBtn, false);
    }
  });

  const seg = segmentSelect(SEGMENTS[0]);
  const name = h("input", { class: "input", placeholder: "Ex.: 6º Ano C", maxlength: 60, required: true });
  const form = h("form", { class: "form-grid" },
    field("Segmento", seg, "class-seg"),
    field("Nome da turma", name, "class-name"),
    button("Cadastrar turma", { icon: "plus", type: "submit" }));
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    try {
      await api("/api/classes", { method: "POST", json: { segment: seg.value, name: name.value } });
      toast("Turma cadastrada.");
      navigate("turmas");
    } catch (err) {
      handleError(err);
    }
  });

  const editClass = async (c) => {
    const s = segmentSelect(c.segment);
    const n = h("input", { class: "input", value: c.name, maxlength: 60 });
    const ok = await openModal("Editar turma", (close) => h("form", {
      onsubmit: (ev) => { ev.preventDefault(); close(true); },
    }, h("div", { class: "stack" }, field("Segmento", s, "edit-seg"), field("Nome", n, "edit-name")),
    h("div", { class: "modal__actions" },
      button("Cancelar", { variant: "ghost", onclick: () => close(false) }),
      button("Salvar", { type: "submit" }))));
    if (!ok) return;
    try {
      await api(`/api/classes/${c.id}`, { method: "PUT", json: { segment: s.value, name: n.value } });
      toast("Turma atualizada.");
      navigate("turmas");
    } catch (err) {
      handleError(err);
    }
  };

  const removeClass = async (c) => {
    if (!(await confirmDialog("Excluir turma", `Excluir a turma "${c.name}"?`, "Excluir"))) return;
    try {
      await api(`/api/classes/${c.id}`, { method: "DELETE" });
      toast("Turma excluída.");
      navigate("turmas");
    } catch (err) {
      handleError(err);
    }
  };

  const card = (c) => h("article", { class: "card class-card" },
    h("div", { class: "class-card__top" },
      h("span", { class: "badge badge--orange" }, c.segment),
      session.canManage ? h("div", { class: "class-card__tools" },
        button("", { variant: "ghost", size: "sm", icon: "edit", title: "Editar turma", onclick: () => editClass(c) }),
        button("", { variant: "danger", size: "sm", icon: "trash", title: "Excluir turma", onclick: () => removeClass(c) }),
      ) : null),
    h("h3", { class: "class-card__name" }, c.name),
    h("div", { class: "class-card__meta" },
      h("span", { class: "badge badge--green" }, `${c.student_count} aluno${c.student_count === 1 ? "" : "s"}`),
      h("span", { class: "badge" }, `${c.exam_count} avaliaç${c.exam_count === 1 ? "ão" : "ões"}`)),
    h("div", { class: "class-card__actions" },
      button("Alunos", { variant: "ghost", size: "sm", icon: "students", onclick: () => navigate("alunos", c.id) }),
      button("Gabarito", { variant: "ghost", size: "sm", icon: "key", onclick: () => navigate("gabarito", "nova", c.id) })));

  const sections = SEGMENTS.map((segment) => {
    const list = classes.filter((c) => c.segment === segment);
    if (!list.length) return null;
    return [h("h2", { class: "section-title" }, segment), h("div", { class: "grid grid--cards" }, list.map(card))];
  });

  const manage = session.canManage
    ? h("section", { class: "card" },
      h("div", { class: "card__head" },
        h("div", {}, h("h2", { class: "card__title" }, "Cadastro de turmas"),
          h("p", { class: "muted small" }, "6º ao 9º Ano (EF II) e 1º ao 3º Ano (Ensino Médio) com um clique.")),
        seedBtn),
      form)
    : h("p", { class: "alert alert--ok only-admin-note" },
      "As turmas são cadastradas pela coordenação. Escolha uma turma para ver os alunos ou criar um gabarito.");

  clear(view,
    manage,
    classes.length ? sections : h("div", { class: "card mt" },
      emptyState("classes", session.canManage
        ? "Nenhuma turma cadastrada ainda. Use o botão laranja para carregar as turmas padrão do CPA."
        : "Nenhuma turma cadastrada ainda. Aguarde a coordenação cadastrar as turmas.")),
  );
}
