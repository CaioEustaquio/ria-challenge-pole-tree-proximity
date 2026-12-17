// Acesso à API. A sessão vai em cookie HttpOnly, fora do alcance do JavaScript.

export class ErroApi extends Error {
  constructor(status, mensagem) {
    super(mensagem);
    this.status = status;
  }
}

async function requisitar(metodo, caminho, { json, form, headers = {} } = {}) {
  const opcoes = { method: metodo, headers: { ...headers }, credentials: "same-origin" };
  if (json !== undefined) {
    opcoes.headers["Content-Type"] = "application/json";
    opcoes.body = JSON.stringify(json);
  } else if (form) {
    opcoes.body = form;
  }

  let resposta;
  try {
    resposta = await fetch(caminho, opcoes);
  } catch {
    throw new ErroApi(0, "Não foi possível falar com o servidor. Verifique sua conexão.");
  }
  if (resposta.status === 204) return null;
  const corpo = await resposta.json().catch(() => null);
  if (!resposta.ok) {
    throw new ErroApi(resposta.status, corpo?.mensagem ?? `Erro ${resposta.status} no servidor.`);
  }
  return corpo;
}

export const api = {
  eu: () => requisitar("GET", "/v1/auth/eu"),
  entrar: (username, password) =>
    requisitar("POST", "/v1/auth/login", { json: { username, password } }),
  sair: () => requisitar("POST", "/v1/auth/logout"),

  listarUsuarios: () => requisitar("GET", "/v1/usuarios"),
  criarUsuario: (dados) => requisitar("POST", "/v1/usuarios", { json: dados }),

  listarOcorrencias: ({ status, antesDe, limite }) => {
    const filtros = new URLSearchParams({ limite });
    if (status) filtros.set("status", status);
    if (antesDe) filtros.set("antes_de", antesDe);
    return requisitar("GET", `/v1/ocorrencias?${filtros}`);
  },
  obterOcorrencia: (id) => requisitar("GET", `/v1/ocorrencias/${id}`),
  criarOcorrencia: (form) => requisitar("POST", "/v1/ocorrencias", { form }),
  alterarStatus: (id, status) =>
    requisitar("PATCH", `/v1/ocorrencias/${id}`, { json: { status } }),
  excluirOcorrencia: (id) => requisitar("DELETE", `/v1/ocorrencias/${id}`),

  analisarAvulsa: (form, chave) =>
    requisitar("POST", "/v1/analisar", { form, headers: { "X-API-Key": chave } }),
};
