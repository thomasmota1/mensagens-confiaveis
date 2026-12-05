import io
import json
import os
import unittest
import uuid
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import pika
from pika.adapters.blocking_connection import BlockingChannel

import produtor


class TesteMensagem(unittest.TestCase):
    def test_cria_avisos_com_ids_distintos_conteudo_preservado_e_data_utc(self):
        antes = datetime.now(timezone.utc)
        mensagem = produtor.criar_mensagem("avisos.sd", " Aula às 19h ", "professor1")
        outra = produtor.criar_mensagem("avisos.sd", " Aula às 19h ", "professor1")
        depois = datetime.now(timezone.utc)

        self.assertEqual(set(mensagem),
                         {"id", "topico", "conteudo", "produtor", "criada_em"})
        self.assertEqual(uuid.UUID(mensagem["id"]).version, 4)
        self.assertNotEqual(mensagem["id"], outra["id"])
        self.assertEqual(mensagem["topico"], "avisos.sd")
        self.assertEqual(mensagem["conteudo"], " Aula às 19h ")
        self.assertEqual(mensagem["produtor"], "professor1")
        criada_em = datetime.fromisoformat(mensagem["criada_em"])
        self.assertEqual(criada_em.utcoffset(), timezone.utc.utcoffset(None))
        self.assertLessEqual(antes, criada_em)
        self.assertLessEqual(criada_em, depois)


