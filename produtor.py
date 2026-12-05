import argparse
import json
import sys
import uuid
from datetime import datetime, timezone

import pika

from conexao import abrir_conexao
from topologia import EXCHANGE


TOPICOS = ("avisos.sd", "avisos.pdm")


def argumentos(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topico", choices=TOPICOS, required=True)
    parser.add_argument("--mensagem", required=True)
    parser.add_argument("--produtor", default="produtor1")
    args = parser.parse_args(argv)
    if not args.mensagem.strip():
        parser.error("--mensagem deve conter um texto não vazio.")
    if not args.produtor.strip():
        parser.error("--produtor deve conter um nome não vazio.")
    return args


def criar_mensagem(topico, conteudo, produtor):
    """Gera a identidade e a data uma única vez para este aviso."""
    return {
        "id": str(uuid.uuid4()),
        "topico": topico,
        "conteudo": conteudo,
        "produtor": produtor,
        "criada_em": datetime.now(timezone.utc).isoformat(),
    }


def publicar(mensagem):
    """Envia uma vez, sem confirmação do broker ou reenvio automático."""
    corpo = json.dumps(mensagem, ensure_ascii=False).encode("utf-8")
    with abrir_conexao() as conexao:
        canal = conexao.channel()
        canal.basic_publish(
            exchange=EXCHANGE,
            routing_key=mensagem["topico"],
            body=corpo,
            properties=pika.BasicProperties(
                content_type="application/json",
                content_encoding="utf-8",
                delivery_mode=2,
                message_id=mensagem["id"],
            ),
        )


def main(argv=None):
    args = argumentos(argv)
    mensagem = criar_mensagem(args.topico, args.mensagem, args.produtor)
    try:
        publicar(mensagem)
    except ValueError as erro:
        print(f"Configuração inválida: {erro}", file=sys.stderr)
        return 2
    except (pika.exceptions.ProbableAuthenticationError,
            pika.exceptions.ProbableAccessDeniedError):
        print("Autenticação ou acesso recusado. Confira usuário e senha.",
              file=sys.stderr)
        return 2
    except pika.exceptions.ChannelClosedByBroker as erro:
        print(f"Publicação recusada pelo broker ({erro.reply_code}): "
              f"{erro.reply_text}. Confira a exchange e as permissões; "
              "prepare as assinaturas com preparar.py.", file=sys.stderr)
        return 2
    except pika.exceptions.AMQPError as erro:
        print(f"Falha AMQP ({type(erro).__name__}). "
              "Confira o broker, o endereço e a porta. "
              "O resultado do envio pode ser desconhecido.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Publicação interrompida; o resultado do envio pode ser desconhecido.",
              file=sys.stderr)
        return 130

    print(f"Aviso enviado: {mensagem['id']}")
    print(f"Tópico: {mensagem['topico']}")
    print("Envio sem confirmação do broker.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
