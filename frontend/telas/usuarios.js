import { api } from "../api.js";
import { areaErro, campo, dataHora, el } from "../ui.js";

const PERFIS = [["USER", "USER — registra ocorrências"], ["OPERATOR", "OPERATOR — gerencia ocorrências"], ["ADMIN", "ADMIN — acesso completo"]];

const linha = (u) =>
  el("tr", {}, el("td", {}, u.name), el("td", {}, u.username), el("td", {}, u.role), el("td", {}, dataHora(u.created_at)));

export async function telaUsuarios() {
  const corpo = el("tbody", {}, (await api.listarUsuarios()).map(linha));
  const erro = areaErro();
  const aviso = el("p", { class: "mensagem-sucesso", role: "status" });
  const botao = el("button", { class: "botao botao-primario", type: "submit" }, "Cadastrar usuário");

  async function enviar(evento) {
    evento.preventDefault();
    const form = evento.currentTarget;
    erro.mostrar("");
    aviso.textContent = "";
    botao.disabled = true;
    try {
      const novo = await api.criarUsuario(Object.fromEntries(new FormData(form)));
      form.reset();
      aviso.textContent = `Usuário ${novo.username} cadastrado.`;
      corpo.replaceChildren(...(await api.listarUsuarios()).map(linha));
    } catch (falha) {
      if (falha.status === 401) return window.dispatchEvent(new Event("sessao-expirada"));
      erro.mostrar(falha.message);
    } finally {
      botao.disabled = false;
    }
  }

  return {
    no: el(
      "div",
      { class: "duas-colunas" },
      el(
        "form",
        { class: "cartao pilha", onsubmit: enviar },
        el("h2", {}, "Novo usuário"),
        campo("Nome", el("input", { name: "name", required: true, maxlength: 120, autocomplete: "off" })),
        campo("Usuário", el("input", { name: "username", required: true, minlength: 3, maxlength: 50, autocomplete: "off", autocapitalize: "none", placeholder: "ex.: maria.silva" })),
        campo("Senha inicial", el("input", { name: "password", type: "password", required: true, minlength: 8, maxlength: 128, autocomplete: "new-password", placeholder: "Mínimo de 8 caracteres" })),
        campo("Perfil", el("select", { name: "role" }, PERFIS.map(([valor, texto]) => el("option", { value: valor }, texto)))),
        erro.no,
        aviso,
        botao,
      ),
      el(
        "section",
        { class: "cartao pilha" },
        el("h2", {}, "Usuários"),
        el(
          "div",
          { class: "tabela-rolagem" },
          el(
            "table",
            { class: "tabela" },
            el("thead", {}, el("tr", {}, ["Nome", "Usuário", "Perfil", "Criado em"].map((t) => el("th", { scope: "col" }, t)))),
            corpo,
          ),
        ),
      ),
    ),
  };
}
