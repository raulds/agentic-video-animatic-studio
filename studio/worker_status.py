"""O estado de cada processo worker, para a página Workers.

O Dramatiq só grava "estou vivo" (zset `dramatiq:__heartbeats__`). Este middleware grava mais: quantas
threads o processo tem, quais filas ouve, o que cada thread está executando agora (ator, argumentos,
desde quando) e quantas mensagens já processou e quantas falharam. Um JSON vai para
`studio:worker:<host>:<pid>` a cada 5 s e sempre que uma thread pega ou solta uma mensagem, com
validade de 30 s: processo morto some sozinho.
"""

import json
import logging
import os
import socket
import threading
import time

import dramatiq

from studio import events

log = logging.getLogger("studio.worker_status")

PREFIX = "studio:worker:"
INTERVAL_S = 5
TTL_S = 30


def worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


class WorkerStatus(dramatiq.Middleware):
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.current: dict[int, dict] = {}
        self.thread_number: dict[int, int] = {}     # id da thread → 1, 2, 3... (estável)
        self.processed = 0
        self.failed = 0
        self.threads = 0
        self.queues: list[str] = []
        self.started_at = time.time()
        self.stop = threading.Event()
        self.redis = None
        self.broker_id = ""

    # ------------------------------------------------------------------ ciclo de vida do worker

    def after_worker_boot(self, broker, worker) -> None:
        self.broker_id = getattr(broker, "broker_id", "")     # para o supervisor devolver as mensagens à fila
        self.threads = worker.worker_threads
        self.queues = sorted(q for q in (worker.consumer_whitelist or broker.get_declared_queues())
                             if not q.endswith(".DQ"))
        self.started_at = time.time()
        threading.Thread(target=self._loop, name="studio-worker-status", daemon=True).start()

    def before_worker_shutdown(self, broker, worker) -> None:
        self.stop.set()
        try:
            events._redis().delete(PREFIX + worker_id())
        except Exception:
            pass

    # ------------------------------------------------------------------ mensagens

    def before_process_message(self, broker, message) -> None:
        ident = threading.get_ident()
        with self.lock:
            number = self.thread_number.setdefault(ident, len(self.thread_number) + 1)
            self.current[ident] = {
                "thread": number, "actor": message.actor_name, "queue": message.queue_name,
                "args": [str(a)[:80] for a in message.args[:3]],
                "retries": message.options.get("retries", 0), "started_at": time.time(),
            }
        self._publish_quietly()

    def after_process_message(self, broker, message, *, result=None, exception=None) -> None:
        with self.lock:
            self.current.pop(threading.get_ident(), None)
            self.processed += 1
            if exception is not None:
                self.failed += 1
        self._publish_quietly()

    def after_skip_message(self, broker, message) -> None:
        with self.lock:
            self.current.pop(threading.get_ident(), None)

    # ------------------------------------------------------------------ publicação

    def snapshot(self) -> dict:
        with self.lock:
            current = sorted(self.current.values(), key=lambda t: t["thread"])
            return {"id": worker_id(), "host": socket.gethostname(), "pid": os.getpid(), "threads": self.threads,
                    "queues": self.queues, "started_at": self.started_at, "seen_at": time.time(),
                    "processed": self.processed, "failed": self.failed, "current": current,
                    "broker_id": self.broker_id, "supervisor": os.environ.get("STUDIO_SUPERVISOR")}

    def publish(self) -> None:
        self.redis = self.redis or events._redis()
        self.redis.set(PREFIX + worker_id(), json.dumps(self.snapshot()), ex=TTL_S)

    def _publish_quietly(self) -> None:
        """Publica na hora em que uma thread pega ou solta uma mensagem (a página não espera os 5 s)."""
        try:
            self.publish()
        except Exception:
            pass

    def _loop(self) -> None:
        while not self.stop.is_set():
            try:
                self.publish()
            except Exception:
                log.warning("não consegui gravar o estado do worker", exc_info=True)
            self.stop.wait(INTERVAL_S)


def read_all() -> list[dict]:
    """O último estado de cada processo worker vivo (os mortos expiram em 30 s)."""
    r = events._redis()
    out = []
    for key in r.scan_iter(match=PREFIX + "*", count=100):
        if raw := r.get(key):
            try:
                out.append(json.loads(raw))
            except ValueError:
                continue
    return sorted(out, key=lambda w: w["started_at"])
