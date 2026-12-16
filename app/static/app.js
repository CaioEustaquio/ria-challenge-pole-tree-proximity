"use strict";

const form = document.querySelector("#form-analise");
const inputArquivo = document.querySelector("#arquivo");
const zonaUpload = document.querySelector("#zona-upload");
const nomeArquivo = document.querySelector("#nome-arquivo");
const inputApiKey = document.querySelector("#api-key");
const inputFocal = document.querySelector("#focal");
const inputDevice = document.querySelector("#device-model");
const checkLembrar = document.querySelector("#lembrar");
const botao = document.querySelector("#btn-analisar");
const statusEl = document.querySelector("#status");

const vazio = document.querySelector("#vazio");
const conteudo = document.querySelector("#conteudo");
const resumo = document.querySelector("#resumo");
const detalhes = document.querySelector("#detalhes");
const riscoEl = document.querySelector("#risco");
const distanciaEl = document.querySelector("#distancia");
const incertezaEl = document.querySelector("#incerteza");
const confiancaEl = document.querySelector("#confianca");
const avisoSegurancaEl = document.querySelector("#aviso-seguranca");
const metaEl = document.querySelector("#meta");
const avisosEl = document.querySelector("#avisos");
const deteccoesEl = document.querySelector("#deteccoes");
const jsonEl = document.querySelector("#json");
const preview = document.querySelector("#preview");
const overlay = document.querySelector("#overlay");
const palco = document.querySelector("#palco");
const galeriaVisualizacao = document.querySelector("#galeria-visualizacao");
const blocoDepth = document.querySelector("#bloco-depth");
const depthImg = document.querySelector("#depth-img");
const depthMinEl = document.querySelector("#depth-min");
const depthMaxEl = document.querySelector("#depth-max");
const perfilSeloEl = document.querySelector("#perfil-selo");
const perfilStatusEl = document.querySelector("#perfil-status");

const CHAVE_STORAGE = "conflito-vegetacao.api-key";

const CORES = {
  vegetacao: { rotulo: "Vegetação", cor: "#22c55e", fundo: "rgba(34, 197, 94, 0.20)" },
  fio: { rotulo: "Fio", cor: "#f59e0b", fundo: "rgba(245, 158, 11, 0.22)" },
  poste: { rotulo: "Poste", cor: "#38bdf8", fundo: "rgba(56, 189, 248, 0.20)" },
};

const NOMES_PAPEL = {
  vegetacao: "Vegetação",
  fio: "Fio",
  poste: "Poste",
};

const ROTULOS_RISCO = {
  baixo: "Risco baixo",
  medio: "Risco médio",
  alto: "Risco alto",
  indeterminado: "Indeterminado",
};

const ROTULOS_FOCAL = {
  app: "informada no app",
  exif: "EXIF",
  estimada_pelo_modelo: "estimada pelo modelo",
  indisponivel: "indisponível",
};

