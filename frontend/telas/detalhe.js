
import { api } from "../api.js";
import {
  areaErro, cartaoProfundidade, cartaoSegmentacao, coordenada, dados, dataHora, dataHoraSegundos,
  el, etiqueta, metrica, metros, precisao, PROXIMIDADE, RISCO, STATUS, STATUS_ANALISE,
} from "../ui.js";

const INTERVALO_MS = 4000;
const emAndamento = (o) =>
  ["PENDING", "PROCESSING"].includes(o.analysis.analysis_status);

// Verifica se a análise já possui os resultados esperados.
function resultadosDisponiveis(o) {
  const a = o.analysis;

  return (
    a.risk_level != null &&
    a.proximity_status != null &&
    a.estimated_distance_meters != null &&
    a.detections != null
  );
}

function detectados({ tree_detected, pole_detected, wires_detected }) {
  if (tree_detected === null) return "Ainda não disponível";

  const nomes = [
    tree_detected && "árvore",
    pole_detected && "poste",
    wires_detected && "fios",
  ].filter(Boolean);

  if (!nomes.length) return "Nenhum elemento identificado";

  const texto = new Intl.ListFormat("pt-BR").format(nomes);
  return texto[0].toUpperCase() + texto.slice(1);
}

function resultado(o) {
  const a = o.analysis;
  const esperando = emAndamento(o);

  const risco = a.risk_level
    ? RISCO[a.risk_level]
    : [esperando ? "Aguardando análise" : "Sem classificação", ""];

  const statusAnalise =
    STATUS_ANALISE[a.analysis_status]?.[2] ?? "Indisponível";

  const proximidade =
    a.proximity_status
      ? PROXIMIDADE[a.proximity_status] ?? "Indisponível"
      : "—";

  const distancia =
    a.estimated_distance_meters == null
      ? "Indisponível"
      : metros(a.estimated_distance_meters, 2);

  return [
    el(
      "section",
      { class: "cartao resumo" },
      etiqueta(risco, "etiqueta-risco"),
      metrica(statusAnalise, "status da análise"),
      metrica(proximidade, "proximidade da fiação"),
      metrica(distancia, "distância estimada"),
    ),

    el(
      "div",
      { class: "visuais" },
      cartaoSegmentacao(o.image_url, a.detections),
      cartaoProfundidade(
        a.depth_image_url,
        esperando
          ? "O mapa aparecerá quando a análise terminar."
          : "Mapa de profundidade não disponível.",
      ),
    ),

    el(
      "section",
      { class: "cartao pilha" },
      el("h2", {}, "Dados da ocorrência"),
      dados([
        ["Descrição", o.description],
        ["Coordenadas", `${coordenada(o.latitude)}, ${coordenada(o.longitude)}`],
        ["Precisão", precisao(o.location_accuracy)],
        [
          "Capturada em",
          o.location_captured_at
            ? dataHoraSegundos(o.location_captured_at)
            : "Não informado",
        ],
        ["Detectados", detectados(a)],
      ]),
      el(
        "p",
        { class: "nota" },
        "A distância só é exibida quando a estimativa for validada. O risco é classificado pela IA e não pode ser editado.",
      ),
    ),
  ];
}

export async function telaDetalhe({ usuario, parametros: [id], irPara }) {
  let ocorrencia = await api.obterOcorrencia(id);
  let temporizador = null;
  let encerrada = false;

  const conteudo = el("div", { class: "coluna" }, resultado(ocorrencia));
  const erro = areaErro();
  const aviso = el("p", { class: "mensagem-sucesso", role: "status" });

  function tratar(falha) {
    if (falha.status === 401) {
      window.dispatchEvent(new Event("sessao-expirada"));
    } else {
      erro.mostrar(falha.message);
    }
  }

  // Atualiza os resultados sem recriar o formulário de status administrativo.
  function acompanhar() {
    if (encerrada) return;

    const precisaAcompanhar =
      emAndamento(ocorrencia) || !resultadosDisponiveis(ocorrencia);

    if (!precisaAcompanhar) return;

    temporizador = setTimeout(async () => {
      try {
        const nova = await api.obterOcorrencia(id);

        if (encerrada) return;

        // Atualiza sempre os dados recebidos da API.
        ocorrencia = nova;
        conteudo.replaceChildren(...resultado(ocorrencia));

      } catch (falha) {
        if (encerrada) return;

        if (falha.status === 401 || falha.status === 404) {
          return tratar(falha);
        }

        // Falha de rede: tenta novamente no próximo ciclo.
      }

      acompanhar();
    }, INTERVALO_MS);
  }

  function formularioStatus() {
    const opcoes = Object.entries(STATUS).map(([valor, [texto]]) =>
      el(
        "label",
        {},
        el("input", {
          type: "radio",
          name: "status",
          value: valor,
          checked: valor === ocorrencia.status,
        }),
        el("span", {}, texto),
      ),
    );

    const salvar = el(
      "button",
      { class: "botao botao-primario", type: "submit" },
      "Salvar status",
    );

    return el(
      "form",
      {
        class: "pilha",

        onchange: () => {
          aviso.textContent = "";
        },

        onsubmit: async (evento) => {
          evento.preventDefault();

          const status = new FormData(evento.currentTarget).get("status");

          erro.mostrar("");
          aviso.textContent = "";
          salvar.disabled = true;

          try {
            await api.alterarStatus(id, status);
            aviso.textContent = "Status salvo.";
          } catch (falha) {
            tratar(falha);
          } finally {
            salvar.disabled = false;
          }
        },
      },

      el(
        "fieldset",
        { class: "opcoes", "aria-label": "Status administrativo" },
        opcoes,
      ),

      el(
        "p",
        { class: "nota" },
        "Operadores e administradores podem alterar o status.",
      ),

      salvar,
    );
  }

  async function excluir() {
    if (
      !window.confirm(
        `Excluir a ocorrência #${id}, a foto e a análise? Esta ação não pode ser desfeita.`,
      )
    ) {
      return;
    }

    try {
      await api.excluirOcorrencia(id);
      irPara("#/ocorrencias");
    } catch (falha) {
      tratar(falha);
    }
  }

  acompanhar();

  return {
    limpar() {
      encerrada = true;
      clearTimeout(temporizador);
    },

    no: el(
      "div",
      { class: "duas-colunas" },

      el(
        "section",
        { class: "cartao pilha" },

        el(
          "div",
          {},
          el("h2", {}, `Ocorrência #${ocorrencia.id}`),
          el(
            "p",
            { class: "nota" },
            `Registrada por ${ocorrencia.username} em ${dataHora(ocorrencia.created_at).replace(" ", " às ")}.`,
          ),
        ),

        el("h2", {}, "Status administrativo"),

        usuario.role === "USER"
          ? etiqueta(STATUS[ocorrencia.status])
          : formularioStatus(),

        aviso,
        erro.no,

        usuario.role === "ADMIN"
          ? el(
              "button",
              {
                class: "botao botao-perigo",
                type: "button",
                onclick: excluir,
              },
              "Excluir ocorrência",
            )
          : null,
      ),

      conteudo,
    ),
  };
}
