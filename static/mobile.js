/* Interface Mobile do Karaokê (Celulares via QR Code) */

let state = null;
let myInfo = null;
let myVotesBySongId = {};
let activeView = "send"; // "send" | "vote"
let toastTimer = null;

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showToast(msg, isError = false) {
  const el = $("toast");
  el.textContent = msg;
  el.style.background = isError ? "#ef4444" : "#10b981";
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.hidden = true;
  }, 2600);
}

async function apiPost(url, body = {}) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.error || "Erro na requisição");
  }
  return data;
}

function buildScoreButtons() {
  const grid = $("score-grid");
  grid.innerHTML = "";
  for (let i = 0; i <= 10; i++) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `score-btn${i === 10 ? " ten" : ""}`;
    btn.dataset.score = String(i);
    btn.textContent = i === 10 ? "10 ⭐" : String(i);
    btn.addEventListener("click", () => submitVote(i));
    grid.appendChild(btn);
  }
}

function switchView(view) {
  activeView = view;
  $("nav-send").classList.toggle("active", view === "send");
  $("nav-vote").classList.toggle("active", view === "vote");
  $("view-send").hidden = view !== "send";
  $("view-vote").hidden = view !== "vote";
}

function render(nextState) {
  state = nextState;
  if (nextState.me) {
    myInfo = nextState.me;
  }
  if (nextState.current && nextState.current.my_vote !== undefined && nextState.current.my_vote !== null) {
    myVotesBySongId[nextState.current.id] = nextState.current.my_vote;
  }

  // Verifica cadastro único por IP
  if (!myInfo || !myInfo.registered) {
    $("register-screen").hidden = false;
    $("app-shell").hidden = true;
    return;
  }

  $("register-screen").hidden = true;
  $("app-shell").hidden = false;
  $("user-name").textContent = myInfo.name;

  const cur = state.current;
  $("now-mini").textContent = cur ? `🎤 ${cur.submitted_by_name}` : "Sem música";

  // Fila na aba Enviar
  const queue = state.queue || [];
  $("mobile-queue-count").textContent = String(queue.length);
  if (!queue.length) {
    $("mobile-queue").innerHTML = `<div class="muted-center">A fila está vazia. Seja o primeiro!</div>`;
  } else {
    $("mobile-queue").innerHTML = queue
      .map(
        (q, i) => `
        <div class="mini-row">
          <div class="mini-left">
            <div class="mini-title">${i + 1}. ${escapeHtml(q.title)}</div>
            <div class="mini-sub">🎤 ${escapeHtml(q.submitted_by_name)} • ${escapeHtml(q.duration_str || "--:--")}</div>
          </div>
        </div>`
      )
      .join("");
  }

  // Votação na aba Votar
  if (!cur) {
    $("vote-empty").hidden = false;
    $("vote-active").hidden = true;
  } else {
    $("vote-empty").hidden = true;
    $("vote-active").hidden = false;
    $("vote-singer").textContent = `🎤 ${cur.submitted_by_name}`;
    $("vote-song").textContent = cur.title;
    $("vote-live-avg").textContent =
      cur.average !== null && cur.average !== undefined ? Number(cur.average).toFixed(1) : "--";
    $("vote-live-count").textContent = `(${cur.vote_count || 0} ${cur.vote_count === 1 ? "voto" : "votos"})`;

    const myVote = myVotesBySongId[cur.id];
    document.querySelectorAll(".score-btn").forEach((btn) => {
      const val = Number(btn.dataset.score);
      btn.classList.toggle("selected", myVote !== undefined && Number(myVote) === val);
    });
    $("my-vote-status").textContent =
      myVote !== undefined
        ? `Seu voto atual: ${myVote} / 10 (toque em outro número para alterar)`
        : "Toque em um número para votar";
  }

  // Histórico na aba Votar
  const history = state.history || [];
  if (!history.length) {
    $("mobile-history").innerHTML = `<div class="muted-center">Nenhuma nota finalizada ainda.</div>`;
  } else {
    $("mobile-history").innerHTML = history
      .slice(0, 10)
      .map(
        (h) => `
        <div class="mini-row">
          <div class="mini-left">
            <div class="mini-title">🎤 ${escapeHtml(h.submitted_by_name)}</div>
            <div class="mini-sub">${escapeHtml(h.title)}</div>
          </div>
          <div class="mini-badge">${h.average !== null && h.average !== undefined ? Number(h.average).toFixed(1) : "—"}</div>
        </div>`
      )
      .join("");
  }
}

