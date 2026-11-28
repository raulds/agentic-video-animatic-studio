"""Supervisor dos workers: o `studio up` e o `studio worker` sobem o Dramatiq por aqui.

- O Dramatiq roda num grupo de processos próprio, então parar mata tudo de uma vez, inclusive um
  ffmpeg filho que travou.
- Se o Dramatiq cair (um worker morreu, por exemplo), sobe de novo em 2 s.
- A página Workers pede "reiniciar" por uma fila no Redis (`studio:supervisor:<id>:commands`). O
  supervisor mata o grupo com SIGKILL (um worker travado não sai com SIGTERM: ele espera a tarefa
  presa terminar), devolve para a fila na hora as mensagens que o worker tinha pegado e sobe outro.
  As tarefas interrompidas recomeçam do zero, sem gastar uma das tentativas.
- Publica `studio:supervisor:<id>` (validade de 15 s) para a página saber que dá para reiniciar.
"""

import json
import logging
import os
import signal
import socket
import subprocess
import sys
import threading
import time

from studio import events, worker_status
from studio.config import settings

log = logging.getLogger("studio.supervisor")

PREFIX = "studio:supervisor:"
TTL_S = 15
RESTART_DELAY_S = 2
QUEUES = ("agents", "media.image", "media.audio", "render", "series")


def stop_on_sigterm() -> None:
    """SIGTERM (ex.: `kill`, systemd) vira Ctrl+C: o `studio up` sai pelo mesmo caminho e mata o worker."""
    def handler(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, handler)


def supervisor_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


def commands_key(sid: str) -> str:
    return f"{PREFIX}{sid}:commands"


def read_all() -> list[dict]:
    """Supervisores vivos (cada `studio up` ou `studio worker` rodando)."""
    r = events._redis()
    out = []
    for key in r.scan_iter(match=PREFIX + "*", count=100):
        if key.endswith(":commands"):
            continue
        if raw := r.get(key):
            try:
                out.append(json.loads(raw))
            except ValueError:
                continue
    return sorted(out, key=lambda s: s["started_at"])


def request_restart(sid: str, reason: str = "") -> None:
    """Pede ao supervisor `sid` que reinicie o worker dele (a API chama isto)."""
    r = events._redis()
    if not r.exists(PREFIX + sid):
        raise LookupError("Este supervisor não está mais rodando.")
    r.rpush(commands_key(sid), json.dumps({"cmd": "restart", "reason": reason, "at": time.time()}))
    r.expire(commands_key(sid), 300)


def requeue_dead() -> None:
    """Na subida: devolve já para a fila o que workers mortos há mais de 1 minuto tinham pegado (por
    exemplo, depois de um `pkill` ou de o computador desligar). Workers vivos não são tocados."""
    requeue_now(set(), force=True)


def requeue_now(broker_ids: set[str], force: bool = False) -> None:
    """Devolve para a fila, já, as mensagens pegas pelos workers mortos.

    Usa a manutenção do próprio Dramatiq: marca os workers como mortos (último sinal de vida = 0) e
    força a manutenção em cada fila. Sem isso, elas voltam sozinhas só depois de 1 a 5 minutos.
    Só chame depois que o processo morreu: um worker vivo regrava o sinal de vida a cada comando.
    """
    if not broker_ids and not force:
        return
    from dramatiq.brokers.redis import MAINTENANCE_SCALE, RedisBroker

    broker = RedisBroker(url=settings.redis_url, maintenance_chance=MAINTENANCE_SCALE)
    try:
        if broker_ids:
            broker.client.zadd("dramatiq:__heartbeats__", dict.fromkeys(broker_ids, 0))
        for queue in QUEUES:
            for name in (queue, f"{queue}.DQ"):
                broker.do_qsize(name)
        broker.client.zrem("dramatiq:__heartbeats__", broker.broker_id)
    finally:
        broker.close()


