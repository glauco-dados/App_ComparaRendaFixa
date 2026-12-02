/**
 * chat-widget.js — Botão de chat flutuante para o Comparador de Renda Fixa.
 *
 * Este arquivo roda no NAVEGADOR do visitante. Por isso ele NÃO tem token nenhum:
 * ele só conversa com o Worker, que é quem guarda o token e roda o LangChain.
 *
 * Como usar numa página:
 *   <script src="chat-widget.js" data-agente-url="https://SEU-WORKER.workers.dev"></script>
 */
(function () {
  const URL_AGENTE = document.currentScript.dataset.agenteUrl;
  const historico = []; // a "memória" da conversa fica aqui, no navegador

  // ---------- Aparência (CSS) ----------
  const estilo = document.createElement("style");
  estilo.textContent = `
    #ag-botao { position: fixed; right: 20px; bottom: 20px; z-index: 99999;
      background: #005CA9; color: #fff; border: 0; border-radius: 999px;
      padding: 12px 18px; font: 600 15px sans-serif; cursor: pointer;
      box-shadow: 0 4px 14px rgba(0,0,0,.2); }
    #ag-painel { position: fixed; right: 20px; bottom: 76px; z-index: 99999;
      width: min(380px, calc(100vw - 40px)); height: min(520px, calc(100vh - 110px));
      background: #fff; border-radius: 12px; box-shadow: 0 8px 30px rgba(0,0,0,.25);
      display: none; flex-direction: column; overflow: hidden; font: 14px sans-serif; }
    #ag-painel.aberto { display: flex; }
    #ag-topo { background: #005CA9; color: #fff; padding: 12px 14px; font-weight: 600; }
    #ag-msgs { flex: 1; overflow-y: auto; padding: 12px; background: #F3F7FA; }
    .ag-msg { margin: 6px 0; padding: 8px 11px; border-radius: 10px; max-width: 85%;
      white-space: pre-wrap; line-height: 1.4; color: #1F2937; }
    .ag-user { background: #005CA9; color: #fff; margin-left: auto; }
    .ag-bot { background: #fff; border: 1px solid #E5E7EB; }
    .ag-info { font-size: 12px; color: #6B7280; margin: 2px 0 8px; }
    #ag-form { display: flex; border-top: 1px solid #E5E7EB; }
    #ag-texto { flex: 1; border: 0; padding: 12px; font: 14px sans-serif; outline: none; }
    #ag-enviar { border: 0; background: #005CA9; color: #fff; padding: 0 16px; cursor: pointer; }
    #ag-enviar:disabled { opacity: .5; cursor: wait; }`;
  document.head.appendChild(estilo);

  // ---------- Estrutura (HTML) ----------
  const botao = document.createElement("button");
  botao.id = "ag-botao";
  botao.textContent = "💬 Dúvidas?";
  const painel = document.createElement("div");
  painel.id = "ag-painel";
  painel.innerHTML = `
    <div id="ag-topo">Assistente do Comparador</div>
    <div id="ag-msgs"></div>
    <form id="ag-form">
      <input id="ag-texto" maxlength="1000" placeholder="Pergunte como usar o comparador..." autocomplete="off" />
      <button id="ag-enviar" type="submit">Enviar</button>
    </form>`;
  document.body.append(botao, painel);

  const caixaMsgs = painel.querySelector("#ag-msgs");
  const form = painel.querySelector("#ag-form");
  const campo = painel.querySelector("#ag-texto");
  const enviar = painel.querySelector("#ag-enviar");

  // Transforma **negrito** em negrito de verdade. Primeiro "escapamos" o texto
  // (< vira &lt;), assim nenhum código HTML vindo da resposta é executado.
  function formatar(texto) {
    const seguro = texto.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    return seguro.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  }

  function mostrar(texto, classe) {
    const div = document.createElement("div");
    div.className = "ag-msg " + classe;
    div.innerHTML = formatar(texto);
    caixaMsgs.appendChild(div);
    caixaMsgs.scrollTop = caixaMsgs.scrollHeight;
    return div;
  }

  botao.onclick = () => {
    painel.classList.toggle("aberto");
    if (painel.classList.contains("aberto")) campo.focus();
  };
  mostrar("Olá! Posso explicar como usar o comparador, o IR, a custódia do Tesouro e mais.", "ag-bot");

  // ---------- Envio da pergunta para o Worker ----------
  form.onsubmit = async (evento) => {
    evento.preventDefault(); // impede a página de recarregar
    const pergunta = campo.value.trim();
    if (!pergunta) return;

    mostrar(pergunta, "ag-user");
    historico.push({ role: "user", content: pergunta });
    campo.value = "";
    enviar.disabled = true;
    const aguarde = mostrar("Pensando…", "ag-bot");

    try {
      // fetch = "faça uma requisição": manda o histórico inteiro, recebe a resposta
      const resp = await fetch(URL_AGENTE, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mensagens: historico }),
      });
      const dados = await resp.json();
      if (!resp.ok) throw new Error(dados.erro || "Erro " + resp.status);

      aguarde.innerHTML = formatar(dados.resposta);
      historico.push({ role: "assistant", content: dados.resposta });
      if (dados.ferramentas?.length) {
        const info = document.createElement("div");
        info.className = "ag-info";
        info.textContent = "🔧 calculado com: " + dados.ferramentas.join(", ");
        caixaMsgs.appendChild(info);
      }
    } catch (erro) {
      aguarde.textContent = "Não consegui responder agora (" + erro.message + "). Tente de novo.";
      historico.pop(); // tira a pergunta sem resposta da memória
    } finally {
      enviar.disabled = false;
      campo.focus();
      caixaMsgs.scrollTop = caixaMsgs.scrollHeight;
    }
  };
})();
