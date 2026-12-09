# Mapeamentos dos eventos do SOC Lab

O `setup.sh` instala `soc-lab-events-ecs` em cada Elasticsearch, após a
verificação de saúde e antes de iniciar/recriar o Filebeat. O template atende
somente `soc-events-*`, mantém os índices diários comuns e usa os tipos do
subconjunto ECS utilizado pelo simulador. Os campos `soc.*` são locais.

A instalação verifica o template efetivo usando a API de simulação. Não há
exclusão, reindexação, alteração de privilégios ou renovação de credenciais
por este módulo. Não altera mapeamentos de índices existentes. Uma instalação
com índices anteriores pode emitir aviso e precisa de migração ou limpeza
explicitamente autorizada antes de testar novos eventos no mesmo índice.

Para verificar apenas a instalação do template em uma stack em execução,
a partir da raiz do projeto: `python3 -m simulator.index_setup 01`.
Repita para as demais equipes. Não execute durante uma run.

A validação do Elasticsearch real continua necessária: a simulação do template
não substitui a ingestão de documentos e a checagem de `_field_caps`.
Consultas novas devem usar os campos canônicos (ex.: `source.ip`, `event.action`),
não os antigos subcampos dinâmicos `.keyword`. Revise consultas salvas se houver.
