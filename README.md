# Mensagens Confiáveis

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Pika 1.3.2](https://img.shields.io/badge/Pika-1.3.2-3776AB)
![RabbitMQ 4.4.1](https://img.shields.io/badge/RabbitMQ-4.4.1-FF6600?logo=rabbitmq&logoColor=white)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)

Trabalho de Sistemas Distribuídos: um sistema de mensagens com entrega confiável,
usando uma central de avisos de disciplinas como exemplo.

> **Em desenvolvimento.** O RabbitMQ tem configuração para execução local.
> A publicação, as assinaturas e o processamento de avisos ainda serão implementados.

## Objetivo e exemplo de uso

Professores poderão publicar avisos sobre SD e PDM. O RabbitMQ encaminhará cada
aviso às assinaturas interessadas, permitindo vários produtores e consumidores.

As assinaturas previstas são:

| Assinatura | Filtro de tópico | Avisos recebidos no exemplo | Fila |
| --- | --- | --- | --- |
| A | `avisos.sd` | Apenas SD | Própria da assinatura A |
| B | `avisos.pdm` | Apenas PDM | Própria da assinatura B |
| C | `avisos.*` | SD e PDM | Própria da assinatura C |

Por exemplo, um aviso publicado em `avisos.sd` deverá chegar a A e C. Um aviso
em `avisos.pdm` deverá chegar a B e C. No filtro de C, `*` corresponde a
exatamente uma palavra do tópico: também permite `avisos.redes`, caso esse
tópico seja utilizado, mas não `avisos.sd.provas`.

A, B e C identificam assinaturas. Cada assinatura terá sua própria fila.
Instâncias que consomem a mesma fila dividem as entregas; assinaturas
independentes precisam de filas diferentes.

## Arquitetura e confiabilidade previstas

O fluxo será: produtores → exchange `topic` no RabbitMQ → filas das assinaturas
→ consumidores → registro do aviso no SQLite → ACK do consumidor.

O produtor guardará publicações pendentes antes do envio, aguardará a
confirmação do broker e identificará publicações sem fila compatível.
Uma publicação sem rota continuará pendente para reenvio, sem ser considerada
concluída. A confirmação de publicação, isoladamente, também pode ocorrer sem
encaminhamento a qualquer fila.

A verificação de rota permitirá detectar quando nenhuma fila receber a
publicação. Se apenas parte das assinaturas esperadas estiver cadastrada,
a publicação ainda poderá encontrar uma rota. Por isso, todas as filas e
seus vínculos com os tópicos deverão ser preparados antes das publicações.

O processamento consistirá em registrar o aviso no SQLite. O consumidor enviará
o ACK somente após concluir a transação de gravação. Esse ACK informa ao broker
o processamento de uma entrega; a confirmação ao produtor se refere à
publicação. São confirmações com responsabilidades diferentes.

Entregas sem ACK voltarão à fila após o fechamento do canal ou da conexão ser
detectado pelo broker e poderão ser reentregues. Os reenvios preservarão ID e
conteúdo. O reconhecimento de duplicatas será independente por assinatura,
usando os registros persistidos no respectivo banco SQLite.

Instâncias da mesma assinatura precisarão consultar o mesmo histórico para
reconhecer avisos já registrados por outra instância. Bancos SQLite independentes
não oferecerão deduplicação entre si. O uso simultâneo de instâncias da mesma
assinatura será documentado e verificado quando esse comportamento for implementado.

Consumidores em execução tentarão restabelecer a conexão e retomar o consumo
após falhas temporárias. Processos encerrados precisarão ser iniciados novamente.
Erros de credenciais ou de configuração exigirão correção.

A estratégia planejada é entrega **pelo menos uma vez**, com possibilidade de
duplicatas. Ela depende da preservação dos bancos e do volume do broker, de
exchange e filas duráveis, de mensagens persistentes e da recuperação dos
serviços, dos processos e dos reenvios. A garantia não cobre perda dos
armazenamentos nem execução única de efeitos externos, como envio de email.
Esses mecanismos ainda serão implementados.

## Tecnologias e responsabilidades

| Tecnologia | Versão ou ambiente | Responsabilidade |
| --- | --- | --- |
| Python | Versão mínima pretendida: 3.10; compatibilidade a verificar | Programas produtores e consumidores |
| Pika | `1.3.2` | Comunicação Python com o RabbitMQ |
| RabbitMQ | Imagem `rabbitmq:4.4.1-management` | Encaminhamento e armazenamento das entregas |
| Docker Compose | Docker Desktop no Windows, com WSL 2 e containers Linux | Definir e iniciar o serviço RabbitMQ e seu volume |
| SQLite (planejado) | Acesso pelo módulo `sqlite3` da biblioteca padrão do Python | Persistir publicações pendentes e avisos processados |

As verificações realizadas e seus limites são descritos nas seções abaixo.

## RabbitMQ no Windows/PowerShell

Instale o [Docker Desktop com WSL 2](https://docs.docker.com/desktop/setup/install/windows-install/)
e use o mecanismo de containers Linux. Execute os comandos na pasta do projeto.

### Conferir o ambiente e as portas

Antes de iniciar um broker, abra o Docker Desktop e confira:

```powershell
docker --version
docker compose version
docker info
docker ps -a --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
docker volume ls
Get-NetTCPConnection -State Listen -LocalPort 5672,15672 -ErrorAction SilentlyContinue
```

Se a consulta de portas exigir permissões, use `netstat -ano -p TCP` e procure
as portas 5672 e 15672 em estado de escuta. Se houver outro serviço nessas
portas, identifique-o antes de continuar; não pare ou remova recursos de outros
projetos. Há uma opção de portas alternativas abaixo.

Se `docker info` falhar, aguarde a inicialização do Docker Desktop e confira
o mecanismo Linux/WSL 2 antes de executar `docker compose up`.

### Iniciar e verificar

```powershell
docker compose config --quiet
docker compose up -d --wait --wait-timeout 120
docker compose ps
docker compose logs --tail 100 rabbitmq
```

O resultado esperado é o serviço `rabbitmq` em estado `healthy`. O healthcheck
executa `rabbitmq-diagnostics -q check_running` dentro do container para conferir
se a aplicação RabbitMQ está em execução. Validar a configuração com `config`
não inicia o broker nem comprova que ele está saudável.

| Acesso | Endereço padrão |
| --- | --- |
| AMQP, usado pelos clientes | `127.0.0.1:5672` |
| Painel de gerenciamento | [http://127.0.0.1:15672](http://127.0.0.1:15672) |

Para acessar o painel, use o usuário e a senha definidos em
`RABBITMQ_DEFAULT_USER` e `RABBITMQ_DEFAULT_PASS`, na seção `environment` do
`compose.yaml`. As duas portas são publicadas somente em `127.0.0.1`.

O nome do projeto Compose é `mensagens-confiaveis`. O volume
`mensagens-confiaveis_rabbitmq_dados` guarda `/var/lib/rabbitmq` e é reutilizado
nas próximas execuções. Mantenha o nome do projeto e o hostname para retomar
o mesmo armazenamento. As credenciais iniciais são criadas quando o volume
ainda está vazio.

Ao trocar as credenciais com um volume já existente, atualize também o cadastro
no RabbitMQ pelo painel ou pelo `rabbitmqctl`, mantendo as permissões no virtual
host `/`. Mantenha os padrões do cliente Python alinhados aos do Compose, ou
configure `RABBITMQ_USER` e `RABBITMQ_PASSWORD` na janela que executará o cliente.

### Usar portas alternativas

Se as portas padrão estiverem ocupadas, escolha duas portas livres, confira-as
antes de iniciar e defina nesta janela do PowerShell:

```powershell
$env:RABBITMQ_PORT = "5673"
$env:RABBITMQ_MANAGEMENT_PORT = "15673"
docker compose config --quiet
docker compose up -d --wait --wait-timeout 120
```

Nesse exemplo, o painel estará em `http://127.0.0.1:15673`. Dentro do container,
o RabbitMQ continua usando 5672 e 15672. As variáveis valem para a janela atual;
use a mesma porta AMQP nas janelas que executarão os clientes.

### Encerrar e preservar os dados

Para parar o serviço mantendo container e volume:

```powershell
docker compose stop rabbitmq
```

Para retomar, use novamente `docker compose up -d --wait --wait-timeout 120`.
Para remover os containers e a rede do projeto, preservando o volume:

```powershell
docker compose down
```

Para remover também o volume e apagar intencionalmente os dados do broker deste
projeto, use o comando abaixo. Esse não é o encerramento normal; os dados
armazenados nesse volume serão perdidos.

```powershell
docker compose down --volumes
```

### Verificações realizadas

O RabbitMQ alcançou o estado `healthy` com a imagem `rabbitmq:4.4.1-management`,
e o acesso ao painel foi verificado. O container também foi removido com
`docker compose down` e recriado em estado `healthy`, reutilizando o volume
existente. A persistência de mensagens será verificada quando o fluxo de
publicação e consumo estiver implementado.

## Conexão Python

Python executará os clientes no Windows. A biblioteca Pika fará a comunicação
AMQP com o RabbitMQ, executado pelo Docker. O Compose define o serviço, suas
portas, seu volume e sua verificação de saúde.

### Criar o ambiente e instalar

Instale Python; a versão mínima pretendida é 3.10. Na pasta do projeto:

```powershell
py --version
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

Se `py` não estiver disponível, use `python -m venv .venv` para criar o ambiente.
Depois, mantenha o executável explícito da `.venv` nos comandos. Não é necessário
ativar scripts do PowerShell. `requirements.txt` fixa `pika==1.3.2`.

### Abrir e fechar uma conexão real

Com o RabbitMQ em estado `healthy`, execute:

```powershell
.\.venv\Scripts\python.exe verificar_conexao.py
$LASTEXITCODE
```

Resultado esperado:

```text
Conexão AMQP aberta.
Conexão AMQP encerrada.
0
```

Essa verificação abre e fecha uma conexão AMQP. Não cria canais, exchange,
filas ou bindings, nem publica mensagens.

`conexao.py` oferece `criar_parametros()` para ler a configuração e
`abrir_conexao()` para usar a conexão em um bloco `with`. Ao sair desse bloco,
o `finally` fecha a conexão caso ela ainda esteja aberta, inclusive se houver
uma exceção no código que a utiliza.

### Configurar o cliente

| Variável de ambiente | Padrão | Uso |
| --- | --- | --- |
| `RABBITMQ_HOST` | `127.0.0.1` | Endereço do broker |
| `RABBITMQ_PORT` | `5672` | Porta AMQP publicada no Windows |
| `RABBITMQ_USER` | Padrão de `conexao.py`, alinhado a `RABBITMQ_DEFAULT_USER` do Compose | Usuário já cadastrado no broker |
| `RABBITMQ_PASSWORD` | Padrão de `conexao.py`, alinhado a `RABBITMQ_DEFAULT_PASS` do Compose | Senha desse usuário |

O cliente lê as variáveis da janela atual e não carrega arquivos `.env`.
Se o Compose usar uma porta alternativa, defina a mesma `RABBITMQ_PORT` na
janela do cliente. Alterar usuário e senha no cliente não altera o cadastro
do broker. `RABBITMQ_MANAGEMENT_PORT` configura apenas a porta do painel no Compose.

A conexão faz uma tentativa por execução, com timeouts de abertura. Ainda não
há reconexão automática. O verificador retorna:

| Código | Significado e ação |
| --- | --- |
| `0` | Conexão aberta e encerrada normalmente |
| `1` | Falha AMQP; conferir serviço, endereço, porta e disponibilidade |
| `2` | Configuração inválida ou autenticação/acesso recusado; corrigir os valores |

Um broker temporariamente indisponível pode permitir nova tentativa depois de
recuperado. Credenciais incorretas ou uma porta não numérica exigem correção;
repetir a execução com os mesmos valores não resolve esses erros.

### Testes locais sem broker

Após instalar as dependências:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s testes -p "teste_*.py" -v
```

São seis testes: valores padrão, configuração pelo ambiente, porta inválida
e fechamento da conexão no uso normal, após erro e quando ela já está encerrada.
Os testes substituem a abertura de conexão por um objeto simulado. Eles verificam
a configuração e o ciclo de vida do cliente; a conexão com RabbitMQ real deve
ser verificada separadamente pelo comando anterior.

A instalação de Pika 1.3.2, o `pip check` e os seis testes sem broker foram
verificados na própria `.venv` do projeto. A conexão AMQP abriu e encerrou
normalmente, com código de retorno `0`, antes e depois da recriação do container.
A conexão também foi confirmada após a atualização das credenciais. Ao alterar
usuário ou senha novamente, repita o verificador para confirmar o acesso com
os novos valores.

| Arquivo | Responsabilidade |
| --- | --- |
| `requirements.txt` | Versão fixa da dependência Pika |
| `conexao.py` | Parâmetros e ciclo de vida compartilhado da conexão |
| `verificar_conexao.py` | Verificação manual da conexão, sem topologia |
| `testes/teste_conexao.py` | Configuração e fechamento, sem exigir broker |

## Limites atuais

O fluxo de avisos ainda não está disponível. O projeto ainda não declara
exchange, filas ou bindings da aplicação, nem publica ou consome mensagens.
Persistência, confirmações e recuperação desse fluxo serão verificadas quando
os respectivos componentes estiverem implementados.

## Referências

- [Exemplos oficiais do RabbitMQ](https://github.com/rabbitmq/rabbitmq-tutorials)
- [RabbitMQ: roteamento por tópicos](https://www.rabbitmq.com/tutorials/tutorial-five-python)
- [RabbitMQ: ACKs de consumidores e confirmações de publicação](https://www.rabbitmq.com/docs/confirms)
- [RabbitMQ: confiabilidade e recuperação de falhas](https://www.rabbitmq.com/docs/reliability)
- [Repositório oficial do Pika](https://github.com/pika/pika)
- [Código do Pika na versão 1.3.2](https://github.com/pika/pika/tree/1.3.2)
- [Docker Compose: iniciar serviços e aguardar saúde](https://docs.docker.com/reference/cli/docker/compose/up/)
- [Docker Compose: encerrar serviços e remover volumes](https://docs.docker.com/reference/cli/docker/compose/down/)
- [RabbitMQ: administração de usuários e permissões](https://www.rabbitmq.com/docs/man/rabbitmqctl.8)
