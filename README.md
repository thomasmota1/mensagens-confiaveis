# Mensagens Confiáveis

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Pika 1.3.2](https://img.shields.io/badge/Pika-1.3.2-3776AB)
![RabbitMQ 4.4.1](https://img.shields.io/badge/RabbitMQ-4.4.1-FF6600?logo=rabbitmq&logoColor=white)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

Trabalho de Sistemas Distribuídos: uma central de avisos por tópicos com
confirmação de publicação, ACK manual, reentrega e reconexão.

O produtor aguarda a confirmação do RabbitMQ e os consumidores A, B e C enviam
ACK manual depois de exibir os avisos. O projeto inclui reconexão, simulação de
falha antes do ACK e validação automatizada com um broker isolado.

## Execução rápida

Requisitos: Python instalado no Windows, Docker Desktop aberto com containers
Linux e PowerShell na pasta do projeto. Os comandos abaixo partem de uma
instalação nova, sem avisos pendentes nas filas.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
docker compose up -d --wait --wait-timeout 120
.\.venv\Scripts\python.exe preparar.py
.\.venv\Scripts\python.exe produtor.py --topico avisos.sd --mensagem "Aviso de SD"
.\.venv\Scripts\python.exe produtor.py --topico avisos.pdm --mensagem "Aviso de PDM"
.\.venv\Scripts\python.exe consumidor.py --nome A --limite 1
.\.venv\Scripts\python.exe consumidor.py --nome B --limite 1
.\.venv\Scripts\python.exe consumidor.py --nome C --limite 2
```

A recebe SD, B recebe PDM e C recebe os dois avisos. Compare os IDs impressos
pelos produtores com os IDs exibidos pelos consumidores. Os comandos de consumo
são executados um após o outro para facilitar a conferência; também podem ser
iniciados em janelas separadas. Se as filas já tiverem mensagens, os limites
podem ser atingidos por avisos anteriores. O [roteiro manual](#roteiro-manual-de-demonstração)
e as seções abaixo explicam os demais cenários.

Para executar a validação completa em um **broker de teste isolado**, com o
Docker Desktop aberto:

```powershell
.\.venv\Scripts\python.exe validar.py --com-broker
$LASTEXITCODE
```

O resultado registrado foi **56 testes aprovados**: 49 locais, cinco de
integração e dois de recuperação. A validação cria e remove seus próprios
recursos Docker; a [saída integral](docs/evidencias/validacao-completa.txt)
permite conferir os casos executados. Depois de usar o broker normal, rode
`docker compose stop rabbitmq` para interrompê-lo sem remover o volume.

## Evidências para avaliação

| Requisito observado | Registro | O que conferir |
| --- | --- | --- |
| Broker e topologia | [Preparação e estado do RabbitMQ](docs/imagens/01_broker_topologia.png) | Exchange `topic`, filas A, B e C e broker saudável |
| Múltiplos clientes e tópicos | [Roteamento para A, B e C](docs/imagens/02_roteamento.png) | Mesmo ID de SD em A e C; mesmo ID de PDM em B e C |
| ACK e reentrega | [Falha antes do ACK](docs/imagens/03_reentrega_apos_falha.png) | Mesmo ID reaparece com `Reentrega: True` |
| Desconexão do broker | [Parada e tentativas de reconexão](docs/imagens/04_desconexao_e_tentativas.png) e [retomada](docs/imagens/05_recuperacao.png) | Produtor e consumidor prosseguem após o retorno do serviço |
| Testes automatizados | [49 locais e cinco de integração](docs/imagens/06_testes_locais_integracao.png), [dois de recuperação](docs/imagens/07_testes_recuperacao.png) e [encerramento](docs/imagens/08_validacao_recuperacao.png) | Três grupos com `OK` e código final `0` |

As capturas são da execução dos autores. A [leitura comentada dos registros](#registros-da-execução)
explica o que cada imagem demonstra e os limites de cada evidência.

## Objetivo e exemplo de uso

Professores podem publicar avisos sobre SD e PDM. Com as assinaturas preparadas,
o RabbitMQ encaminha cada aviso às filas interessadas e os consumidores exibem
os avisos no terminal.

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

## Arquitetura e confiabilidade

O produtor envia os avisos à exchange `topic`, que os encaminha às filas das
assinaturas. A exchange e as filas são duráveis, as mensagens são marcadas como
persistentes e o volume do RabbitMQ guarda os dados do broker.

O esquema abaixo apresenta o encaminhamento implementado em `topologia.py`.
As setas representam publicação e entrega; cada consumidor confirma apenas
o atendimento da sua própria fila.

```mermaid
flowchart TD
    P["Produtores Python"] -->|"avisos.sd ou avisos.pdm"| X
    subgraph R["RabbitMQ: topologia durável"]
        X["Exchange topic<br/>mensagens-confiaveis.avisos"]
        X -->|"avisos.sd"| QA["Fila da assinatura A"]
        X -->|"avisos.pdm"| QB["Fila da assinatura B"]
        X -->|"avisos.*"| QC["Fila da assinatura C"]
    end
    QA --> A["Consumidor A<br/>SD"]
    QB --> B["Consumidor B<br/>PDM"]
    QC --> C["Consumidor C<br/>SD e PDM"]
```

Um aviso de SD gera entregas independentes em A e C; um aviso de PDM, em B e C.
O ACK de uma assinatura não conclui a entrega das demais. O *publisher confirm*
é o retorno do broker ao produtor e não depende de todos os consumidores já
terem exibido o aviso. Fonte do esquema: implementação do projeto.

Cada consumidor valida o aviso e o processa ao exibi-lo no terminal. O
consumidor envia o ACK manual ao broker depois de concluir a exibição.

O produtor aguarda a confirmação de publicação (*publisher confirm*) e
detecta o caso em que nenhuma fila combina com o tópico. Uma única fila
compatível já permite o encaminhamento. Execute `preparar.py` para cadastrar
todas as assinaturas esperadas.

Publicações ainda não aceitas pelo broker existem apenas em memória e se perdem
ao encerrar o produtor.

O RabbitMQ pode reentregar uma mensagem cujo ACK ficou pendente quando o canal
ou a conexão fechou. Reenvios após a perda da confirmação de publicação e
reentregas de avisos já exibidos podem gerar duplicatas. Consumidores ativos
tentam se reconectar após falhas temporárias, com um segundo entre tentativas.
Processos encerrados precisam ser iniciados novamente.

A confirmação do produtor indica aceitação pelo broker; o ACK do consumidor
indica que a exibição terminou. Nenhuma dessas confirmações elimina a possibilidade
de duplicatas. Não há deduplicação nem garantia de processamento exatamente uma vez.

## Tecnologias e responsabilidades

| Tecnologia | Versão ou ambiente | Responsabilidade |
| --- | --- | --- |
| Python | Versão mínima pretendida: 3.10; compatibilidade a verificar | Programas produtores e consumidores |
| Pika | `1.3.2` | Comunicação Python com o RabbitMQ |
| RabbitMQ | Imagem `rabbitmq:4.4.1-management` | Encaminhamento e armazenamento das entregas |
| Docker Compose | Docker Desktop no Windows, com WSL 2 e containers Linux | Definir e iniciar o serviço RabbitMQ e seu volume |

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
existente. O comando de validação completa, descrito ao final, também verifica
mensagens persistentes e bindings após recriar o container com o mesmo volume.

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

Uma perda de TCP durante a negociação inicial pode ser informada pela Pika
1.3.2 como `IncompatibleProtocolError` contendo `StreamLostError`. A conexão
compartilhada reconhece esse caso como falha temporária de transporte, permitindo
as tentativas do produtor e a reconexão do consumidor. Outros erros de protocolo
continuam sendo tratados como configuração inválida.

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

Cada chamada de `abrir_conexao()` faz uma tentativa de conexão com prazo de
abertura. O produtor abre uma nova conexão a cada tentativa de publicação.
O verificador usa uma chamada de `abrir_conexao()`.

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

O comando `.\.venv\Scripts\python.exe validar.py` executa a mesma suíte e
retorna `0` quando todos os testes passam. Não exige Docker nem abre conexão AMQP.

Os testes simulam as conexões e os canais. Cobrem a topologia, o formato dos
avisos, as confirmações e tentativas do produtor e a ordem entre a exibição e
o ACK do consumidor, a falha controlada, a reconexão e a perda de TCP durante
a negociação inicial. Os 49 testes passaram na
`.venv` do projeto.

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
| `produtor.py` | Criação do aviso JSON, publicação confirmada e tentativas limitadas |
| `testes/teste_produtor.py` | Metadados, confirmação, erro de rota e reenvios, sem exigir broker |
| `testes/integracao_produtor.py` | Roteamento e ausência de rota com broker real |
| `consumidor.py` | Consumo por assinatura, validação, exibição e ACK manual |
| `testes/teste_consumidor.py` | Validação, ordem do ACK e falhas, sem exigir broker |
| `testes/integracao_consumidor.py` | Consumo, ACK e reentrega em filas de teste |
| `validar.py` | Execução dos testes e ciclo de vida de um broker isolado opcional |
| `testes/recuperacao_broker.py` | Persistência após recriação e reconexão após parada real |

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
Publicação confirmada pelo broker.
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
O produtor usa `confirm_delivery()` e publica com `mandatory=True`. Ele aguarda
a confirmação do RabbitMQ antes de anunciar o envio. Uma publicação sem fila
compatível encerra a execução com erro.

| Código de retorno | Significado |
| --- | --- |
| `0` | Publicação confirmada pelo broker com pelo menos uma fila compatível |
| `1` | Falha AMQP ou confirmação negativa depois das tentativas aplicáveis |
| `2` | Ausência de rota, argumentos ou configuração inválidos, acesso recusado ou canal encerrado pelo broker |
| `130` | Publicação interrompida com `Ctrl+C` |

Por padrão, o produtor faz até três tentativas, incluindo a inicial, com um
segundo entre elas. Use `--tentativas` para alterar esse total. Falhas
temporárias de conexão e confirmações negativas podem levar a um reenvio. As
tentativas da mesma execução mantêm o ID e o conteúdo. Um novo comando gera
outro ID.

### Conferir o encaminhamento

Sem consumidores ativos, uma publicação em cada tópico deve aumentar as
mensagens disponíveis nas filas conforme a tabela:

| Fila da assinatura | Após SD | Após PDM | Aumento total |
| --- | --- | --- | --- |
| A | +1 | 0 | +1 |
| B | 0 | +1 | +1 |
| C | +1 | +1 | +2 |

As contagens podem ser consultadas em **Queues and Streams** no painel. Os
testes de integração usam recursos próprios para conferir o roteamento, o
corpo e os metadados dos avisos.

## Consumir avisos com ACK manual

Com o RabbitMQ em execução e as assinaturas preparadas, execute cada comando
em uma janela do PowerShell.

| Assinatura | Comando |
| --- | --- |
| A | `.\.venv\Scripts\python.exe consumidor.py --nome A` |
| B | `.\.venv\Scripts\python.exe consumidor.py --nome B` |
| C | `.\.venv\Scripts\python.exe consumidor.py --nome C` |

Publique um aviso de SD e outro de PDM em outra janela. A e C exibem o aviso de
SD. B e C exibem o de PDM. Compare o ID mostrado pelo produtor com o ID exibido
pelos consumidores.

Cada consumidor usa a fila da sua assinatura, valida o JSON, exibe o aviso e
só então envia o ACK. `--limite 1` encerra o processo após enviar um ACK. O
padrão `--limite 0` mantém o consumo até `Ctrl+C` ou uma falha que encerre o
processo. O total de ACKs contado pelo limite é mantido entre reconexões.

| Código de retorno | Significado |
| --- | --- |
| `0` | Limite de ACKs atingido ou encerramento com `Ctrl+C` |
| `1` | Falha AMQP não recuperável automaticamente ou falha na exibição |
| `2` | Argumentos, configuração ou aviso inválidos; acesso ou consumo recusado |
| `3` | Falha controlada depois da exibição e antes do ACK |

Um aviso inválido encerra o consumidor sem ACK. A entrega volta à fila ao
fechar a conexão; a mensagem deve ser investigada antes de reiniciar o consumo.

### Demonstrar reentrega após a exibição

Encerre com `Ctrl+C` as instâncias anteriores da assinatura A e aguarde o
retorno do prompt antes de publicar. Caso outra instância continue consumindo
a fila A, ela poderá receber e confirmar o aviso antes da falha simulada.
Prepare as assinaturas com `preparar.py`, publique um aviso de SD e inicie
apenas uma instância de A com a falha controlada.

```powershell
.\.venv\Scripts\python.exe consumidor.py --nome A --falhar-antes-ack
$LASTEXITCODE
```

O consumidor exibe o aviso e encerra com código `3` antes do ACK. Execute
novamente com a opção de consumo normal.

```powershell
.\.venv\Scripts\python.exe consumidor.py --nome A --limite 1
```

O mesmo ID aparece novamente com `Reentrega: True`. Depois da exibição, o
consumidor envia o ACK e encerra. Consulte `$LASTEXITCODE` após o retorno do
prompt para conferir o código `0`. Cada exibição conta como processamento,
portanto esse cenário produz um processamento duplicado.

### Demonstrar reconexão

Mantenha um consumidor aberto e, em outra janela na pasta do projeto, pare e
inicie o broker preservando seu volume.

```powershell
docker compose stop rabbitmq
docker compose up -d --wait
```

O consumidor registra a falha e tenta se reconectar. Quando aparecer novamente
a mensagem de espera por avisos, publique um novo aviso no tópico da assinatura.
O consumidor deve exibi-lo e confirmar a entrega. A detecção da falha pode levar
alguns segundos. Erros de credenciais, fila ou configuração encerram o processo
para que os valores sejam corrigidos.

## Testes de integração com RabbitMQ

Com o broker em execução, rode a suíte de integração.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s testes -p "integracao_*.py" -v
```

Os cinco testes de publicação com rota, ausência de rota, consumo com ACK,
reentrega após falha controlada e retomada após reconexão passaram com RabbitMQ
4.4.1. A suíte cria e remove seus próprios recursos. O teste de reconexão
injeta uma exceção AMQP e verifica a retomada do consumo em uma nova conexão
com o broker real. O roteiro de parada e retorno do broker permite verificar
a recuperação após uma interrupção do serviço.

## Validação completa em um broker isolado

Com as dependências instaladas e o Docker Desktop aberto com containers Linux:

```powershell
.\.venv\Scripts\python.exe validar.py --com-broker
$LASTEXITCODE
```

O comando executa os 49 testes locais, inicia a mesma imagem do `compose.yaml`
em um projeto `mensagens-confiaveis-testes-<identificador>` e roda os cinco
testes de integração. Em seguida executa dois cenários adicionais:

1. Publica SD e PDM, repete a preparação e remove o container preservando seu
   volume. Após recriá-lo, publica outro aviso sem declarar novamente a
   topologia. Confere os IDs, o conteúdo e os tópicos nas filas A, B e C,
   incluindo as mensagens anteriores à recriação e os bindings recuperados.
2. Inicia um processo real de `consumidor.py`, para o broker e observa a
   tentativa de reconexão. Após o retorno do broker, verifica que o mesmo
   processo recebe um novo aviso, envia o ACK e encerra com código `0`.

As portas são atribuídas pelo Docker em `127.0.0.1`; a porta AMQP escolhida é
mantida nas reinicializações. Não é necessário liberar 5672 e 15672 nem alterar
variáveis na janela. As credenciais do broker de
teste são obtidas do Compose. O projeto de teste tem container, rede e volume
próprios. Ao terminar, inclusive em falhas de teste, o comando remove esses
recursos. O broker normal e as filas de outros projetos são preservados.

Cada etapa tem um prazo máximo. Se o processo for encerrado à força ou o Docker
ficar indisponível durante a limpeza, use o nome do projeto impresso na saída
para remover apenas os recursos daquela execução:

```powershell
docker compose -p <nome-do-projeto-de-teste> down --volumes
```

O resultado esperado é `Validação concluída com sucesso.` e código `0`.
Qualquer teste ou comando obrigatório que falhar produz código diferente de
zero. Não é necessário iniciar o broker normal nem executar `preparar.py`
antes dessa validação. A primeira execução pode precisar baixar a imagem.

### Roteiro manual de demonstração

Para observar as saídas no terminal, inicie o broker normal e prepare as
assinaturas. Em uma instalação nova, sem avisos pendentes nem consumidores
ativos, publique um aviso de cada tópico e consuma nesta ordem:

```powershell
docker compose up -d --wait --wait-timeout 120
.\.venv\Scripts\python.exe preparar.py
.\.venv\Scripts\python.exe produtor.py --produtor professor1 --topico avisos.sd --mensagem "Demonstração: aula de SD às 19h"
.\.venv\Scripts\python.exe produtor.py --produtor professor2 --topico avisos.pdm --mensagem "Demonstração: exercício de PDM disponível"
.\.venv\Scripts\python.exe consumidor.py --nome A --limite 1
.\.venv\Scripts\python.exe consumidor.py --nome B --limite 1
.\.venv\Scripts\python.exe consumidor.py --nome C --limite 2
```

A deve exibir somente SD, B somente PDM e C os dois. Compare os IDs com os
anunciados pelos produtores. Os três consumidores encerram após enviar os
ACKs correspondentes. Em filas já utilizadas, avisos anteriores também serão
consumidos e contam para o limite.

| Cenário | Como conferir | Resultado esperado |
| --- | --- | --- |
| Falha antes do ACK | Publicar outro SD e seguir a seção de reentrega | Código `3`; na segunda execução, mesmo ID e `Reentrega: True` |
| Reconexão | Manter A ativo e seguir a seção de parada e retorno | Nova mensagem de espera e consumo após o retorno |
| Persistência | Publicar sem consumidores, executar `docker compose down` e depois `up -d --wait`; consumir | Mesmos IDs disponíveis após recriação; preservar o volume |
| Ausência de rota | Executar a suíte de integração, que usa exchange própria sem bindings | `UnroutableError`, sem anunciar sucesso da publicação |

### Resultados e limites

Validação completa executada em 11/12/2026 no Windows/PowerShell, com Python
3.14.3, Pika 1.3.2, Docker Compose v5.7.1 e RabbitMQ 4.4.1 em container Linux:

| Grupo | Resultado observado |
| --- | --- |
| Testes locais sem broker | 49 aprovados |
| Integração AMQP | 5 aprovados |
| Persistência e reconexão com interrupção real | 2 aprovados |
| Encerramento da validação | Código `0`; container, rede e volume temporários removidos |

O total foi de 56 testes aprovados. A compatibilidade de execução com Python
3.10 continua sem validação específica.

Os testes verificam uma instância de RabbitMQ, com armazenamento local em
volume Docker. A recriação e a parada são controladas; não simulam corrupção
de disco, perda do volume, queda de energia ou tolerância à perda do host.
As duplicatas possíveis em reenvios e reentregas continuam fazendo parte do
comportamento descrito na arquitetura.

## Registros da execução

As capturas abaixo foram registradas na demonstração de 11/12/2026. Cada
imagem conserva as saídas originais e pode ser aberta em tamanho completo
clicando nela. Os títulos dos terminais identificam o papel de cada janela.

<details>
<summary>Preparação: broker saudável e assinaturas cadastradas</summary>

Antes das publicações, o serviço RabbitMQ foi iniciado e `preparar.py`
declarou a exchange, as três filas e seus filtros de tópico. O registro reúne
a saída da preparação e o estado do container.

[![Broker saudável e topologia preparada](docs/imagens/01_broker_topologia.png)](docs/imagens/01_broker_topologia.png)

O estado `Healthy` indica que o serviço passou no healthcheck do Compose; a
saída de `preparar.py` identifica os filtros de A, B e C. O healthcheck sozinho
não demonstra entrega de mensagens, verificada nos registros seguintes.
Fonte: execução pelos autores.

</details>

<details>
<summary>Roteamento: SD chega a A e C; PDM chega a B e C</summary>

Foram publicados dois avisos, com produtores lógicos `professor1` e
`professor2`, enquanto A, B e C aguardavam mensagens. A captura permite
comparar os IDs das publicações com os recebidos em cada assinatura.

[![Publicações e recebimento seletivo pelos consumidores A, B e C](docs/imagens/02_roteamento.png)](docs/imagens/02_roteamento.png)

O aviso de SD, com ID iniciado por `d1d233e4`, aparece em A e C. O de PDM,
iniciado por `7f5c213f`, aparece em B e C. São entregas independentes do mesmo
aviso em filas diferentes, conforme os bindings. Fonte: execução pelos autores.

</details>

<details>
<summary>Reentrega: falha antes do ACK e recuperação do mesmo aviso</summary>

O teste acompanha o aviso de ID iniciado por `376fe42b`. A primeira execução
de A exibe o conteúdo e encerra antes do ACK; a seguinte consome uma entrega
com `--limite 1`.

[![Falha anterior ao ACK, código 3, reentrega e encerramento com código zero](docs/imagens/03_reentrega_apos_falha.png)](docs/imagens/03_reentrega_apos_falha.png)

O código `3` marca a falha controlada. Na nova execução, o mesmo ID aparece
com `Reentrega: True`, seguido de um ACK enviado e retorno `0`. A repetição
decorre da entrega que ficou sem confirmação. Fonte: execução pelos autores.

</details>

<details>
<summary>Indisponibilidade: parada do broker e novas tentativas</summary>

O broker foi parado enquanto A aguardava avisos. Durante a interrupção, A
registrou falhas AMQP e continuou tentando se conectar. Um produtor executado
com `--tentativas 600` também repetiu a tentativa de publicação.

[![Broker parado, consumidor em reconexão e produtor repetindo o envio](docs/imagens/04_desconexao_e_tentativas.png)](docs/imagens/04_desconexao_e_tentativas.png)

Esse registro mostra a reação à indisponibilidade. O sucesso do envio e do
consumo só aparece na captura seguinte, após o retorno do broker. Fonte:
execução pelos autores.

</details>

<details>
<summary>Retomada: publicação e consumo após a interrupção do RabbitMQ</summary>

Neste registro, A permaneceu ativo enquanto o broker estava parado. A janela
B passou a executar um produtor com `--tentativas 600` durante a interrupção.
Após o reinício do serviço, a captura registra a conclusão do envio e do
consumo. Essa sequência também testa o produtor durante a parada, além do
roteiro simples de reconexão apresentado acima.

[![Retorno do broker, confirmação da publicação e recebimento com ACK](docs/imagens/05_recuperacao.png)](docs/imagens/05_recuperacao.png)

O ID iniciado por `adb3f100` é preservado nas tentativas e aparece no aviso
recebido por A. O valor `Reentrega: False` indica a primeira entrega dessa
publicação pelo broker; não é o cenário de falta de ACK anterior. A janela C
já estava encerrada e conserva saídas antigas. Fonte: execução pelos autores.

</details>

<details>
<summary>Validação automatizada: 49 testes locais e cinco de integração</summary>

O comando `validar.py --com-broker` executou primeiro os testes locais e depois
criou um broker isolado para os testes de integração. A captura reúne o fim da
primeira etapa e os resultados da segunda.

[![Quarenta e nove testes locais e cinco testes de integração aprovados](docs/imagens/06_testes_locais_integracao.png)](docs/imagens/06_testes_locais_integracao.png)

Os dois grupos terminam com `OK`. Os testes locais verificam regras do código;
os de integração exercitam publicação e consumo com RabbitMQ. Fonte: execução
pelos autores.

</details>

<details>
<summary>Validação automatizada: recuperação e encerramento</summary>

A etapa final recriou o broker mantendo o volume e também parou um broker real
enquanto um processo consumidor estava ativo. As capturas mostram os dois
cenários de recuperação e o término do comando de validação.

[![Testes de persistência e reconexão após parada do broker](docs/imagens/07_testes_recuperacao.png)](docs/imagens/07_testes_recuperacao.png)

Os dois testes de recuperação terminam com `OK`. O registro seguinte mostra a
limpeza dos recursos do broker isolado e o código de saída final.

[![Encerramento da validação completa e código de saída zero](docs/imagens/08_validacao_recuperacao.png)](docs/imagens/08_validacao_recuperacao.png)

O código `0` indica que a validação completa terminou com sucesso naquela
execução. Esses testes cobrem a recriação controlada com o mesmo volume e a
retomada após parada do serviço; não simulam perda do volume ou do host.
Fonte: execução pelos autores.

</details>

O [log integral da validação](docs/evidencias/validacao-completa.txt) documenta
os 49 testes locais, os cinco de integração e os dois de recuperação,
totalizando 56 aprovados. Os tempos registrados são 0,502 s, 1,555 s e
34,753 s, respectivamente; não incluem todo o tempo de inicialização e limpeza
dos recursos Docker.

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
