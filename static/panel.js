/* Painel Principal do Karaokê (Notebook / TV) */

let state = null;
let ytPlayer = null;
let ytReady = false;
let loadedSongId = null;
let isPaused = false;
let isMuted = false;
let activeHistoryTab = "history"; // "history" | "ranking"
let advancingSongId = null;

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtSec(sec) {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const s = Math.floor(sec);
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, "0")}`;
}

async function apiPost(url, body = {}) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return res.json();
}

/* ===== YOUTUBE IFRAME API ===== */
window.onYouTubeIframeAPIReady = function () {
  ytPlayer = new YT.Player("yt-player", {
    width: "100%",
    height: "100%",
    playerVars: {
      autoplay: 1,
      controls: 1,
      rel: 0,
      modestbranding: 1,
      playsinline: 1,
      origin: window.location.origin,
    },
    events: {
      onReady: () => {
        ytReady = true;
        syncPlayerToState();
      },
      onStateChange: (ev) => {
        if (ev.data === YT.PlayerState.PLAYING) {
          isPaused = false;
          $("stage-error").hidden = true;
          updatePlayPauseButton();
        } else if (ev.data === YT.PlayerState.PAUSED) {
          isPaused = true;
          updatePlayPauseButton();
        } else if (ev.data === YT.PlayerState.ENDED) {
          handleSongEnded();
        }
      },
      onError: () => {
        if (!state || !state.current) return;
        $("open-yt-link").href = `https://www.youtube.com/watch?v=${state.current.video_id}`;
        $("stage-error").hidden = false;
      },
    },
  });
};

function updatePlayPauseButton() {
  $("play-pause-icon").textContent = isPaused ? "▶" : "⏸";
  $("play-pause-label").textContent = isPaused ? "Retomar" : "Pausar";
}

function syncPlayerToState() {
  const cur = state?.current || null;
  if (!cur) {
    loadedSongId = null;
    $("stage-empty").hidden = false;
    $("stage-error").hidden = true;
    if (ytReady && ytPlayer && typeof ytPlayer.stopVideo === "function") {
      try {
        ytPlayer.stopVideo();
      } catch (_) {}
    }
    return;
  }

  $("stage-empty").hidden = true;
  if (loadedSongId !== cur.id) {
    loadedSongId = cur.id;
    advancingSongId = null;
    $("stage-error").hidden = true;
    if (ytReady && ytPlayer && typeof ytPlayer.loadVideoById === "function") {
      ytPlayer.loadVideoById(cur.video_id);
      isPaused = false;
      updatePlayPauseButton();
    }
  }
}

async function handleSongEnded() {
  const cur = state?.current;
  if (!cur || advancingSongId === cur.id) return;
  advancingSongId = cur.id;

  // Mostra banner rápido com a nota final antes de ir para a próxima
  if (cur.average !== null && cur.average !== undefined) {
    $("score-banner-value").textContent = Number(cur.average).toFixed(1);
    $("score-banner-singer").textContent = `🎤 ${cur.submitted_by_name}`;
    $("score-banner").hidden = false;
    await new Promise((r) => setTimeout(r, 3200));
    $("score-banner").hidden = true;
  }

  await apiPost("/api/host/next", { current_id: cur.id });
}

