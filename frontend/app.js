const form = document.querySelector("#analise-form");
const apiUrlInput = document.querySelector("#api-url");
const apiKeyInput = document.querySelector("#api-key");
const fotoInput = document.querySelector("#foto-input");
const focalInput = document.querySelector("#focal-input");
const deviceInput = document.querySelector("#device-input");
const submitBtn = document.querySelector("#submit-btn");
const feedbackErro = document.querySelector("#feedback-erro");
const healthStatus = document.querySelector("#health-status");
const perfilBadge = document.querySelector("#perfil-badge");
const perfilHint = document.querySelector("#perfil-hint");

const visualGrid = document.querySelector("#visual-grid");
const previewStage = document.querySelector("#preview-stage");
const previewImg = document.querySelector("#preview-img");
const yoloOverlay = document.querySelector("#yolo-overlay");
const previewPlaceholder = document.querySelector("#preview-box .muted");
const depthCard = document.querySelector("#depth-card");
const depthImg = document.querySelector("#depth-img");
const depthMin = document.querySelector("#depth-min");
const depthMax = document.querySelector("#depth-max");
const resultadoVazio = document.querySelector("#resultado-vazio");
const resultadoConteudo = document.querySelector("#resultado-conteudo");
const riscoBadge = document.querySelector("#risco-badge");
const metricDistancia = document.querySelector("#metric-distancia");
const metricIncerteza = document.querySelector("#metric-incerteza");
const metricLower = document.querySelector("#metric-lower");
const metricDispositivo = document.querySelector("#metric-dispositivo");
const metricFocal = document.querySelector("#metric-focal");
const avisoSeguranca = document.querySelector("#aviso-seguranca");
const jsonRaw = document.querySelector("#json-raw");
const historicoTbody = document.querySelector("#historico-tbody");

const CORES_YOLO = {
  vegetacao: { rotulo: "Vegetação", cor: "#22c55e", fundo: "rgba(34, 197, 94, 0.20)" },
  fio: { rotulo: "Fio", cor: "#f59e0b", fundo: "rgba(245, 158, 11, 0.22)" },
  poste: { rotulo: "Poste", cor: "#38bdf8", fundo: "rgba(56, 189, 248, 0.20)" },
};

let historicoInicializado = false;
let currentObjectUrl = null;
let ultimoResultado = null;
let perfilAtual = { perfil: null, eh_adm: false };
let chaveVerificada = "";
let requisicaoPerfilSeq = 0;

if (
  window.location.protocol.startsWith("http") &&
  apiUrlInput.value === "http://127.0.0.1:8000" &&
  !["127.0.0.1", "localhost", ""].includes(window.location.hostname)
) {
  apiUrlInput.value = `${window.location.protocol}//${window.location.hostname}:8000`;
}

function normalizarBaseUrl(url) {
  return url.trim().replace(/\/+$/, "");
}

function formatarMetros(valor) {
  if (valor === null || valor === undefined || Number.isNaN(Number(valor))) {
    return "indisponível";
  }
  return `${Number(valor).toFixed(3)} m`;
}

function mostrarErro(mensagem) {
  feedbackErro.textContent = mensagem;
  feedbackErro.hidden = false;
}

function limparErro() {
  feedbackErro.textContent = "";
  feedbackErro.hidden = true;
}

function escapeHtml(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function limparOverlayYolo() {
  const ctx = yoloOverlay.getContext("2d");
  if (ctx) {
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, yoloOverlay.width, yoloOverlay.height);
  }
}