const MENSAGENS_AVISO = {
  focal_exif_35mm_aproximada: "Focal do EXIF convertida do equivalente 35 mm.",
  focal_exif_sensor_aproximada: "Focal do EXIF calculada com largura de sensor aproximada.",
  focal_exif_sem_sensor: "O EXIF tinha focal, mas não a largura do sensor.",
  orientacao_exif_aplicada: "A orientação do EXIF foi aplicada à imagem.",
  imagem_redimensionada: "A imagem foi redimensionada para o limite de trabalho.",
  focal_exif_invalida: "A focal do EXIF era inválida e foi ignorada.",
  focal_fora_da_faixa: "A focal informada estava fora da faixa aceita.",
  focal_ausente: "Sem focal disponível; a distância ficou indeterminada.",
  focal_estimada: "Focal estimada pelo Depth Pro.",
  focal_estimada_invalida: "O modelo não conseguiu estimar uma focal válida.",
  fallback_cpu_mps: "Alguns operadores rodaram em CPU como fallback.",
  fp16_desativado: "FP16 desativado neste dispositivo.",
  poligono_fragmentado: "Fragmentos pequenos da máscara foram descartados.",
  poligono_muito_pequeno: "Uma detecção era pequena demais para gerar polígono.",
  deteccoes_truncadas: "O limite de detecções por classe foi aplicado.",
  vegetacao_ausente: "Nenhuma vegetação foi detectada.",
  fio_ausente: "Nenhum fio foi detectado.",
  poste_ausente: "Nenhum poste foi detectado.",
  vegetacao_sem_pontos_validos: "A vegetação não gerou pontos 3D válidos.",
  fio_sem_pontos_validos: "O fio não gerou pontos 3D válidos.",
  profundidade_fio_corrigida: "Profundidade do fio corrigida pela vizinhança.",
  fio_sem_profundidade_vizinhanca: "Sem vizinhança válida para corrigir a profundidade do fio.",
  fio_sem_anel_valido: "O anel de correção do fio era inválido.",
  poucos_pontos_para_dispersao: "Poucos pontos para estimar a dispersão.",
  risco_indeterminado: "Dados insuficientes para classificar o risco.",
  falha_segmentacao: "Falha na segmentação.",
  falha_profundidade: "Falha na estimativa de profundidade.",
  profundidade_nao_metrica: "O modelo não devolveu profundidade métrica.",
  falha_geometria: "Falha no cálculo da geometria 3D.",
  falha_ao_salvar_imagem: "A imagem não pôde ser salva.",
};

let arquivoAtual = null;
let urlPreview = null;
let ultimoResultado = null;
let versaoArquivo = 0;
let perfilAtual = { perfil: null, eh_adm: false };
let chaveVerificada = "";
let requisicaoPerfilAtual = 0;

function definirStatus(mensagem, tipo) {
  statusEl.textContent = mensagem;
  statusEl.className = tipo ? `status status-${tipo}` : "status";
}

function metros(valor) {
  if (valor === null || valor === undefined || Number.isNaN(Number(valor))) {
    return "—";
  }
  const numero = Number(valor);
  const casas = Math.abs(numero) < 1 ? 3 : 2;
  return `${numero.toLocaleString("pt-BR", {
    minimumFractionDigits: casas,
    maximumFractionDigits: casas,
  })} m`;
}

function segundos(ms) {
  if (!Number.isFinite(Number(ms))) {
    return "—";
  }
  return `${(Number(ms) / 1000).toLocaleString("pt-BR", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })} s`;
}

function definirCarregando(carregando) {
  botao.disabled = carregando;
  botao.setAttribute("aria-busy", String(carregando));
  botao.textContent = carregando ? "Analisando…" : "Analisar imagem";
}

function limparOverlay() {
  const ctx = overlay.getContext("2d");
  if (ctx) {
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, overlay.width, overlay.height);
  }
}

function limparMapaProfundidade() {
  blocoDepth.hidden = true;
  galeriaVisualizacao.classList.remove("com-depth");
  depthImg.hidden = true;
  depthImg.removeAttribute("src");
  depthMinEl.textContent = "—";
  depthMaxEl.textContent = "—";
  requestAnimationFrame(desenharOverlay);
}

function atualizarIndicadorPerfil(perfil, ehAdm, erroMensagem = "") {
  perfilAtual = { perfil: perfil ?? null, eh_adm: Boolean(ehAdm) };

  if (!perfilAtual.eh_adm) {
    limparMapaProfundidade();
  }

  if (erroMensagem) {
    perfilSeloEl.hidden = true;
    perfilStatusEl.textContent = erroMensagem;
    perfilStatusEl.className = "perfil-status perfil-status-erro";
    perfilStatusEl.hidden = false;
    return;
  }

  if (!perfil) {
    perfilSeloEl.hidden = true;
    perfilStatusEl.textContent = "";
    perfilStatusEl.hidden = true;
    return;
  }

  if (perfilAtual.eh_adm) {
    perfilSeloEl.textContent = "Perfil: ADM";
    perfilSeloEl.className = "selo selo-perfil-adm";
    perfilSeloEl.hidden = false;
    perfilStatusEl.textContent = "Perfil autenticado: Administrador (adm) — Depth Pro habilitado.";
    perfilStatusEl.className = "perfil-status perfil-status-adm";
    perfilStatusEl.hidden = false;
  } else {
    perfilSeloEl.textContent = "Perfil: Padrão";
    perfilSeloEl.className = "selo selo-perfil-padrao";
    perfilSeloEl.hidden = false;
    perfilStatusEl.textContent = "Perfil autenticado: Padrão (somente segmentação YOLO).";
    perfilStatusEl.className = "perfil-status";
    perfilStatusEl.hidden = false;
  }
}

