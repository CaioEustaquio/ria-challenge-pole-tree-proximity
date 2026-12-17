import { api } from "../api.js";
import { areaErro, campo, coordenada, dados, dataHoraSegundos, el, etiqueta, precisao, seletorFoto } from "../ui.js";

const FINALIDADE = "Usamos a localização do seu dispositivo apenas para registrar onde a ocorrência foi observada.";

function explicarErro(erro) {
  if (!window.isSecureContext) {
    return "O navegador só libera a localização em páginas HTTPS. Abra o endereço seguro da aplicação.";
  }
  if (erro?.code === 2) {
    return "O dispositivo não conseguiu determinar sua posição. Verifique se a localização está ligada e tente novamente. Sem localização, a ocorrência não pode ser registrada.";
  }
  if (erro?.code === 3) {
    return "A localização demorou demais para responder. Tente novamente, de preferência em área aberta. Sem localização, a ocorrência não pode ser registrada.";
  }
  return "Não foi possível obter sua localização. Permita o acesso à localização no navegador e tente novamente. Sem localização, a ocorrência não pode ser registrada.";
}

export function telaNova({ irPara }) {
  let posicao = null;
  let enviando = false;

  const erro = areaErro();
  const foto = seletorFoto({ alto: true, aoEscolher: () => erro.mostrar(""), aoRecusar: erro.mostrar });
  const descricao = el("textarea", {
    required: true, maxlength: 2000,
    placeholder: "Descreva o que foi observado: copa, fiação, distância aparente, riscos visíveis.",
  });
  const painel = el("div", { class: "localizacao", "aria-live": "polite" });
  const capturar = el("button", { class: "botao", type: "button", onclick: capturarLocalizacao });
  const registrar = el("button", { class: "botao botao-primario", type: "submit" }, "Registrar ocorrência");

  function desenhar(estado, mensagem) {
    painel.classList.toggle("localizacao-erro", estado === "erro");
    const partes = {
      capturando: () => [etiqueta(["Capturando localização…", "amarela"])],
      erro: () => [etiqueta(["Localização indisponível", "vermelha"]), el("p", {}, mensagem)],
      ok: () => [
        etiqueta(["Localização capturada", "verde"]),
        dados([
          ["Latitude", coordenada(posicao.latitude)],
          ["Longitude", coordenada(posicao.longitude)],
          ["Precisão", precisao(posicao.precisao)],
          ["Horário da captura", dataHoraSegundos(posicao.horario)],
        ]),
      ],
    };
    painel.replaceChildren(...partes[estado](), el("p", { class: "nota" }, FINALIDADE));
    capturar.textContent = estado === "erro" ? "Tentar novamente" : "Capturar localização novamente";
    capturar.disabled = estado === "capturando" || enviando;
    registrar.disabled = !posicao || enviando;
  }

  function capturarLocalizacao() {
    posicao = null;
    if (!window.isSecureContext || !navigator.geolocation) return desenhar("erro", explicarErro());
    desenhar("capturando");
    navigator.geolocation.getCurrentPosition(
      ({ coords, timestamp }) => {
        posicao = {
          latitude: coords.latitude,
          longitude: coords.longitude,
          precisao: Number.isFinite(coords.accuracy) ? coords.accuracy : null,
          horario: new Date(timestamp).toISOString(),
        };
        desenhar("ok");
      },
      (falha) => desenhar("erro", explicarErro(falha)),
      { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 },
    );
  }

  async function enviar(evento) {
    evento.preventDefault();
    if (!posicao || enviando) return;
    if (!foto.arquivo) return erro.mostrar("Escolha a fotografia da ocorrência.");
    if (!descricao.value.trim()) return erro.mostrar("Descreva a ocorrência.");

    const form = new FormData();
    form.append("foto", foto.arquivo);
    form.append("description", descricao.value);
    form.append("latitude", posicao.latitude);
    form.append("longitude", posicao.longitude);
    if (posicao.precisao !== null) form.append("location_accuracy", posicao.precisao);
    form.append("location_captured_at", posicao.horario);

    erro.mostrar("");
    enviando = true;
    registrar.textContent = "Enviando…";
    desenhar("ok");
    try {
      const criada = await api.criarOcorrencia(form);
      irPara(`#/ocorrencias/${criada.id}`);
    } catch (falha) {
      if (falha.status === 401) return window.dispatchEvent(new Event("sessao-expirada"));
      enviando = false;
      registrar.textContent = "Registrar ocorrência";
      desenhar("ok");
      erro.mostrar(falha.message);
    }
  }

  capturarLocalizacao();
  return {
    limpar: foto.limpar,
    no: el(
      "form",
      { class: "duas-colunas", onsubmit: enviar, novalidate: true },
      el(
        "section",
        { class: "cartao pilha" },
        el("h2", {}, "Fotografia da ocorrência"),
        foto.no,
        el("p", { class: "nota" }, "A imagem é armazenada no servidor de arquivos, não no banco de dados."),
        el("p", { class: "nota" }, "A classificação de risco é feita pelo processamento de IA, não por você."),
      ),
      el(
        "section",
        { class: "cartao pilha" },
        el("h2", {}, "Nova ocorrência"),
        campo("Descrição", descricao),
        painel,
        erro.no,
        el("div", { class: "acoes" }, capturar, registrar),
        el("p", { class: "nota" }, "Preenchidos automaticamente: identificador, usuário responsável, data e horário de criação."),
      ),
    ),
  };
}