function desenharOverlayYolo() {
  const ctx = yoloOverlay.getContext("2d");
  if (!ctx) return;

  const ret = previewImg.getBoundingClientRect();
  if (!ret.width || !ret.height || previewStage.hidden) {
    limparOverlayYolo();
    return;
  }

  const dpr = window.devicePixelRatio || 1;
  yoloOverlay.width = Math.round(ret.width * dpr);
  yoloOverlay.height = Math.round(ret.height * dpr);

  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, yoloOverlay.width, yoloOverlay.height);

  if (!ultimoResultado) return;

  const baseLargura = Number(ultimoResultado.imagem?.largura) || previewImg.naturalWidth;
  const baseAltura = Number(ultimoResultado.imagem?.altura) || previewImg.naturalHeight;
  if (!baseLargura || !baseAltura) return;

  const escalaX = ret.width / baseLargura;
  const escalaY = ret.height / baseAltura;
  const escala = Math.max(escalaX, 1e-6);

  ctx.setTransform(dpr * escalaX, 0, 0, dpr * escalaY, 0, 0);
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.textBaseline = "middle";

  for (const papel of ["poste", "vegetacao", "fio"]) {
    const config = CORES_YOLO[papel];
    const itens = ultimoResultado.deteccoes?.[papel];
    if (!Array.isArray(itens)) continue;

    for (const det of itens) {
      const pontos = det?.poligono;
      if (!Array.isArray(pontos) || pontos.length < 3) continue;

      ctx.beginPath();
      pontos.forEach(([x, y], indice) => {
        if (indice === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.closePath();

      ctx.fillStyle = config.fundo;
      ctx.fill();
      ctx.lineWidth = 2 / escala;
      ctx.strokeStyle = config.cor;
      ctx.stroke();

      const [primeiroX, primeiroY] = pontos[0];
      const texto = `${config.rotulo} ${Math.round((det.score ?? 0) * 100)}%`;
      ctx.font = `700 ${12 / escala}px system-ui, sans-serif`;
      const larguraTexto = ctx.measureText(texto).width;
      const alturaCaixa = 18 / escala;
      const margem = 4 / escala;
      const larguraCaixa = larguraTexto + margem * 2;
      const x = Math.min(Math.max(primeiroX, 0), Math.max(0, baseLargura - larguraCaixa));
      const y = Math.min(Math.max(primeiroY - alturaCaixa, 0), Math.max(0, baseAltura - alturaCaixa));

      ctx.fillStyle = "rgba(15, 23, 42, 0.86)";
      ctx.fillRect(x, y, larguraCaixa, alturaCaixa);
      ctx.fillStyle = "#ffffff";
      ctx.fillText(texto, x + margem, y + alturaCaixa / 2);
    }
  }
}

function limparMapaProfundidade() {
  depthCard.hidden = true;
  visualGrid.classList.remove("with-depth");
  depthImg.hidden = true;
  depthImg.removeAttribute("src");
  depthMin.textContent = "—";
  depthMax.textContent = "—";
  requestAnimationFrame(desenharOverlayYolo);
}

function atualizarPerfilUI(perfil, ehAdm, erroMsg = "") {
  perfilAtual = { perfil: perfil ?? null, eh_adm: Boolean(ehAdm) };
  if (!perfilAtual.eh_adm) {
    limparMapaProfundidade();
  }

  if (erroMsg) {
    perfilBadge.hidden = true;
    perfilHint.textContent = erroMsg;
    perfilHint.hidden = false;
    return;
  }

  if (!perfil) {
    perfilBadge.hidden = true;
    perfilHint.textContent = "";
    perfilHint.hidden = true;
    return;
  }

  if (perfilAtual.eh_adm) {
    perfilBadge.textContent = "Perfil: ADM";
    perfilBadge.className = "badge badge-adm";
    perfilBadge.hidden = false;
    perfilHint.textContent = "Perfil Administrador (adm): mapa do Depth Pro habilitado.";
    perfilHint.hidden = false;
  } else {
    perfilBadge.textContent = "Perfil: Padrão";
    perfilBadge.className = "badge badge-neutro";
    perfilBadge.hidden = false;
    perfilHint.textContent = "Perfil Padrão: visualização restrita à segmentação YOLO.";
    perfilHint.hidden = false;
  }
}

async function consultarPerfil() {
  const baseUrl = normalizarBaseUrl(apiUrlInput.value);
  const apiKey = apiKeyInput.value.trim();
  requisicaoPerfilSeq += 1;
  const seq = requisicaoPerfilSeq;

  if (!baseUrl || !apiKey) {
    chaveVerificada = "";
    atualizarPerfilUI(null, false);
    return null;
  }

  try {
    const resp = await fetch(`${baseUrl}/v1/perfil`, {
      headers: { "X-API-Key": apiKey },
    });
    if (seq !== requisicaoPerfilSeq) return null;
    if (resp.status === 401) {
      chaveVerificada = "";
      atualizarPerfilUI(null, false, "Chave não reconhecida.");
      return null;
    }
    if (!resp.ok) return null;
    const dados = await resp.json();
    chaveVerificada = apiKey;
    atualizarPerfilUI(dados.perfil, dados.eh_adm);
    return dados;
  } catch {
    return null;
  }
}

async function verificarHealth() {
  const baseUrl = normalizarBaseUrl(apiUrlInput.value);
  if (!baseUrl) return;

  try {
    const resp = await fetch(`${baseUrl}/health`);
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    const dev = data.device ?? data.dispositivo ?? "ok";
    healthStatus.textContent = `API online (${dev})`;
    healthStatus.className = "badge badge-baixo";
  } catch {
    healthStatus.textContent = "API offline";
    healthStatus.className = "badge badge-alto";
  }
}

fotoInput.addEventListener("change", () => {
  const arquivo = fotoInput.files?.[0];
  if (currentObjectUrl) {
    URL.revokeObjectURL(currentObjectUrl);
    currentObjectUrl = null;
  }

  ultimoResultado = null;
  limparOverlayYolo();
  limparMapaProfundidade();

  if (!arquivo) {
    previewStage.hidden = true;
    previewImg.removeAttribute("src");
    previewPlaceholder.hidden = false;
    return;
  }

  currentObjectUrl = URL.createObjectURL(arquivo);
  previewImg.src = currentObjectUrl;
  previewStage.hidden = false;
  previewPlaceholder.hidden = true;
});

apiUrlInput.addEventListener("change", () => {
  verificarHealth();
  consultarPerfil();
});
apiKeyInput.addEventListener("change", consultarPerfil);
apiKeyInput.addEventListener("blur", consultarPerfil);
apiKeyInput.addEventListener("input", () => {
  if (apiKeyInput.value.trim() !== chaveVerificada) {
    chaveVerificada = "";
    atualizarPerfilUI(null, false);
  }
});

previewImg.addEventListener("load", desenharOverlayYolo);
window.addEventListener("resize", desenharOverlayYolo);
if ("ResizeObserver" in window) {
  new ResizeObserver(desenharOverlayYolo).observe(previewStage);
}

function renderizarResultado(nomeArquivo, data, ehAdm) {
  ultimoResultado = data;
  resultadoVazio.hidden = true;
  resultadoConteudo.hidden = false;

  const risco = String(data.risco ?? "indeterminado").toLowerCase();
  const classeRisco = ["alto", "medio", "baixo"].includes(risco) ? risco : "indeterminado";

  riscoBadge.textContent = risco;
  riscoBadge.className = `badge badge-${classeRisco}`;

  const dist = data.distancia_min_m;
  const inc = data.incerteza_m;
  const lower =
    typeof dist === "number" && typeof inc === "number"
      ? Math.max(0, dist - inc)
      : null;

  metricDistancia.textContent = formatarMetros(dist);
  metricIncerteza.textContent = formatarMetros(inc);
  metricLower.textContent = formatarMetros(lower);
  metricDispositivo.textContent = data.dispositivo ?? "—";
  metricFocal.textContent = data.focal_origem ?? "—";

  if (data.aviso_seguranca) {
    avisoSeguranca.textContent = data.aviso_seguranca;
    avisoSeguranca.hidden = false;
  } else {
    avisoSeguranca.hidden = true;
  }

  if (ehAdm && data.imagem_profundidade?.data_url) {
    depthImg.src = data.imagem_profundidade.data_url;
    depthImg.hidden = false;
    depthMin.textContent = formatarMetros(data.imagem_profundidade.profundidade_min_m);
    depthMax.textContent = formatarMetros(data.imagem_profundidade.profundidade_max_m);
    depthCard.hidden = false;
    visualGrid.classList.add("with-depth");
  } else {
    limparMapaProfundidade();
  }

  jsonRaw.textContent = JSON.stringify(data, null, 2);
  requestAnimationFrame(desenharOverlayYolo);

  if (!historicoInicializado) {
    historicoTbody.innerHTML = "";
    historicoInicializado = true;
  }

  const tr = document.createElement("tr");
  tr.innerHTML = `
    <td>${escapeHtml(nomeArquivo)}</td>
    <td><span class="badge badge-${classeRisco}">${escapeHtml(risco)}</span></td>
    <td>${escapeHtml(formatarMetros(dist))}</td>
    <td>${escapeHtml(formatarMetros(inc))}</td>
    <td>${escapeHtml(String(data.dispositivo ?? "—"))}</td>
    <td>${escapeHtml(String(data.focal_origem ?? "—"))}</td>
  `;
  historicoTbody.prepend(tr);
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  limparErro();

  const baseUrl = normalizarBaseUrl(apiUrlInput.value);
  const apiKey = apiKeyInput.value.trim();
  const arquivo = fotoInput.files?.[0];

  if (!arquivo) {
    mostrarErro("Escolha uma imagem antes de clicar em analisar.");
    return;
  }

  const formData = new FormData();
  formData.append("file", arquivo);

  if (focalInput.value.trim() !== "") {
    formData.append("focal_length_px", focalInput.value.trim());
  }
  if (deviceInput.value.trim() !== "") {
    formData.append("device_model", deviceInput.value.trim());
  }

  submitBtn.disabled = true;
  submitBtn.textContent = "Analisando... aguarde";

  try {
    const resp = await fetch(`${baseUrl}/v1/analisar`, {
      method: "POST",
      headers: {
        "X-API-Key": apiKey,
      },
      body: formData,
    });

    const payload = await resp.json().catch(() => null);

    if (!resp.ok) {
      const detalhe = payload?.mensagem || payload?.erro || `Erro HTTP ${resp.status}`;
      throw new Error(detalhe);
    }

    if (payload?.imagem_profundidade?.data_url) {
      chaveVerificada = apiKey;
      atualizarPerfilUI("adm", true);
    } else if (chaveVerificada !== apiKey) {
      await consultarPerfil();
    }

    renderizarResultado(arquivo.name, payload, perfilAtual.eh_adm);
  } catch (err) {
    mostrarErro(`Não foi possível analisar: ${err.message}`);
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "Analisar imagem";
  }
});

verificarHealth();
