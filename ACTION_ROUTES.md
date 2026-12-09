# Respostas alternativas por fluxo

O formato anterior (`evaluation={"type": "automatic", "expected": resposta}`) continua inalterado, inclusive respostas JSON. O novo formato opcional permite **uma entre várias ações exatas** em um mesmo fluxo, cada uma direcionada a um resultado nomeado:

```python
evaluation={
    "type": "automatic",
    "answers": {
        "isolate_host:pc-02": "host_isolated",
        "remove_email:msg-42": "email_removed",
    },
},
transitions={
    "host_isolated": "remove_remaining_email",
    "email_removed": "isolate_remaining_host",
    "timeout": "failure",
}
```

Cada fluxo seguinte exige a ação que ainda falta, podendo usar `expected` normalmente. Ambos os caminhos alcançam um fluxo de sucesso comum somente após as duas ações. O sistema não exige duas respostas simultâneas nem adiciona um estado global de incidentes; a posição no grafo de fluxos representa as ações já realizadas. O timeout continua independente das respostas e só pode ser emitido pelo motor. Não use resultados reservados `timeout`, `incorrect`, `manual` ou `complete` no mapa. Resultados nomeados devem existir em `transitions`; o destino pode ser um fluxo ou `None` para concluir. Não misture `answers` e `expected`.

A API mantém seu contrato: `{run_id, flow_id, answer}`; o resultado interno ou próximo fluxo não é revelado. Ações erradas retornam `stay`. Caso duas aplicações enviem ações quase simultaneamente, somente a primeira transição é solicitada; a outra deve atualizar o status e reenviar a ação na janela do novo fluxo quando apropriado. Nenhuma mudança no gerenciador de Runs, nas flags, nos ruídos ou no painel é necessária.
