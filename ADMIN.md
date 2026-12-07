# Controle administrativo central

Execute a partir da raiz, com o ambiente virtual ativo:

```bash
bash setup.sh --teams 6
python3 -m simulator.admin --teams 6
```

Use `--teams 2` para testar duas equipes. Sem `--teams`, o administrador
seleciona todos os diretórios provisionados; se algum ainda estiver apenas
preparado (token ausente ou CHANGE_ME), o início será recusado.
Encerre os simuladores individuais antes de abrir o administrador.

O administrador usa um único processo Python, um RunManager e uma API
local por equipe, com locks, tokens, histórico e eventos independentes.
No modo terminal não há API administrativa. Os containers Docker devem estar ativos antes
do início; este módulo não inicia nem verifica a saúde das stacks Elastic.

Menu:

- 1: escolher cenário e iniciar uma rodada para todas as equipes (início
  concorrente, não sincronização de tempo real). Se uma Run estiver ativa,
  a rodada é recusada. Se houver falha parcial no início, as Runs iniciadas
  são interrompidas; os eventos/históricos permanecem.
- 2: consultar estado das Runs e das threads HTTP (não é teste de rede).
- 3: interromper todas as Runs, mantendo as APIs ativas.
- 4: reiniciar apenas a Run da equipe indicada, com confirmação explícita;
  usar exclusivamente por problema técnico. Cria novo ID e preserva dados.
  Não reinicia containers nem recupera uma API que tenha falhado.
- 0: parar as Runs e fechar as APIs; os containers permanecem ativos.

Não há reinício automático em caso de erro, ranking ou lógica de flags.
O processo administrativo é um ponto único de falha para as APIs; os
serviços Docker permanecem separados. A validação com seis equipes e a
medição do intervalo real entre os inícios ficam para o ensaio.

## Painel web local

```bash
python3 -m simulator.admin --teams 2 --web
```

Abra `http://localhost:8080` no navegador do servidor. Use `--web-port 8081`
se necessário. O modo terminal continua disponível sem `--web`.
O painel mostra os cenários cadastrados (atualmente força bruta e diagnóstico),
as Runs e o estado das threads HTTP. Não verifica o Elasticsearch nem mede
pontuação. Início, interrupção e reinício usam o mesmo controlador central.
A página se atualiza a cada dois segundos. Fechar a aba não encerra a rodada;
Ctrl+C no terminal encerra o administrador e suas APIs, preservando as stacks.

O painel possui endpoints administrativos **separados**, vinculados somente a
127.0.0.1, com validação de Host, Origin e token por sessão do processo contra
requisições cruzadas de navegador. Não há login: qualquer usuário local com
acesso ao painel pode administrá-lo. Não publique essa porta na LAN nem use
proxy/túnel para expô-la. Os tokens das equipes não são enviados ao painel.

### Limpeza manual de eventos

No painel, em Manutenção do ambiente, use **Limpar eventos de todas as equipes**.
O comando exige confirmação e ausência de Runs ativas. Atua somente nas equipes
selecionadas pelo administrador, remove arquivos JSONL, reinicia o registro de
leitura do Filebeat e remove documentos de `soc-events-*`, sem apagar índices,
volumes ou históricos. Se falhar, `.cleanup-pending` impede início e reinício
até repetir a limpeza com sucesso. Alertas derivados em índices de segurança
não são apagados por este comando. Não execute outros simuladores ou comandos
Docker de manutenção concorrentes. A limpeza é irreversível.
O menu de terminal do controlador central também oferece a opção 5 para limpar.
Se houver falha, o Filebeat da equipe afetada poderá permanecer parado até uma
nova tentativa bem-sucedida. Não use o simulador individual durante essa pendência.
