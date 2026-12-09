# Campos adicionais dos eventos

A Engine continua aceitando os acontecimentos existentes (`user`, `source_ip`,
`outcome`, `delay`, etc.). O dicionário opcional `fields` acrescenta informações
sem alterar o timestamp, o resultado ou outros campos básicos.

```python
{
    "delay": 0,
    "user": "tester",
    "source_ip": "10.50.10.11",
    "outcome": "success",
    "host": "example-server",
    "action": "file_read",
    "dataset": "soc.files",
    "provider": "file_service",
    "category": "file",
    "type": "access",
    "fields": {
        "destination.ip": "10.50.20.40",
        "file.name": "report.txt",
        "file.path": "/projects/report.txt",
        "file.size": 2048,
    },
}
```

Os nomes pontuados são convertidos em objetos JSON aninhados. O resultado pode
ser usado tanto nos fluxos quanto na futura biblioteca de geração de ruídos.
`timestamp_offset` continua funcionando como antes.

## Contrato

A lista dos campos aceitos e suas validações está em
`simulator/core/event_fields.py`. IPs devem ser válidos, portas são inteiros
entre 0 e 65535, tamanhos/contadores são inteiros não negativos, códigos HTTP
são inteiros de 100 a 599 e os campos de lista recebem listas/tuplas não vazias.
Campos desconhecidos e tentativas de sobrescrever os campos básicos são
rejeitados. A lista poderá crescer quando os cenários exigirem novos campos.

`destination.*`, `process.*`, `file.*`, `email.*`, `network.*`, `url.*`,
`http.*` e demais campos ECS da lista seguem os nomes do Elastic Common Schema.
`soc.session.id` e `soc.repository.name` são extensões
locais para correlacionar sessões e repositórios, não campos oficiais do ECS.

Referência: https://www.elastic.co/guide/en/ecs/8.17/ecs-field-reference.html

## Elasticsearch

Este patch valida a forma dos dados no Python, não instala index templates nem
modifica índices existentes. `setup.template.enabled: false` no Filebeat
significa que não se deve presumir que os tipos do ECS estejam instalados.
Antes de gerar os novos eventos no ambiente real, verificar os mapeamentos dos
índices `soc-events-*` e configurar um template compatível com ECS: IPs como
`ip`, contadores e portas como `long`, e os identificadores/textos com os tipos
previstos pelo ECS (campos locais de ID/nome como `keyword`). Não alterar tipos
incompatíveis de índices existentes em lugar, nem excluir dados sem autorização.
