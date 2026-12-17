import { api } from "../api.js";
import { areaErro, coordenada, dataHora, el, estadoVazio, etiqueta, STATUS, STATUS_ANALISE } from "../ui.js";

const POR_PAGINA = 20;
const FILTROS = [
  [null, "Todas"],
  ["OPEN", "Abertas"],
  ["IN_ANALYSIS", "Em análise"],
  ["IN_PROGRESS", "Em atendimento"],
  ["RESOLVED", "Resolvidas"],
  ["CLOSED", "Encerradas"],
];

function item(o) {
  return el(
    "li",
    {},
    el(
      "a",
      { class: "ocorrencia", href: `#/ocorrencias/${o.id}` },
      el("img", { src: o.thumbnail_url, alt: "", loading: "lazy" }),
      el(
        "div",
        {},
        el("p", { class: "ocorrencia-titulo" }, o.description),
        el("p", { class: "nota" }, `${coordenada(o.latitude)}, ${coordenada(o.longitude)} · ${dataHora(o.created_at)}`),
      ),
      el(
        "div",
        { class: "ocorrencia-etiquetas" },
        etiqueta(STATUS[o.status]),
        etiqueta(STATUS_ANALISE[o.analysis.analysis_status]),
      ),
    ),
  );
}

export async function telaLista({ usuario }) {
  let status = null;
  let ultimoId = null;
  let pedido = 0;

  const erro = areaErro();
  const lista = el("ul", { class: "lista" });
  const vazio = el("div", { class: "cartao", hidden: true });
  const mais = el("button", { class: "botao", type: "button", hidden: true, onclick: () => tentar(false) }, "Carregar mais");

  async function carregar(doInicio) {
    const atual = ++pedido;
    const itens = await api.listarOcorrencias({
      status, antesDe: doInicio ? null : ultimoId, limite: POR_PAGINA,
    });
    if (atual !== pedido) return; // outro filtro foi escolhido enquanto isso
    if (doInicio) lista.replaceChildren();
    lista.append(...itens.map(item));
    ultimoId = itens.at(-1)?.id ?? ultimoId;
    mais.hidden = itens.length < POR_PAGINA;
    vazio.hidden = lista.childElementCount > 0;
    vazio.replaceChildren(
      estadoVazio(
        "Nenhuma ocorrência",
        status ? "Nenhuma ocorrência com este status." : "As ocorrências registradas aparecerão aqui.",
      ),
    );
  }

  async function tentar(doInicio) {
    erro.mostrar("");
    try {
      await carregar(doInicio);
    } catch (falha) {
      if (falha.status === 401) return window.dispatchEvent(new Event("sessao-expirada"));
      erro.mostrar(falha.message);
    }
  }

  const botoes = FILTROS.map(([valor, texto]) =>
    el(
      "button",
      {
        type: "button",
        "aria-pressed": String(valor === status),
        onclick: (evento) => {
          status = valor;
          botoes.forEach((b) => b.setAttribute("aria-pressed", String(b === evento.currentTarget)));
          tentar(true);
        },
      },
      texto,
    ),
  );

  await carregar(true);

  return {
    no: el(
      "div",
      { class: "duas-colunas" },
      el(
        "section",
        { class: "cartao pilha" },
        el("h2", {}, "Ocorrências"),
        el(
          "p",
          { class: "texto-suave" },
          usuario.role === "USER"
            ? "Somente as ocorrências registradas por você."
            : "Ocorrências registradas por todos os usuários.",
        ),
        el("div", { class: "filtros", role: "group", "aria-label": "Filtrar por status" }, botoes),
        usuario.role === "OPERATOR"
          ? null
          : el("a", { class: "botao botao-primario", href: "#/ocorrencias/nova" }, "Nova ocorrência"),
      ),
      el("div", { class: "coluna" }, erro.no, lista, vazio, mais),
    ),
  };
}
