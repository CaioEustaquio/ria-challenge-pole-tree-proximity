// Sessão, navegação e troca de telas (rotas em location.hash).

import { api } from "./api.js";
import { el, areaErro } from "./ui.js";
import { telaAnalise } from "./telas/analise.js";
import { telaDetalhe } from "./telas/detalhe.js";
import { telaLista } from "./telas/lista.js";
import { telaLogin } from "./telas/login.js";
import { telaNova } from "./telas/nova.js";
import { telaUsuarios } from "./telas/usuarios.js";

const INICIO = "#/ocorrencias";
const tela = document.querySelector("#tela");
const navegacao = document.querySelector("#navegacao");

let usuario = null;
let limparTela = null;
let navegacaoAtual = 0;

// `perfis` só evita mostrar telas inúteis: quem decide a permissão é a API.
const ROTAS = [
  { padrao: /^#\/entrar$/, abrir: telaLogin, publica: true },
  { padrao: /^#\/analise$/, abrir: telaAnalise, publica: true },
  { padrao: /^#\/ocorrencias$/, abrir: telaLista },
  { padrao: /^#\/ocorrencias\/nova$/, abrir: telaNova, perfis: ["USER", "ADMIN"] },
  { padrao: /^#\/ocorrencias\/(\d+)$/, abrir: telaDetalhe },
  { padrao: /^#\/usuarios$/, abrir: telaUsuarios, perfis: ["ADMIN"] },
];

function desenharNavegacao(hash) {
  const link = (destino, texto) =>
    el("a", { href: destino, "aria-current": hash === destino ? "page" : null }, texto);

  if (!usuario) {
    navegacao.replaceChildren(
      hash === "#/analise" ? link("#/entrar", "Entrar") : link("#/analise", "Análise avulsa"),
    );
    return;
  }
  navegacao.replaceChildren(
    link(INICIO, "Ocorrências"),
    ...(usuario.role === "ADMIN" ? [link("#/usuarios", "Usuários")] : []),
    link("#/analise", "Análise avulsa"),
    el("span", { class: "perfil", title: usuario.name }, `Perfil: ${usuario.role}`),
    el("button", { class: "botao-texto", type: "button", onclick: sair }, "Sair"),
  );
}

async function sair() {
  try {
    await api.sair();
  } catch (erro) {
    if (erro.status !== 401) {
      window.alert(`Não foi possível sair: ${erro.message}`);
      return;
    }
  }
  usuario = null;
  irPara("#/entrar");
}

function irPara(hash) {
  if (location.hash === hash) navegar();
  else location.hash = hash;
}

async function navegar() {
  const hash = location.hash;
  const rota = ROTAS.find(({ padrao }) => padrao.test(hash));
  if (!rota) return location.replace(INICIO);
  if (!usuario && !rota.publica) return location.replace("#/entrar");
  if (usuario && hash === "#/entrar") return location.replace(INICIO);
  if (rota.perfis && !rota.perfis.includes(usuario.role)) return location.replace(INICIO);

  const atual = ++navegacaoAtual;
  limparTela?.();
  limparTela = null;
  desenharNavegacao(hash);

  const contexto = {
    usuario,
    parametros: rota.padrao.exec(hash).slice(1),
    irPara,
    aoEntrar(novo) {
      usuario = novo;
      irPara(INICIO);
    },
  };
  try {
    const { no, limpar } = await rota.abrir(contexto);
    if (atual !== navegacaoAtual) return limpar?.(); // o usuário já saiu desta rota
    limparTela = limpar ?? null;
    tela.replaceChildren(no);
    tela.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  } catch (erro) {
    if (atual !== navegacaoAtual) return;
    if (erro.status === 401) return sessaoExpirou();
    mostrarFalha(erro);
  }
}

function sessaoExpirou() {
  usuario = null;
  irPara("#/entrar");
}

function mostrarFalha(erro) {
  const aviso = areaErro();
  aviso.mostrar(erro.message);
  tela.replaceChildren(
    el(
      "div",
      { class: "cartao pilha login" },
      aviso.no,
      el("button", { class: "botao", type: "button", onclick: iniciar }, "Tentar novamente"),
    ),
  );
}

async function iniciar() {
  try {
    usuario = await api.eu();
  } catch (erro) {
    if (erro.status !== 401) return mostrarFalha(erro);
    usuario = null;
  }
  navegar();
}

window.addEventListener("hashchange", navegar);
// Telas avisam por aqui quando a sessão expira no meio de uma ação.
window.addEventListener("sessao-expirada", sessaoExpirou);
iniciar();
