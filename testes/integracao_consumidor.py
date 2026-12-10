import io
import unittest
import uuid
from contextlib import ExitStack, contextmanager
from unittest.mock import call, patch

import pika

import consumidor
from conexao import abrir_conexao
from produtor import criar_mensagem, publicar
from topologia import ASSINATURAS, EXCHANGE


@contextmanager
def abrir_com_timeout():
    def esgotar_tempo():
        raise TimeoutError("O consumidor não concluiu o teste em cinco segundos.")

    with abrir_conexao() as conexao:
        conexao.call_later(5, esgotar_tempo)
        yield conexao


class IntegracaoConsumidor(unittest.TestCase):
    def setUp(self):
        self.limpeza = ExitStack()
        self.addCleanup(self.limpeza.close)
        self.conexao = self.limpeza.enter_context(abrir_conexao())
        self.canal = self.conexao.channel()
        self.exchange = f"{EXCHANGE}.teste-consumidor.{uuid.uuid4().hex}"
        self.canal.exchange_declare(exchange=self.exchange, exchange_type="topic",
                                   durable=True, auto_delete=False)
        self.limpeza.callback(self.remover, "exchange_delete", exchange=self.exchange)
        self.assinaturas = {}
        for nome, (_, filtro) in ASSINATURAS.items():
            fila = f"{self.exchange}.{nome}"
            self.canal.queue_declare(queue=fila, durable=True,
                                    exclusive=False, auto_delete=False)
            self.limpeza.callback(self.remover, "queue_delete", queue=fila)
            self.canal.queue_bind(exchange=self.exchange, queue=fila, routing_key=filtro)
            self.assinaturas[nome] = (fila, filtro)
        self.limpeza.enter_context(patch("produtor.EXCHANGE", self.exchange))
        self.limpeza.enter_context(patch("consumidor.ASSINATURAS", self.assinaturas))
        self.limpeza.enter_context(patch("consumidor.abrir_conexao", abrir_com_timeout))
        self.limpeza.enter_context(patch("sys.stdout", new_callable=io.StringIO))

    def remover(self, operacao, **campos):
        if self.conexao.is_open:
            canal = self.conexao.channel()
            try:
                getattr(canal, operacao)(**campos)
            finally:
                if canal.is_open:
                    canal.close()

    def conferir_fila_vazia(self, nome):
        fila, _ = self.assinaturas[nome]
        entrega, _, _ = self.canal.basic_get(queue=fila, auto_ack=False)
        self.assertIsNone(entrega, f"A fila de teste {nome} ainda contém um aviso.")

    def test_consumidores_recebem_os_topicos_corretos_e_enviam_ack(self):
        sd = criar_mensagem("avisos.sd", "Aula de SD às 19h", "professor1")
        pdm = criar_mensagem("avisos.pdm", "Exercício de PDM disponível", "professor2")
        publicar(sd)
        publicar(pdm)
        esperadas = {"A": [sd], "B": [pdm], "C": [sd, pdm]}

        for nome, avisos in esperadas.items():
            with self.subTest(assinatura=nome):
                with patch("consumidor.exibir_aviso") as exibir:
                    quantidade = consumidor.consumir(nome, limite=len(avisos))
                self.assertEqual(quantidade, len(avisos))
                self.assertCountEqual(exibir.call_args_list,
                                      [call(nome, aviso, False) for aviso in avisos])
                self.conferir_fila_vazia(nome)

    def test_falha_antes_do_ack_reentrega_o_mesmo_aviso(self):
        aviso = criar_mensagem("avisos.sd", "Aviso para reentrega", "professor1")
        publicar(aviso)

        with patch("consumidor.exibir_aviso") as exibir:
            with self.assertRaises(consumidor.FalhaSimulada):
                consumidor.consumir("A", limite=1, falhar_antes_ack=True)
        exibir.assert_called_once_with("A", aviso, False)

        with patch("consumidor.exibir_aviso") as exibir:
            quantidade = consumidor.consumir("A", limite=1)
        self.assertEqual(quantidade, 1)
        exibir.assert_called_once_with("A", aviso, True)
        self.conferir_fila_vazia("A")

    def test_reconecta_apos_falha_injetada_e_retoma_consumo(self):
        primeiro = criar_mensagem("avisos.sd", "Antes da falha", "professor1")
        segundo = criar_mensagem("avisos.sd", "Depois da reconexão", "professor1")
        publicar(primeiro)
        aberturas = 0

        @contextmanager
        def abrir_e_interromper():
            nonlocal aberturas
            aberturas += 1
            with abrir_com_timeout() as conexao:
                if aberturas == 1:
                    def interromper():
                        raise pika.exceptions.StreamLostError("Falha de conexão injetada")
                    conexao.call_later(0.1, interromper)
                else:
                    publicar(segundo)
                yield conexao

        with (
            patch("consumidor.abrir_conexao", abrir_e_interromper),
            patch("consumidor.exibir_aviso") as exibir,
            patch("consumidor.time.sleep") as esperar,
            patch("sys.stderr", new_callable=io.StringIO),
        ):
            quantidade = consumidor.consumir("A", limite=2)
        self.assertEqual(quantidade, 2)
        self.assertEqual(aberturas, 2)
        self.assertEqual(exibir.call_args_list,
                         [call("A", primeiro, False), call("A", segundo, False)])
        esperar.assert_called_once_with(1)
        self.conferir_fila_vazia("A")


if __name__ == "__main__":
    unittest.main()
