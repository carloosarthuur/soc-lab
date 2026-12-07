#!/usr/bin/env bash
# Executa Compose usando o código central e os dados de uma única equipe.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
team="${1:-}"
[[ "$team" =~ ^(0[1-9]|[1-9][0-9])$ ]] || { echo 'Uso: bash team-compose.sh 01 <comando compose>' >&2; exit 1; }
shift
dir="$root/instances/team-$team"
[[ ! -L "$root/instances" && ! -L "$dir" && ! -L "$dir/.env" && -f "$dir/.env" && -d "$dir/events" && ! -L "$dir/events" ]] || { echo 'Equipe não provisionada ou diretório inválido.' >&2; exit 1; }
# Variáveis exportadas não podem trocar as portas ou credenciais de outra equipe.
for key in COMPOSE_PROJECT_NAME COMPOSE_FILE COMPOSE_ENV_FILES COMPOSE_DISABLE_ENV_FILE ELASTIC_PORT KIBANA_PORT SOC_API_PORT ELASTIC_MEMORY ES_HEAP KIBANA_MEMORY KIBANA_HEAP FILEBEAT_MEMORY ELASTIC_PASSWORD KIBANA_SERVICE_TOKEN FILEBEAT_API_KEY SOC_ACTION_TOKEN SOC_EVENTS_DIR SOC_FILEBEAT_CONFIG KIBANA_SECURITY_KEY KIBANA_SAVED_OBJECTS_KEY KIBANA_REPORTING_KEY; do
  unset "$key"
done
python3 - "$dir/.env" "$team" <<'PY'
from pathlib import Path
import sys
p, team = Path(sys.argv[1]), sys.argv[2]
n = int(team)
lines = p.read_text().splitlines()
for k,v in dict(COMPOSE_PROJECT_NAME=f'soc-lab-instance-{team}', ELASTIC_PORT=9199+n,
                KIBANA_PORT=5600+n, SOC_API_PORT=7999+n).items():
    if [line.split('=',1)[1].strip() for line in lines if line.startswith(k+'=')] != [str(v)]:
        sys.exit(f'ERRO: configuração incompatível de {k} na equipe {team}.')
PY
export SOC_EVENTS_DIR="$dir/events"
export SOC_FILEBEAT_CONFIG="$root/filebeat/filebeat.yml"
exec docker compose --project-directory "$root" --env-file "$dir/.env" -f "$root/docker-compose.yml" -p "soc-lab-instance-$team" "$@"
