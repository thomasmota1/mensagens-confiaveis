import io
import os
import unittest
from unittest.mock import Mock, call, patch

import pika
from pika.adapters.blocking_connection import BlockingChannel

import preparar
from topologia import declarar_topologia


class TesteDeclaracao(unittest.TestCase):
    def test_declara_exchange_filas_duraveis_e_filtros_de_cada_assinatura(self):
        canal = Mock(spec_set=BlockingChannel)

        declarar_topologia(canal)

        self.assertEqual(canal.method_calls, [
            call.exchange_declare(
                exchange="mensagens-confiaveis.avisos", exchange_type="topic",
                durable=True, auto_delete=False,
            ),
            call.queue_declare(
                queue="mensagens-confiaveis.assinatura.A", durable=True,
                exclusive=False, auto_delete=False,
            ),
            call.queue_bind(
                exchange="mensagens-confiaveis.avisos",
                queue="mensagens-confiaveis.assinatura.A", routing_key="avisos.sd",
            ),
            call.queue_declare(
                queue="mensagens-confiaveis.assinatura.B", durable=True,
                exclusive=False, auto_delete=False,
            ),
            call.queue_bind(
                exchange="mensagens-confiaveis.avisos",
                queue="mensagens-confiaveis.assinatura.B", routing_key="avisos.pdm",
            ),
            call.queue_declare(
                queue="mensagens-confiaveis.assinatura.C", durable=True,
                exclusive=False, auto_delete=False,
            ),
            call.queue_bind(
                exchange="mensagens-confiaveis.avisos",
                queue="mensagens-confiaveis.assinatura.C", routing_key="avisos.*",
            ),
        ])

    def test_interrompe_e_propaga_erro_se_um_binding_falhar(self):
        canal = Mock(spec_set=BlockingChannel)
        erro = pika.exceptions.ChannelClosedByBroker(403, "ACCESS_REFUSED")
        canal.queue_bind.side_effect = erro

        with self.assertRaises(pika.exceptions.ChannelClosedByBroker) as captura:
            declarar_topologia(canal)

        self.assertIs(captura.exception, erro)
        self.assertEqual(canal.queue_declare.call_count, 1)
        self.assertEqual(canal.queue_bind.call_count, 1)


@patch.dict(os.environ, {}, clear=True)
class TestePreparacao(unittest.TestCase):
    def test_prepara_assinaturas_e_fecha_conexao_antes_de_anunciar_sucesso(self):
        conexao = Mock(is_open=True)
        conexao.channel.return_value = Mock(spec_set=BlockingChannel)
        saida = io.StringIO()

        def verificar_fechamento(texto):
            conexao.close.assert_called_once_with()
            saida.write(texto + "\n")

        with patch("conexao.pika.BlockingConnection", return_value=conexao):
            with patch("preparar.print", side_effect=verificar_fechamento):
                codigo = preparar.main()

        self.assertEqual(codigo, 0)
        self.assertEqual(saida.getvalue().splitlines(), [
            "Exchange preparada: mensagens-confiaveis.avisos (topic, durável).",
            "Assinatura A: mensagens-confiaveis.assinatura.A <- avisos.sd",
            "Assinatura B: mensagens-confiaveis.assinatura.B <- avisos.pdm",
            "Assinatura C: mensagens-confiaveis.assinatura.C <- avisos.*",
            "Topologia preparada.",
        ])

    def test_configuracao_invalida_retorna_2_sem_anunciar_sucesso(self):
        saida, erros = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, {"RABBITMQ_PORT": "invalida"}):
            with patch("conexao.pika.BlockingConnection") as criar:
                with patch("sys.stdout", saida), patch("sys.stderr", erros):
                    codigo = preparar.main()

        self.assertEqual(codigo, 2)
        self.assertEqual(saida.getvalue(), "")
        self.assertIn("Configuração inválida", erros.getvalue())
        criar.assert_not_called()

    def test_autenticacao_ou_acesso_recusado_retorna_2(self):
        for classe in (pika.exceptions.ProbableAuthenticationError,
                       pika.exceptions.ProbableAccessDeniedError):
            with self.subTest(erro=classe.__name__):
                saida, erros = io.StringIO(), io.StringIO()
                with patch("conexao.pika.BlockingConnection", side_effect=classe()):
                    with patch("sys.stdout", saida), patch("sys.stderr", erros):
                        codigo = preparar.main()

                self.assertEqual(codigo, 2)
                self.assertEqual(saida.getvalue(), "")
                self.assertIn("Autenticação ou acesso recusado", erros.getvalue())

    def test_falha_amqp_retorna_1_sem_anunciar_sucesso(self):
        saida, erros = io.StringIO(), io.StringIO()
        with patch("conexao.pika.BlockingConnection", side_effect=pika.exceptions.AMQPConnectionError()):
            with patch("sys.stdout", saida), patch("sys.stderr", erros):
                codigo = preparar.main()

        self.assertEqual(codigo, 1)
        self.assertEqual(saida.getvalue(), "")
        self.assertIn("AMQPConnectionError", erros.getvalue())

    def test_recusa_de_permissao_ou_topologia_fecha_conexao_e_retorna_2(self):
        for codigo_broker, motivo in ((403, "ACCESS_REFUSED"),
                                      (406, "PRECONDITION_FAILED")):
            with self.subTest(codigo=codigo_broker):
                conexao = Mock(is_open=True)
                canal = conexao.channel.return_value
                canal.exchange_declare.side_effect = pika.exceptions.ChannelClosedByBroker(
                    codigo_broker, motivo,
                )
                saida, erros = io.StringIO(), io.StringIO()
                with patch("conexao.pika.BlockingConnection", return_value=conexao):
                    with patch("sys.stdout", saida), patch("sys.stderr", erros):
                        codigo = preparar.main()

                self.assertEqual(codigo, 2)
                self.assertEqual(saida.getvalue(), "")
                self.assertIn(str(codigo_broker), erros.getvalue())
                self.assertIn(motivo, erros.getvalue())
                conexao.close.assert_called_once_with()
                canal.queue_declare.assert_not_called()


if __name__ == "__main__":
    unittest.main()
