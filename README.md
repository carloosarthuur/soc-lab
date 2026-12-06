# SOC Lab

**Instalação atual:** consulte [INSTANCES.md](INSTANCES.md) para provisionar equipes com código compartilhado e dados isolados. Os exemplos de caminhos e comandos Compose da instalação antiga abaixo se referem ao modo legado (`--legacy`).

Laboratório didático de SOC. Um simulador em Python gera eventos de segurança em JSONL, o Filebeat os envia ao Elasticsearch e a investigação é feita no Kibana.

```
SimulationScenario → SimulationFlow → Engine → Event Writer → JSONL → Filebeat → Elasticsearch → Kibana
```

## Funcionamento

- Um cenário (`SimulationScenario`) define um ou mais fluxos (`SimulationFlow`).
- Cada fluxo é uma lista de eventos com um atraso (`delay`) antes de cada um.
- O `Engine` converte cada evento para o formato ECS e o Event Writer grava uma linha em `events/simulated_events.jsonl`.
- O Filebeat lê esse arquivo e envia os eventos para o índice `soc-events-AAAA.MM.DD` (a data é a do evento, não a do envio).
- Cada execução de um cenário é uma Run, registrada em `simulator/runs/history.json`.

O cenário disponível hoje é um ataque de força bruta SSH, com 7 eventos por Run: logins bem-sucedidos de `alice` e `bob`, quatro falhas seguidas do usuário `admin` e um login bem-sucedido de `carlos`.

## Requisitos

- Linux (incluindo WSL), com Docker e o plugin Docker Compose
- Python 3.10 ou superior (o código usa a sintaxe `str | None`)
- `curl`, `python3` e `base64` (usados pelo `setup.sh`)
- Cerca de 4 GB de RAM livres para os containers

## Instalação

1. Baixe o projeto:

   ```bash
   git clone git@github.com:carloosarthuur/soc-lab.git
   cd soc-lab
   ```

2. Ajuste o sistema (uma vez por máquina):

   ```bash
   sudo usermod -aG docker "$USER"
   sudo sysctl -w vm.max_map_count=262144
   echo 'vm.max_map_count=262144' | sudo tee /etc/sysctl.d/99-elasticsearch.conf
   ```

   Depois do `usermod`, faça logout e login para o grupo valer. O `vm.max_map_count` é exigência do Elasticsearch.

3. Suba a infraestrutura:

   ```bash
   bash setup.sh
   ```

   O script cria o `.env` a partir do `.env.example`, gera a senha do usuário `elastic`, sobe o Elasticsearch, cria o token do Kibana e a API key do Filebeat, grava tudo no `.env` e sobe o restante. Nada é exibido na tela. Pode ser executado de novo sem problema, e `bash setup.sh --force` gera credenciais novas.

4. Confira:

   ```bash
   docker compose ps
   ```

   Os três containers devem estar `Up`. O Kibana leva um ou dois minutos para responder em `http://localhost:5601`.

O Elasticsearch fica em `127.0.0.1:9200` e o Kibana em `127.0.0.1:5601`. As portas só aceitam conexões da própria máquina.

## Executar o simulador

Na pasta raiz do projeto:

```bash
python3 -m simulator.main
```

A opção `1` inicia o cenário de força bruta SSH. Deixe a Run terminar sozinha, o que leva cerca de um minuto e meio. Ctrl+C interrompe a Run e ela fica registrada como `stopped`.

## Ver os eventos no Kibana

1. Abra `http://localhost:5601` e entre com o usuário `elastic` e a senha de `ELASTIC_PASSWORD`, que está no `.env`.
2. Em Discover, crie a data view `soc-events-*`, com `@timestamp` como campo de tempo.
3. Ajuste o intervalo de datas para cobrir a Run (por exemplo, Today).

Pela linha de comando, a contagem de documentos é:

```bash
curl -u elastic "http://localhost:9200/soc-events-*/_count?pretty"
```

O comando pede a senha do `elastic`.

## Testes

```bash
python3 -m venv venv
source venv/bin/activate
python3 -m pip install -r requirements-dev.txt
python3 -m pytest -v
```

Mais detalhes em `TESTING.md`.

## Estrutura do projeto

