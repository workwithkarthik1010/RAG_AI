(() => {
  const script = document.currentScript;
  if (!script) return;
  const publicId = script.dataset.chatbotId;
  if (!publicId) return;
  const apiBase = `${new URL(script.src).origin}/api/public`;
  const storageKey = `rag_ai_widget_session_${publicId}`;
  let sessionToken = sessionStorage.getItem(storageKey);

  const host = document.createElement("div");
  host.id = "rag-ai-widget-host";
  document.body.append(host);
  const shadow = host.attachShadow({ mode: "closed" });
  shadow.innerHTML = `
    <style>
      :host { all: initial; font-family: Inter, ui-sans-serif, system-ui, sans-serif; }
      * { box-sizing: border-box; }
      button, textarea { font: inherit; }
      .launcher {
        position: fixed; right: 20px; bottom: 20px; z-index: 2147483000;
        width: 58px; height: 58px; border: 0; border-radius: 50%;
        color: #fff; background: #5b62e8; box-shadow: 0 10px 28px rgba(55,61,179,.35);
        cursor: pointer; font-size: 24px;
      }
      .panel {
        position: fixed; right: 20px; bottom: 88px; z-index: 2147483000;
        width: min(380px, calc(100vw - 32px)); height: min(560px, calc(100vh - 120px));
        display: none; flex-direction: column; overflow: hidden;
        border: 1px solid #e3e6ed; border-radius: 18px; background: #fff;
        box-shadow: 0 20px 55px rgba(34,44,75,.22);
      }
      .panel.open { display: flex; }
      header { padding: 16px; color: #fff; background: linear-gradient(135deg,#676dea,#5056d9); }
      h1 { margin: 0; font-size: 16px; }
      header p { margin: 5px 0 0; opacity: .9; font-size: 11px; }
      .messages { flex: 1; display: flex; flex-direction: column; gap: 10px; overflow-y: auto; padding: 14px; }
      .message { max-width: 86%; display: flex; flex-direction: column; gap: 4px; }
      .message.user { align-self: flex-end; align-items: flex-end; }
      .bubble { padding: 9px 11px; border-radius: 13px 13px 13px 4px; background: #f1f3f8; color: #263044; font-size: 12px; line-height: 1.45; white-space: pre-wrap; overflow-wrap: anywhere; }
      .message.user .bubble { color: #fff; border-radius: 13px 13px 4px 13px; background: #5b62e8; }
      .sources { display:flex; flex-wrap:wrap; gap:4px; color:#70798d; font-size:9px; }
      .source { padding:2px 6px; border:1px solid #e2e5ed; border-radius:999px; }
      .notice { display:none; margin:0 12px 8px; padding:8px; color:#9a352f; border-radius:8px; background:#fff4f2; font-size:11px; }
      .notice.visible { display:block; }
      .typing { display:none; padding:0 14px 8px; color:#777f91; font-size:10px; }
      .typing.visible { display:block; }
      form { display:flex; gap:7px; padding:10px; border-top:1px solid #e8ebf1; }
      textarea { min-height:38px; max-height:90px; flex:1; resize:none; padding:8px; border:1px solid #dde2eb; border-radius:8px; }
      form button { width:65px; color:#fff; border:0; border-radius:8px; background:#5b62e8; font-weight:700; cursor:pointer; }
      form button:disabled { opacity:.6; cursor:wait; }
      @media (max-width:540px) { .panel { right:8px; bottom:76px; width:calc(100vw - 16px); height:calc(100vh - 92px); } .launcher { right:14px; bottom:14px; } }
    </style>
    <button class="launcher" type="button" aria-label="Open chat">💬</button>
    <section class="panel" aria-label="Chatbot">
      <header><h1>Chatbot</h1><p>Loading…</p></header>
      <div class="messages" role="log" aria-live="polite"></div>
      <div class="notice" role="alert"></div>
      <div class="typing">Assistant is typing…</div>
      <form><textarea maxlength="2000" aria-label="Message" placeholder="Type your message…" required></textarea><button type="submit">Send</button></form>
    </section>
  `;

  const launcher = shadow.querySelector(".launcher");
  const panel = shadow.querySelector(".panel");
  const title = shadow.querySelector("h1");
  const subtitle = shadow.querySelector("header p");
  const messages = shadow.querySelector(".messages");
  const notice = shadow.querySelector(".notice");
  const typing = shadow.querySelector(".typing");
  const form = shadow.querySelector("form");
  const input = shadow.querySelector("textarea");
  const send = shadow.querySelector("form button");

  launcher.addEventListener("click", () => {
    panel.classList.toggle("open");
    launcher.setAttribute("aria-label", panel.classList.contains("open") ? "Close chat" : "Open chat");
    if (panel.classList.contains("open")) input.focus();
  });

  function showError(message) {
    notice.textContent = message;
    notice.classList.add("visible");
  }

  function addMessage(role, text, sources) {
    const row = document.createElement("article");
    row.className = `message ${role}`;
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = text;
    row.append(bubble);
    if (Array.isArray(sources) && sources.length) {
      const refs = document.createElement("div");
      refs.className = "sources";
      for (const source of sources) {
        const ref = document.createElement("span");
        ref.className = "source";
        ref.textContent = source.page_number
          ? `${source.source_name} · page ${source.page_number}`
          : source.source_name;
        refs.append(ref);
      }
      row.append(refs);
    }
    messages.append(row);
    messages.scrollTop = messages.scrollHeight;
  }

  async function request(path, options = {}) {
    const response = await fetch(`${apiBase}${path}`, {
      ...options,
      headers: { "Content-Type": "application/json", ...(options.headers || {}) }
    });
    let data = {};
    try { data = await response.json(); } catch {}
    if (!response.ok) throw new Error(data.detail || "The chat service is unavailable.");
    return data;
  }

  async function createSession() {
    const result = await request(`/chatbots/${encodeURIComponent(publicId)}/sessions`, {
      method: "POST",
      body: JSON.stringify({ channel: "widget" })
    });
    sessionToken = result.session_token;
    sessionStorage.setItem(storageKey, sessionToken);
    title.textContent = result.chatbot.name;
    subtitle.textContent = result.chatbot.description || result.chatbot.business_name || "Ask us a question.";
    addMessage("assistant", result.chatbot.welcome_message);
  }

  async function initialize() {
    try {
      const metadata = await request(`/chatbots/${encodeURIComponent(publicId)}`);
      title.textContent = metadata.name;
      subtitle.textContent = metadata.description || metadata.business_name || "Ask us a question.";
      if (sessionToken) {
        try {
          const history = await request(`/sessions/${encodeURIComponent(sessionToken)}/messages`);
          for (const item of history) addMessage(item.role, item.content);
          return;
        } catch {
          sessionStorage.removeItem(storageKey);
          sessionToken = null;
        }
      }
      await createSession();
    } catch (error) {
      showError(error.message);
      form.hidden = true;
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message || send.disabled) return;
    send.disabled = true;
    typing.classList.add("visible");
    notice.classList.remove("visible");
    addMessage("user", message);
    input.value = "";
    try {
      const result = await request(`/sessions/${encodeURIComponent(sessionToken)}/messages`, {
        method: "POST",
        body: JSON.stringify({ message })
      });
      addMessage("assistant", result.reply, result.sources);
    } catch (error) {
      showError(error.message);
    } finally {
      send.disabled = false;
      typing.classList.remove("visible");
      input.focus();
    }
  });

  initialize();
})();