async function consultarPerfil() {
  const chave = inputApiKey.value.trim();
  requisicaoPerfilAtual += 1;
  const idReq = requisicaoPerfilAtual;

  if (!chave) {
    chaveVerificada = "";
    atualizarIndicadorPerfil(null, false);
    return null;
  }

  try {
    const resposta = await fetch("/v1/perfil", {
      headers: { "X-API-Key": chave },
    });
    if (idReq !== requisicaoPerfilAtual) {
      return null;
    }
    if (resposta.status === 401) {
      chaveVerificada = "";
      atualizarIndicadorPerfil(null, false, "Chave não reconhecida.");
      return null;
    }
    if (!resposta.ok) {
      return null;
    }
    const dados = await resposta.json();
    chaveVerificada = chave;
    atualizarIndicadorPerfil(dados.perfil, dados.eh_adm);
    return dados;
  } catch {
    return null;
  }
}

function renderizarMapaProfundidade(imagemProfundidade, ehAdm) {
  if (!ehAdm || !imagemProfundidade?.data_url) {
    limparMapaProfundidade();
    return;
  }
  depthImg.src = imagemProfundidade.data_url;
  depthImg.hidden = false;
  depthMinEl.textContent = metros(imagemProfundidade.profundidade_min_m);
  depthMaxEl.textContent = metros(imagemProfundidade.profundidade_max_m);
  blocoDepth.hidden = false;
  galeriaVisualizacao.classList.add("com-depth");
  requestAnimationFrame(desenharOverlay);
}

function limparResultado() {
  ultimoResultado = null;
  resumo.hidden = true;
  detalhes.hidden = true;
  riscoEl.textContent = "—";
  riscoEl.className = "risco";
  distanciaEl.textContent = "—";
  incertezaEl.textContent = "—";
  confiancaEl.textContent = "—";
  avisoSegurancaEl.textContent = "";
  metaEl.replaceChildren();
  avisosEl.replaceChildren();
  avisosEl.hidden = true;
  deteccoesEl.replaceChildren();
  jsonEl.textContent = "";
  limparMapaProfundidade();
  limparOverlay();
}

function selecionarArquivo(arquivo) {
  if (!arquivo) {
    return;
  }
  const tipos = new Set(["image/jpeg", "image/jpg", "image/png"]);
  if (!tipos.has(arquivo.type)) {
    definirStatus("Escolha uma imagem JPEG ou PNG.", "erro");
    return;
  }

  arquivoAtual = arquivo;
  versaoArquivo += 1;
  if (urlPreview) {
    URL.revokeObjectURL(urlPreview);
  }
  urlPreview = URL.createObjectURL(arquivo);

  limparResultado();
  preview.src = urlPreview;
  preview.hidden = false;
  vazio.hidden = true;
  conteudo.hidden = false;

  const tamanhoMb = arquivo.size / (1024 * 1024);
  nomeArquivo.textContent = `${arquivo.name} — ${tamanhoMb.toLocaleString("pt-BR", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })} MB`;
  definirStatus("Imagem pronta. Clique em “Analisar imagem”.", "ok");
}

function chip(rotulo, valor) {
  const elemento = document.createElement("span");
  elemento.className = "chip";
  const forte = document.createElement("strong");
  forte.textContent = rotulo;
  elemento.append(forte, document.createTextNode(` ${valor}`));
  return elemento;
}