class Supervisor:
    def __init__(self, threads: int) -> None:
        self.threads = threads
        self.id = supervisor_id()
        self.proc: subprocess.Popen | None = None
        self.stopping = threading.Event()
        self.started_at = time.time()
        self.worker_started_at: float | None = None
        self.restarts = 0
        self.last_restart: dict | None = None
        self.thread: threading.Thread | None = None

    # ------------------------------------------------------------------ processo

    def command(self) -> list[str]:
        return [sys.executable, "-m", "dramatiq", "studio.tasks", "--processes", "1", "--threads", str(self.threads)]

    def start_worker(self) -> None:
        env = {**os.environ, "STUDIO_SUPERVISOR": self.id}
        self.proc = subprocess.Popen(self.command(), env=env, start_new_session=True)
        self.worker_started_at = time.time()

    def kill_group(self, sig: signal.Signals = signal.SIGKILL, wait_s: float = 10) -> None:
        """Mata o Dramatiq e tudo o que ele abriu (threads, ffmpeg), pelo grupo de processos."""
        if self.proc is None:
            return
        try:
            os.killpg(self.proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            self.proc.wait(timeout=wait_s)
        except subprocess.TimeoutExpired:
            if sig != signal.SIGKILL:
                self.kill_group(signal.SIGKILL)

    def stop(self) -> None:
        """Saída do `studio up`: pede para parar (SIGTERM) e, se não parar em 10 s, mata."""
        self.stopping.set()
        if self.proc and self.proc.poll() is None:
            log.info("Parando o worker...")
            self.kill_group(signal.SIGTERM, wait_s=10)
        self.kill_group(signal.SIGKILL, wait_s=5)     # sobras no grupo (um ffmpeg órfão, por exemplo)
        self._forget(events._redis)
        if self.thread:
            self.thread.join(timeout=5)

    def restart(self, reason: str) -> None:
        mine = [w for w in self._statuses() if w.get("supervisor") == self.id]
        log.warning("Reiniciando o worker (%s)...", reason)
        self.kill_group(signal.SIGKILL)
        try:
            requeue_now({w["broker_id"] for w in mine if w.get("broker_id")})
            r = events._redis()
            for w in mine:
                r.delete(worker_status.PREFIX + w["id"])
        except Exception:
            log.warning("não consegui devolver as mensagens para a fila agora; o Dramatiq devolve em alguns "
                        "minutos", exc_info=True)
        if self.stopping.is_set():
            return
        self.start_worker()
        self.restarts += 1
        self.last_restart = {"at": time.time(), "reason": reason,
                             "interrupted": [t.get("actor", "") for w in mine for t in w.get("current", [])]}

    # ------------------------------------------------------------------ laço

    def run_in_background(self) -> None:
        try:
            requeue_dead()
        except Exception:
            log.warning("não consegui devolver à fila as mensagens de workers mortos", exc_info=True)
        self.start_worker()
        self.thread = threading.Thread(target=self._loop, name="studio-supervisor", daemon=True)
        self.thread.start()

    def wait(self) -> int:
        """Para o `studio worker`: fica até Ctrl+C."""
        try:
            while self.thread and self.thread.is_alive():
                self.thread.join(timeout=1)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()
        return 0

    def _loop(self) -> None:
        r = None
        while not self.stopping.is_set():
            try:
                r = r or events._redis()
                self._publish(r)
                item = r.blpop([commands_key(self.id)], timeout=1)
                if item and not self.stopping.is_set():
                    cmd = json.loads(item[1])
                    if cmd.get("cmd") == "restart":
                        self.restart(cmd.get("reason") or "pedido pela página Workers")
            except Exception:
                log.warning("supervisor sem Redis; tento de novo", exc_info=True)
                r = None
                self.stopping.wait(1)
            if self.proc and self.proc.poll() is not None and not self.stopping.is_set():
                code = self.proc.returncode
                log.warning("O worker parou sozinho (código %s). Subindo de novo em %s s...", code, RESTART_DELAY_S)
                self.stopping.wait(RESTART_DELAY_S)
                if not self.stopping.is_set():
                    self.restart(f"o worker parou sozinho (código {code})")

    def _statuses(self) -> list[dict]:
        try:
            return worker_status.read_all()
        except Exception:
            return []

    def _publish(self, r) -> None:
        r.set(PREFIX + self.id, json.dumps({
            "id": self.id, "host": socket.gethostname(), "pid": os.getpid(), "started_at": self.started_at,
            "worker_pid": self.proc.pid if self.proc else None, "worker_started_at": self.worker_started_at,
            "restarts": self.restarts, "last_restart": self.last_restart, "threads": self.threads,
        }), ex=TTL_S)

    def _forget(self, redis_factory) -> None:
        try:
            r = redis_factory()
            r.delete(PREFIX + self.id, commands_key(self.id))
        except Exception:
            pass
