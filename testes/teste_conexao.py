import os
import unittest
from unittest.mock import Mock, patch

import pika

from conexao import abrir_conexao, criar_parametros


@patch.dict(os.environ, {}, clear=True)
class TesteParametros(unittest.TestCase):
    def test_valores_padrao_do_cliente(self):
        parametros = criar_parametros()
        self.assertEqual(parametros.host, "127.0.0.1")
        self.assertEqual(parametros.port, 5672)
        self.assertEqual(parametros.credentials.username, "sd")
        self.assertEqual(parametros.credentials.password, "diego")

    def test_variaveis_substituem_os_valores_padrao(self):
        with patch.dict(os.environ, {
            "RABBITMQ_HOST": "broker.exemplo",
            "RABBITMQ_PORT": "5673",
            "RABBITMQ_USER": "usuario_teste",
            "RABBITMQ_PASSWORD": "senha_teste",
        }):
            parametros = criar_parametros()
        self.assertEqual(parametros.host, "broker.exemplo")
        self.assertEqual(parametros.port, 5673)
        self.assertEqual(parametros.credentials.username, "usuario_teste")
        self.assertEqual(parametros.credentials.password, "senha_teste")

    def test_porta_nao_numerica_e_erro_de_configuracao(self):
        with patch.dict(os.environ, {"RABBITMQ_PORT": "invalida"}):
            with self.assertRaises(ValueError):
                criar_parametros()


@patch.dict(os.environ, {}, clear=True)
class TesteAbertura(unittest.TestCase):
    def test_perda_de_tcp_na_negociacao_e_tratada_como_falha_de_conexao(self):
        original = pika.exceptions.IncompatibleProtocolError(
            repr(pika.exceptions.StreamLostError("Transport indicated EOF"))
        )
        with patch("conexao.pika.BlockingConnection", side_effect=original):
            with self.assertRaises(pika.exceptions.StreamLostError) as captura:
                with abrir_conexao():
                    self.fail("Uma conexão interrompida não deve ser entregue ao cliente.")
        self.assertIs(captura.exception.__cause__, original)

    def test_incompatibilidade_real_de_protocolo_e_preservada(self):
        for original in (pika.exceptions.IncompatibleProtocolError("versão não suportada"),
                         pika.exceptions.IncompatibleProtocolError()):
            with self.subTest(erro=original):
                with patch("conexao.pika.BlockingConnection", side_effect=original):
                    with self.assertRaises(pika.exceptions.IncompatibleProtocolError) as captura:
                        with abrir_conexao():
                            self.fail("Protocolo incompatível deve impedir a abertura.")
                self.assertIs(captura.exception, original)


@patch.dict(os.environ, {}, clear=True)
class TesteFechamento(unittest.TestCase):
    def test_fecha_apos_uso_normal(self):
        conexao = Mock(is_open=True)
        with patch("conexao.pika.BlockingConnection", return_value=conexao):
            with abrir_conexao() as aberta:
                self.assertIs(aberta, conexao)
                conexao.close.assert_not_called()
        conexao.close.assert_called_once_with()

    def test_fecha_e_preserva_erro_do_bloco(self):
        conexao = Mock(is_open=True)
        with patch("conexao.pika.BlockingConnection", return_value=conexao):
            with self.assertRaisesRegex(RuntimeError, "falha simulada"):
                with abrir_conexao():
                    raise RuntimeError("falha simulada")
        conexao.close.assert_called_once_with()

    def test_nao_fecha_novamente_uma_conexao_encerrada(self):
        conexao = Mock(is_open=False)
        with patch("conexao.pika.BlockingConnection", return_value=conexao):
            with abrir_conexao():
                pass
        conexao.close.assert_not_called()


if __name__ == "__main__":
    unittest.main()
