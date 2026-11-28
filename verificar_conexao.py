import sys

import pika

from conexao import abrir_conexao


def main():
    try:
        with abrir_conexao():
            print("Conexão AMQP aberta.")
        print("Conexão AMQP encerrada.")
        return 0
    except ValueError as erro:
        print(f"Configuração inválida: {erro}", file=sys.stderr)
        return 2
    except (pika.exceptions.ProbableAuthenticationError,
            pika.exceptions.ProbableAccessDeniedError):
        print("Autenticação ou acesso recusado. Confira usuário e senha.",
              file=sys.stderr)
        return 2
    except pika.exceptions.AMQPError as erro:
        print(f"Falha AMQP ({type(erro).__name__}). "
              "Confira o broker, o endereço e a porta.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
