import io
import json
import os
import unittest
import uuid
from datetime import datetime, timezone
from unittest.mock import Mock, call, patch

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
                self.assertEqual(canal.method_calls,
                                 [call.confirm_delivery(), call.basic_publish(**envio)])
                self.assertEqual(envio["exchange"], "mensagens-confiaveis.avisos")
                self.assertEqual(envio["routing_key"], topico)
                self.assertIs(envio["mandatory"], True)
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
                self.assertIn("Publicação confirmada pelo broker", saida)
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
            ["--topico", "avisos.sd", "--mensagem", "Aviso", "--tentativas", "0"],
            ["--topico", "avisos.sd", "--mensagem", "Aviso", "--tentativas", "-1"],
            ["--topico", "avisos.sd", "--mensagem", "Aviso", "--tentativas", "1.5"],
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

    def test_autenticacao_ou_acesso_recusado_retorna_2_sem_repetir(self):
        falhas = (pika.exceptions.AuthenticationError("PLAIN"),
                  pika.exceptions.ProbableAuthenticationError(),
                  pika.exceptions.ProbableAccessDeniedError())
        for falha in falhas:
            with self.subTest(erro=type(falha).__name__):
                with (
                    patch("conexao.pika.BlockingConnection", side_effect=falha) as conectar,
                    patch("produtor.time.sleep") as esperar,
                ):
                    codigo, saida, erros = self.executar()
                self.assertEqual(codigo, 2)
                self.assertEqual(saida, "")
                self.assertIn("Autenticação ou acesso recusado", erros)
                conectar.assert_called_once()
                esperar.assert_not_called()

    def test_broker_indisponivel_retorna_1_sem_anunciar_envio(self):
        with (
            patch("conexao.pika.BlockingConnection",
                  side_effect=pika.exceptions.AMQPConnectionError()) as conectar,
            patch("produtor.time.sleep") as esperar,
        ):
            codigo, saida, erros = self.executar()

        self.assertEqual(codigo, 1)
        self.assertEqual(saida, "")
        self.assertIn("AMQPConnectionError", erros)
        self.assertEqual(conectar.call_count, 3)
        self.assertEqual(esperar.call_args_list, [call(1), call(1)])

    def test_perda_de_tcp_na_negociacao_respeita_tentativas_e_codigo_de_saida(self):
        for recupera in (True, False):
            with self.subTest(recupera=recupera):
                falha = pika.exceptions.IncompatibleProtocolError(
                    repr(pika.exceptions.StreamLostError("Transport indicated EOF"))
                )
                conexao = Mock(is_open=True)
                aviso = produtor.criar_mensagem("avisos.sd", "Aviso", "professor1")
                with (
                    patch("conexao.pika.BlockingConnection", side_effect=[
                        falha, conexao if recupera else falha,
                    ]) as conectar,
                    patch("produtor.criar_mensagem", return_value=aviso) as criar,
                    patch("produtor.time.sleep") as esperar,
                ):
                    codigo, saida, erros = self.executar(
                        ["--topico", "avisos.sd", "--mensagem", "Aviso", "--tentativas", "2"]
                    )
                self.assertEqual(codigo, 0 if recupera else 1)
                self.assertEqual(conectar.call_count, 2)
                criar.assert_called_once()
                esperar.assert_called_once_with(1)
                self.assertIn("Nova tentativa", erros)
                self.assertNotIn("Configuração inválida", erros)
                if recupera:
                    envio = conexao.channel.return_value.basic_publish.call_args.kwargs
                    self.assertEqual(json.loads(envio["body"]), aviso)
                    self.assertIn(aviso["id"], saida)
                    conexao.close.assert_called_once()
                else:
                    self.assertEqual(saida, "")

    def test_reenvia_mesmo_aviso_depois_de_falha_temporaria(self):
        falhas = (pika.exceptions.StreamLostError(), pika.exceptions.NackError([]),
                  pika.exceptions.ConnectionClosedByBroker(320, "CONNECTION_FORCED"))
        for falha in falhas:
            with self.subTest(erro=type(falha).__name__):
                primeira = Mock(is_open=True)
                segunda = Mock(is_open=True)
                primeira.channel.return_value.basic_publish.side_effect = falha
                argv = ["--topico", "avisos.sd", "--mensagem", "Aula às 19h", "--tentativas", "2"]
                with (
                    patch("conexao.pika.BlockingConnection", side_effect=[primeira, segunda]) as conectar,
                    patch("produtor.time.sleep") as esperar,
                ):
                    codigo, saida, erros = self.executar(argv)

                self.assertEqual(codigo, 0)
                self.assertEqual(conectar.call_count, 2)
                esperar.assert_called_once_with(1)
                envio_anterior = primeira.channel.return_value.basic_publish.call_args.kwargs
                envio_final = segunda.channel.return_value.basic_publish.call_args.kwargs
                self.assertEqual(envio_anterior["body"], envio_final["body"])
                self.assertEqual(envio_anterior["routing_key"], envio_final["routing_key"])
                identificador = envio_final["properties"].message_id
                self.assertEqual(envio_anterior["properties"].message_id, identificador)
                self.assertIn(identificador, saida)
                self.assertIn("Tentativa 1/2", erros)
                primeira.close.assert_called_once_with()
                segunda.close.assert_called_once_with()

    def test_falha_no_canal_envio_ou_fechamento_nao_anuncia_envio(self):
        for etapa in ("canal", "confirms", "envio", "fechamento"):
            with self.subTest(etapa=etapa):
                conexao = Mock(is_open=True)
                operacao = {
                    "canal": conexao.channel,
                    "confirms": conexao.channel.return_value.confirm_delivery,
                    "envio": conexao.channel.return_value.basic_publish,
                    "fechamento": conexao.close,
                }[etapa]
                operacao.side_effect = pika.exceptions.StreamLostError()
                with patch("conexao.pika.BlockingConnection", return_value=conexao):
                    codigo, saida, erros = self.executar(
                        ["--topico", "avisos.sd", "--mensagem", "Aviso", "--tentativas", "1"]
                    )

                self.assertEqual(codigo, 1)
                self.assertEqual(saida, "")
                self.assertIn("StreamLostError", erros)
                conexao.close.assert_called_once_with()

    def test_publicacao_sem_rota_retorna_2_sem_repetir(self):
        falhas = (pika.exceptions.UnroutableError([]), pika.exceptions.NackError([Mock()]))
        for falha in falhas:
            with self.subTest(erro=type(falha).__name__):
                conexao = Mock(is_open=True)
                canal = conexao.channel.return_value
                canal.basic_publish.side_effect = falha
                with (
                    patch("conexao.pika.BlockingConnection", return_value=conexao) as conectar,
                    patch("produtor.time.sleep") as esperar,
                ):
                    codigo, saida, erros = self.executar()

                self.assertEqual(codigo, 2)
                self.assertEqual(saida, "")
                self.assertIn("Publicação sem rota", erros)
                conectar.assert_called_once()
                canal.basic_publish.assert_called_once()
                esperar.assert_not_called()
                conexao.close.assert_called_once_with()

    def test_interrupcao_durante_a_espera_retorna_130(self):
        with (
            patch("conexao.pika.BlockingConnection",
                  side_effect=pika.exceptions.AMQPConnectionError()) as conectar,
            patch("produtor.time.sleep", side_effect=KeyboardInterrupt()),
        ):
            codigo, saida, erros = self.executar()

        self.assertEqual(codigo, 130)
        self.assertEqual(saida, "")
        self.assertIn("interrompida", erros)
        conectar.assert_called_once()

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
