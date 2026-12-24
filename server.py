#!/usr/bin/env python3
"""Servidor LAN do Karaokê da Família.

Sem dependências extras além da biblioteca padrão do Python 3 e yt-dlp (opcional
para busca automática no YouTube; colar link funciona mesmo sem yt-dlp).
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import queue
import re
import socket
import sys
import threading
import time
import urllib.parse
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from qr import generate_qr_svg

try:
    import yt_dlp  # type: ignore
except ImportError:
    yt_dlp = None

# Garante tipos MIME corretos no Windows (onde o registro às vezes mapeia .js como text/plain)
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("application/json", ".json")

IS_FROZEN = bool(getattr(sys, "frozen", False))
if IS_FROZEN:
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    APP_DIR = Path(sys.executable).resolve().parent
else:
    BUNDLE_DIR = Path(__file__).resolve().parent
    APP_DIR = BUNDLE_DIR

BASE_DIR = APP_DIR
STATIC_DIR = BUNDLE_DIR / "static"
DATA_DIR = APP_DIR / "data"
STATE_FILE = DATA_DIR / "state.json"


def resolve_writable_data_dir(preferred: Path = DATA_DIR) -> Path:
    """Usa data/ ao lado do executável; faz fallback para a pasta do usuário se não for gravável."""
    try:
        preferred.mkdir(parents=True, exist_ok=True)
        probe = preferred / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return preferred
    except OSError:
        fallback = Path.home() / ".karaoke-familiar" / "data"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback

YOUTUBE_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.|m\.|music\.)?"
    r"(?:youtube\.com/(?:watch\?(?:[^&\s]*&)*v=|embed/|shorts/|live/)|youtu\.be/)"
    r"([A-Za-z0-9_-]{11})"
)


def detect_lan_ip() -> str:
    """Detecta o IP local na rede Wi-Fi/LAN."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        sock.close()
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return "127.0.0.1"


def format_duration(seconds: Any) -> str:
    if seconds is None:
        return "--:--"
    try:
        total = int(float(seconds))
    except (TypeError, ValueError):
        return "--:--"
    if total <= 0:
        return "--:--"
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def normalize_ip(raw_ip: str) -> str:
    ip = (raw_ip or "").strip()
    if ip.startswith("::ffff:"):
        ip = ip[7:]
    return ip or "unknown"


def extract_youtube_id(text: str) -> str | None:
    match = YOUTUBE_URL_RE.search(text.strip())
    if match:
        return match.group(1)
    return None


def search_youtube_karaoke(query: str) -> list[dict[str, Any]]:
    """Busca vídeos de karaokê no YouTube via yt-dlp ou extrai dados de um link colado."""
    cleaned = query.strip()
    if not cleaned:
        return []

    direct_id = extract_youtube_id(cleaned)
    if direct_id:
        title = f"Vídeo do YouTube ({direct_id})"
        channel = "YouTube"
        duration = None
        if yt_dlp is not None:
            try:
                opts = {
                    "quiet": True,
                    "no_warnings": True,
                    "skip_download": True,
                    "extract_flat": True,
                    "noplaylist": True,
                }
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(
                        f"https://www.youtube.com/watch?v={direct_id}", download=False
                    )
                if isinstance(info, dict):
                    title = info.get("title") or title
                    channel = info.get("channel") or info.get("uploader") or channel
                    duration = info.get("duration")
            except Exception:
                pass
        return [
            {
                "video_id": direct_id,
                "title": title,
                "channel": channel,
                "duration": duration,
                "duration_str": format_duration(duration),
                "thumbnail": f"https://i.ytimg.com/vi/{direct_id}/mqdefault.jpg",
                "is_direct_link": True,
            }
        ]

    if yt_dlp is None:
        return []

    search_term = cleaned
    lower = cleaned.lower()
    if "karaoke" not in lower and "karaokê" not in lower:
        search_term = f"{cleaned} karaoke"

    opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "noplaylist": True,
        "skip_download": True,
    }
    results: list[dict[str, Any]] = []
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch6:{search_term}", download=False)
    entries = (info or {}).get("entries") or []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        vid = entry.get("id")
        if not vid or len(str(vid)) != 11:
            continue
        duration = entry.get("duration")
        results.append(
            {
                "video_id": str(vid),
                "title": entry.get("title") or "Sem título",
                "channel": entry.get("channel") or entry.get("uploader") or "YouTube",
                "duration": duration,
                "duration_str": format_duration(duration),
                "thumbnail": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
                "is_direct_link": False,
            }
        )
        if len(results) >= 5:
            break
    return results


