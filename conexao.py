import os
from contextlib import contextmanager

import pika


def criar_parametros():
    return pika.ConnectionParameters(
        host=os.getenv("RABBITMQ_HOST", "127.0.0.1"),
        port=int(os.getenv("RABBITMQ_PORT", "5672")),
        credentials=pika.PlainCredentials(
            os.getenv("RABBITMQ_USER", 'sd'),
            os.getenv("RABBITMQ_PASSWORD", 'diego'),
        ),
        heartbeat=30,
        socket_timeout=5,
        stack_timeout=10,
        blocked_connection_timeout=10,
        connection_attempts=1,
    )


@contextmanager
def abrir_conexao():
    conexao = pika.BlockingConnection(criar_parametros())
    try:
        yield conexao
    finally:
        if conexao.is_open:
            conexao.close()
