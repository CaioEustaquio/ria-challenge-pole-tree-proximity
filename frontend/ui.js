
// Criação de elementos, textos e componentes usados por mais de uma tela.

/** Cria um elemento. Textos entram como nós de texto, nunca como HTML. */
export function el(tag, atributos = {}, ...filhos) {
  const no = document.createElement(tag);
  for (const [nome, valor] of Object.entries(atributos)) {
    if (valor === undefined || valor === null || valor === false) continue;
    if (nome.startsWith("on")) no.addEventListener(nome.slice(2), valor);
    else if (nome === "class") no.className = valor;
    else if (valor === true) no.setAttribute(nome, "");
    else no.setAttribute(nome, valor);
  }
  no.append(...filhos.flat().filter((filho) => filho !== null && filho !== undefined));
  return no;
}

const SVG = "http://www.w3.org/2000/svg";

function svg(tag, atributos, ...filhos) {
  const no = document.createElementNS(SVG, tag);
  for (const [nome, valor] of Object.entries(atributos)) no.setAttribute(nome, valor);
  no.append(...filhos);
  return no;
}

export const STATUS = {
  OPEN: ["Aberta", "azul"],
  IN_ANALYSIS: ["Em análise", "amarela"],
  IN_PROGRESS: ["Em atendimento", "amarela"],
  RESOLVED: ["Resolvida", "verde"],
  CLOSED: ["Encerrada", ""],
};

export const STATUS_ANALISE = {
  PENDING: ["Aguardando análise", "", "Na fila"],
  PROCESSING: ["Processando", "amarela", "Processando"],
  COMPLETED: ["Análise concluída", "verde", "Concluída"],
  FAILED: ["Falha na análise", "vermelha", "Falhou"],
};

export const RISCO = {
  HIGH: ["Risco alto", "vermelha"],
  MEDIUM: ["Risco médio", "amarela"],
  LOW: ["Risco baixo", "verde"],
  UNDETERMINED: ["Risco indeterminado", ""],
};

export const PROXIMIDADE = {
  NEAR: "Próxima",
  MODERATE: "Moderada",
  FAR: "Distante",
  UNDETERMINED: "Indeterminada",
};

export function etiqueta([texto, cor], extra = "") {
  return el("span", { class: `etiqueta ${cor ? `etiqueta-${cor}` : ""} ${extra}` }, texto);
}

// Configuração de datas: horário de Brasília (UTC-3 atualmente).
const FUSO_HORARIO = "America/Sao_Paulo";

