"""Executa os testes locais e, opcionalmente, um RabbitMQ descartável."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
import uuid


RAIZ = Path(__file__).resolve().parent


def executar(comando, ambiente=None, capturar=False, timeout=180):
    return subprocess.run(
        comando, cwd=RAIZ, env=ambiente, check=True, timeout=timeout,
        capture_output=capturar, text=True, encoding="utf-8", errors="replace",
    )


class BrokerTeste:
    """Administra somente o projeto de nome único criado por esta execução."""

    def __init__(self):
        self.projeto = f"mensagens-confiaveis-testes-{uuid.uuid4().hex[:12]}"
        self.ambiente = os.environ.copy()
        self.ambiente.update(
            RABBITMQ_HOST="127.0.0.1", RABBITMQ_PORT="0",
            RABBITMQ_MANAGEMENT_PORT="0", PYTHONUTF8="1", PYTHONUNBUFFERED="1",
        )
        self.comando = [
            "docker", "compose", "--project-name", self.projeto,
            "--env-file", os.devnull, "--file", str(RAIZ / "compose.yaml"),
        ]
        # As portas zero são usadas só pelo Compose. A porta AMQP atribuída
        # pelo Docker é informada separadamente aos clientes.
        self.ambiente_compose = self.ambiente.copy()

    def compose(self, *argumentos, capturar=False):
        return executar(self.comando + list(argumentos),
                        self.ambiente_compose, capturar)

    def iniciar(self):
        # Depois da primeira atribuição automática, manter o endereço dos
        # clientes durante paradas e recriações do container.
        self.ambiente_compose["RABBITMQ_PORT"] = self.ambiente["RABBITMQ_PORT"]
        try:
            self.compose("up", "-d", "--wait", "--wait-timeout", "120")
        except subprocess.SubprocessError:
            # Guardar o diagnóstico no terminal antes de remover o container.
            self.compose("logs", "--tail", "80", "rabbitmq")
            raise
        endereco = self.compose("port", "rabbitmq", "5672", capturar=True).stdout.strip()
        self.ambiente["RABBITMQ_PORT"] = str(int(endereco.rsplit(":", 1)[1]))

    def __enter__(self):
        sistema = executar(["docker", "info", "--format", "{{.OSType}}"],
                           capturar=True).stdout.strip()
        if sistema != "linux":
            raise RuntimeError("Use o Docker Desktop com containers Linux.")
        configuracao = json.loads(self.compose("config", "--format", "json",
                                              capturar=True).stdout)
        credenciais = configuracao["services"]["rabbitmq"]["environment"]
        self.ambiente["RABBITMQ_USER"] = credenciais["RABBITMQ_DEFAULT_USER"]
        self.ambiente["RABBITMQ_PASSWORD"] = credenciais["RABBITMQ_DEFAULT_PASS"]
        print(f"Broker isolado: {self.projeto}", flush=True)
        try:
            self.iniciar()
        except BaseException:
            self.compose("down", "--volumes", "--timeout", "10")
            raise
        return self

    def __exit__(self, tipo, erro, traceback):
        self.compose("down", "--volumes", "--timeout", "10")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--com-broker", action="store_true",
        help="Inclui integração, persistência e reconexão em um broker isolado.",
    )
    args = parser.parse_args(argv)
    try:
        print("Executando testes locais sem broker...", flush=True)
        executar([sys.executable, "-m", "unittest", "discover", "-s", "testes",
                  "-p", "teste_*.py", "-v"])
        if args.com_broker:
            from testes.recuperacao_broker import TesteRecuperacao

            with BrokerTeste() as broker:
                print("Executando testes de integração...", flush=True)
                executar([sys.executable, "-m", "unittest", "discover", "-s", "testes",
                          "-p", "integracao_*.py", "-v"], broker.ambiente)
                nomes = unittest.defaultTestLoader.getTestCaseNames(TesteRecuperacao)
                suite = unittest.TestSuite(TesteRecuperacao(nome, broker) for nome in nomes)
                if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
                    return 1
    except KeyboardInterrupt:
        print("Validação interrompida.", file=sys.stderr)
        return 130
    except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as erro:
        print(f"Validação falhou: {erro}", file=sys.stderr)
        return 1
    print("Validação concluída com sucesso.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
