import argparse
import json
import sys
import time
import uuid
from datetime import datetime, timezone

import pika

from conexao import abrir_conexao
from topologia import EXCHANGE


TOPICOS = ("avisos.sd", "avisos.pdm")
INTERVALO_TENTATIVAS = 1


def argumentos(argv=None):
    parser = argparse.ArgumentParser(description="Publica avisos com confirmação do RabbitMQ.")
    parser.add_argument("--topico", choices=TOPICOS, required=True)
    parser.add_argument("--mensagem", required=True)
    parser.add_argument("--produtor", default="produtor1")
    parser.add_argument("--tentativas", type=int, default=3,
                        help="Total de tentativas por execução (padrão: %(default)s).")
    args = parser.parse_args(argv)
    if not args.mensagem.strip():
        parser.error("--mensagem deve conter um texto não vazio.")
    if not args.produtor.strip():
        parser.error("--produtor deve conter um nome não vazio.")
    if args.tentativas < 1:
        parser.error("--tentativas deve ser pelo menos 1.")
    return args


def criar_mensagem(topico, conteudo, produtor):
    return {
        "id": str(uuid.uuid4()),
        "topico": topico,
        "conteudo": conteudo,
        "produtor": produtor,
        "criada_em": datetime.now(timezone.utc).isoformat(),
    }


def publicar(mensagem):
    corpo = json.dumps(mensagem, ensure_ascii=False).encode("utf-8")
    propriedades = pika.BasicProperties(
        content_type="application/json",
        content_encoding="utf-8",
        delivery_mode=2,
        message_id=mensagem["id"],
    )
    with abrir_conexao() as conexao:
        canal = conexao.channel()
        canal.confirm_delivery()
        try:
            canal.basic_publish(
                exchange=EXCHANGE,
                routing_key=mensagem["topico"],
                body=corpo,
                mandatory=True,
                properties=propriedades,
            )
        except pika.exceptions.NackError as erro:
            if erro.messages:
                raise pika.exceptions.UnroutableError(erro.messages) from erro
            raise


def falha_temporaria(erro):
    if isinstance(erro, pika.exceptions.ConnectionClosedByBroker):
        return erro.reply_code == 320
    return type(erro) is pika.exceptions.AMQPConnectionError or isinstance(
        erro, (pika.exceptions.StreamLostError,
               pika.exceptions.ConnectionBlockedTimeout,
               pika.exceptions.AMQPHeartbeatTimeout,
               pika.exceptions.NackError)
    )


def publicar_com_tentativas(mensagem, tentativas):
    for tentativa in range(1, tentativas + 1):
        try:
            publicar(mensagem)
        except pika.exceptions.AMQPError as erro:
            if tentativa == tentativas or not falha_temporaria(erro):
                raise
            print(f"Tentativa {tentativa}/{tentativas} do aviso {mensagem['id']} falhou "
                  f"({type(erro).__name__}). Nova tentativa em {INTERVALO_TENTATIVAS} s.",
                  file=sys.stderr)
            time.sleep(INTERVALO_TENTATIVAS)
        else:
            return


def main(argv=None):
    args = argumentos(argv)
    mensagem = criar_mensagem(args.topico, args.mensagem, args.produtor)
    try:
        publicar_com_tentativas(mensagem, args.tentativas)
    except (ValueError, pika.exceptions.IncompatibleProtocolError) as erro:
        print(f"Configuração inválida: {erro}", file=sys.stderr)
        return 2
    except (pika.exceptions.AuthenticationError,
            pika.exceptions.ProbableAuthenticationError,
            pika.exceptions.ProbableAccessDeniedError):
        print("Autenticação ou acesso recusado. Confira usuário e senha.",
              file=sys.stderr)
        return 2
    except pika.exceptions.UnroutableError:
        print(f"Publicação sem rota para o tópico {mensagem['topico']}. "
              "Confira as filas e os vínculos com preparar.py.", file=sys.stderr)
        return 2
    except pika.exceptions.NackError:
        print("O broker enviou uma confirmação negativa para a publicação.", file=sys.stderr)
        return 1
    except pika.exceptions.ConnectionClosedByBroker as erro:
        print(f"Conexão encerrada pelo broker ({erro.reply_code}): {erro.reply_text}.",
              file=sys.stderr)
        return 1 if erro.reply_code == 320 else 2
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
    print("Publicação confirmada pelo broker.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
