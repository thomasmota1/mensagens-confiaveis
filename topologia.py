PREFIXO = "mensagens-confiaveis"
EXCHANGE = f"{PREFIXO}.avisos"
ASSINATURAS = {
    "A": (f"{PREFIXO}.assinatura.A", "avisos.sd"),
    "B": (f"{PREFIXO}.assinatura.B", "avisos.pdm"),
    "C": (f"{PREFIXO}.assinatura.C", "avisos.*"),
}


def declarar_topologia(canal):
    """Cria os recursos ausentes e reutiliza os que têm as mesmas propriedades."""
    canal.exchange_declare(
        exchange=EXCHANGE,
        exchange_type="topic",
        durable=True,
        auto_delete=False,
    )
    for fila, filtro in ASSINATURAS.values():
        canal.queue_declare(
            queue=fila,
            durable=True,
            exclusive=False,
            auto_delete=False,
        )
        canal.queue_bind(exchange=EXCHANGE, queue=fila, routing_key=filtro)
