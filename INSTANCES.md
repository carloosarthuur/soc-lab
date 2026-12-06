# Instâncias independentes com código compartilhado

Execute os comandos a partir da raiz do SOC Lab (Linux/WSL). Instale as dependências Python em um único ambiente virtual.

```bash
bash setup.sh --teams 6 --prepare-only   # cria somente os diretórios
bash setup.sh --teams 6                 # prepara e sobe seis stacks
python3 -m simulator.main --team 01 --api
python3 -m simulator.main --team 02 --api
```

Sem `--teams`, o setup seleciona apenas a equipe 01. Sem `--team`, o simulador também seleciona a equipe 01. O setup não inicia os simuladores. As configurações de memória padrão são Elasticsearch 2g (heap 1g), Kibana 1500m (heap 768 MiB) e Filebeat 300m por equipe. Ajuste apenas as variáveis de memória no `.env` da equipe, caso necessário. O teste com seis stacks exige hardware adequado e deve ser feito antes da oficina.

```
soc-lab/
├── simulator/                # código único
├── filebeat/filebeat.yml     # configuração única
├── docker-compose.yml        # definição única
├── setup.sh
├── provision-teams.sh
├── team-compose.sh
└── instances/                # ignorado pelo Git
    ├── team-01/
    │   ├── .env               # credenciais e parâmetros próprios
    │   ├── events/            # simulated_events.jsonl
    │   └── runs/              # history.json
    └── team-02/               # mesma estrutura de dados
```

As equipes usam projetos Compose `soc-lab-instance-01`, `soc-lab-instance-02` etc. As portas Elasticsearch, Kibana e API da equipe n são respectivamente 9199+n, 5600+n e 7999+n. Cada projeto possui volumes e rede Docker próprios. A configuração permanece restrita ao localhost. O arquivo `.env` é privado e não deve ser compartilhado com participantes. O modo `--prepare-only` deixa as credenciais em `CHANGE_ME`; o setup real gera as credenciais. Não use esses placeholders para executar a API.

Operação da equipe 01:

```bash
bash team-compose.sh 01 ps
bash team-compose.sh 01 logs kibana --tail 50
bash team-compose.sh 01 down
```

O último comando preserva os volumes. Para voltar a iniciar a infraestrutura, execute `bash setup.sh --teams 1`. Se o simulador já estiver ativo, encerre-o antes de rodar novamente o setup (a verificação de portas recusa a porta API ocupada). A execução repetida preserva os arquivos `.env`, dados e credenciais válidas. `--force` renova as credenciais Kibana/Filebeat conforme a lógica existente.

## Transição da versão anterior

As pastas antigas e os volumes anteriores não são migrados nem apagados. Encerre os simuladores anteriores e pare as stacks que ocupam as portas antes de subir o novo formato. Os projetos Compose novos têm nomes diferentes dos anteriores para evitar reutilizar volumes com credenciais incompatíveis. O modo explícito `bash setup.sh --legacy` e `python3 -m simulator.main --legacy --api` mantém o uso da antiga instância da raiz. Não execute os modos antigo e novo simultaneamente nas mesmas portas. A migração de dados antigos, se necessária, deve ser planejada separadamente.