function textoAviso(codigo) {
  if (MENSAGENS_AVISO[codigo]) {
    return MENSAGENS_AVISO[codigo];
  }
  if (codigo.startsWith("classe_nao_mapeada:")) {
    return `Classe “${codigo.split(":").slice(1).join(":")}” não mapeada em YOLO_CLASSES.`;
  }
  if (codigo.endsWith("_ausente")) {
    const papel = codigo.slice(0, -"_ausente".length);
    return `Nenhuma detecção de ${papel} na imagem.`;
  }
  return "Aviso do processamento.";
}

function renderizarAvisos(avisos) {
  const unicos = [...new Set(Array.isArray(avisos) ? avisos : [])];
  avisosEl.replaceChildren();
  if (!unicos.length) {
    avisosEl.hidden = true;
    return;
  }

  const titulo = document.createElement("h3");
  titulo.textContent = "Avisos do processamento";
  const lista = document.createElement("ul");
  for (const codigo of unicos) {
    const item = document.createElement("li");
    item.append(document.createTextNode(textoAviso(codigo)));
    const codigoEl = document.createElement("code");
    codigoEl.textContent = ` ${codigo}`;
    item.append(codigoEl);
    lista.append(item);
  }
  avisosEl.append(titulo, lista);
  avisosEl.hidden = false;
}

function renderizarDeteccoes(deteccoes) {
  deteccoesEl.replaceChildren();
  for (const papel of ["vegetacao", "fio", "poste"]) {
    const itens = Array.isArray(deteccoes?.[papel]) ? deteccoes[papel] : [];
    const bloco = document.createElement("section");
    bloco.className = `bloco-deteccao bloco-deteccao-${papel}`;

    const titulo = document.createElement("h3");
    titulo.textContent = `${NOMES_PAPEL[papel]} (${itens.length})`;
    bloco.append(titulo);

    if (!itens.length) {
      const texto = document.createElement("p");
      texto.textContent = "Nenhuma detecção.";
      bloco.append(texto);
    } else {
      const lista = document.createElement("ul");
      itens.forEach((deteccao, indice) => {
        const item = document.createElement("li");
        const score = Number.isFinite(Number(deteccao?.score))
          ? `${(Number(deteccao.score) * 100).toFixed(1)}%`
          : "—";
        const pontos = Array.isArray(deteccao?.poligono)
          ? deteccao.poligono.length
          : 0;
        item.textContent = `#${indice + 1} — score ${score} — ${pontos} pontos`;
        lista.append(item);
      });
      bloco.append(lista);
    }
    deteccoesEl.append(bloco);
  }
}

function renderizar(resultado) {
  ultimoResultado = resultado;
  vazio.hidden = true;
  conteudo.hidden = false;
  resumo.hidden = false;
  detalhes.hidden = false;

  const risco = ROTULOS_RISCO[resultado.risco] ?? resultado.risco;
  riscoEl.textContent = risco;
  riscoEl.className = `risco risco-${resultado.risco}`;

  distanciaEl.textContent = metros(resultado.distancia_min_m);
  incertezaEl.textContent =
    resultado.incerteza_m === null || resultado.incerteza_m === undefined
      ? "—"
      : `± ${metros(resultado.incerteza_m)}`;
  confiancaEl.textContent = `${(Number(resultado.confianca) * 100).toFixed(1)}%`;

  avisoSegurancaEl.textContent = resultado.aviso_seguranca ?? "";

  metaEl.replaceChildren(
    chip("Focal:", ROTULOS_FOCAL[resultado.focal_origem] ?? resultado.focal_origem),
    chip("Profundidade:", resultado.modelo_profundidade),
    chip("Dispositivo:", String(resultado.dispositivo).toUpperCase()),
    chip("Tempo:", segundos(resultado.tempo_ms?.total)),
  );

  const imagem = resultado.imagem;
  if (imagem?.largura && imagem?.altura) {
    metaEl.append(chip("Imagem:", `${imagem.largura} × ${imagem.altura}`));
  }

  renderizarAvisos(resultado.avisos);
  renderizarDeteccoes(resultado.deteccoes);
  const ehAdm = Boolean(resultado.imagem_profundidade?.data_url) || perfilAtual.eh_adm;
  renderizarMapaProfundidade(resultado.imagem_profundidade, ehAdm);
  jsonEl.textContent = JSON.stringify(resultado, null, 2);

  requestAnimationFrame(desenharOverlay);
}

