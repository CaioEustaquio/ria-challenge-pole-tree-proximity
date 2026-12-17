// Análise avulsa: usa a chave de API e não registra ocorrência.

import { api } from "../api.js";
import {
  areaErro, campo, cartaoProfundidade, cartaoSegmentacao, contagens, el, estadoVazio, etiqueta,
  metrica, metros, numero, RISCO, seletorFoto,
} from "../ui.js";

const NIVEL = { alto: "HIGH", medio: "MEDIUM", baixo: "LOW", indeterminado: "UNDETERMINED" };
const metrosOuTraco = (valor, prefixo = "") => (valor === null ? "—" : prefixo + metros(valor));

export function telaAnalise() {
  const raiz = el("div", { style: "display: contents" });
  let chaveDigitada = "";
  let foto = null;

  function mostrarInicio() {
    foto?.limpar();
    const erro = areaErro();
    foto = seletorFoto({ aoEscolher: () => erro.mostrar(""), aoRecusar: erro.mostrar });
    const chave = el("input", { type: "password", required: true, autocomplete: "off", placeholder: "Cole sua chave" });
    chave.value = chaveDigitada;
    const focal = el("input", { type: "number", min: 1, step: "any", inputmode: "decimal", placeholder: "Ex.: 2800" });
    const modelo = el("input", { maxlength: 100, placeholder: "Ex.: iPhone 13" });
    const botao = el("button", { class: "botao botao-primario", type: "submit" }, "Analisar imagem");

    async function enviar(evento) {
      evento.preventDefault();
      if (!foto.arquivo) return erro.mostrar("Escolha uma foto para analisar.");
      const form = new FormData();
      form.append("file", foto.arquivo);
      if (focal.value) form.append("focal_length_px", focal.value);
      if (modelo.value.trim()) form.append("device_model", modelo.value.trim());
      chaveDigitada = chave.value;
      erro.mostrar("");
      botao.disabled = true;
      botao.textContent = "Analisando…";
      try {
        mostrarResultado(await api.analisarAvulsa(form, chaveDigitada));
      } catch (falha) {
        erro.mostrar(falha.message);
        botao.disabled = false;
        botao.textContent = "Analisar imagem";
      }
    }

    raiz.replaceChildren(
      el(
        "div",
        { class: "duas-colunas" },
        el(
          "form",
          { class: "cartao pilha", onsubmit: enviar },
          el("h2", {}, "Enviar foto"),
          foto.no,
          campo("Chave de API", chave),
          el("p", { class: "nota" }, "Não é gravada em log."),
          el("hr", { class: "divisor" }),
          el(
            "details",
            {},
            el("summary", {}, "Opções avançadas"),
            el("div", { class: "pilha" }, campo("Focal em pixels", focal), campo("Modelo do celular", modelo)),
          ),
          erro.no,
          botao,
        ),
        el(
          "section",
          { class: "cartao" },
          estadoVazio("Pronto para inspecionar", "Envie uma foto de rua para estimar a distância, o risco e as segmentações."),
        ),
      ),
    );
  }

  function mostrarResultado(r) {
    const nova = (classe) =>
      el("button", { class: `botao ${classe}`, type: "button", onclick: mostrarInicio }, "Nova análise");
    const profundidade = r.imagem_profundidade?.data_url;
    raiz.replaceChildren(
      el(
        "div",
        { class: "duas-colunas resultado-avulso" },
        el(
          "section",
          { class: "cartao pilha" },
          el("p", { class: "nota" }, "Foto analisada"),
          el(
            "div",
            { class: "linha-arquivo" },
            el("span", {}, foto.arquivo.name),
            el("button", { class: "botao-texto", type: "button", onclick: mostrarInicio }, "Trocar"),
          ),
          el("img", { class: "previa", src: foto.url, alt: "Foto analisada" }),
          nova(""),
        ),
        el(
          "div",
          { class: "coluna" },
          el(
            "section",
            { class: "cartao resumo" },
            etiqueta(RISCO[NIVEL[r.risco]], "etiqueta-risco"),
            metrica(metrosOuTraco(r.distancia_min_m), "distância mínima"),
            metrica(metrosOuTraco(r.incerteza_m, "± "), "incerteza"),
            metrica(`${numero(r.confianca * 100, 1)}%`, "confiança"),
          ),
          el(
            "div",
            { class: "visuais" },
            cartaoSegmentacao(foto.url, { ...r.deteccoes, imagem: r.imagem }),
            // A API só devolve o mapa para a chave de administrador.
            profundidade ? cartaoProfundidade(profundidade) : null,
          ),
          contagens(r.deteccoes),
          r.avisos.length ? el("p", { class: "nota" }, `Avisos da análise: ${r.avisos.join(", ")}.`) : null,
          nova("so-celular"),
        ),
      ),
    );
    window.scrollTo(0, 0);
  }

  mostrarInicio();
  return { no: raiz, limpar: () => foto.limpar() };
}
