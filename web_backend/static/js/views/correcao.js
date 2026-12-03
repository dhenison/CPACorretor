// Menu 4 — Correção de Prova pelo navegador (câmera ao vivo ou foto do celular).
// Fluxo: foto -> /api/omr/read (prévia) -> conferência -> "Salvar Nota" ou "Corrigir Novamente".
import { api, brNumber, busy, button, clear, emptyState, field, h, handleError, icon, toast } from "../core.js";

const OPTIONS = ["A", "B", "C", "D", "E"];
const MAX_SIDE = 2000;

function toCents(text) {
  const [int, dec = ""] = String(text).split(".");
  return Number(int) * 100 + Number(dec.padEnd(2, "0").slice(0, 2));
}

/** Reduz a foto para no máximo 2000 px (upload rápido no Wi-Fi da escola). */
async function shrink(blob) {
  const bitmap = await createImageBitmap(blob).catch(() => null);
  if (!bitmap) return blob;
  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  if (scale === 1 && blob.size < 3_000_000) return blob;
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return new Promise((resolve) => canvas.toBlob((b) => resolve(b || blob), "image/jpeg", 0.92));
}

export async function render(view, { navigate }) {
  const exams = await api("/api/exams");
  if (!exams.length) {
    clear(view, h("div", { class: "card" }, emptyState("key", "Cadastre um gabarito antes de corrigir.",
      button("Cadastrar gabarito", { onclick: () => navigate("gabarito") }))));
    return;
  }

  let stream = null;
  let current = null;       // resultado da leitura
  let previewUrl = null;

  const examSelect = h("select", { class: "select" },
    h("option", { value: "" }, "Identificar automaticamente pelo QR Code"),
    exams.map((e) => h("option", { value: e.id }, `${e.title} — ${e.class_name}`)));
  const fileInput = h("input", { type: "file", accept: "image/*", capture: "environment", class: "hidden" });
  const camera = h("div", { class: "camera camera--empty" });
  const resultBox = h("div", { class: "stack" });
  const liveSupported = Boolean(navigator.mediaDevices?.getUserMedia) && window.isSecureContext;

  const photoBtn = button("Tirar foto do cartão", { icon: "camera", variant: "accent", size: "lg", block: true,
    onclick: () => fileInput.click() });
  const liveBtn = button("Abrir câmera ao vivo", { icon: "scan", variant: "ghost", block: true, onclick: () => openLive() });
  const captureBtn = button("Capturar", { icon: "camera", variant: "accent", size: "lg", block: true, onclick: () => capture() });
  captureBtn.classList.add("hidden");
  if (!liveSupported) liveBtn.classList.add("hidden");

  function stopLive() {
    if (stream) stream.getTracks().forEach((t) => t.stop());
    stream = null;
    captureBtn.classList.add("hidden");
  }

  function idleCamera(message) {
    stopLive();
    camera.classList.add("camera--empty");
    clear(camera, h("div", {}, icon("camera"),
      h("p", {}, message || "Enquadre a folha inteira, com os 4 quadrados pretos visíveis, boa luz e sem sombra.")));
  }

  async function openLive() {
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1440 } }, audio: false });
    } catch {
      toast("Não foi possível abrir a câmera. Use \"Tirar foto do cartão\".", "error");
      return;
    }
    const video = h("video", { autoplay: true, playsinline: true, muted: true });
    video.srcObject = stream;
    camera.classList.remove("camera--empty");
    clear(camera, video, h("div", { class: "camera__frame" }),
      h("div", { class: "camera__hint" }, "Alinhe os 4 quadrados pretos dentro da moldura"));
    captureBtn.classList.remove("hidden");
  }

  async function capture() {
    const video = camera.querySelector("video");
    if (!video || !video.videoWidth) return;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    const blob = await new Promise((r) => canvas.toBlob(r, "image/jpeg", 0.92));
    stopLive();
    await process(blob);
  }

  async function process(blob) {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = URL.createObjectURL(blob);
    camera.classList.remove("camera--empty");
    clear(camera, h("img", { src: previewUrl, alt: "Foto do cartão-resposta" }));
    clear(resultBox, h("div", { class: "card" }, h("div", { class: "btn-row" },
      h("span", { class: "spinner spinner--dark" }), "Lendo as bolhas e o QR Code...")));
    const form = new FormData();
    form.append("image", await shrink(blob), "cartao.jpg");
    if (examSelect.value) form.append("exam_id", examSelect.value);
    try {
      current = await api("/api/omr/read", { method: "POST", form });
      await showResult();
    } catch (err) {
      current = null;
      clear(resultBox, h("div", { class: "alert alert--error" }, err.message),
        button("Corrigir Novamente", { icon: "refresh", variant: "accent", block: true, onclick: retry }));
    }
  }

  function retry() {
    current = null;
    clear(resultBox);
    idleCamera();
    if (liveSupported) openLive();
    else fileInput.click();
  }

  async function showResult() {
    const r = current;
    const answers = { ...r.answers };
    let studentSelect = null;
    if (!r.student) {
      const students = await api(`/api/students?class_id=${r.exam.class_id}`);
      studentSelect = h("select", { class: "select", required: true },
        h("option", { value: "" }, "Selecione o aluno"),
        students.map((s) => h("option", { value: s.id }, `${s.full_name} (${s.student_code})`)));
    }

    const scoreEl = h("strong", {});
    const summary = h("span", {});
    const recompute = () => {
      let cents = 0; let ok = 0; let wrong = 0; let blank = 0;
      for (const d of r.details) {
        const a = answers[String(d.question)];
        if (a === d.correct) { ok += 1; cents += toCents(d.points); } else if (!a) blank += 1; else wrong += 1;
      }
      scoreEl.textContent = (cents / 100).toLocaleString("pt-BR", { minimumFractionDigits: 2 });
      summary.textContent = `de ${brNumber(r.exam.total_points)} · ${ok} acertos · ${wrong} erros · ${blank} em branco`;
    };

    const rows = r.details.map((d) => {
      const btns = OPTIONS.map((opt) => h("button", { class: "opt", type: "button", "aria-label": `Questão ${d.question} ${opt}` }, opt));
      const paint = () => {
        const a = answers[String(d.question)];
        btns.forEach((b, i) => {
          const o = OPTIONS[i];
          b.setAttribute("aria-pressed", String(a === o && a === d.correct));
          b.classList.toggle("is-wrong", a === o && a !== d.correct);
          b.classList.toggle("is-key", o === d.correct && a !== d.correct);
        });
      };
      btns.forEach((b, i) => b.addEventListener("click", () => {
        const k = String(d.question);
        answers[k] = answers[k] === OPTIONS[i] ? null : OPTIONS[i];
        paint();
        recompute();
      }));
      paint();
      const a = answers[String(d.question)];
      return h("div", { class: "q-row" }, h("span", { class: "q-row__num" }, String(d.question).padStart(2, "0")),
        h("div", { class: "opts" }, btns),
        h("span", { class: "muted small q-row__pts" }, a === "*" ? "múltipla" : (a ? "" : "branco")));
    });
    recompute();

    const saveBtn = button("Salvar Nota", { icon: "save", variant: "primary", size: "lg", block: true });
    saveBtn.addEventListener("click", async () => {
      const studentId = r.student ? r.student.id : Number(studentSelect.value);
      if (!studentId) return toast("Selecione o aluno.", "error");
      busy(saveBtn, true, "Salvando...");
      try {
        const saved = await api("/api/omr/grades", { method: "POST",
          json: { exam_id: r.exam.id, student_id: studentId, answers, source: "web" } });
        toast(`Nota ${brNumber(saved.final_score)} salva para ${saved.student_name}.`);
        retry();
      } catch (err) {
        handleError(err);
      } finally {
        busy(saveBtn, false);
      }
    });

    clear(resultBox,
      h("div", { class: "card" },
        h("div", { class: "card__head" },
          h("div", {}, h("h2", { class: "card__title" }, r.student ? r.student.full_name : "Aluno não identificado"),
            h("p", { class: "muted small" }, `${r.exam.title} · ${r.exam.class_name}`)),
          h("span", { class: `badge ${r.qr_read ? "badge--green" : "badge--orange"}` }, r.qr_read ? "QR lido" : "Sem QR")),
        studentSelect ? field("Aluno", studentSelect, "omr-student") : null,
        r.already_graded ? h("p", { class: "alert alert--warn" },
          `Este aluno já tem nota ${brNumber(r.already_graded.final_score)} nesta avaliação. Salvar substituirá a nota.`) : null,
        r.warnings.map((w) => h("p", { class: "alert alert--warn" }, w)),
        h("div", { class: "result-score mt" }, scoreEl, summary),
        h("div", { class: "result-actions mt" }, saveBtn,
          button("Corrigir Novamente", { icon: "refresh", variant: "ghost", size: "lg", block: true, onclick: retry }))),
      h("div", { class: "card" },
        h("div", { class: "card__head" }, h("h2", { class: "card__title" }, "Conferência"),
          h("span", { class: "muted small" }, "Toque para corrigir uma leitura")),
        h("div", { class: "answer-grid" }, rows)));
  }

  fileInput.addEventListener("change", async () => {
    const file = fileInput.files?.[0];
    fileInput.value = "";
    if (file) await process(file);
  });

  idleCamera();
  clear(view, 
    h("section", { class: "card" }, field("Avaliação", examSelect, "omr-exam"),
      h("p", { class: "muted small mt" },
        "O QR Code do cartão identifica a avaliação e o aluno. Escolha a avaliação só se o QR estiver danificado.")),
    h("div", { class: "scanner mt" },
      h("div", { class: "stack" }, camera, captureBtn, photoBtn, liveBtn, fileInput,
        liveSupported ? null : h("p", { class: "muted small" },
          "Dica: no celular, \"Tirar foto do cartão\" abre a câmera traseira direto.")),
      resultBox),
  );

  return () => {
    stopLive();
    if (previewUrl) URL.revokeObjectURL(previewUrl);
  };
}