function desenharOverlay() {
  const ctx = overlay.getContext("2d");
  if (!ctx) {
    return;
  }

  const retangulo = preview.getBoundingClientRect();
  if (!retangulo.width || !retangulo.height || preview.hidden) {
    limparOverlay();
    return;
  }

  const dpr = window.devicePixelRatio || 1;
  overlay.width = Math.round(retangulo.width * dpr);
  overlay.height = Math.round(retangulo.height * dpr);

  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, overlay.width, overlay.height);

  if (!ultimoResultado) {
    return;
  }

  const baseLargura =
    Number(ultimoResultado.imagem?.largura) || preview.naturalWidth;
  const baseAltura =
    Number(ultimoResultado.imagem?.altura) || preview.naturalHeight;
  if (!baseLargura || !baseAltura) {
    return;
  }

  const escalaX = retangulo.width / baseLargura;
  const escalaY = retangulo.height / baseAltura;
  const escala = Math.max(escalaX, 1e-6);

  ctx.setTransform(dpr * escalaX, 0, 0, dpr * escalaY, 0, 0);
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.textBaseline = "middle";

  for (const papel of ["poste", "vegetacao", "fio"]) {
    const config = CORES[papel];
    const itens = ultimoResultado.deteccoes?.[papel];
    if (!Array.isArray(itens)) {
      continue;
    }

    for (const deteccao of itens) {
      const pontos = deteccao?.poligono;
      if (!Array.isArray(pontos) || pontos.length < 3) {
        continue;
      }

      ctx.beginPath();
      pontos.forEach(([x, y], indice) => {
        if (indice === 0) {
          ctx.moveTo(x, y);
        } else {
          ctx.lineTo(x, y);
        }
      });
      ctx.closePath();

      ctx.fillStyle = config.fundo;
      ctx.fill();
      ctx.lineWidth = 2 / escala;
      ctx.strokeStyle = config.cor;
      ctx.stroke();

      const [primeiroX, primeiroY] = pontos[0];
      const texto = `${config.rotulo} ${Math.round((deteccao.score ?? 0) * 100)}%`;
      ctx.font = `700 ${12 / escala}px ${getComputedStyle(document.body).fontFamily}`;
      const larguraTexto = ctx.measureText(texto).width;
      const alturaCaixa = 18 / escala;
      const margem = 4 / escala;
      const larguraCaixa = larguraTexto + margem * 2;
      const x = Math.min(Math.max(primeiroX, 0), Math.max(0, baseLargura - larguraCaixa));
      const y = Math.min(
        Math.max(primeiroY - alturaCaixa, 0),
        Math.max(0, baseAltura - alturaCaixa),
      );

      ctx.fillStyle = "rgba(15, 23, 42, 0.86)";
      ctx.fillRect(x, y, larguraCaixa, alturaCaixa);
      ctx.fillStyle = "#ffffff";
      ctx.fillText(texto, x + margem, y + alturaCaixa / 2);
    }
  }
}

