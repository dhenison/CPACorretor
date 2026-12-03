// Início: resumo e endereço de conexão para o celular/app Android.
import { clear, api, button, download, h, handleError, icon, session } from "../core.js";
import { greeting, pickQuote } from "./mensagens.js";

function welcomeCard(navigate) {
  const name = session.teacherName;
  const first = name.split(" ")[0] || "";
  const quote = pickQuote();
  const today = new Date().toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  const next = button("Corrigir provas", { icon: "scan", variant: "ghost", onclick: () => navigate("correcao") });
  next.classList.add("welcome__next");
  return h("section", { class: "card welcome", "aria-label": "Boas-vindas" },
    h("div", {},
      h("h2", { class: "welcome__hello" }, `${greeting()}, Prof(a). ${first}!`),
      h("p", { class: "welcome__date" }, today.charAt(0).toUpperCase() + today.slice(1)),
      h("blockquote", { class: "welcome__quote" },
        h("p", {}, `“${quote.text}”`),
        quote.author ? h("cite", {}, `— ${quote.author}`) : null)),
    next);
}

export async function render(view, { navigate }) {
  const [stats, info] = await Promise.all([api("/api/stats"), api("/api/server-info")]);
  const stat = (label, value, route) => h("button", { class: "card stat", type: "button", onclick: () => navigate(route) },
    h("span", { class: "muted small" }, label), h("strong", {}, value));

  const qrBox = h("div", { class: "qr-box" }, h("div", { class: "spinner spinner--dark" }));
  let qrUrl = null;
  const cloud = info.mode === "cloud";
  const loadQr = async (ip) => {
    try {
      const qs = cloud ? "" : `?ip=${encodeURIComponent(ip)}`;
      const res = await api(`/api/server-info/qr.svg${qs}`, { blob: true });
      if (qrUrl) URL.revokeObjectURL(qrUrl);
      qrUrl = URL.createObjectURL(await res.blob());
      clear(qrBox, h("img", { src: qrUrl, alt: `QR Code para abrir ${cloud ? info.url : `http://${ip}:${info.port}`}` }));
    } catch (err) {
      clear(qrBox, h("p", { class: "muted small" }, "QR Code indisponível."));
      handleError(err);
    }
  };

  const steps = [
    ["1", "Turmas", "Carregue as turmas padrão do CPA com 1 clique.", "turmas"],
    ["2", "Alunos", "Cadastre os alunos ou cole a lista da turma.", "alunos"],
    ["3", "Gabarito", "Marque as respostas certas e imprima os cartões.", "gabarito"],
    ["4", "Correção", "Fotografe cada cartão (celular ou app Android).", "correcao"],
    ["5", "Corrigidas", "Baixe a planilha .XLSX e o relatório .PDF.", "corrigidas"],
  ];

  clear(view,
    welcomeCard(navigate),
    h("div", { class: "grid grid--stats" },
      stat("Turmas", stats.classes, "turmas"),
      stat("Alunos", stats.students, "alunos"),
      stat("Avaliações", stats.exams, "gabarito"),
      stat("Provas corrigidas", stats.graded, "corrigidas")),
    h("div", { class: "grid grid--2 mt" },
      h("section", { class: "card" },
        h("div", { class: "card__head" }, h("h2", { class: "card__title" }, "Passo a passo")),
        h("ol", { class: "list" }, steps.map(([n, title, text, route]) =>
          h("li", { class: "list-item" },
            h("span", { class: "avatar" }, n),
            h("div", { class: "list-item__main" }, h("div", { class: "list-item__title" }, title),
              h("div", { class: "muted small" }, text)),
            button("Abrir", { variant: "ghost", size: "sm", onclick: () => navigate(route) }))))),
      cloud
        ? h("section", { class: "card" },
          h("div", { class: "card__head" }, h("h2", { class: "card__title" }, "Abrir no celular"),
            h("span", { class: "card__icon" }, icon("wifi"))),
          h("div", { class: "qr-connect" },
            qrBox,
            h("div", {},
              h("p", { class: "muted small" }, "Aponte a câmera do celular para o QR Code ou digite o endereço:"),
              h("p", {}, h("strong", {}, info.url)),
              h("p", { class: "muted small" }, "Entre com o mesmo e-mail e senha. Funciona em qualquer lugar com internet."))))
        : h("section", { class: "card" },
        h("div", { class: "card__head" }, h("h2", { class: "card__title" }, "Conectar celular e app Android"),
          h("span", { class: "card__icon" }, icon("wifi"))),
        h("div", { class: "qr-connect" },
          qrBox,
          h("div", {},
            h("p", { class: "muted small" }, "Aponte a câmera do celular para o QR Code (mesmo Wi-Fi deste computador) ou digite:"),
            h("ul", { class: "list" }, info.ips.map((ip) => h("li", { class: "list-item" },
              h("button", { class: "btn btn--ghost btn--sm", type: "button", onclick: () => loadQr(ip) },
                `http://${ip}:${info.port}`)))))),
        h("p", { class: "muted small" },
          "No app Android, toque em Servidor e informe o IP acima, a porta ", String(info.port),
          " e o mesmo PIN usado aqui."),
        h("p", { class: "muted small" },
          "Sem Wi-Fi: baixe o pacote abaixo, copie para o celular e use Importar .JSON no app."),
        button("Baixar pacote para o app (.JSON)", { icon: "download", variant: "ghost",
          onclick: () => download("/api/sync/package", "cpa_pacote_app.json").catch(handleError) }))),
  );
  loadQr(cloud ? null : info.ips[0]);
  return () => { if (qrUrl) URL.revokeObjectURL(qrUrl); };
}
