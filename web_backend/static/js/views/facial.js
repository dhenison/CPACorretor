// Menu Cadastro Facial (somente administrador): turmas -> alunos -> foto pela câmera do celular.
import { api, busy, button, clear, emptyState, field, h, handleError, icon, session, toast } from "../core.js";
import {
  avatar, brBirth, liveCameraSupported, photoFromFile, photoFromVideo, previewFileName, startCamera, stopCamera,
} from "../faces.js";

const CLASS_KEY = "cpa-facial-class";

export async function render(view) {
  if (!session.canManage) {
    clear(view, emptyState("camera", "Somente o administrador acessa o Cadastro Facial."));
    return;
  }
  const classes = await api("/api/faces/classes");
  if (!classes.length) {
    clear(view, emptyState("classes", "Cadastre as turmas e os alunos antes de tirar as fotos."));
    return;
  }

  let classId = Number(localStorage.getItem(CLASS_KEY)) || 0;
  if (!classes.some((c) => c.id === classId)) classId = (classes.find((c) => c.student_count) || classes[0]).id;
  let students = [];
  let filter = "todos";
  let query = "";

  const chipsBox = h("div", { class: "face-classes", role: "tablist", "aria-label": "Turmas" });
  const progress = h("div", { class: "face-progress" });
  const grid = h("div", { class: "face-grid" });
  const search = h("input", { class: "input", type: "search", placeholder: "Buscar aluno", "aria-label": "Buscar aluno" });
  search.addEventListener("input", () => { query = search.value.trim().toLowerCase(); paintGrid(); });

  const filterBtns = ["todos", "pendentes", "com foto"].map((f) => h("button", {
    class: "seg__btn", type: "button", "aria-pressed": String(f === filter),
    onclick: () => { filter = f; filterBtns.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.f === f))); paintGrid(); },
    dataset: { f },
  }, f === "todos" ? "Todos" : f === "pendentes" ? "Sem foto" : "Com foto"));

  function paintChips() {
    clear(chipsBox, classes.map((c) => h("button", {
      class: "face-chip", type: "button", role: "tab", "aria-selected": String(c.id === classId),
      onclick: () => selectClass(c.id),
    }, h("span", { class: "face-chip__name" }, c.name),
    h("span", { class: `face-chip__count${c.student_count && c.photo_count >= c.student_count ? " is-done" : ""}` },
      `${c.photo_count}/${c.student_count}`))));
  }

  function paintProgress() {
    const c = classes.find((x) => x.id === classId);
    const total = students.length;
    const done = students.filter((s) => s.has_photo).length;
    if (c) { c.photo_count = done; c.student_count = total; }
    const pct = total ? Math.round((done / total) * 100) : 0;
    const bar = h("progress", { class: "face-progress__bar", max: 100, value: pct });
    clear(progress,
      h("div", { class: "face-progress__text" },
        h("strong", {}, `${done} de ${total}`), h("span", { class: "muted small" }, ` alunos com foto (${pct}%)`)),
      bar);
  }

  function visible() {
    return students.filter((s) => (filter === "todos" || (filter === "pendentes" ? !s.has_photo : s.has_photo))
      && (!query || s.full_name.toLowerCase().includes(query)));
  }

  function card(s) {
    return h("button", { class: `face-card${s.has_photo ? " has-photo" : ""}`, type: "button", onclick: () => capture(s) },
      avatar(s.full_name, s.thumb, "lg"),
      h("span", { class: "face-card__name" }, s.full_name),
      h("span", { class: "face-card__meta" },
        s.birth_date ? `Nasc. ${brBirth(s.birth_date)}` : "Sem data de nascimento"),
      s.has_photo
        ? h("span", { class: "badge badge--green" }, s.file_name)
        : h("span", { class: "badge badge--orange" }, icon("camera"), "Tirar foto"));
  }

  function paintGrid() {
    const list = visible();
    paintProgress();
    paintChips();
    if (!students.length) {
      clear(grid, emptyState("students", "Esta turma ainda não tem alunos cadastrados."));
      return;
    }
    clear(grid, list.length ? list.map(card) : emptyState("students", "Nenhum aluno neste filtro."));
  }

  async function selectClass(id) {
    classId = id;
    localStorage.setItem(CLASS_KEY, String(id));
    paintChips();
    clear(grid, h("div", { class: "empty" }, h("div", { class: "spinner spinner--dark" })));
    try {
      students = await api(`/api/faces/students?class_id=${id}`);
      paintGrid();
    } catch (err) {
      handleError(err);
    }
  }

  // ---------------- captura ----------------
  const dialog = document.getElementById("modal");

  function nextPending(after) {
    const i = students.findIndex((x) => x.id === after.id);
    return students.slice(i + 1).find((x) => !x.has_photo) || students.slice(0, i).find((x) => !x.has_photo);
  }

  async function capture(student) {
    const next = await openCapture(student);
    if (next) capture(next);
  }

  function openCapture(student) {
    return new Promise((resolve) => {
      let facing = "environment";
      let shot = null;        // { blob, thumb, width, height }
      let shotUrl = null;
      let resultNext = null;

      const birth = h("input", { class: "input", type: "date", required: true, value: student.birth_date || "",
        max: new Date().toISOString().slice(0, 10), min: "1950-01-01" });
      const fileHint = h("p", { class: "face-filename" });
      const paintName = () => {
        const name = previewFileName(student.full_name, birth.value);
        clear(fileHint, icon("file"), name ? h("span", {}, "Arquivo: ", h("strong", {}, name))
          : h("span", { class: "muted" }, "Informe a data de nascimento para nomear a foto."));
      };
      birth.addEventListener("input", paintName);
      paintName();

      const stage = h("div", { class: "face-stage" });
      const camInput = h("input", { type: "file", accept: "image/*", capture: "environment", class: "hidden" });
      const galInput = h("input", { type: "file", accept: "image/*", class: "hidden" });
      const actions = h("div", { class: "face-actions" });

      const onFile = async (ev) => {
        const file = ev.target.files && ev.target.files[0];
        ev.target.value = "";
        if (!file) return;
        try {
          showShot(await photoFromFile(file));
        } catch (err) {
          handleError(err);
        }
      };
      camInput.addEventListener("change", onFile);
      galInput.addEventListener("change", onFile);

      function idle(message) {
        stopCamera();
        clear(stage, h("div", { class: "face-stage__empty" },
          student.thumb ? h("img", { src: student.thumb, alt: `Foto atual de ${student.full_name}` }) : icon("camera"),
          h("p", {}, message || (student.has_photo
            ? "Esta é a foto atual. Uma nova foto não apaga a anterior: ela fica guardada nos Registros."
            : "Enquadre o rosto do aluno de frente, com boa luz e fundo liso."))));
        const live = liveCameraSupported()
          ? button("Abrir câmera", { icon: "camera", variant: "accent", size: "lg", block: true, onclick: openLive }) : null;
        const phone = button(live ? "Câmera do celular" : "Tirar foto", {
          icon: "camera", variant: live ? "ghost" : "accent", size: live ? undefined : "lg", block: true,
          onclick: () => camInput.click() });
        clear(actions, live, phone,
          button("Escolher da galeria", { icon: "image", variant: "ghost", block: true, onclick: () => galInput.click() }));
      }

      async function openLive() {
        const video = h("video", { autoplay: true, playsinline: true, muted: true,
          class: facing === "user" ? "is-mirrored" : "" });
        clear(stage, video, h("div", { class: "face-stage__guide", "aria-hidden": "true" }),
          h("div", { class: "face-stage__hint" }, "Rosto dentro do contorno"));
        const shutter = button("Tirar foto", { icon: "camera", variant: "accent", size: "lg", block: true });
        shutter.addEventListener("click", async () => {
          try {
            showShot(await photoFromVideo(video));
          } catch (err) {
            handleError(err);
          }
        });
        const flip = button("Virar câmera", { icon: "refresh", variant: "ghost", block: true, onclick: () => {
          facing = facing === "user" ? "environment" : "user";
          openLive();
        } });
        clear(actions, shutter, flip, button("Cancelar", { variant: "ghost", block: true, onclick: () => idle() }));
        try {
          await startCamera(video, facing);
        } catch (err) {
          idle(err.message);
        }
      }

      function showShot(result) {
        stopCamera();
        shot = result;
        if (shotUrl) URL.revokeObjectURL(shotUrl);
        shotUrl = URL.createObjectURL(result.blob);
        clear(stage, h("img", { src: shotUrl, alt: `Nova foto de ${student.full_name}`, class: "face-stage__shot" }));
        const save = button("Salvar foto", { icon: "save", variant: "accent", size: "lg", block: true });
        const saveNext = button("Salvar e ir para o próximo", { icon: "save", variant: "primary", block: true });
        save.addEventListener("click", () => submit(save, false));
        saveNext.addEventListener("click", () => submit(saveNext, true));
        clear(actions, save, saveNext, button("Tirar outra", { icon: "refresh", variant: "ghost", block: true, onclick: () => idle() }));
      }

      async function submit(btn, goNext) {
        if (!birth.value) {
          birth.focus();
          toast("Informe a data de nascimento do aluno.", "error");
          return;
        }
        const form = new FormData();
        form.append("birth_date", birth.value);
        form.append("width", String(shot.width));
        form.append("height", String(shot.height));
        form.append("taken_by", session.teacherName || "");
        form.append("photo", shot.blob, "foto.jpg");
        form.append("thumb", shot.thumb, "miniatura.jpg");
        busy(btn, true, "Salvando...");
        try {
          const saved = await api(`/api/faces/students/${student.id}/photo`, { method: "POST", form });
          Object.assign(student, saved);
          toast(`Foto salva: ${saved.file_name}`);
          paintGrid();
          resultNext = goNext ? nextPending(student) : null;
          if (goNext && !resultNext) toast("Todos os alunos desta turma já têm foto.");
          dialog.close();
        } catch (err) {
          handleError(err);
          busy(btn, false);
        }
      }

      const body = document.getElementById("modal-body");
      clear(body,
        h("div", { class: "face-capture" },
          h("div", { class: "face-capture__head" },
            avatar(student.full_name, student.thumb, "md"),
            h("div", {}, h("h2", {}, student.full_name),
              h("p", { class: "muted small" }, `${student.class_name} · ${student.student_code}`)),
            button("", { icon: "close", variant: "ghost", title: "Fechar", onclick: () => dialog.close() })),
          field("Data de nascimento", birth, "face-birth"),
          fileHint, stage, actions, camInput, galInput));
      dialog.classList.add("modal--camera");
      dialog.onclose = () => {
        stopCamera();
        if (shotUrl) URL.revokeObjectURL(shotUrl);
        dialog.classList.remove("modal--camera");
        resolve(resultNext);
      };
      idle();
      dialog.showModal();
      if (!student.birth_date) birth.focus();
    });
  }

  clear(view,
    h("section", { class: "card face-intro" },
      h("div", { class: "card__head" },
        h("h2", { class: "card__title" }, "Cadastro Facial"),
        h("span", { class: "badge" }, icon("key"), "Somente administrador")),
      h("p", { class: "muted small" },
        "Escolha a turma, toque no aluno, informe a data de nascimento e tire a foto. ",
        "O arquivo recebe o primeiro nome + a data (ex.: dhenison10041988.jpg) e fica guardado no banco de dados."),
      chipsBox),
    h("section", { class: "card mt" },
      h("div", { class: "face-toolbar" }, progress, h("div", { class: "seg" }, filterBtns), search),
      grid));
  await selectClass(classId);
  return () => stopCamera();
}
