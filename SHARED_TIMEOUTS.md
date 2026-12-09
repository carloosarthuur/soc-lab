# Prazos compartilhados entre fluxos

O formato antigo continua funcionando: sem `timeout_group` ou `timeout_seconds`, o fim do último evento fecha a janela de ações e dispara a transição `timeout` normalmente.

Para uma ameaça com prazo que não deve reiniciar a cada ação, configure os mesmos parâmetros nos fluxos que representam estados alternativos daquela fase:

```python
SimulationFlow(
    id="conta_desabilitada",
    events=[...],
    evaluation={"type": "automatic", "answers": {...}},
    transitions={"server_isolated": "contained", "timeout": "exfiltrated"},
    timeout_group="exfiltracao",
    timeout_seconds=900,
)
```

* O primeiro fluxo visitado de cada grupo inicia o cronômetro. Outros fluxos do grupo reutilizam o mesmo prazo, mesmo após sair do grupo e voltar. Todos devem especificar a mesma duração positiva em segundos. Cada Run e cada instância possuem cronômetros próprios.
* A janela de ações permanece aberta até o prazo, ainda que todos os eventos do fluxo já tenham sido emitidos. Eventos que ainda não tenham sido emitidos quando o prazo expira são descartados. Coloque a consequência irreversível (exfiltração bem-sucedida, por exemplo) no fluxo de destino do `timeout`, não em um evento agendado no próprio limite.
* O relógio monotônico não depende de ajustes de data/hora. O RunManager verifica o prazo sob o mesmo lock das ações, rejeitando respostas atrasadas (`flow_timeout`). O status volta a aceitar ações somente quando o próximo fluxo estiver ativo; a aplicação pode consultar o status novamente.
* Transições para um grupo novo iniciam o cronômetro daquele grupo; uma Run reiniciada recebe novos cronômetros. A interrupção administrativa continua imediata e não gera o fluxo de falha por timeout.
* Os prazos não modificam `@timestamp`; eventos históricos continuam com `timestamp_offset` relativo ao início da Run. O intervalo entre eventos permanece definido por `delay` relativo ao início/execução de cada fluxo; o recurso compartilha o prazo de intervenção, não a sequência de eventos. Evite repetir evidências indevidamente ao escrever os fluxos de um mesmo grupo.
