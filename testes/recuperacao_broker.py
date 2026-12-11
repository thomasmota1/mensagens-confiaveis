"""Cenários que param o broker; executados apenas por validar.py --com-broker."""

import json
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

from conexao import abrir_conexao
from produtor import criar_mensagem, publicar
from topologia import ASSINATURAS, declarar_topologia


RAIZ = Path(__file__).resolve().parents[1]


class TesteRecuperacao(unittest.TestCase):
    def __init__(self, nome, broker):
        super().__init__(nome)
        self.broker = broker

    def setUp(self):
        with patch.dict("os.environ", self.broker.ambiente), abrir_conexao() as conexao:
            canal = conexao.channel()
            declarar_topologia(canal)
            # Este broker é descartável; cada cenário começa sem avisos dos demais.
            for fila, _ in ASSINATURAS.values():
                canal.queue_purge(queue=fila)

    def publicar(self, aviso):
        with patch.dict("os.environ", self.broker.ambiente):
            publicar(aviso)

    def test_mensagens_e_bindings_sobrevivem_a_recriacao_do_container(self):
        sd = criar_mensagem("avisos.sd", "Aviso de SD persistente", "professor1")
        pdm = criar_mensagem("avisos.pdm", "Aviso de PDM persistente", "professor2")
        self.publicar(sd)
        self.publicar(pdm)
        # Repetir a preparação com mensagens pendentes não pode removê-las.
        with patch.dict("os.environ", self.broker.ambiente), abrir_conexao() as conexao:
            declarar_topologia(conexao.channel())

        self.broker.compose("down", "--timeout", "10")
        self.broker.iniciar()

        # Não declarar novamente: as filas, os bindings e os avisos devem ter
        # sido recuperados do volume. Uma nova publicação verifica os bindings.
        novo = criar_mensagem("avisos.sd", "Depois da recriação", "professor1")
        self.publicar(novo)
        esperadas = {"A": [sd, novo], "B": [pdm], "C": [sd, pdm, novo]}
        with patch.dict("os.environ", self.broker.ambiente), abrir_conexao() as conexao:
            canal = conexao.channel()
            for nome, avisos in esperadas.items():
                with self.subTest(assinatura=nome):
                    fila, _ = ASSINATURAS[nome]
                    recebidas = []
                    for _ in avisos:
                        entrega, propriedades, corpo = canal.basic_get(queue=fila, auto_ack=False)
                        self.assertIsNotNone(entrega, f"Aviso perdido na assinatura {nome}.")
                        aviso = json.loads(corpo.decode("utf-8"))
                        self.assertEqual(propriedades.message_id, aviso["id"])
                        self.assertEqual(propriedades.delivery_mode, 2)
                        self.assertEqual(entrega.routing_key, aviso["topico"])
                        recebidas.append(aviso)
                        canal.basic_ack(delivery_tag=entrega.delivery_tag)
                    self.assertCountEqual(recebidas, avisos)
                    entrega, _, _ = canal.basic_get(queue=fila, auto_ack=False)
                    self.assertIsNone(entrega, f"Aviso inesperado na assinatura {nome}.")

    def test_processo_consumidor_reconecta_apos_parada_real_do_broker(self):
        processo = subprocess.Popen(
            [sys.executable, "-u", str(RAIZ / "consumidor.py"), "--nome", "A", "--limite", "1"],
            cwd=RAIZ, env=self.broker.ambiente, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
        )
        linhas = queue.Queue()
        saida = []

        def ler_saida():
            try:
                for linha in processo.stdout:
                    linhas.put(linha)
            finally:
                linhas.put(None)

        leitura = threading.Thread(target=ler_saida, daemon=True)
        leitura.start()

        def aguardar(texto):
            prazo = time.monotonic() + 45
            while time.monotonic() < prazo:
                try:
                    linha = linhas.get(timeout=max(0.01, prazo - time.monotonic()))
                except queue.Empty:
                    break
                if linha is None:
                    self.fail(f"Consumidor encerrou antes de {texto!r}: {''.join(saida)}")
                saida.append(linha)
                if texto in linha:
                    return
            self.fail(f"Tempo esgotado esperando {texto!r}: {''.join(saida)}")

        try:
            aguardar("aguardando avisos")
            self.broker.compose("stop", "--timeout", "10", "rabbitmq")
            aguardar("Nova tentativa de conexão")
            self.assertIsNone(processo.poll(), "O consumidor deve continuar ativo sem o broker.")
            self.broker.iniciar()
            aguardar("aguardando avisos")
            aviso = criar_mensagem("avisos.sd", "Consumidor recuperado", "professor1")
            self.publicar(aviso)
            aguardar(f"ID: {aviso['id']}")
            aguardar("encerrado após 1 ACK(s)")
            self.assertEqual(processo.wait(timeout=10), 0)
            with patch.dict("os.environ", self.broker.ambiente), abrir_conexao() as conexao:
                entrega, _, _ = conexao.channel().basic_get(
                    queue=ASSINATURAS["A"][0], auto_ack=False,
                )
                self.assertIsNone(entrega, "O ACK deve remover a entrega da assinatura A.")
        finally:
            if processo.poll() is None:
                processo.kill()
            processo.wait(timeout=10)
            leitura.join(timeout=5)
            processo.stdout.close()
