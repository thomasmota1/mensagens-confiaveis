import sys

import pika

from conexao import abrir_conexao
from topologia import ASSINATURAS, EXCHANGE, declarar_topologia


def main():
    try:
        with abrir_conexao() as conexao:
            canal = conexao.channel()
            declarar_topologia(canal)

        print(f"Exchange preparada: {EXCHANGE} (topic, durável).")
        for assinatura, (fila, filtro) in ASSINATURAS.items():
            print(f"Assinatura {assinatura}: {fila} <- {filtro}")
        print("Topologia preparada.")
        return 0
    except ValueError as erro:
        print(f"Configuração inválida: {erro}", file=sys.stderr)
        return 2
    except (pika.exceptions.ProbableAuthenticationError,
            pika.exceptions.ProbableAccessDeniedError):
        print("Autenticação ou acesso recusado. Confira usuário e senha.",
              file=sys.stderr)
        return 2
    except pika.exceptions.ChannelClosedByBroker as erro:
        print(f"Preparação recusada pelo broker ({erro.reply_code}): "
              f"{erro.reply_text}", file=sys.stderr)
        return 2
    except pika.exceptions.AMQPError as erro:
        print(f"Falha AMQP ({type(erro).__name__}). "
              "Confira o broker, o endereço e a porta.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