/* ===== CADASTRO ===== */
$("register-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const name = $("name-input").value.trim();
  if (!name) return;
  $("btn-register").disabled = true;
  $("reg-error").hidden = true;
  try {
    const newState = await apiPost("/api/register", { name });
    render(newState);
    showToast(`Bem-vindo(a), ${name}! 🎤`);
  } catch (err) {
    $("reg-error").textContent = err.message;
    $("reg-error").hidden = false;
  } finally {
    $("btn-register").disabled = false;
  }
});

/* ===== NAVEGAÇÃO ===== */
$("nav-send").addEventListener("click", () => switchView("send"));
$("nav-vote").addEventListener("click", () => switchView("vote"));

/* ===== BUSCA YOUTUBE / LINK ===== */
$("search-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const q = $("search-input").value.trim();
  if (!q) return;

  const list = $("results-list");
  $("btn-search").disabled = true;
  $("btn-search").textContent = "...";
  list.innerHTML = `<div class="muted-center">Buscando karaokê no YouTube...</div>`;

  try {
    const res = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
    const data = await res.json();
    const items = data.results || [];
    if (!items.length) {
      list.innerHTML = `<div class="muted-center">Nenhum vídeo encontrado. Tente outro termo ou cole o link do YouTube.</div>`;
      return;
    }

    list.innerHTML = items
      .map(
        (it, i) => `
        <div class="result-item">
          <img src="${escapeHtml(it.thumbnail)}" alt="" />
          <div class="result-meta">
            <div class="result-title">${escapeHtml(it.title)}</div>
            <div class="result-sub">${escapeHtml(it.channel)} • ${escapeHtml(it.duration_str || "--:--")}</div>
          </div>
          <button type="button" class="add-btn" data-idx="${i}">+ Enviar</button>
        </div>`
      )
      .join("");

    list.querySelectorAll(".add-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const it = items[Number(btn.dataset.idx)];
        btn.disabled = true;
        btn.textContent = "Enviando...";
        try {
          const resp = await apiPost("/api/queue/add", it);
          btn.textContent = "✓ Na fila";
          if (resp.state) render(resp.state);
          const msg =
            resp.position === 0
              ? "Sua música já começou a tocar! 🎤"
              : `Adicionada na posição #${resp.position} da fila!`;
          showToast(msg);
        } catch (err) {
          btn.disabled = false;
          btn.textContent = "+ Enviar";
          showToast(err.message, true);
        }
      });
    });
  } catch (err) {
    list.innerHTML = `<div class="muted-center">Erro na busca: ${escapeHtml(err.message)}</div>`;
  } finally {
    $("btn-search").disabled = false;
    $("btn-search").textContent = "Buscar";
  }
});

/* ===== VOTAR ===== */
async function submitVote(score) {
  if (!state?.current) return;
  const songId = state.current.id;
  try {
    const newState = await apiPost("/api/vote", { score });
    myVotesBySongId[songId] = score;
    render(newState);
    showToast(`Voto ${score}/10 enviado! ⭐`);
  } catch (err) {
    showToast(err.message, true);
  }
}

/* ===== INICIALIZAÇÃO + SSE ===== */
async function init() {
  buildScoreButtons();
  try {
    const res = await fetch("/api/state");
    render(await res.json());
  } catch (_) {}

  const connectSSE = () => {
    const es = new EventSource("/api/events");
    es.onmessage = (ev) => {
      try {
        const broadcast = JSON.parse(ev.data);
        render(broadcast);
      } catch (_) {}
    };
    es.onerror = () => {
      es.close();
      setTimeout(connectSSE, 2000);
    };
  };
  connectSSE();
}

init();