class KaraokeStore:
    """Estado central em memória com persistência em JSON e broadcast SSE."""

    def __init__(self, lan_url: str, data_dir: Path | None = None) -> None:
        self.lan_url = lan_url
        self.data_dir = resolve_writable_data_dir(data_dir or DATA_DIR)
        self.state_file = self.data_dir / "state.json"
        self._lock = threading.RLock()
        self._subscribers: set[queue.Queue[str]] = set()
        self.users: dict[str, dict[str, Any]] = {}
        self.current: dict[str, Any] | None = None
        self.queue: list[dict[str, Any]] = []
        self.history: list[dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if not self.state_file.exists():
            return
        try:
            raw = json.loads(self.state_file.read_text(encoding="utf-8"))
            self.users = raw.get("users", {})
            self.current = raw.get("current")
            self.queue = raw.get("queue", [])
            self.history = raw.get("history", [])
        except Exception:
            pass

    def _save_locked(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        payload = {
            "users": self.users,
            "current": self.current,
            "queue": self.queue,
            "history": self.history,
        }
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.state_file)

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=32)
        with self._lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[str]) -> None:
        with self._lock:
            self._subscribers.discard(q)

    def _broadcast_locked(self) -> None:
        data = json.dumps(self.public_state_locked(), ensure_ascii=False)
        dead: list[queue.Queue[str]] = []
        for q in list(self._subscribers):
            try:
                q.put_nowait(data)
            except queue.Full:
                dead.append(q)
        for q in dead:
            self._subscribers.discard(q)

    def _score_summary(self, votes: dict[str, float]) -> tuple[float | None, int]:
        if not votes:
            return None, 0
        vals = list(votes.values())
        return round(sum(vals) / len(vals), 1), len(vals)

    def _compute_ranking_locked(self) -> list[dict[str, Any]]:
        by_singer: dict[str, dict[str, Any]] = {}
        for item in self.history:
            avg = item.get("average")
            if avg is None:
                continue
            key = item.get("submitted_by_ip") or item.get("submitted_by_name") or "Anônimo"
            name = item.get("submitted_by_name") or "Anônimo"
            entry = by_singer.setdefault(
                key,
                {"name": name, "scores": [], "songs": 0},
            )
            entry["name"] = name
            entry["scores"].append(float(avg))
            entry["songs"] += 1

        ranking = []
        for entry in by_singer.values():
            scores = entry["scores"]
            ranking.append(
                {
                    "name": entry["name"],
                    "average": round(sum(scores) / len(scores), 1),
                    "best": round(max(scores), 1),
                    "songs": entry["songs"],
                }
            )
        ranking.sort(key=lambda r: (-r["average"], -r["best"], -r["songs"], r["name"].lower()))
        return ranking

    def public_state_locked(self, client_ip: str | None = None) -> dict[str, Any]:
        current_view = None
        if self.current:
            votes = self.current.get("votes") or {}
            avg, count = self._score_summary(votes)
            current_view = {
                "id": self.current["id"],
                "video_id": self.current["video_id"],
                "title": self.current["title"],
                "channel": self.current.get("channel", ""),
                "duration": self.current.get("duration"),
                "duration_str": self.current.get("duration_str", "--:--"),
                "thumbnail": self.current.get("thumbnail", ""),
                "submitted_by_name": self.current.get("submitted_by_name", "Anônimo"),
                "average": avg,
                "vote_count": count,
                "started_at": self.current.get("started_at"),
            }
            if client_ip is not None:
                current_view["my_vote"] = votes.get(client_ip)

        queue_view = [
            {
                "id": item["id"],
                "video_id": item["video_id"],
                "title": item["title"],
                "channel": item.get("channel", ""),
                "duration": item.get("duration"),
                "duration_str": item.get("duration_str", "--:--"),
                "thumbnail": item.get("thumbnail", ""),
                "submitted_by_name": item.get("submitted_by_name", "Anônimo"),
            }
            for item in self.queue
        ]

        state: dict[str, Any] = {
            "mobile_url": f"{self.lan_url}/mobile",
            "search_enabled": yt_dlp is not None,
            "current": current_view,
            "queue": queue_view,
            "history": self.history[:30],
            "ranking": self._compute_ranking_locked(),
            "registered_count": len(self.users),
        }
        if client_ip is not None:
            user = self.users.get(client_ip)
            state["me"] = {
                "ip": client_ip,
                "registered": user is not None,
                "name": user["name"] if user else None,
            }
        return state

    def get_state(self, client_ip: str | None = None) -> dict[str, Any]:
        with self._lock:
            return self.public_state_locked(client_ip)

    def register_user(self, ip: str, name: str) -> dict[str, Any]:
        clean_name = " ".join(name.strip().split())[:28]
        if not clean_name:
            raise ValueError("Digite um nome válido.")
        with self._lock:
            self.users[ip] = {
                "name": clean_name,
                "registered_at": time.time(),
            }
            # Atualiza nome em músicas ainda na fila ou tocando do mesmo IP
            if self.current and self.current.get("submitted_by_ip") == ip:
                self.current["submitted_by_name"] = clean_name
            for item in self.queue:
                if item.get("submitted_by_ip") == ip:
                    item["submitted_by_name"] = clean_name
            self._save_locked()
            self._broadcast_locked()
            return self.public_state_locked(ip)

    def add_song(
        self,
        *,
        video_id: str,
        title: str,
        channel: str,
        duration: Any,
        duration_str: str | None,
        thumbnail: str | None,
        ip: str,
        override_name: str | None = None,
    ) -> dict[str, Any]:
        vid = video_id.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
            raise ValueError("ID de vídeo do YouTube inválido.")

        with self._lock:
            user = self.users.get(ip)
            singer_name = (override_name or "").strip() or (user["name"] if user else None)
            if not singer_name:
                raise PermissionError("Cadastre seu nome antes de enviar uma música.")

            song = {
                "id": uuid.uuid4().hex[:10],
                "video_id": vid,
                "title": (title or f"Vídeo ({vid})").strip()[:120],
                "channel": (channel or "YouTube").strip()[:60],
                "duration": duration,
                "duration_str": duration_str or format_duration(duration),
                "thumbnail": thumbnail or f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
                "submitted_by_ip": ip,
                "submitted_by_name": singer_name[:28],
            }

            position = 0
            if self.current is None:
                song["votes"] = {}
                song["started_at"] = time.time()
                self.current = song
                position = 0
            else:
                self.queue.append(song)
                position = len(self.queue)

            self._save_locked()
            self._broadcast_locked()
            return {
                "added": song,
                "position": position,
                "state": self.public_state_locked(ip),
            }

    def cast_vote(self, ip: str, score: float) -> dict[str, Any]:
        if score < 0 or score > 10:
            raise ValueError("A nota deve ser entre 0 e 10.")
        rounded = round(float(score) * 2) / 2  # permite inteiros ou meios pontos
        with self._lock:
            if ip not in self.users:
                raise PermissionError("Cadastre seu nome antes de votar.")
            if self.current is None:
                raise ValueError("Nenhuma música tocando no momento.")
            votes = self.current.setdefault("votes", {})
            votes[ip] = rounded
            self._save_locked()
            self._broadcast_locked()
            return self.public_state_locked(ip)

    def _archive_current_locked(self) -> dict[str, Any] | None:
        if not self.current:
            return None
        votes = self.current.get("votes") or {}
        avg, count = self._score_summary(votes)
        record = {
            "id": self.current["id"],
            "video_id": self.current["video_id"],
            "title": self.current["title"],
            "duration_str": self.current.get("duration_str", "--:--"),
            "submitted_by_ip": self.current.get("submitted_by_ip", ""),
            "submitted_by_name": self.current.get("submitted_by_name", "Anônimo"),
            "average": avg,
            "vote_count": count,
            "played_at": time.time(),
        }
        self.history.insert(0, record)
        self.history = self.history[:50]
        return record

    def next_song(self, expected_current_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            if expected_current_id and self.current and self.current["id"] != expected_current_id:
                return {"archived": None, "state": self.public_state_locked()}
            archived = self._archive_current_locked()
            if self.queue:
                nxt = self.queue.pop(0)
                nxt["votes"] = {}
                nxt["started_at"] = time.time()
                self.current = nxt
            else:
                self.current = None
            self._save_locked()
            self._broadcast_locked()
            return {"archived": archived, "state": self.public_state_locked()}

    def move_queue_item(self, item_id: str, direction: str) -> dict[str, Any]:
        with self._lock:
            idx = next((i for i, s in enumerate(self.queue) if s["id"] == item_id), -1)
            if idx == -1:
                return self.public_state_locked()
            if direction == "up" and idx > 0:
                self.queue[idx - 1], self.queue[idx] = self.queue[idx], self.queue[idx - 1]
            elif direction == "down" and idx < len(self.queue) - 1:
                self.queue[idx + 1], self.queue[idx] = self.queue[idx], self.queue[idx + 1]
            self._save_locked()
            self._broadcast_locked()
            return self.public_state_locked()

    def remove_queue_item(self, item_id: str) -> dict[str, Any]:
        with self._lock:
            self.queue = [s for s in self.queue if s["id"] != item_id]
            self._save_locked()
            self._broadcast_locked()
            return self.public_state_locked()

    def play_now_from_queue(self, item_id: str) -> dict[str, Any]:
        with self._lock:
            idx = next((i for i, s in enumerate(self.queue) if s["id"] == item_id), -1)
            if idx == -1:
                return self.public_state_locked()
            self._archive_current_locked()
            chosen = self.queue.pop(idx)
            chosen["votes"] = {}
            chosen["started_at"] = time.time()
            self.current = chosen
            self._save_locked()
            self._broadcast_locked()
            return self.public_state_locked()

    def clear_history(self) -> dict[str, Any]:
        with self._lock:
            self.history = []
            self._save_locked()
            self._broadcast_locked()
            return self.public_state_locked()


def make_handler(store: KaraokeStore, qr_svg_bytes: bytes):
    class KaraokeHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            # Log enxuto no terminal
            if os.environ.get("KARAOKE_VERBOSE") == "1":
                super().log_message(format, *args)

        def _client_ip(self) -> str:
            forwarded = self.headers.get("X-Forwarded-For")
            if forwarded:
                return normalize_ip(forwarded.split(",")[0])
            return normalize_ip(self.client_address[0])

        def _send_bytes(
            self,
            body: bytes,
            content_type: str,
            status: int = HTTPStatus.OK,
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self._send_bytes(body, "application/json; charset=utf-8", status)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(min(length, 256 * 1024))
            return json.loads(raw.decode("utf-8"))

        def _serve_file(self, path: Path) -> None:
            if not path.exists() or not path.is_file():
                self._send_json({"error": "Arquivo não encontrado"}, HTTPStatus.NOT_FOUND)
                return
            mime, _ = mimetypes.guess_type(str(path))
            ctype = mime or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype = f"{ctype}; charset=utf-8"
            self._send_bytes(path.read_bytes(), ctype)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if path == "/" or path == "/panel":
                self._serve_file(STATIC_DIR / "panel.html")
                return

            if path == "/mobile":
                self._serve_file(STATIC_DIR / "mobile.html")
                return

            if path.startswith("/static/"):
                rel = path[len("/static/") :]
                target = (STATIC_DIR / rel).resolve()
                if STATIC_DIR.resolve() not in target.parents and target != STATIC_DIR.resolve():
                    self._send_json({"error": "Forbidden"}, HTTPStatus.FORBIDDEN)
                    return
                self._serve_file(target)
                return

            if path == "/api/qr.svg":
                self._send_bytes(qr_svg_bytes, "image/svg+xml; charset=utf-8")
                return

            if path == "/api/state":
                self._send_json(store.get_state(self._client_ip()))
                return

            if path == "/api/search":
                q = (qs.get("q") or [""])[0]
                try:
                    results = search_youtube_karaoke(q)
                    self._send_json({"results": results, "search_enabled": yt_dlp is not None})
                except Exception as exc:
                    self._send_json({"error": f"Erro ao buscar no YouTube: {exc}", "results": []}, HTTPStatus.OK)
                return

            if path == "/api/events":
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()

                sub = store.subscribe()
                try:
                    initial = json.dumps(store.get_state(), ensure_ascii=False)
                    self.wfile.write(f"data: {initial}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    while True:
                        try:
                            payload = sub.get(timeout=20)
                            self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
                            self.wfile.flush()
                        except queue.Empty:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    store.unsubscribe(sub)
                return

            self._send_json({"error": "Rota não encontrada"}, HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            ip = self._client_ip()

            try:
                body = self._read_json()
            except Exception:
                self._send_json({"error": "JSON inválido"}, HTTPStatus.BAD_REQUEST)
                return

            try:
                if path == "/api/register":
                    state = store.register_user(ip, str(body.get("name", "")))
                    self._send_json(state)
                    return

                if path == "/api/queue/add":
                    result = store.add_song(
                        video_id=str(body.get("video_id", "")),
                        title=str(body.get("title", "")),
                        channel=str(body.get("channel", "")),
                        duration=body.get("duration"),
                        duration_str=body.get("duration_str"),
                        thumbnail=body.get("thumbnail"),
                        ip=ip,
                    )
                    self._send_json(result)
                    return

                if path == "/api/vote":
                    score = float(body.get("score"))
                    state = store.cast_vote(ip, score)
                    self._send_json(state)
                    return

                if path == "/api/host/next":
                    res = store.next_song(body.get("current_id"))
                    self._send_json(res)
                    return

                if path == "/api/host/queue/move":
                    state = store.move_queue_item(
                        str(body.get("id", "")), str(body.get("direction", ""))
                    )
                    self._send_json(state)
                    return

                if path == "/api/host/queue/remove":
                    state = store.remove_queue_item(str(body.get("id", "")))
                    self._send_json(state)
                    return

                if path == "/api/host/queue/play-now":
                    state = store.play_now_from_queue(str(body.get("id", "")))
                    self._send_json(state)
                    return

                if path == "/api/host/clear-history":
                    state = store.clear_history()
                    self._send_json(state)
                    return

                if path == "/api/host/add":
                    singer = str(body.get("singer_name", "")).strip() or "Host"
                    result = store.add_song(
                        video_id=str(body.get("video_id", "")),
                        title=str(body.get("title", "")),
                        channel=str(body.get("channel", "")),
                        duration=body.get("duration"),
                        duration_str=body.get("duration_str"),
                        thumbnail=body.get("thumbnail"),
                        ip=ip,
                        override_name=singer,
                    )
                    self._send_json(result)
                    return

                self._send_json({"error": "Rota não encontrada"}, HTTPStatus.NOT_FOUND)
            except PermissionError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.FORBIDDEN)
            except (ValueError, TypeError) as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json({"error": f"Erro interno: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    return KaraokeHandler


def _bind_server(host: str, requested_port: int | None, handler_cls: type[BaseHTTPRequestHandler]) -> tuple[ThreadingHTTPServer, int]:
    """Inicia o servidor na porta pedida; se a padrão (8000) estiver ocupada, tenta a próxima livre."""
    ThreadingHTTPServer.allow_reuse_address = True
    if requested_port is not None:
        return ThreadingHTTPServer((host, requested_port), handler_cls), requested_port

    last_exc: OSError | None = None
    for port in range(8000, 8021):
        try:
            return ThreadingHTTPServer((host, port), handler_cls), port
        except OSError as exc:
            last_exc = exc
    raise last_exc or OSError("Nenhuma porta disponível entre 8000 e 8020.")


def _pause_if_frozen() -> None:
    if IS_FROZEN and sys.stdin and sys.stdin.isatty():
        try:
            input("\nPressione Enter para fechar...")
        except (EOFError, KeyboardInterrupt):
            pass


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="Servidor LAN de Karaokê")
    parser.add_argument("--host", default="0.0.0.0", help="Endereço de bind (padrão: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=None, help="Porta HTTP (padrão: 8000)")
    parser.add_argument("--ip", default="", help="IP LAN manual para o QR Code (opcional)")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Não abrir o navegador automaticamente ao iniciar",
    )
    args = parser.parse_args()

    lan_ip = args.ip.strip() or detect_lan_ip()

    # Placeholder criado depois de descobrir a porta real (caso 8000 esteja ocupada)
    store = KaraokeStore(lan_url="")
    qr_holder: dict[str, bytes] = {"svg": b""}

    class DynamicHandler(make_handler(store, b"")):
        def do_GET(self) -> None:
            if urllib.parse.urlsplit(self.path).path == "/api/qr.svg":
                self._send_bytes(qr_holder["svg"], "image/svg+xml; charset=utf-8")
                return
            super().do_GET()

    try:
        server, actual_port = _bind_server(args.host, args.port, DynamicHandler)
    except OSError as exc:
        print(f"Erro ao iniciar o servidor na porta {args.port or 8000}: {exc}")
        _pause_if_frozen()
        sys.exit(1)

    lan_url = f"http://{lan_ip}:{actual_port}"
    mobile_url = f"{lan_url}/mobile"
    local_url = f"http://localhost:{actual_port}"
    store.lan_url = lan_url
    qr_holder["svg"] = generate_qr_svg(mobile_url).encode("utf-8")

    print("=" * 60)
    print("  KARAOKÊ DA FAMÍLIA - SERVIDOR LAN")
    print("=" * 60)
    print(f"  Painel do Notebook : {local_url}")
    print(f"  Acesso na Rede     : {lan_url}")
    print(f"  Celulares (QR Code): {mobile_url}")
    print(f"  Dados da Sessão    : {store.state_file}")
    print(f"  Busca YouTube      : {'ATIVA (yt-dlp)' if yt_dlp else 'SOMENTE LINK (instale yt-dlp para busca)'}")
    print("=" * 60)
    print("  Dica: Se o Firewall do Windows pedir permissão, clique em Permitir")
    print("        para que os celulares na rede Wi-Fi consigam conectar.")
    print("  Pressione Ctrl+C (ou feche esta janela) para encerrar.", flush=True)

    if not args.no_browser:
        def _open_panel() -> None:
            try:
                webbrowser.open(local_url)
            except Exception:
                pass

        timer = threading.Timer(0.6, _open_panel)
        timer.daemon = True
        timer.start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando servidor...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
