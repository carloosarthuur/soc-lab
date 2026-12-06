#!/usr/bin/env bash
# Chamado pelo setup.sh. Não copia dados de execução nem credenciais.
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")"
root="$PWD"
die() { printf 'ERRO: %s\n' "$*" >&2; exit 1; }
usage() { echo 'Uso: bash setup.sh --teams N [--prepare-only]'; }
count="${1:-}"
[[ "$count" =~ ^[1-9][0-9]?$ ]] || { usage; exit 1; }
shift
prepare=0
if [[ "${1:-}" == --prepare-only ]]; then prepare=1; shift; fi
[[ $# -eq 0 ]] || { usage; exit 1; }
command -v git >/dev/null || die 'git não encontrado.'
command -v python3 >/dev/null || die 'python3 não encontrado.'
command -v tar >/dev/null || die 'tar não encontrado.'
[[ "$(git rev-parse --show-toplevel)" == "$root" ]] || die 'Execute a partir do repositório original.'
git diff --quiet HEAD -- || die 'Registre as alterações versionadas no Git antes de provisionar.'
# Evita que variáveis exportadas substituam a configuração de cada equipe.
for key in COMPOSE_PROJECT_NAME COMPOSE_FILE COMPOSE_ENV_FILES COMPOSE_DISABLE_ENV_FILE ELASTIC_PORT KIBANA_PORT SOC_API_PORT ELASTIC_MEMORY ES_HEAP KIBANA_MEMORY KIBANA_HEAP FILEBEAT_MEMORY ELASTIC_PASSWORD KIBANA_SERVICE_TOKEN FILEBEAT_API_KEY SOC_ACTION_TOKEN; do
  unset "$key"
done
base="$(dirname "$root")/soc-lab-teams"
[[ ! -L "$base" ]] || die 'Diretório de equipes é um link simbólico.'
mkdir -p "$base"
revision="$(git rev-parse HEAD)"
# Verifica todos os diretórios antes de iniciar qualquer serviço.
for ((i=1; i<=count; i++)); do
  printf -v team '%02d' "$i"
  dir="$base/soc-lab-$team"
  [[ ! -L "$dir" ]] || die "Link simbólico inesperado: $dir"
  if [[ -e "$dir" ]]; then
    [[ -f "$dir/.soclab-provisioned" && -f "$dir/.env" ]] || die "Diretório existente não gerenciado: $dir"
    [[ "$(cat "$dir/.soclab-provisioned")" == "$revision" ]] || die "Equipe $team usa outra revisão. Atualização automática não implementada."
  fi
done
for ((i=1; i<=count; i++)); do
  printf -v team '%02d' "$i"
  dir="$base/soc-lab-$team"
  if [[ ! -e "$dir" ]]; then
    temp="$(mktemp -d "$base/.team-$team.XXXXXX")"
    git archive "$revision" | tar -xf - -C "$temp"
    # Evita incluir estado de execução mesmo se algum dia for versionado.
    [[ ! -e "$temp/.env" && ! -e "$temp/.env.bak" ]] || die 'Credenciais versionadas encontradas; interrompendo.'
    [[ ! -e "$temp/events/simulated_events.jsonl" && ! -e "$temp/simulator/runs/history.json" ]] || die 'Dados de execução versionados encontrados; interrompendo.'
    python3 - "$temp" "$team" "$i" <<'PY'
from pathlib import Path
import sys
p, team, n = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
values = dict(COMPOSE_PROJECT_NAME=f'soc-lab-team-{team}', ELASTIC_PORT=9199+n,
              KIBANA_PORT=5600+n, SOC_API_PORT=7999+n, ELASTIC_MEMORY='2g',
              ES_HEAP='1g', KIBANA_MEMORY='1500m', KIBANA_HEAP=768,
              FILEBEAT_MEMORY='300m', ELASTIC_PASSWORD='CHANGE_ME',
              KIBANA_SERVICE_TOKEN='CHANGE_ME', FILEBEAT_API_KEY='CHANGE_ME',
              SOC_ACTION_TOKEN='CHANGE_ME')
(p/'.env').write_text(''.join(f'{k}={v}\n' for k,v in values.items()))
(p/'.env').chmod(0o600)
PY
    printf '%s\n' "$revision" > "$temp/.soclab-provisioned"
    mv -T "$temp" "$dir"
    echo "[OK] Equipe $team criada."
  else
    echo "[OK] Equipe $team existente; preservada."
  fi
  # Impede iniciar uma equipe se os identificadores ou portas foram alterados.
  python3 - "$dir/.env" "$team" "$i" <<'PY'
from pathlib import Path
import sys
p, team, n = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
lines = p.read_text().splitlines()
for k,v in dict(COMPOSE_PROJECT_NAME=f'soc-lab-team-{team}', ELASTIC_PORT=9199+n,
                KIBANA_PORT=5600+n, SOC_API_PORT=7999+n).items():
    matches = [line.split('=',1)[1].strip() for line in lines if line.startswith(k+'=')]
    if matches != [str(v)]:
        sys.exit(f'ERRO: configuração incompatível de {k} na equipe {team}.')
PY
done
if (( ! prepare )); then
  command -v docker >/dev/null || die 'docker não encontrado.'
  command -v curl >/dev/null || die 'curl não encontrado.'
  docker info >/dev/null 2>&1 || die 'Sem acesso ao Docker.'
  # Verifica portas de containers e processos locais antes de subir as equipes.
  python3 - "$count" <<'PY'
import socket, subprocess, sys, json
n=int(sys.argv[1]); expected={9199+i:(i,'elasticsearch') for i in range(1,n+1)}
expected.update({5600+i:(i,'kibana') for i in range(1,n+1)})
expected.update({7999+i:(i,'api') for i in range(1,n+1)})
ids=subprocess.check_output(['docker','ps','-q'],text=True).split()
owned=set()
if ids:
    for c in json.loads(subprocess.check_output(['docker','inspect',*ids],text=True)):
        labels=c['Config']['Labels'] or {}
        for bindings in (c['NetworkSettings']['Ports'] or {}).values():
            for b in bindings or []:
                port=int(b['HostPort'])
                if port not in expected: continue
                i,service=expected[port]
                if labels.get('com.docker.compose.project') != f'soc-lab-team-{i:02d}' or labels.get('com.docker.compose.service') != service:
                    sys.exit(f'ERRO: porta {port} ocupada por outro container.')
                owned.add(port)
for port in expected:
    if port in owned: continue
    with socket.socket() as s:
        try: s.bind(('127.0.0.1',port))
        except OSError: sys.exit(f'ERRO: porta {port} indisponível. Encerre o serviço conflitante antes de continuar.')
PY
  for ((i=1; i<=count; i++)); do
    printf -v team '%02d' "$i"
    dir="$base/soc-lab-$team"
    echo "==> Inicializando equipe $team..."
    (cd "$dir" && bash setup.sh)
    ready=0
    for ((attempt=1; attempt<=90; attempt++)); do
      if curl -fsS --max-time 5 "http://127.0.0.1:$((5600+i))/api/status" 2>/dev/null | python3 -c 'import json,sys; sys.exit(json.load(sys.stdin).get("status",{}).get("overall",{}).get("level") != "available")' 2>/dev/null; then
        ready=1; break
      fi
      sleep 3
    done
    (( ready )) || die "Kibana da equipe $team não ficou disponível. Consulte os logs; dados preservados."
    echo "[OK] Kibana da equipe $team disponível."
  done
fi
printf '\n%-8s %-15s %-12s %-12s\n' Equipe Elasticsearch Kibana API
for ((i=1; i<=count; i++)); do
  printf '%02d       %-15s %-12s %-12s\n' "$i" "$((9199+i))" "$((5600+i))" "$((7999+i))"
done
printf '\nDiretórios: %s\n' "$base"
if (( prepare )); then echo 'Somente preparação: nenhum container iniciado.'; else echo 'Infraestrutura inicializada; simuladores ainda não iniciados.'; fi