async function analisar(evento) {
  evento.preventDefault();

  if (!arquivoAtual) {
    definirStatus("Escolha uma imagem antes de analisar.", "erro");
    inputArquivo.focus();
    return;
  }

  const chave = inputApiKey.value.trim();
  if (!chave) {
    definirStatus("Informe a API key.", "erro");
    inputApiKey.focus();
    return;
  }

  const dados = new FormData();
  dados.append("file", arquivoAtual, arquivoAtual.name);

  const focal = inputFocal.value.trim();
  if (focal) {
    dados.append("focal_length_px", focal);
  }
  const modelo = inputDevice.value.trim();
  if (modelo) {
    dados.append("device_model", modelo);
  }

  definirCarregando(true);
  definirStatus("Analisando… isso pode levar cerca de 10 segundos.", "carregando");
  const versaoDaAnalise = versaoArquivo;

  try {
    const resposta = await fetch("/v1/analisar", {
      method: "POST",
      headers: { "X-API-Key": chave },
      body: dados,
    });

    const texto = await resposta.text();
    if (versaoDaAnalise !== versaoArquivo) {
      definirStatus("A imagem mudou durante a análise; resultado descartado.", "erro");
      return;
    }

    let corpo = null;
    try {
      corpo = texto ? JSON.parse(texto) : null;
    } catch {
      throw new Error(`A API respondeu algo que não é JSON (HTTP ${resposta.status}).`);
    }

    if (!resposta.ok) {
      const mensagem =
        corpo?.mensagem || corpo?.detail || `Falha HTTP ${resposta.status}.`;
      throw new Error(mensagem);
    }
    if (!corpo) {
      throw new Error("A API devolveu uma resposta vazia.");
    }

    if (corpo.imagem_profundidade?.data_url) {
      chaveVerificada = chave;
      atualizarIndicadorPerfil("adm", true);
    } else if (chaveVerificada !== chave) {
      await consultarPerfil();
    }

    renderizar(corpo);
    definirStatus(
      `Análise concluída em ${segundos(corpo.tempo_ms?.total)}.`,
      "ok",
    );

    try {
      if (checkLembrar.checked) {
        sessionStorage.setItem(CHAVE_STORAGE, chave);
      } else {
        sessionStorage.removeItem(CHAVE_STORAGE);
      }
    } catch {
      /* sessionStorage pode estar bloqueado; a análise já foi concluída. */
    }
  } catch (erro) {
    if (versaoDaAnalise !== versaoArquivo) {
      return;
    }
    const mensagem =
      erro instanceof TypeError
        ? "Não foi possível conectar à API. Verifique se o servidor está rodando."
        : erro.message;
    definirStatus(`Falha: ${mensagem}`, "erro");
  } finally {
    definirCarregando(false);
  }
}

inputArquivo.addEventListener("change", () => {
  selecionarArquivo(inputArquivo.files?.[0]);
});

for (const evento of ["dragenter", "dragover"]) {
  zonaUpload.addEventListener(evento, (e) => {
    e.preventDefault();
    zonaUpload.classList.add("arrastando");
  });
}

for (const evento of ["dragleave", "drop"]) {
  zonaUpload.addEventListener(evento, (e) => {
    e.preventDefault();
    zonaUpload.classList.remove("arrastando");
  });
}

zonaUpload.addEventListener("drop", (e) => {
  const arquivo = e.dataTransfer?.files?.[0];
  if (arquivo) {
    selecionarArquivo(arquivo);
  }
});

preview.addEventListener("load", desenharOverlay);
window.addEventListener("resize", desenharOverlay);

if ("ResizeObserver" in window) {
  new ResizeObserver(desenharOverlay).observe(palco);
}

inputApiKey.addEventListener("change", consultarPerfil);
inputApiKey.addEventListener("blur", consultarPerfil);
inputApiKey.addEventListener("input", () => {
  if (inputApiKey.value.trim() !== chaveVerificada) {
    chaveVerificada = "";
    atualizarIndicadorPerfil(null, false);
  }
});

form.addEventListener("submit", analisar);

try {
  const chaveSalva = sessionStorage.getItem(CHAVE_STORAGE);
  if (chaveSalva) {
    inputApiKey.value = chaveSalva;
    checkLembrar.checked = true;
    consultarPerfil();
  }
} catch {
  /* Sem sessionStorage: o usuário digita a chave a cada análise. */
}
