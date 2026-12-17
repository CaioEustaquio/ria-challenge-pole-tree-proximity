import { api } from "../api.js";
import { areaErro, campo, el } from "../ui.js";

export function telaLogin({ aoEntrar }) {
  const usuario = el("input", {
    name: "username", required: true, autocomplete: "username", autocapitalize: "none",
    spellcheck: "false", placeholder: "ex.: maria.silva",
  });
  const senha = el("input", {
    name: "password", type: "password", required: true, autocomplete: "current-password",
    placeholder: "Sua senha",
  });
  const botao = el("button", { class: "botao botao-primario", type: "submit" }, "Entrar");
  const erro = areaErro();

  async function enviar(evento) {
    evento.preventDefault();
    erro.mostrar("");
    botao.disabled = true;
    try {
      aoEntrar(await api.entrar(usuario.value, senha.value));
    } catch (falha) {
      erro.mostrar(falha.message);
      senha.select();
    } finally {
      botao.disabled = false;
    }
  }

  return {
    no: el(
      "form",
      { class: "cartao login pilha", onsubmit: enviar },
      el("h1", {}, "Entrar"),
      el("p", { class: "texto-suave" }, "Use seu usuário cadastrado para registrar e acompanhar ocorrências."),
      campo("Usuário", usuario),
      campo("Senha", senha),
      erro.no,
      botao,
      el("p", { class: "nota" }, "Não tem acesso? Peça um cadastro a um administrador."),
    ),
  };
}
