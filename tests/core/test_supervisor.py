"""Supervisor dos workers: devolver para a fila, na hora, o que um worker morto tinha pegado."""

import time

import dramatiq
import pytest
from dramatiq.brokers.redis import RedisBroker

from studio import supervisor
from studio.config import settings


@pytest.fixture
def broker():
    b = RedisBroker(url=settings.redis_url)
    b.declare_queue("agents")
    b.flush("agents")
    yield b
    b.flush("agents")
    b.client.zrem("dramatiq:__heartbeats__", b.broker_id)
    b.close()


def _fetch_one(broker) -> None:
    """Um 'worker' pega a mensagem e morre sem confirmar (ack)."""
    broker.enqueue(dramatiq.Message(queue_name="agents", actor_name="agent_task", args=("job",), kwargs={},
                                    options={}))
    consumer = broker.consume("agents", prefetch=1, timeout=1000)
    assert next(consumer) is not None
    assert broker.client.llen("dramatiq:agents") == 0


def test_requeue_now(broker):
    _fetch_one(broker)
    supervisor.requeue_now({broker.broker_id})
    assert broker.client.llen("dramatiq:agents") == 1


def test_requeue_dead_only_touches_dead_workers(broker):
    _fetch_one(broker)
    supervisor.requeue_dead()                       # o worker ainda está "vivo": nada muda
    assert broker.client.llen("dramatiq:agents") == 0
    broker.client.zadd("dramatiq:__heartbeats__", {broker.broker_id: (time.time() - 120) * 1000})
    supervisor.requeue_dead()                       # sem sinal há 2 min: volta para a fila
    assert broker.client.llen("dramatiq:agents") == 1
