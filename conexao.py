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
    try:
        conexao = pika.BlockingConnection(criar_parametros())
    except pika.exceptions.IncompatibleProtocolError as erro:
        # Pika 1.3.2 representa a perda de TCP antes do Connection.Start como
        # IncompatibleProtocolError(repr(StreamLostError(...))). Recuperar
        # somente esse caso; incompatibilidade real continua sendo propagada.
        if (len(erro.args) == 1 and isinstance(erro.args[0], str)
                and erro.args[0].startswith("StreamLostError:")):
            raise pika.exceptions.StreamLostError(*erro.args) from erro
        raise
    try:
        yield conexao
    finally:
        if conexao.is_open:
            conexao.close()
