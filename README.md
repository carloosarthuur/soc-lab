# SOC Lab

Laboratório didático de SOC: um simulador em Python gera eventos de segurança em
JSONL; o Filebeat os envia ao Elasticsearch, e a investigação é feita no
Kibana / Elastic Security.

Fluxo: `SimulationScenario → SimulationFlow → Engine → Event Writer → JSONL → Filebeat → Elasticsearch → Kibana`

## Pré-requisitos
- Docker e Docker Compose
- Python 3.10+ (o código usa a sintaxe `str | None`)

## Configuração
1. Copie `.env.example` para `.env` e preencha `ELASTIC_PASSWORD`,
   `KIBANA_SERVICE_TOKEN` e `FILEBEAT_API_KEY` no seu ambiente. Nunca versione o `.env`.
2. Suba a infraestrutura: `docker compose up -d`
   (Elasticsearch em `127.0.0.1:9200`, Kibana em `127.0.0.1:5601`).

## Executar o simulador
Na pasta raiz do projeto:

```bash
python3 -m simulator.main
```

Escolha a opção `1` para iniciar o cenário de força bruta SSH. Ctrl+C solicita a
interrupção da Run. Os eventos são gravados em `events/simulated_events.jsonl`
e o histórico das Runs em `simulator/runs/history.json`.

## Testes
Veja `TESTING.md`. Resumo: `python3 -m pip install -r requirements-dev.txt` e
`python3 -m pytest -v`.

## Campos opcionais de um evento
Cada item de `events` em um `SimulationFlow` exige `delay`, `user`, `source_ip` e
`outcome`. Opcionais (padrão = evento SSH original): `host`, `action`, `dataset`,
`provider`, `category`, `type`, `message`.
