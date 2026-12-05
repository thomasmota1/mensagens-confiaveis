# Mensagens Confiáveis

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Pika 1.3.2](https://img.shields.io/badge/Pika-1.3.2-3776AB)
![RabbitMQ 4.4.1](https://img.shields.io/badge/RabbitMQ-4.4.1-FF6600?logo=rabbitmq&logoColor=white)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)

Trabalho de Sistemas Distribuídos: um sistema de mensagens com entrega confiável,
usando uma central de avisos de disciplinas como exemplo.

> **Em desenvolvimento.** Estão disponíveis o RabbitMQ local, a preparação
> de exchange, filas e bindings e o produtor de avisos JSON. Os consumidores
> e os mecanismos completos de confiabilidade ainda serão implementados.

## Objetivo e exemplo de uso

Professores podem publicar avisos sobre SD e PDM. Com as assinaturas preparadas,
o RabbitMQ encaminha cada aviso às filas interessadas. O processamento por
consumidores será acrescentado posteriormente.

O comando `preparar.py` cadastra as seguintes assinaturas:

| Assinatura | Filtro de tópico | Avisos recebidos no exemplo | Fila |
| --- | --- | --- | --- |
| A | `avisos.sd` | Apenas SD | `mensagens-confiaveis.assinatura.A` |
| B | `avisos.pdm` | Apenas PDM | `mensagens-confiaveis.assinatura.B` |
| C | `avisos.*` | SD e PDM | `mensagens-confiaveis.assinatura.C` |

Por exemplo, um aviso publicado em `avisos.sd` deverá chegar a A e C. Um aviso
em `avisos.pdm` deverá chegar a B e C. No filtro de C, `*` corresponde a
exatamente uma palavra do tópico: também permite `avisos.redes`, caso esse
tópico seja utilizado, mas não `avisos.sd.provas`.

A, B e C identificam assinaturas. Cada assinatura tem sua própria fila.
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
A publicação básica está disponível. Confirmações de publicação, processamento
e recuperação desse fluxo ainda serão implementados.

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
existente. A persistência de mensagens após reinício ainda não foi verificada.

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

Os testes cobrem configuração e fechamento da conexão, declarações da
topologia, argumentos do produtor, criação do JSON, metadados e falhas de
publicação. As conexões e os canais são simulados. O teste com RabbitMQ real
tem um comando separado, descrito na seção de publicação.

Os 22 testes sem broker passaram na própria `.venv` do projeto: seis de conexão,
sete de topologia e nove de criação e publicação de avisos.

A instalação de Pika 1.3.2 e o `pip check` foram verificados na própria `.venv`
do projeto. A conexão AMQP abriu e encerrou normalmente, com código de retorno
`0`, antes e depois da recriação do container.
A conexão também foi confirmada após a atualização das credenciais. Ao alterar
usuário ou senha novamente, repita o verificador para confirmar o acesso com
os novos valores.

| Arquivo | Responsabilidade |
| --- | --- |
| `requirements.txt` | Versão fixa da dependência Pika |
| `conexao.py` | Parâmetros e ciclo de vida compartilhado da conexão |
| `verificar_conexao.py` | Verificação manual da conexão, sem topologia |
| `testes/teste_conexao.py` | Configuração e fechamento, sem exigir broker |
| `topologia.py` | Nomes, exchange, filas e filtros das três assinaturas |
| `preparar.py` | Preparação das assinaturas usando a conexão compartilhada |
| `testes/teste_topologia.py` | Declarações, filtros e tratamento de falhas de preparação |
| `produtor.py` | Argumentos, criação do aviso JSON e publicação na exchange existente |
| `testes/teste_produtor.py` | Corpo, metadados, argumentos e erros, sem exigir broker |
| `testes/integracao_produtor.py` | Verificação de publicação e roteamento com broker real |

## Preparar exchange, filas e bindings

Com o RabbitMQ em estado `healthy` e as dependências instaladas, execute:

```powershell
.\.venv\Scripts\python.exe preparar.py
$LASTEXITCODE
```

Resultado esperado:

```text
Exchange preparada: mensagens-confiaveis.avisos (topic, durável).
Assinatura A: mensagens-confiaveis.assinatura.A <- avisos.sd
Assinatura B: mensagens-confiaveis.assinatura.B <- avisos.pdm
Assinatura C: mensagens-confiaveis.assinatura.C <- avisos.*
Topologia preparada.
0
```

A exchange `mensagens-confiaveis.avisos` tem tipo `topic`, é durável e não tem
exclusão automática. Cada assinatura usa uma fila durável, não exclusiva e
sem exclusão automática. Os bindings ligam a exchange às filas pelos filtros
da tabela no início deste documento.

O comando abre um canal, declara todos os recursos e fecha a conexão, incluindo
seus canais. A saída de sucesso só aparece após concluir a preparação e o
fechamento. Ele pode ser repetido: recursos com os mesmos nomes e propriedades
são reutilizados, sem criar outras filas ou bindings duplicados. Se houver um
recurso com o mesmo nome e propriedades incompatíveis, o broker recusa a
declaração. O comando informa o erro e preserva os recursos existentes.
Uma falha pode deixar parte da topologia preparada; após corrigir a causa,
execute o comando novamente.

No painel, confira a exchange em **Exchanges** e as três filas em **Queues and
Streams**. Na exchange, devem aparecer os três bindings com `avisos.sd`,
`avisos.pdm` e `avisos.*`. O fechamento da conexão não remove esses recursos.

| Código de retorno | Significado |
| --- | --- |
| `0` | Topologia preparada e conexão encerrada |
| `1` | Falha AMQP; conferir broker, endereço, porta e disponibilidade |
| `2` | Configuração inválida, autenticação/acesso recusado ou declaração rejeitada pelo broker |

Prepare todas as assinaturas antes de publicar. O produtor usa a exchange
existente; as filas e os bindings determinam o encaminhamento. Durabilidade
da topologia e persistência de mensagens são verificações diferentes.

A preparação foi executada duas vezes consecutivas no RabbitMQ real, ambas com
código de retorno `0`. A API de gerenciamento confirmou uma exchange `topic`
durável, três filas com as propriedades descritas e exatamente três bindings
da aplicação, sem duplicação. Os recursos continuaram disponíveis após o
fechamento das conexões. As demais definições de exchanges, filas e bindings
do broker permaneceram inalteradas.

## Publicar um aviso

Com o RabbitMQ em estado `healthy`, execute `preparar.py` conforme a seção
anterior. Se a preparação terminar com código `0`, publique:

```powershell
.\.venv\Scripts\python.exe produtor.py --produtor professor1 --topico avisos.sd --mensagem "A aula de SD começa às 19h"
$LASTEXITCODE
```

Exemplo da saída do produtor, com um UUID diferente a cada execução:

```text
Aviso enviado: 550e8400-e29b-41d4-a716-446655440000
Tópico: avisos.sd
Envio sem confirmação do broker.
0
```

O produtor aceita `avisos.sd` e `avisos.pdm`. `--mensagem` é obrigatório e deve
conter texto; `--produtor` usa `produtor1` quando omitido e também deve conter
texto quando informado. O conteúdo é preservado, incluindo acentos e espaços.
Para publicar em PDM:

```powershell
.\.venv\Scripts\python.exe produtor.py --produtor professor2 --topico avisos.pdm --mensagem "O exercício de PDM está disponível"
```

O corpo enviado é um JSON em UTF-8 com os seguintes campos:

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "topico": "avisos.sd",
  "conteudo": "A aula de SD começa às 19h",
  "produtor": "professor1",
  "criada_em": "2026-12-05T12:00:00+00:00"
}
```

O UUID e a data em UTC são gerados uma vez por execução. O tópico também é
usado como `routing_key`, e o mesmo ID é enviado na propriedade `message_id`.
As propriedades incluem `content_type="application/json"`,
`content_encoding="utf-8"` e `delivery_mode=2` (mensagem persistente).
O produtor usa `abrir_conexao()` e fecha a conexão antes de anunciar o envio.

| Código de retorno | Significado |
| --- | --- |
| `0` | Envio e fechamento sem erro observado; sem confirmação do broker |
| `1` | Falha AMQP; conferir broker, endereço, porta e disponibilidade |
| `2` | Argumentos ou configuração inválidos, autenticação/acesso recusado ou canal encerrado pelo broker |
| `130` | Publicação interrompida com `Ctrl+C` |

Esta versão faz uma tentativa. Ainda não usa publisher confirms, detecção de
ausência de rota, armazenamento local ou reenvio. Código `0` não comprova
armazenamento, encaminhamento nem processamento do aviso. Mesmo com
`delivery_mode=2`, a confirmação de persistência depende de publisher confirms.
Uma falha durante o envio pode deixar seu resultado desconhecido; executar o
comando novamente gera outro ID.

### Conferir o encaminhamento

Sem consumidores ativos, uma publicação em cada tópico deve aumentar as
mensagens disponíveis nas filas conforme a tabela:

| Fila da assinatura | Após SD | Após PDM | Aumento total |
| --- | --- | --- | --- |
| A | +1 | 0 | +1 |
| B | 0 | +1 | +1 |
| C | +1 | +1 | +2 |

As contagens podem ser consultadas em **Queues and Streams** no painel.
Para verificar também o corpo e os metadados sem consumir os avisos dessas
filas, execute o teste separado:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s testes -p "integracao_produtor.py" -v
```

Ele cria uma exchange `topic` com nome único e três filas temporárias, aplica
os filtros das assinaturas, publica os dois avisos e confere os JSONs, IDs,
tópicos e propriedades. As filas são exclusivas da conexão de teste e removidas
no fechamento; a exchange de teste também é removida. O teste não depende de
`preparar.py` nem altera as filas da aplicação. Ele verifica publicação e
roteamento, sem verificar persistência após reinício ou processamento por
consumidores.

Na verificação local de 05/12/2026, os 22 testes sem broker passaram. O teste
de integração falhou na abertura da conexão com `AMQPConnectionError`; o Docker
Engine também estava indisponível. A publicação e o roteamento no broker real
ainda precisam ser validados pelo comando acima.

## Limites atuais

Estão disponíveis a conexão AMQP e a preparação da exchange, das filas e dos
bindings, além do produtor JSON. Ainda não há consumidores, ACK de
processamento, publisher confirms, detecção de ausência de rota, SQLite,
deduplicação, reenvio ou reconexão automática. A garantia planejada de entrega
pelo menos uma vez depende desses mecanismos. A marcação de mensagem
persistente já está no produtor; sua sobrevivência ao reinício e o roteamento
no broker real continuam pendentes de verificação.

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
- [RabbitMQ: propriedades e durabilidade de filas](https://www.rabbitmq.com/docs/queues)
