# Mensagens Confiáveis

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Pika 1.3.2](https://img.shields.io/badge/Pika-1.3.2-3776AB)
![RabbitMQ 4.4.1](https://img.shields.io/badge/RabbitMQ-4.4.1-FF6600?logo=rabbitmq&logoColor=white)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)

Trabalho de Sistemas Distribuídos: um sistema de mensagens com entrega confiável,
usando uma central de avisos de disciplinas como exemplo.

> **Em desenvolvimento.** As tecnologias indicadas compõem a arquitetura
> planejada. Esta versão apresenta a proposta do sistema; a aplicação e os
> testes automatizados ainda não foram implementados.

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

## Tecnologias previstas

| Tecnologia | Versão ou ambiente previsto | Responsabilidade |
| --- | --- | --- |
| Python | Versão mínima pretendida: 3.10; compatibilidade a verificar | Programas produtores e consumidores |
| Pika | `1.3.2` | Comunicação Python com o RabbitMQ |
| RabbitMQ | Imagem `rabbitmq:4.4.1-management` | Encaminhamento e armazenamento das entregas |
| Docker Compose | Docker Desktop no Windows, com WSL 2 e containers Linux | Definir e iniciar o serviço RabbitMQ e seu volume |
| SQLite | Acesso pelo módulo `sqlite3` da biblioteca padrão do Python | Persistir publicações pendentes e avisos processados |

As versões efetivamente verificadas serão informadas após a implementação e
os testes dos respectivos componentes.

## Execução e testes

A aplicação ainda não está disponível para execução nesta versão. As instruções
de instalação no Windows/PowerShell, os comandos para iniciar e encerrar os
componentes e os exemplos de publicação, consumo e testes serão acrescentados
conforme essas funcionalidades estiverem implementadas e verificadas.

## Referências

- [Exemplos oficiais do RabbitMQ](https://github.com/rabbitmq/rabbitmq-tutorials)
- [RabbitMQ: roteamento por tópicos](https://www.rabbitmq.com/tutorials/tutorial-five-python)
- [RabbitMQ: ACKs de consumidores e confirmações de publicação](https://www.rabbitmq.com/docs/confirms)
- [RabbitMQ: confiabilidade e recuperação de falhas](https://www.rabbitmq.com/docs/reliability)
- [Repositório oficial do Pika](https://github.com/pika/pika)
- [Código do Pika na versão 1.3.2](https://github.com/pika/pika/tree/1.3.2)
