# Eventos históricos

Um modelo de evento pode opcionalmente indicar `timestamp_offset` em segundos, relativo ao `started_at` da Run. Valores válidos são zero ou negativos (inteiros ou decimais finitos). Sem esse campo, o horário de geração continua sendo utilizado. Exemplo:

```python
{"delay": 0, "timestamp_offset": -1200, "user": "lab", "source_ip": "192.0.2.1", "outcome": "success"}
```

Se uma Run começa às 14h00 UTC, esse evento terá `@timestamp` de 13h40 UTC. `delay` continua sendo a espera real antes da emissão; use zero para inserir os logs históricos imediatamente. `timestamp_offset` não é enviado como campo no ECS e não altera a hora do relógio do host, o timeout, as transições nem a ordem de escrita do JSONL. Todos os fluxos da mesma Run usam a mesma referência; uma nova Run obtém uma referência nova. A validação rejeita offsets inválidos antes de iniciar a Run.

Para contextualização inicial, utilize eventos em ordenação cronológica e `delay: 0`, seguidos de uma transição `timeout` para o fluxo atual. O tempo de ingestão e o horário de ocorrência são diferentes: no Discover, amplie o intervalo temporal para enxergar os logs anteriores. Regras do Elastic com janela curta não encontrarão necessariamente esses eventos históricos; configure alertas que detectem atividade atual e utilize o histórico como contexto, ou planeje uma janela de análise adequada. A funcionalidade não implementa prazos compartilhados entre fluxos; estes serão definidos separadamente para os cenários avançados.
