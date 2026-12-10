import argparse
import json
import sys
import time

import pika

from conexao import abrir_conexao
from topologia import ASSINATURAS


class MensagemInvalida(ValueError):
    pass


class FalhaSimulada(Exception):
    pass


def argumentos(argv=None):
    parser = argparse.ArgumentParser(
        description="Exibe avisos de uma assinatura e confirma cada entrega."
    )
    parser.add_argument("--nome", choices=ASSINATURAS, required=True)
    parser.add_argument("--limite", type=int, default=0,
                        help="Encerra após N ACKs; 0 aguarda continuamente.")
    parser.add_argument("--falhar-antes-ack", action="store_true",
                        help="Encerra após exibir o primeiro aviso e antes do ACK.")
    args = parser.parse_args(argv)
    if args.limite < 0:
        parser.error("--limite deve ser não negativo.")
    return args


def validar_mensagem(corpo, propriedades, topico):
    try:
        mensagem = json.loads(corpo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as erro:
        raise MensagemInvalida("O corpo deve conter JSON válido em UTF-8.") from erro

    campos = ("id", "topico", "conteudo", "produtor", "criada_em")
    if not isinstance(mensagem, dict) or not all(
        isinstance(mensagem.get(campo), str) and mensagem[campo].strip()
        for campo in campos
    ):
        raise MensagemInvalida("O aviso deve conter os cinco campos de texto não vazios.")
    if (mensagem["id"] != getattr(propriedades, "message_id", None)
            or mensagem["topico"] != topico):
        raise MensagemInvalida("ID ou tópico do corpo diverge dos metadados da entrega.")
    return mensagem


def exibir_aviso(nome, mensagem, reentrega):
    print(f"[{nome}] ID: {mensagem['id']} | Tópico: {mensagem['topico']} | "
          f"Produtor: {mensagem['produtor']} | Reentrega: {reentrega}\n"
          f"{mensagem['conteudo']}", flush=True)


def falha_temporaria(erro):
    if isinstance(erro, pika.exceptions.ConnectionClosedByBroker):
        return erro.reply_code == 320
    return type(erro) is pika.exceptions.AMQPConnectionError or isinstance(
        erro, (pika.exceptions.StreamLostError,
               pika.exceptions.ConnectionBlockedTimeout,
               pika.exceptions.AMQPHeartbeatTimeout)
    )


def consumir(nome, limite=0, falhar_antes_ack=False):
    fila, _ = ASSINATURAS[nome]
    confirmadas = 0

    def receber(canal, entrega, propriedades, corpo):
        nonlocal confirmadas
        mensagem = validar_mensagem(corpo, propriedades, entrega.routing_key)
        exibir_aviso(nome, mensagem, entrega.redelivered)
        if falhar_antes_ack:
            raise FalhaSimulada(f"Aviso {mensagem['id']} exibido. Falha simulada antes do ACK.")
        canal.basic_ack(delivery_tag=entrega.delivery_tag)
        confirmadas += 1
        if limite and confirmadas >= limite:
            canal.stop_consuming()

    while True:
        try:
            with abrir_conexao() as conexao:
                canal = conexao.channel()
                canal.basic_qos(prefetch_count=1)
                canal.basic_consume(queue=fila, on_message_callback=receber, auto_ack=False)
                print(f"Consumidor {nome} aguardando avisos na fila {fila}.", flush=True)
                canal.start_consuming()
            return confirmadas
        except pika.exceptions.AMQPError as erro:
            if limite and confirmadas >= limite:
                return confirmadas
            if not falha_temporaria(erro):
                raise
            print(f"Consumidor {nome}: falha AMQP ({type(erro).__name__}). "
                  "Nova tentativa de conexão em 1 s.", file=sys.stderr, flush=True)
            time.sleep(1)


def main(argv=None):
    args = argumentos(argv)
    try:
        confirmadas = consumir(args.nome, args.limite, args.falhar_antes_ack)
    except FalhaSimulada as erro:
        print(str(erro), file=sys.stderr)
        return 3
    except MensagemInvalida as erro:
        print(f"Mensagem inválida: {erro} Cliente encerrado sem ACK para esse aviso; "
              "confira a mensagem na fila antes de reiniciar.", file=sys.stderr)
        return 2
    except (ValueError, pika.exceptions.IncompatibleProtocolError) as erro:
        print(f"Configuração inválida: {erro}", file=sys.stderr)
        return 2
    except (pika.exceptions.AuthenticationError,
            pika.exceptions.ProbableAuthenticationError,
            pika.exceptions.ProbableAccessDeniedError):
        print("Autenticação ou acesso recusado. Confira usuário e senha.",
              file=sys.stderr)
        return 2
    except pika.exceptions.ConnectionClosedByBroker as erro:
        print(f"Conexão recusada pelo broker ({erro.reply_code}): {erro.reply_text}.",
              file=sys.stderr)
        return 2
    except pika.exceptions.ChannelClosedByBroker as erro:
        print(f"Consumo recusado pelo broker ({erro.reply_code}): "
              f"{erro.reply_text}. Confira a fila e as permissões; "
              "prepare as assinaturas com preparar.py.", file=sys.stderr)
        return 2
    except pika.exceptions.AMQPError as erro:
        print(f"Falha AMQP ({type(erro).__name__}). "
              "Confira o broker, o endereço e a porta; "
              "reinicie o consumidor após a recuperação.", file=sys.stderr)
        return 1
    except OSError as erro:
        print(f"Falha ao exibir o aviso ({type(erro).__name__}); "
              "o consumidor foi encerrado.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print(f"Consumidor {args.nome} encerrado.")
        return 0

    print(f"Consumidor {args.nome} encerrado após {confirmadas} ACK(s) enviado(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