```
soc-lab/
├── docker-compose.yml        Elasticsearch, Kibana e Filebeat
├── filebeat/filebeat.yml     lê events/*.jsonl e envia ao Elasticsearch
├── setup.sh                  prepara o .env e gera as credenciais
├── .env.example              modelo do .env
├── events/                   saída do simulador (JSONL)
├── simulator/
│   ├── main.py               menu de terminal
│   ├── core/                 engine, fluxo, controle de Run, avaliador
│   ├── scenarios/            cenários (brute_force.py)
│   ├── services/             gravação de eventos e histórico de Runs
│   └── runs/                 history.json (gerado ao executar)
├── participant/evaluators/   reservado, ainda vazio
├── tests/                    testes automatizados
└── archive/events/           arquivos de teste antigos
```

## Campos de um evento

Cada item de `events` em um `SimulationFlow` exige `delay`, `user`, `source_ip` e `outcome`. Os campos opcionais são `host`, `action`, `dataset`, `provider`, `category`, `type` e `message`. Sem eles, o evento sai como o evento SSH original (host `linux-server-01`, ação `ssh_login`, dataset `soc.authentication`, provedor `sshd`).

## Operação

- Parar sem perder dados: `docker compose down`
- Subir de novo: `docker compose up -d`
- Ver os logs de um serviço: `docker compose logs <serviço> --tail 50`
- Apagar tudo, incluindo índices e o registry do Filebeat: `docker compose down -v`. Depois disso, rode `bash setup.sh` outra vez, porque as credenciais deixam de existir no Elasticsearch.

Os dados do Elasticsearch ficam no volume `soc-lab_elasticsearch_data` e a posição de leitura do Filebeat em `soc-lab_filebeat_data`. Se o segundo for apagado, o Filebeat relê o arquivo de eventos inteiro e os documentos aparecem duplicados.

## Problemas comuns

- `permission denied` no `docker.sock`: o usuário não está no grupo `docker`, ou a sessão não foi renovada depois de adicioná-lo.
- Filebeat com `401` e `unable to find apikey`, ou Kibana com `failed to authenticate service account`: as credenciais do `.env` não existem neste Elasticsearch. Isso acontece quando o `.env` veio de outra máquina. Rode `bash setup.sh`.
- O `setup.sh` diz que o Elasticsearch recusou a senha: o volume já existe com outra senha. Use a senha original no `.env` ou, se puder perder os dados, rode `docker compose down -v` e execute o script de novo.
- Aviso WARN do Fleet sobre chave de criptografia nos logs do Kibana: pode ser ignorado por enquanto.

## Segurança

Este projeto é um laboratório local. A segurança do Elasticsearch está ligada e as portas só escutam em `127.0.0.1`, mas não exponha esses serviços na rede. O `.env` guarda senhas e chaves e nunca deve ser versionado (o `.gitignore` já o exclui, junto com o `.env.bak` que o `setup.sh` cria).

## Estado atual

Estão prontos o simulador com o cenário de força bruta, a ingestão até o Kibana e os testes automatizados. O cenário usa avaliação manual e o simulador ainda não tem interface para o participante enviar respostas.

## API REST (desenvolvimento)

O terminal administrativo e a API de participante compartilham o mesmo
RunManager no mesmo processo. Não execute outra instância na mesma pasta.
A API não possui endpoints administrativos. O terminal inicia, consulta e
interrompe Runs; a opção 0 encerra o simulador e a API.

```bash
python3 -m pip install -r requirements-dev.txt
export SOC_ACTION_TOKEN=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
python3 -m simulator.main --api
```

A API escuta apenas em 127.0.0.1:8000 (porta alterável com `--port`).
Para testar em outro terminal, disponibilize o mesmo token localmente sem
versioná-lo. Não exponha esta API HTTP à rede; TLS e isolamento ficam para
etapas posteriores.

```bash
curl -s http://127.0.0.1:8000/health
curl -s -H "Authorization: Bearer $SOC_ACTION_TOKEN" http://127.0.0.1:8000/run/status
```

`GET /health` verifica apenas a API. `GET /run/status` retorna status, run_id,
flow_id (somente enquanto aceita ações) e accepting_actions.
`POST /run/action` recebe `run_id`, `flow_id` e `answer` (valor JSON), com o
mesmo token. `accepted` indica processamento, não acerto: `action: stay`
não modifica o cenário; `transition_requested` solicita transição e
`run_completed` solicita conclusão. O cenário SSH original continua com
avaliação manual. Sem `--api`, o terminal funciona sem servidor HTTP.