@patch.dict(os.environ, {}, clear=True)
class TesteProdutor(unittest.TestCase):
    def executar(self, argv=None):
        if argv is None:
            argv = ["--topico", "avisos.sd", "--mensagem", "Aula às 19h"]
        saida, erros = io.StringIO(), io.StringIO()
        with patch("sys.stdout", saida), patch("sys.stderr", erros):
            codigo = produtor.main(argv)
        return codigo, saida.getvalue(), erros.getvalue()

    def test_envia_json_utf8_com_id_topico_e_metadados_coerentes(self):
        for topico, nome in (("avisos.sd", "professor1"), ("avisos.pdm", None)):
            with self.subTest(topico=topico):
                conexao = Mock(is_open=True)
                canal = conexao.channel.return_value = Mock(spec_set=BlockingChannel)
                argv = ["--topico", topico, "--mensagem", " Aula às 19h "]
                if nome is not None:
                    argv.extend(["--produtor", nome])

                with patch("conexao.pika.BlockingConnection", return_value=conexao):
                    codigo, saida, erros = self.executar(argv)

                self.assertEqual(codigo, 0)
                self.assertEqual(erros, "")
                canal.basic_publish.assert_called_once()
                envio = canal.basic_publish.call_args.kwargs
                self.assertEqual(envio["exchange"], "mensagens-confiaveis.avisos")
                self.assertEqual(envio["routing_key"], topico)
                self.assertIsInstance(envio["body"], bytes)
                self.assertIn("às".encode("utf-8"), envio["body"])
                mensagem = json.loads(envio["body"].decode("utf-8"))
                self.assertEqual(mensagem["topico"], topico)
                self.assertEqual(mensagem["conteudo"], " Aula às 19h ")
                self.assertEqual(mensagem["produtor"], nome or "produtor1")
                propriedades = envio["properties"]
                self.assertEqual(propriedades.message_id, mensagem["id"])
                self.assertEqual(propriedades.content_type, "application/json")
                self.assertEqual(propriedades.content_encoding, "utf-8")
                self.assertEqual(propriedades.delivery_mode, 2)
                self.assertIn(mensagem["id"], saida)
                self.assertIn(topico, saida)
                self.assertIn("sem confirmação do broker", saida)
                conexao.close.assert_called_once_with()

    def test_rejeita_argumentos_invalidos_antes_de_abrir_conexao(self):
        casos = [
            [],
            ["--topico", "avisos.sd"],
            ["--mensagem", "Aviso"],
            ["--topico", "avisos.redes", "--mensagem", "Aviso"],
            ["--topico", "avisos.sd", "--mensagem", ""],
            ["--topico", "avisos.sd", "--mensagem", " \t "],
            ["--topico", "avisos.sd", "--mensagem", "Aviso", "--produtor", " "],
        ]
        for argv in casos:
            with self.subTest(argv=argv):
                with patch("conexao.pika.BlockingConnection") as criar:
                    with patch("sys.stderr", new_callable=io.StringIO) as erros:
                        with self.assertRaises(SystemExit) as captura:
                            produtor.main(argv)
                self.assertEqual(captura.exception.code, 2)
                self.assertTrue(erros.getvalue())
                criar.assert_not_called()

    def test_configuracao_invalida_retorna_2_sem_tentar_conectar(self):
        with patch.dict(os.environ, {"RABBITMQ_PORT": "invalida"}):
            with patch("conexao.pika.BlockingConnection") as criar:
                codigo, saida, erros = self.executar()

        self.assertEqual(codigo, 2)
        self.assertEqual(saida, "")
        self.assertIn("Configuração inválida", erros)
        criar.assert_not_called()

    def test_autenticacao_ou_acesso_recusado_retorna_2(self):
        for classe in (pika.exceptions.ProbableAuthenticationError,
                       pika.exceptions.ProbableAccessDeniedError):
            with self.subTest(erro=classe.__name__):
                with patch("conexao.pika.BlockingConnection", side_effect=classe()):
                    codigo, saida, erros = self.executar()
                self.assertEqual(codigo, 2)
                self.assertEqual(saida, "")
                self.assertIn("Autenticação ou acesso recusado", erros)

    def test_broker_indisponivel_retorna_1_sem_anunciar_envio(self):
        with patch("conexao.pika.BlockingConnection",
                   side_effect=pika.exceptions.AMQPConnectionError()):
            codigo, saida, erros = self.executar()

        self.assertEqual(codigo, 1)
        self.assertEqual(saida, "")
        self.assertIn("AMQPConnectionError", erros)

    def test_falha_no_canal_envio_ou_fechamento_nao_anuncia_envio(self):
        for etapa in ("canal", "envio", "fechamento"):
            with self.subTest(etapa=etapa):
                conexao = Mock(is_open=True)
                operacao = {
                    "canal": conexao.channel,
                    "envio": conexao.channel.return_value.basic_publish,
                    "fechamento": conexao.close,
                }[etapa]
                operacao.side_effect = pika.exceptions.StreamLostError()
                with patch("conexao.pika.BlockingConnection", return_value=conexao):
                    codigo, saida, erros = self.executar()

                self.assertEqual(codigo, 1)
                self.assertEqual(saida, "")
                self.assertIn("StreamLostError", erros)
                conexao.close.assert_called_once_with()

    def test_recusa_do_broker_fecha_conexao_e_retorna_2(self):
        for numero, motivo in ((403, "ACCESS_REFUSED"), (404, "NOT_FOUND"),
                               (406, "PRECONDITION_FAILED")):
            with self.subTest(codigo_broker=numero):
                conexao = Mock(is_open=True)
                conexao.channel.return_value.basic_publish.side_effect = (
                    pika.exceptions.ChannelClosedByBroker(numero, motivo)
                )
                with patch("conexao.pika.BlockingConnection", return_value=conexao):
                    codigo, saida, erros = self.executar()

                self.assertEqual(codigo, 2)
                self.assertEqual(saida, "")
                self.assertIn(str(numero), erros)
                self.assertIn(motivo, erros)
                conexao.close.assert_called_once_with()

    def test_interrupcao_fecha_conexao_e_retorna_130(self):
        conexao = Mock(is_open=True)
        conexao.channel.return_value.basic_publish.side_effect = KeyboardInterrupt()
        with patch("conexao.pika.BlockingConnection", return_value=conexao):
            codigo, saida, erros = self.executar()

        self.assertEqual(codigo, 130)
        self.assertEqual(saida, "")
        self.assertIn("interrompida", erros)
        conexao.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
