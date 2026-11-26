# Testes automatizados do SOC Lab

## Instalação da dependência de desenvolvimento

No ambiente virtual do projeto, execute:

```bash
python3 -m pip install -r requirements-dev.txt
```

## Executar toda a suíte

Na pasta raiz do projeto:

```bash
python3 -m pytest -v
```

## Executar um grupo específico

```bash
python3 -m pytest tests/test_flow.py -v
python3 -m pytest tests/test_flow_controller.py -v
python3 -m pytest tests/test_evaluator.py -v
python3 -m pytest tests/test_engine.py -v
python3 -m pytest tests/test_run_manager.py -v
python3 -m pytest tests/test_integration.py -v
```

## Organização

- `test_flow.py`: validação das definições de fluxo.
- `test_flow_controller.py`: transições, timeout, conclusão e rejeição de respostas inválidas.
- `test_evaluator.py`: avaliação automática e sinalização de avaliação manual.
- `test_engine.py`: geração, interrupção, delays e erros de gravação.
- `test_run_manager.py`: ciclo de vida da Run, respostas, parada, histórico e erros.
- `test_integration.py`: cenários ponta a ponta com múltiplos fluxos e sincronização.

Os testes substituem a persistência do histórico e a gravação de eventos por mocks. Portanto, não devem alterar `simulator/runs/history.json`, `events/simulated_events.jsonl` nem exigir Elasticsearch, Kibana, Filebeat ou Docker em execução.

A avaliação `manual` continua deliberadamente adiada: a suíte verifica que o RunManager a identifica e não a trata como avaliação automática.
- `test_persistence.py`: leitura/gravação do histórico e escrita JSONL em diretório temporário.

## Observações sobre sincronização

A Engine sinaliza separadamente o início e o término de cada fluxo. O RunManager só aceita respostas depois que a Engine iniciou o fluxo e antes de ela sinalizar sua conclusão. A troca desses sinais ocorre sob o mesmo lock usado para processar respostas, evitando aceitar respostas na janela entre dois fluxos.
