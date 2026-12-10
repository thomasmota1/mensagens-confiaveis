import json
import time
import unittest
import uuid
from unittest.mock import patch

import pika

from conexao import abrir_conexao
from produtor import criar_mensagem, publicar
from topologia import ASSINATURAS, EXCHANGE


class IntegracaoProdutor(unittest.TestCase):
    def test_deteccao_de_publicacao_sem_rota(self):
        exchange = f"{EXCHANGE}.teste.{uuid.uuid4().hex}"
        aviso = criar_mensagem("avisos.sd", "Aviso sem fila", "professor1")
        with abrir_conexao() as conexao:
            canal = conexao.channel()
            canal.exchange_declare(exchange=exchange, exchange_type="topic",
                                   durable=False, auto_delete=False)
            try:
                with patch("produtor.EXCHANGE", exchange):
                    with self.assertRaises(pika.exceptions.UnroutableError):
                        publicar(aviso)
            finally:
                canal.exchange_delete(exchange=exchange)

    def test_json_e_metadados_chegam_somente_as_assinaturas_compativeis(self):
        exchange = f"{EXCHANGE}.teste.{uuid.uuid4().hex}"
        sd = criar_mensagem("avisos.sd", "Aula de SD às 19h", "professor1")
        pdm = criar_mensagem("avisos.pdm", "Exercício de PDM disponível", "professor2")
        esperadas = {"A": [sd], "B": [pdm], "C": [sd, pdm]}

        with abrir_conexao() as conexao:
            canal = conexao.channel()
            canal.exchange_declare(exchange=exchange, exchange_type="topic",
                                   durable=False, auto_delete=False)
            try:
                filas = {}
                for assinatura, (_, filtro) in ASSINATURAS.items():
                    resultado = canal.queue_declare(queue="", exclusive=True,
                                                   auto_delete=True)
                    fila = filas[assinatura] = resultado.method.queue
                    canal.queue_bind(exchange=exchange, queue=fila, routing_key=filtro)

                with patch("produtor.EXCHANGE", exchange):
                    publicar(sd)
                    publicar(pdm)

                limite = time.monotonic() + 5
                while True:
                    contagens = {
                        assinatura: canal.queue_declare(
                            queue=fila, passive=True,
                        ).method.message_count
                        for assinatura, fila in filas.items()
                    }
                    if all(contagens[nome] >= len(avisos)
                           for nome, avisos in esperadas.items()):
                        break
                    if time.monotonic() >= limite:
                        self.fail(f"Roteamento incompleto: {contagens}")
                    conexao.sleep(0.05)

                self.assertEqual(contagens, {"A": 1, "B": 1, "C": 2})
                for assinatura, avisos in esperadas.items():
                    with self.subTest(assinatura=assinatura):
                        recebidas = []
                        for _ in avisos:
                            entrega, propriedades, corpo = canal.basic_get(
                                queue=filas[assinatura], auto_ack=True,
                            )
                            self.assertIsNotNone(entrega)
                            mensagem = json.loads(corpo.decode("utf-8"))
                            self.assertEqual(entrega.routing_key, mensagem["topico"])
                            self.assertEqual(propriedades.message_id, mensagem["id"])
                            self.assertEqual(propriedades.content_type, "application/json")
                            self.assertEqual(propriedades.content_encoding, "utf-8")
                            self.assertEqual(propriedades.delivery_mode, 2)
                            recebidas.append(mensagem)
                        self.assertCountEqual(recebidas, avisos)
                        entrega, _, _ = canal.basic_get(queue=filas[assinatura],
                                                       auto_ack=True)
                        self.assertIsNone(entrega)
            finally:
                if conexao.is_open:
                    conexao.channel().exchange_delete(exchange=exchange)


if __name__ == "__main__":
    unittest.main()
