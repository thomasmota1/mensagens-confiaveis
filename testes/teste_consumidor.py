import io
import json
import os
import unittest
from unittest.mock import Mock, call, patch

import pika
from pika.adapters.blocking_connection import BlockingChannel

import consumidor
from produtor import criar_mensagem


class TesteValidacao(unittest.TestCase):
    def setUp(self):
        self.mensagem = criar_mensagem("avisos.sd", " Aula às 19h ", "professor1")
        self.propriedades = pika.BasicProperties(message_id=self.mensagem["id"])

    def validar(self, mensagem):
        corpo = json.dumps(mensagem, ensure_ascii=False).encode("utf-8")
        return consumidor.validar_mensagem(corpo, self.propriedades, "avisos.sd")

    def test_aceita_json_do_produtor_preservando_o_conteudo(self):
        self.assertEqual(self.validar(self.mensagem), self.mensagem)

    def test_rejeita_corpo_invalido_ou_json_que_nao_e_objeto(self):
        for corpo in (b"\xff", b"{", b"[]", b"null", b"42", b'"aviso"'):
            with self.subTest(corpo=corpo):
                with self.assertRaises(consumidor.MensagemInvalida):
                    consumidor.validar_mensagem(corpo, self.propriedades, "avisos.sd")

    def test_rejeita_campos_ausentes_vazios_ou_com_tipo_incorreto(self):
        for campo in ("id", "topico", "conteudo", "produtor", "criada_em"):
            for valor in (None, "", " \t ", 123):
                with self.subTest(campo=campo, valor=valor):
                    mensagem = dict(self.mensagem)
                    if valor is None:
                        del mensagem[campo]
                    else:
                        mensagem[campo] = valor
                    with self.assertRaises(consumidor.MensagemInvalida):
                        self.validar(mensagem)

    def test_rejeita_id_ou_topico_divergente_dos_metadados(self):
        casos = [(pika.BasicProperties(message_id="outro-id"), "avisos.sd"),
                 (self.propriedades, "avisos.pdm"),
                 (pika.BasicProperties(), "avisos.sd")]
        corpo = json.dumps(self.mensagem).encode("utf-8")
        for propriedades, topico in casos:
            with self.subTest(propriedades=propriedades, topico=topico):
                with self.assertRaises(consumidor.MensagemInvalida):
                    consumidor.validar_mensagem(corpo, propriedades, topico)


