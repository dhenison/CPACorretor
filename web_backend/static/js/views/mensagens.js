// Mensagens de inspiração sobre educação exibidas ao professor na tela Início.
export const QUOTES = [
  { text: "Ensinar não é transferir conhecimento, mas criar as possibilidades para a sua própria produção ou a sua construção.", author: "Paulo Freire" },
  { text: "Quem ensina aprende ao ensinar e quem aprende ensina ao aprender.", author: "Paulo Freire" },
  { text: "Se a educação sozinha não transforma a sociedade, sem ela tampouco a sociedade muda.", author: "Paulo Freire" },
  { text: "A educação é a arma mais poderosa que você pode usar para mudar o mundo.", author: "Nelson Mandela" },
  { text: "Uma criança, um professor, um livro e uma caneta podem mudar o mundo.", author: "Malala Yousafzai" },
  { text: "Feliz aquele que transfere o que sabe e aprende o que ensina.", author: "Cora Coralina" },
  { text: "Ensinar é um exercício de imortalidade.", author: "Rubem Alves" },
  { text: "Cada aluno que aprende leva um pouco de você para o futuro. Obrigado por ensinar!" },
  { text: "Por trás de cada nota existe uma história de esforço. Seu olhar faz toda a diferença." },
  { text: "Uma boa aula pode durar 50 minutos, mas o que ela desperta dura a vida inteira." },
  { text: "Professor não ensina só conteúdo: ensina a acreditar que é possível." },
  { text: "Pequenos avanços de cada aluno, todos os dias, constroem grandes conquistas." },
];

const LAST_KEY = "cpa-last-quote";

/** Sorteia uma mensagem diferente da última exibida neste aparelho. */
export function pickQuote() {
  const last = Number(sessionStorage.getItem(LAST_KEY));
  let i = Math.floor(Math.random() * QUOTES.length);
  if (QUOTES.length > 1 && i === last) i = (i + 1) % QUOTES.length;
  sessionStorage.setItem(LAST_KEY, String(i));
  return QUOTES[i];
}

/** "Bom dia" / "Boa tarde" / "Boa noite" conforme o horário do aparelho. */
export function greeting(date = new Date()) {
  const hour = date.getHours();
  if (hour >= 5 && hour < 12) return "Bom dia";
  if (hour >= 12 && hour < 18) return "Boa tarde";
  return "Boa noite";
}