/* ===== RENDERIZAÇÃO DO PAINEL ===== */
function renderState(nextState) {
  state = nextState;

  // QR Code URL
  if (state.mobile_url) {
    $("qr-url").textContent = state.mobile_url.replace(/^https?:\/\//, "");
  }

  // Música atual
  const cur = state.current;
  if (cur) {
    $("live-dot").classList.add("active");
    $("now-title").textContent = cur.title;
    $("now-sub").textContent = `${cur.channel || "YouTube"} • ${cur.duration_str || "--:--"}`;
    $("stage-singer").hidden = false;
    $("stage-singer-name").textContent = cur.submitted_by_name;

    if (cur.average !== null && cur.average !== undefined) {
      $("current-score").textContent = Number(cur.average).toFixed(1);
      $("score-meter-fill").style.width = `${Math.min(100, Math.max(0, (cur.average / 10) * 100))}%`;
      $("vote-count").textContent = `${cur.vote_count} ${cur.vote_count === 1 ? "voto" : "votos"}`;
    } else {
      $("current-score").textContent = "--";
      $("score-meter-fill").style.width = "0%";
      $("vote-count").textContent = "Aguardando votos...";
    }
    $("score-singer").textContent = `🎤 ${cur.submitted_by_name}`;
  } else {
    $("live-dot").classList.remove("active");
    $("now-title").textContent = "Aguardando próxima música...";
    $("now-sub").textContent = "Escaneie o QR Code no celular para escolher uma música";
    $("stage-singer").hidden = true;
    $("current-score").textContent = "--";
    $("score-meter-fill").style.width = "0%";
    $("vote-count").textContent = "Sem votos ainda";
    $("score-singer").textContent = "Ninguém cantando";
  }

  syncPlayerToState();
  renderQueue();
  renderHistory();
}

function renderQueue() {
  const queue = state?.queue || [];
  $("queue-count").textContent = `${queue.length} na fila`;
  const container = $("queue-list");

  if (!queue.length) {
    container.innerHTML = `<div class="empty-small">Fila vazia — envie músicas pelo celular!</div>`;
    return;
  }

  container.innerHTML = queue
    .map(
      (item, idx) => `
      <div class="queue-item" data-id="${escapeHtml(item.id)}">
        <div class="queue-pos">${idx + 1}</div>
        <div class="queue-info">
          <span class="queue-title" title="${escapeHtml(item.title)}">${escapeHtml(item.title)}</span>
          <span class="queue-sep">/</span>
          <span class="queue-meta">${escapeHtml(item.duration_str || "--:--")}</span>
          <span class="queue-sep">/</span>
          <span class="queue-singer">${escapeHtml(item.submitted_by_name)}</span>
        </div>
        <div class="queue-actions">
          <button class="q-btn" data-action="up" title="Subir na fila" ${idx === 0 ? "disabled" : ""}>▲</button>
          <button class="q-btn" data-action="down" title="Descer na fila" ${idx === queue.length - 1 ? "disabled" : ""}>▼</button>
          <button class="q-btn" data-action="play" title="Tocar agora">▶</button>
          <button class="q-btn danger" data-action="remove" title="Remover da fila">✕</button>
        </div>
      </div>`
    )
    .join("");
}

function renderHistory() {
  const container = $("history-list");

  if (activeHistoryTab === "ranking") {
    const ranking = state?.ranking || [];
    if (!ranking.length) {
      container.innerHTML = `<div class="empty-small">Ainda não há notas registradas no ranking.</div>`;
      return;
    }
    const medals = ["🥇", "🥈", "🥉"];
    container.innerHTML = ranking
      .map(
        (r, i) => `
        <div class="history-item">
          <div class="history-info">
            <div class="history-singer">${medals[i] || `#${i + 1}`} ${escapeHtml(r.name)}</div>
            <div class="history-song">${r.songs} ${r.songs === 1 ? "música" : "músicas"} • Melhor: ${Number(r.best).toFixed(1)}</div>
          </div>
          <div class="history-score">${Number(r.average).toFixed(1)}</div>
        </div>`
      )
      .join("");
    return;
  }

  const history = state?.history || [];
  if (!history.length) {
    container.innerHTML = `<div class="empty-small">Nenhuma música finalizada ainda.</div>`;
    return;
  }

  container.innerHTML = history
    .map((h) => {
      const hasScore = h.average !== null && h.average !== undefined;
      return `
      <div class="history-item">
        <div class="history-info">
          <div class="history-singer">🎤 ${escapeHtml(h.submitted_by_name)}</div>
          <div class="history-song" title="${escapeHtml(h.title)}">${escapeHtml(h.title)}</div>
        </div>
        <div class="history-score ${hasScore ? "" : "no-votes"}">
          ${hasScore ? Number(h.average).toFixed(1) : "—"}
        </div>
      </div>`;
    })
    .join("");
}

/* ===== EVENTOS DOS CONTROLES DO HOST ===== */
$("btn-play-pause").addEventListener("click", () => {
  if (!ytReady || !ytPlayer || !state?.current) return;
  const st = ytPlayer.getPlayerState();
  if (st === YT.PlayerState.PLAYING) {
    ytPlayer.pauseVideo();
  } else {
    ytPlayer.playVideo();
  }
});

$("btn-restart").addEventListener("click", () => {
  if (!ytReady || !ytPlayer || !state?.current) return;
  ytPlayer.seekTo(0, true);
  ytPlayer.playVideo();
});

$("btn-skip").addEventListener("click", async () => {
  if (!state?.current && !(state?.queue?.length)) return;
  await apiPost("/api/host/next", {});
});

$("btn-error-skip").addEventListener("click", async () => {
  await apiPost("/api/host/next", {});
});

$("btn-mute").addEventListener("click", () => {
  if (!ytReady || !ytPlayer) return;
  if (ytPlayer.isMuted()) {
    ytPlayer.unMute();
    isMuted = false;
  } else {
    ytPlayer.mute();
    isMuted = true;
  }
  $("btn-mute").textContent = isMuted ? "🔇" : "🔊";
});

$("btn-fullscreen").addEventListener("click", () => {
  if (!document.fullscreenElement) {
    document.documentElement.requestFullscreen?.();
  } else {
    document.exitFullscreen?.();
  }
});

$("progress-bar").addEventListener("click", (ev) => {
  if (!ytReady || !ytPlayer || !state?.current) return;
  const dur = ytPlayer.getDuration?.() || 0;
  if (dur <= 0) return;
  const rect = ev.currentTarget.getBoundingClientRect();
  const ratio = Math.min(1, Math.max(0, (ev.clientX - rect.left) / rect.width));
  ytPlayer.seekTo(dur * ratio, true);
});

$("queue-list").addEventListener("click", async (ev) => {
  const btn = ev.target.closest(".q-btn");
  if (!btn) return;
  const row = btn.closest(".queue-item");
  const id = row?.dataset.id;
  if (!id) return;
  const action = btn.dataset.action;

  if (action === "up" || action === "down") {
    await apiPost("/api/host/queue/move", { id, direction: action });
  } else if (action === "remove") {
    await apiPost("/api/host/queue/remove", { id });
  } else if (action === "play") {
    await apiPost("/api/host/queue/play-now", { id });
  }
});

$("tab-history").addEventListener("click", () => {
  activeHistoryTab = "history";
  $("tab-history").classList.add("active");
  $("tab-ranking").classList.remove("active");
  renderHistory();
});

$("tab-ranking").addEventListener("click", () => {
  activeHistoryTab = "ranking";
  $("tab-ranking").classList.add("active");
  $("tab-history").classList.remove("active");
  renderHistory();
});

$("btn-clear-history").addEventListener("click", async () => {
  if (!confirm("Limpar todas as médias de votos anteriores?")) return;
  await apiPost("/api/host/clear-history", {});
});

/* ===== MODAL ADICIONAR MÚSICA (HOST) ===== */
$("btn-open-add").addEventListener("click", () => {
  $("add-modal").hidden = false;
  $("host-search-input").focus();
});

$("btn-close-add").addEventListener("click", () => {
  $("add-modal").hidden = true;
});

$("add-modal").addEventListener("click", (ev) => {
  if (ev.target === $("add-modal")) $("add-modal").hidden = true;
});

async function runHostSearch() {
  const q = $("host-search-input").value.trim();
  if (!q) return;
  const box = $("host-results");
  box.innerHTML = `<div class="empty-small">Buscando karaokê no YouTube...</div>`;
  try {
    const res = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
    const data = await res.json();
    const items = data.results || [];
    if (!items.length) {
      box.innerHTML = `<div class="empty-small">Nenhum vídeo encontrado. Tente outro nome ou cole um link do YouTube.</div>`;
      return;
    }
    box.innerHTML = items
      .map(
        (it, i) => `
        <div class="result-row">
          <img src="${escapeHtml(it.thumbnail)}" alt="" />
          <div class="result-info">
            <div class="result-title">${escapeHtml(it.title)}</div>
            <div class="result-sub">${escapeHtml(it.channel)} • ${escapeHtml(it.duration_str)}</div>
          </div>
          <button class="btn btn-primary" data-idx="${i}">+ Fila</button>
        </div>`
      )
      .join("");
    box.querySelectorAll("button[data-idx]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const it = items[Number(btn.dataset.idx)];
        const singer = $("host-singer-input").value.trim() || "Host";
        btn.disabled = true;
        btn.textContent = "✓";
        await apiPost("/api/host/add", { ...it, singer_name: singer });
        $("add-modal").hidden = true;
        $("host-search-input").value = "";
        box.innerHTML = "";
      });
    });
  } catch (err) {
    box.innerHTML = `<div class="empty-small">Erro ao buscar: ${escapeHtml(err.message)}</div>`;
  }
}

$("btn-host-search").addEventListener("click", runHostSearch);
$("host-search-input").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter") runHostSearch();
});

// Barra de progresso do vídeo
setInterval(() => {
  if (!ytReady || !ytPlayer || !state?.current) {
    $("time-current").textContent = "0:00";
    $("time-total").textContent = "0:00";
    $("progress-fill").style.width = "0%";
    return;
  }
  try {
    const cur = ytPlayer.getCurrentTime?.() || 0;
    const dur = ytPlayer.getDuration?.() || 0;
    $("time-current").textContent = fmtSec(cur);
    $("time-total").textContent = fmtSec(dur);
    $("progress-fill").style.width = dur > 0 ? `${Math.min(100, (cur / dur) * 100)}%` : "0%";
  } catch (_) {}
}, 500);

// Atalho Espaço para pausar/retomar (quando não estiver digitando)
document.addEventListener("keydown", (ev) => {
  if (ev.code === "Space" && !["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName)) {
    ev.preventDefault();
    $("btn-play-pause").click();
  }
});

/* ===== CONEXÃO EM TEMPO REAL (SSE) ===== */
async function init() {
  try {
    const res = await fetch("/api/state");
    renderState(await res.json());
  } catch (_) {}

  const connectSSE = () => {
    const es = new EventSource("/api/events");
    es.onmessage = (ev) => {
      try {
        renderState(JSON.parse(ev.data));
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