@patch.dict(os.environ, {}, clear=True)
class TesteConsumidor(unittest.TestCase):
    def setUp(self):
        self.conexao = Mock(is_open=True)
        self.canal = self.conexao.channel.return_value = Mock(spec_set=BlockingChannel)
        self.mensagem = criar_mensagem("avisos.sd", "Aula às 19h", "professor1")
        self.propriedades = pika.BasicProperties(message_id=self.mensagem["id"])
        self.corpo = json.dumps(self.mensagem, ensure_ascii=False).encode("utf-8")
        self.entrega = Mock(routing_key="avisos.sd", delivery_tag=43, redelivered=True)

    def executar(self, argv=None):
        if argv is None:
            argv = ["--nome", "A"]
        saida, erros = io.StringIO(), io.StringIO()
        with patch("sys.stdout", saida), patch("sys.stderr", erros):
            codigo = consumidor.main(argv)
        return codigo, saida.getvalue(), erros.getvalue()

    def entregar(self, canal=None, corpo=None):
        callback = self.canal.basic_consume.call_args.kwargs["on_message_callback"]
        callback(canal if canal is not None else self.canal, self.entrega,
                 self.propriedades, self.corpo if corpo is None else corpo)

    def test_seleciona_fila_da_assinatura_com_ack_manual_e_prefetch(self):
        for nome in ("A", "B", "C"):
            with self.subTest(nome=nome):
                self.setUp()
                with patch("conexao.pika.BlockingConnection", return_value=self.conexao):
                    codigo, _, erros = self.executar(["--nome", nome])
                self.assertEqual(codigo, 0)
                self.assertEqual(erros, "")
                self.canal.basic_qos.assert_called_once_with(prefetch_count=1)
                registro = self.canal.basic_consume.call_args.kwargs
                self.assertEqual(registro["queue"], f"mensagens-confiaveis.assinatura.{nome}")
                self.assertIs(registro["auto_ack"], False)
                self.assertTrue(callable(registro["on_message_callback"]))
                self.canal.basic_ack.assert_not_called()
                self.conexao.close.assert_called_once_with()

    def test_exibe_antes_do_ack_no_canal_e_tag_da_entrega(self):
        canal_entrega = Mock(spec_set=BlockingChannel)

        def exibir(nome, mensagem, reentrega):
            canal_entrega.basic_ack.assert_not_called()
            self.assertEqual((nome, mensagem, reentrega), ("A", self.mensagem, True))

        self.canal.start_consuming.side_effect = lambda: self.entregar(canal_entrega)
        with patch("conexao.pika.BlockingConnection", return_value=self.conexao):
            with patch("consumidor.exibir_aviso", side_effect=exibir) as tratar:
                codigo, saida, erros = self.executar()

        self.assertEqual(codigo, 0)
        self.assertEqual(erros, "")
        tratar.assert_called_once()
        canal_entrega.basic_ack.assert_called_once_with(delivery_tag=43)
        self.canal.basic_ack.assert_not_called()
        self.assertIn("1 ACK(s)", saida)
        self.conexao.close.assert_called_once_with()

    def test_limite_encerra_apos_os_acks_e_zero_continua(self):
        for limite in (0, 2):
            with self.subTest(limite=limite):
                self.setUp()
                def entregar_duas():
                    self.entregar()
                    self.entrega.delivery_tag = 44
                    self.entregar()

                self.canal.start_consuming.side_effect = entregar_duas

                def parar():
                    self.assertEqual(self.canal.basic_ack.call_count, 2)

                self.canal.stop_consuming.side_effect = parar
                with patch("conexao.pika.BlockingConnection", return_value=self.conexao):
                    codigo, saida, erros = self.executar(["--nome", "A", "--limite", str(limite)])
                self.assertEqual(codigo, 0)
                self.assertEqual(erros, "")
                self.assertIn("Aula às 19h", saida)
                self.assertIn("Reentrega: True", saida)
                self.assertEqual(self.canal.basic_ack.call_args_list,
                                 [call(delivery_tag=43), call(delivery_tag=44)])
                self.assertEqual(self.canal.stop_consuming.call_count, int(limite > 0))

    def test_mensagem_invalida_encerra_sem_exibir_ou_enviar_ack(self):
        self.canal.start_consuming.side_effect = lambda: self.entregar(corpo=b"{")
        with patch("conexao.pika.BlockingConnection", return_value=self.conexao):
            with patch("consumidor.exibir_aviso") as exibir:
                codigo, _, erros = self.executar()
        self.assertEqual(codigo, 2)
        self.assertIn("Mensagem inválida", erros)
        exibir.assert_not_called()
        self.canal.basic_ack.assert_not_called()
        self.conexao.close.assert_called_once_with()

    def test_falha_ao_exibir_encerra_sem_ack(self):
        self.canal.start_consuming.side_effect = self.entregar
        with patch("conexao.pika.BlockingConnection", return_value=self.conexao):
            with patch("consumidor.exibir_aviso", side_effect=OSError("Saída indisponível")):
                codigo, _, erros = self.executar()
        self.assertEqual(codigo, 1)
        self.assertIn("Falha ao exibir", erros)
        self.canal.basic_ack.assert_not_called()
        self.conexao.close.assert_called_once_with()

    def test_falha_no_ack_tenta_reconectar(self):
        self.canal.start_consuming.side_effect = self.entregar
        self.canal.basic_ack.side_effect = pika.exceptions.StreamLostError()
        with (
            patch("conexao.pika.BlockingConnection", return_value=self.conexao) as criar,
            patch("consumidor.time.sleep", side_effect=KeyboardInterrupt()) as esperar,
        ):
            codigo, saida, erros = self.executar()
        self.assertEqual(codigo, 0)
        self.assertIn("Aula às 19h", saida)
        self.assertIn("StreamLostError", erros)
        criar.assert_called_once()
        esperar.assert_called_once_with(1)
        self.canal.basic_ack.assert_called_once_with(delivery_tag=43)
        self.conexao.close.assert_called_once_with()

    def test_ctrl_c_fecha_conexao_e_encerra_normalmente(self):
        self.canal.start_consuming.side_effect = KeyboardInterrupt()
        with patch("conexao.pika.BlockingConnection", return_value=self.conexao):
            codigo, saida, erros = self.executar()
        self.assertEqual(codigo, 0)
        self.assertEqual(erros, "")
        self.assertIn("Consumidor A encerrado", saida)
        self.canal.basic_ack.assert_not_called()
        self.conexao.close.assert_called_once_with()

    def test_rejeita_argumentos_invalidos_antes_de_conectar(self):
        for argv in ([], ["--nome", "D"], ["--nome", "A", "--limite", "-1"],
                     ["--nome", "A", "--limite", "invalido"]):
            with self.subTest(argv=argv):
                with patch("conexao.pika.BlockingConnection") as criar:
                    with patch("sys.stderr", new_callable=io.StringIO):
                        with self.assertRaises(SystemExit) as captura:
                            consumidor.main(argv)
                self.assertEqual(captura.exception.code, 2)
                criar.assert_not_called()

    def test_configuracao_invalida_retorna_2_sem_conectar(self):
        with patch.dict(os.environ, {"RABBITMQ_PORT": "invalida"}):
            with patch("conexao.pika.BlockingConnection") as criar:
                codigo, _, erros = self.executar()
        self.assertEqual(codigo, 2)
        self.assertIn("Configuração inválida", erros)
        criar.assert_not_called()

    def test_autenticacao_ou_acesso_recusado_retorna_2(self):
        for classe in (pika.exceptions.ProbableAuthenticationError,
                       pika.exceptions.ProbableAccessDeniedError):
            with self.subTest(erro=classe.__name__):
                with patch("conexao.pika.BlockingConnection", side_effect=classe()):
                    codigo, _, erros = self.executar()
                self.assertEqual(codigo, 2)
                self.assertIn("Autenticação ou acesso recusado", erros)

    def test_fila_inexistente_ou_sem_permissao_retorna_2(self):
        for numero, motivo in ((404, "NOT_FOUND"), (403, "ACCESS_REFUSED")):
            with self.subTest(codigo_broker=numero):
                self.setUp()
                self.canal.basic_consume.side_effect = (
                    pika.exceptions.ChannelClosedByBroker(numero, motivo)
                )
                with patch("conexao.pika.BlockingConnection", return_value=self.conexao):
                    codigo, _, erros = self.executar()
                self.assertEqual(codigo, 2)
                self.assertIn(motivo, erros)
                self.assertIn("preparar.py", erros)
                self.canal.basic_ack.assert_not_called()
                self.conexao.close.assert_called_once_with()

    def test_falhas_temporarias_tentam_reconectar(self):
        for etapa in ("abertura", "qos", "registro", "consumo", "fechamento"):
            with self.subTest(etapa=etapa):
                self.setUp()
                with (
                    patch("conexao.pika.BlockingConnection", return_value=self.conexao) as criar,
                    patch("consumidor.time.sleep", side_effect=KeyboardInterrupt()) as esperar,
                ):
                    operacao = {
                        "abertura": criar,
                        "qos": self.canal.basic_qos,
                        "registro": self.canal.basic_consume,
                        "consumo": self.canal.start_consuming,
                        "fechamento": self.conexao.close,
                    }[etapa]
                    operacao.side_effect = pika.exceptions.StreamLostError()
                    codigo, _, erros = self.executar()
                self.assertEqual(codigo, 0)
                self.assertIn("StreamLostError", erros)
                criar.assert_called_once()
                esperar.assert_called_once_with(1)
                self.canal.basic_ack.assert_not_called()
                if etapa != "abertura":
                    self.conexao.close.assert_called_once_with()

    def test_falha_controlada_exibe_e_encerra_sem_ack(self):
        self.canal.start_consuming.side_effect = self.entregar
        with (
            patch("conexao.pika.BlockingConnection", return_value=self.conexao),
            patch("consumidor.time.sleep") as esperar,
        ):
            codigo, saida, erros = self.executar(["--nome", "A", "--falhar-antes-ack"])
        self.assertEqual(codigo, 3)
        self.assertIn("Aula às 19h", saida)
        self.assertIn(self.mensagem["id"], erros)
        self.canal.basic_ack.assert_not_called()
        self.conexao.close.assert_called_once_with()
        esperar.assert_not_called()

    def test_reconexao_preserva_contagem_total_do_limite(self):
        primeira = Mock(is_open=True)
        canal_anterior = primeira.channel.return_value = Mock(spec_set=BlockingChannel)

        def receber_e_falhar():
            callback = canal_anterior.basic_consume.call_args.kwargs["on_message_callback"]
            callback(canal_anterior, self.entrega, self.propriedades, self.corpo)
            raise pika.exceptions.StreamLostError()

        canal_anterior.start_consuming.side_effect = receber_e_falhar
        self.canal.start_consuming.side_effect = self.entregar
        with (
            patch("conexao.pika.BlockingConnection", side_effect=[primeira, self.conexao]) as criar,
            patch("consumidor.time.sleep") as esperar,
        ):
            codigo, saida, erros = self.executar(["--nome", "A", "--limite", "2"])
        self.assertEqual(codigo, 0)
        self.assertIn("2 ACK(s)", saida)
        self.assertIn("Nova tentativa", erros)
        self.assertEqual(criar.call_count, 2)
        canal_anterior.stop_consuming.assert_not_called()
        self.canal.stop_consuming.assert_called_once()
        esperar.assert_called_once_with(1)
        primeira.close.assert_called_once()
        self.conexao.close.assert_called_once()

    def test_recusa_de_conexao_nao_tenta_reconectar(self):
        with (
            patch("conexao.pika.BlockingConnection",
                  side_effect=pika.exceptions.ConnectionClosedByBroker(530, "NOT_ALLOWED")) as criar,
            patch("consumidor.time.sleep") as esperar,
        ):
            codigo, _, erros = self.executar()
        self.assertEqual(codigo, 2)
        self.assertIn("530", erros)
        criar.assert_called_once()
        esperar.assert_not_called()

    def test_reconecta_apos_perda_de_tcp_durante_a_negociacao(self):
        falha = pika.exceptions.IncompatibleProtocolError(
            repr(pika.exceptions.StreamLostError("Transport indicated EOF"))
        )
        self.canal.start_consuming.side_effect = self.entregar
        with (
            patch("conexao.pika.BlockingConnection", side_effect=[falha, self.conexao]) as criar,
            patch("consumidor.time.sleep") as esperar,
        ):
            codigo, saida, erros = self.executar(["--nome", "A", "--limite", "1"])
        self.assertEqual(codigo, 0)
        self.assertEqual(criar.call_count, 2)
        esperar.assert_called_once_with(1)
        self.canal.basic_ack.assert_called_once_with(delivery_tag=43)
        self.assertIn("1 ACK(s)", saida)
        self.assertIn("Nova tentativa", erros)

    def test_incompatibilidade_real_de_protocolo_encerra_sem_reconectar(self):
        with (
            patch("conexao.pika.BlockingConnection", side_effect=(
                pika.exceptions.IncompatibleProtocolError("versão não suportada")
            )) as criar,
            patch("consumidor.time.sleep") as esperar,
        ):
            codigo, _, erros = self.executar()
        self.assertEqual(codigo, 2)
        self.assertIn("Configuração inválida", erros)
        criar.assert_called_once()
        esperar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