const formatadorData = new Intl.DateTimeFormat("pt-BR", {
  timeZone: FUSO_HORARIO,
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

const formatadorDataSegundos = new Intl.DateTimeFormat("pt-BR", {
  timeZone: FUSO_HORARIO,
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

/**
 * Formata uma data no horário de São Paulo.
 * A data recebida deve estar em formato ISO 8601 com fuso explícito.
 */
function formatarData(iso, formatador) {
  if (!iso) return "Não informado";

  const data = new Date(iso);

  if (Number.isNaN(data.getTime())) return "Data inválida";

  return formatador.format(data).replace(",", "");
}

export const dataHora = (iso) =>
  formatarData(iso, formatadorData);

export const dataHoraSegundos = (iso) =>
  formatarData(iso, formatadorDataSegundos);

export const numero = (valor, casas) =>
  valor.toLocaleString("pt-BR", {
    minimumFractionDigits: casas,
    maximumFractionDigits: casas,
  });

export const metros = (valor, casas = 3) => `${numero(valor, casas)} m`;

export const precisao = (valor) =>
  valor === null ? "Não informada" : `± ${numero(valor, 0)} m`;

export const coordenada = (valor) => valor.toFixed(4);

/** Lista de pares rótulo/valor. */
export function dados(pares) {
  return el(
    "dl",
    { class: "dados" },
    pares.map(([rotulo, valor]) =>
      el("div", {}, el("dt", {}, rotulo), el("dd", {}, valor)),
    ),
  );
}

export function campo(rotulo, controle) {
  return el("label", { class: "campo" }, el("span", {}, rotulo), controle);
}

/** Área de mensagens de erro; some quando o texto é vazio. */
export function areaErro() {
  const no = el("p", { class: "mensagem-erro", role: "alert", hidden: true });

  return {
    no,
    mostrar(texto) {
      no.textContent = texto ?? "";
      no.hidden = !texto;
    },
  };
}

export function estadoVazio(titulo, texto) {
  return el(
    "div",
    { class: "estado-vazio" },
    el("h1", {}, titulo),
    el("p", { class: "texto-suave" }, texto),
  );
}

/** Seletor de foto por clique ou arraste, com prévia. */
export function seletorFoto({
  alto = false,
  aoEscolher = () => {},
  aoRecusar = () => {},
} = {}) {
  let arquivo = null;
  let url = null;

  const entrada = el("input", {
    type: "file",
    accept: "image/jpeg,image/png",
    "aria-label": "Escolher foto JPEG ou PNG",
    onchange: () => escolher(entrada.files[0]),
  });

  const conteudo = el("div", { style: "display: contents" });
  const zona = el("div", { class: `upload ${alto ? "upload-alto" : ""}` }, conteudo, entrada);

  function desenhar() {
    if (arquivo) {
      conteudo.replaceChildren(
        el("img", {
          class: "upload-previa",
          src: url,
          alt: "Prévia da foto escolhida",
        }),
        el("strong", { class: "upload-nome" }, arquivo.name),
        el("small", {}, "Clique para trocar"),
      );
      return;
    }

    const icone = svg(
      "svg",
      {
        width: 20,
        height: 20,
        viewBox: "0 0 24 24",
        fill: "none",
        stroke: "currentColor",
        "stroke-width": 2,
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
        "aria-hidden": "true",
      },
      svg("path", { d: "M12 16V4M7 9l5-5 5 5M3 16v4h18v-4" }),
    );

    conteudo.replaceChildren(
      el("span", { class: "upload-icone" }, icone),
      el("strong", {}, "Arraste uma foto ou clique para escolher"),
      el("small", {}, "JPEG ou PNG"),
    );
  }

  function escolher(novo) {
    if (!novo) return;

    if (!["image/jpeg", "image/png"].includes(novo.type)) {
      entrada.value = "";
      aoRecusar("Envie uma foto em JPEG ou PNG.");
      return;
    }

    if (url) URL.revokeObjectURL(url);

    arquivo = novo;
    url = URL.createObjectURL(novo);

    desenhar();
    aoEscolher(arquivo);
  }

  const alternar = (ativo) => (evento) => {
    evento.preventDefault();
    zona.classList.toggle("arrastando", ativo);
  };

  zona.addEventListener("dragover", alternar(true));
  zona.addEventListener("dragleave", alternar(false));

  zona.addEventListener("drop", (evento) => {
    alternar(false)(evento);
    escolher(evento.dataTransfer.files[0]);
  });

  desenhar();

  return {
    no: zona,
    get arquivo() {
      return arquivo;
    },
    get url() {
      return url;
    },
    limpar() {
      if (url) URL.revokeObjectURL(url);
    },
  };
}

const PAPEIS = [
  ["vegetacao", "Vegetação"],
  ["fio", "Fio"],
  ["poste", "Poste"],
];

const papel = ([chave, nome]) =>
  el("span", { class: `papel papel-${chave}` }, el("span", {}, nome));

/** Foto com os contornos da segmentação por cima. */
export function cartaoSegmentacao(fotoUrl, deteccoes) {
  const quadro = el(
    "div",
    { class: "quadro" },
    el("img", { src: fotoUrl, alt: "Foto da ocorrência" }),
  );

  if (deteccoes) {
    const { largura, altura } = deteccoes.imagem;

    quadro.append(
      svg(
        "svg",
        { viewBox: `0 0 ${largura} ${altura}`, "aria-hidden": "true" },
        ...PAPEIS.flatMap(([chave]) =>
          deteccoes[chave].map((d) =>
            svg("polygon", {
              class: `mascara-${chave}`,
              points: d.poligono.map((p) => p.join(",")).join(" "),
            }),
          ),
        ),
      ),
    );
  }

  return el(
    "section",
    { class: "cartao" },
    el("h2", {}, "Segmentação (YOLO11-seg)"),
    quadro,
    el("div", { class: "legenda" }, PAPEIS.map(papel)),
  );
}

export function cartaoProfundidade(url, textoVazio) {
  const quadro = url
    ? el("div", { class: "quadro" }, el("img", {
        src: url,
        alt: "Mapa de profundidade estimado",
      }))
    : el("div", { class: "quadro sem-imagem" }, textoVazio);

  return el(
    "section",
    { class: "cartao" },
    el("h2", {}, "Profundidade (Depth Pro)"),
    quadro,
    el("div", { class: "escala" }, el("i", { "aria-hidden": "true" })),
  );
}

export function contagens(deteccoes) {
  return el(
    "div",
    { class: "contagens" },
    PAPEIS.map((p) =>
      el("div", {}, papel(p), el("strong", {}, String(deteccoes[p[0]].length))),
    ),
  );
}

export function metrica(valor, rotulo) {
  return el(
    "div",
    { class: "metrica" },
    el("strong", {}, valor),
    el("span", {}, rotulo),
  );
}

dataHora("2026-12-17T12:00:00.000Z");
// 17/12/2026 09:00

dataHoraSegundos("2026-12-17T12:00:45.000Z");
// 17/12/2026 09:00:45