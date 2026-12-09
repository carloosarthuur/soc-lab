#!/usr/bin/env bash
# setup.sh - prepara o .env e gera as credenciais do SOC Lab.
#
# Uso (na pasta raiz do projeto):
#   bash setup.sh                         # prepara e inicia a equipe 01
#   bash setup.sh --teams 6               # prepara e inicia seis equipes
#   bash setup.sh --teams 6 --prepare-only # somente prepara os diretórios
#   bash setup.sh --legacy                # ambiente anterior na raiz
#   bash setup.sh --force                 # renova credenciais da equipe 01
#
# O que faz:
#   1. Cria o .env a partir do .env.example, se o .env não existir.
#   2. Gera uma ELASTIC_PASSWORD aleatória, se estiver vazia ou CHANGE_ME.
#   3. Sobe o Elasticsearch e espera ele responder.
#   4. Cria o token de serviço do Kibana e a API key do Filebeat,
#      somente se as atuais não forem aceitas pelo Elasticsearch.
#   5. Grava as credenciais no .env e sobe/recria Kibana e Filebeat.
#
# Nenhum segredo é exibido na tela nem passado como argumento de comando.

set -euo pipefail
umask 077
root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$root"
case "${1:-}" in
  --teams) shift; exec bash "$root/provision-teams.sh" "$@" ;;
  --instance-internal)
    unset team
    shift
    team="${1:-}"
    [[ "$team" =~ ^(0[1-9]|[1-9][0-9])$ ]] || { echo 'Equipe inválida.' >&2; exit 1; }
    shift
    [[ ! -L "$root/instances" && ! -L "$root/instances/team-$team" && ! -L "$root/instances/team-$team/.env" && -f "$root/instances/team-$team/.env" ]] || { echo 'Equipe inválida ou não provisionada.' >&2; exit 1; }
    cd "$root/instances/team-$team"
    compose() { bash "$root/team-compose.sh" "$team" "$@"; }
    ;;
  --legacy)
    unset team
    shift
    compose() { docker compose "$@"; }
    ;;
  *) exec bash "$root/provision-teams.sh" 1 "$@" ;;
esac
FORCE=0
if [[ "${1:-}" == --force ]]; then FORCE=1; shift; fi
[[ $# -eq 0 ]] || { echo 'Argumentos inválidos.' >&2; exit 1; }

info() { echo "==> $*"; }
die()  { echo "ERRO: $*" >&2; exit 1; }

# ---------------------------------------------------------------- pré-requisitos
command -v docker  >/dev/null 2>&1 || die "docker não encontrado."
command -v curl    >/dev/null 2>&1 || die "curl não encontrado."
command -v python3 >/dev/null 2>&1 || die "python3 não encontrado."
command -v base64  >/dev/null 2>&1 || die "base64 não encontrado."

docker info >/dev/null 2>&1 || die "sem acesso ao Docker. Verifique se o serviço está ativo e se seu usuário está no grupo 'docker' (faça logout/login após adicioná-lo)."

max_map="$(cat /proc/sys/vm/max_map_count 2>/dev/null || echo 0)"
if [ "$max_map" -lt 262144 ]; then
  die "vm.max_map_count=$max_map (mínimo 262144 para o Elasticsearch). Corrija com:
  sudo sysctl -w vm.max_map_count=262144
  echo 'vm.max_map_count=262144' | sudo tee /etc/sysctl.d/99-elasticsearch.conf"
fi

# ---------------------------------------------------------------- funções do .env
env_get() {
  python3 - "$1" <<'PY'
import sys
key = sys.argv[1]
try:
    with open(".env", encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if line.startswith(key + "="):
                print(line[len(key) + 1:].strip().strip('"').strip("'"))
                break
except FileNotFoundError:
    pass
PY
}

env_set() {
  ENV_VALUE="$2" python3 - "$1" <<'PY'
import os, sys
key = sys.argv[1]
value = os.environ["ENV_VALUE"]
try:
    with open(".env", encoding="utf-8") as f:
        lines = f.read().splitlines()
except FileNotFoundError:
    lines = []
out, done = [], False
for line in lines:
    if line.startswith(key + "="):
        if not done:
            out.append(f"{key}={value}")
            done = True
    else:
        out.append(line)
if not done:
    out.append(f"{key}={value}")
with open(".env", "w", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")
PY
}

# ---------------------------------------------------------------- funções HTTP
# A autenticação é enviada ao curl pela entrada padrão (-K -), assim
# o segredo não aparece na lista de processos (ps).
cfg_escape() {
  local s="$1"
  s="${s//\\/\\\\}"
  s="${s//\"/\\\"}"
  printf '%s' "$s"
}

# es_call "<linha de config do curl>" MÉTODO CAMINHO [CORPO_JSON]
# Imprime o corpo da resposta e, na última linha, o código HTTP.
es_call() {
  local auth="$1" method="$2" path="$3" body="${4:-}"
  local args=(-s -w $'\n%{http_code}' -X "$method" -K - "$ES_URL$path")
  if [ -n "$body" ]; then
    args+=(-H "Content-Type: application/json" -d "$body")
  fi
  printf '%s\n' "$auth" | curl "${args[@]}"
}

http_code() { printf '%s' "${1##*$'\n'}"; }
http_body() { printf '%s' "${1%$'\n'*}"; }

auth_basic() {
  printf 'user = "elastic:%s"' "$(cfg_escape "$ELASTIC_PASSWORD")"
}

kibana_token_ok() {
  local token resp
  token="$(env_get KIBANA_SERVICE_TOKEN)"
  { [ -n "$token" ] && [ "$token" != "CHANGE_ME" ]; } || return 1
  resp="$(es_call "header = \"Authorization: Bearer $(cfg_escape "$token")\"" \
          GET /_security/_authenticate 2>/dev/null || true)"
  [ "$(http_code "$resp")" = "200" ]
}

filebeat_key_ok() {
  local key encoded resp
  key="$(env_get FILEBEAT_API_KEY)"
  { [ -n "$key" ] && [ "$key" != "CHANGE_ME" ]; } || return 1
  encoded="$(printf '%s' "$key" | base64 | tr -d '\n')"
  resp="$(es_call "header = \"Authorization: ApiKey $encoded\"" \
          GET /_security/_authenticate 2>/dev/null || true)"
  [ "$(http_code "$resp")" = "200" ]
}

# ---------------------------------------------------------------- 1. .env
if [ ! -f .env ]; then
  [[ -z "${team:-}" ]] || die "Equipe não provisionada."
  [ -f "$root/.env.example" ] || die "não existe .env.example."
  cp "$root/.env.example" .env
  info ".env criado a partir do .env.example."
fi
chmod 600 .env

# ---------------------------------------------------------------- configuração da instância
ELASTIC_PORT="$(env_get ELASTIC_PORT)"
KIBANA_PORT="$(env_get KIBANA_PORT)"

ELASTIC_PORT="${ELASTIC_PORT:-9200}"
KIBANA_PORT="${KIBANA_PORT:-5601}"

ES_URL="http://127.0.0.1:${ELASTIC_PORT}"

# ---------------------------------------------------------------- token da API
SOC_ACTION_TOKEN="$(env_get SOC_ACTION_TOKEN)"

if [ -z "$SOC_ACTION_TOKEN" ] || [ "$SOC_ACTION_TOKEN" = "CHANGE_ME" ]; then
  SOC_ACTION_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
  env_set SOC_ACTION_TOKEN "$SOC_ACTION_TOKEN"
  info "SOC_ACTION_TOKEN gerado e gravado no .env."
else
  info "SOC_ACTION_TOKEN existente; mantendo."
fi
# ---------------------------------------------------------------- 2. senha do elastic
ELASTIC_PASSWORD="$(env_get ELASTIC_PASSWORD)"
if [ -z "$ELASTIC_PASSWORD" ] || [ "$ELASTIC_PASSWORD" = "CHANGE_ME" ]; then
  ELASTIC_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_hex(24))')"
  env_set ELASTIC_PASSWORD "$ELASTIC_PASSWORD"
  info "ELASTIC_PASSWORD gerada e gravada no .env."
fi

# ---------------------------------------------------------------- 3. Elasticsearch
info "Subindo o Elasticsearch..."
compose up -d elasticsearch >/dev/null

info "Aguardando o Elasticsearch responder (pode levar 1 a 2 minutos)..."
ready=0
for _ in $(seq 1 60); do
  resp="$(es_call "$(auth_basic)" GET /_cluster/health 2>/dev/null || true)"
  case "$(http_code "$resp")" in
    200) ready=1; break ;;
    401) die "o Elasticsearch recusou a senha do .env. Isso acontece quando o volume já existia com outra senha. Use a senha original desse volume no .env ou, se não precisar dos dados, recrie o volume (docker compose down -v) ciente de que isso apaga os dados indexados." ;;
  esac
  sleep 3
done
[ "$ready" -eq 1 ] || die "o Elasticsearch não respondeu a tempo. Consulte os logs do Elasticsearch da instância."

# Install the event mappings before Filebeat can create new indices.
info "Instalando e verificando o template ECS do SOC Lab..."
PYTHONPATH="$root" python3 -m simulator.index_setup "${team:-legacy}"

# ---------------------------------------------------------------- 4. credenciais
CHANGED=0

if [ "$FORCE" -eq 0 ] && kibana_token_ok; then
  info "Token do Kibana atual é válido; mantendo."
else
  info "Gerando token de serviço do Kibana..."
  resp="$(es_call "$(auth_basic)" POST \
          "/_security/service/elastic/kibana/credential/token/kibana-token-$(date +%s)")"
  [ "$(http_code "$resp")" = "200" ] || die "falha ao criar o token do Kibana (HTTP $(http_code "$resp")): $(http_body "$resp")"
  kibana_token="$(python3 -c 'import sys, json; print(json.load(sys.stdin)["token"]["value"])' <<<"$(http_body "$resp")")"
  [ -n "$kibana_token" ] || die "resposta inesperada ao criar o token do Kibana."
  [ "$CHANGED" -eq 0 ] && cp -p .env .env.bak && chmod 600 .env.bak
  env_set KIBANA_SERVICE_TOKEN "$kibana_token"
  CHANGED=1
fi

if [ "$FORCE" -eq 0 ] && filebeat_key_ok; then
  info "API key do Filebeat atual é válida; mantendo."
else
  info "Gerando API key do Filebeat..."
  key_body='{
    "name": "soc-lab-filebeat",
    "role_descriptors": {
      "filebeat_writer": {
        "cluster": ["monitor"],
        "index": [
          {
            "names": ["soc-events-*"],
            "privileges": ["view_index_metadata", "create_doc", "auto_configure"]
          }
        ]
      }
    }
  }'
  resp="$(es_call "$(auth_basic)" POST /_security/api_key "$key_body")"
  [ "$(http_code "$resp")" = "200" ] || die "falha ao criar a API key do Filebeat (HTTP $(http_code "$resp")): $(http_body "$resp")"
  filebeat_key="$(python3 -c 'import sys, json; d = json.load(sys.stdin); print(d["id"] + ":" + d["api_key"])' <<<"$(http_body "$resp")")"
  [ -n "$filebeat_key" ] || die "resposta inesperada ao criar a API key do Filebeat."
  [ "$CHANGED" -eq 0 ] && cp -p .env .env.bak && chmod 600 .env.bak
  env_set FILEBEAT_API_KEY "$filebeat_key"
  CHANGED=1
fi

# ---------------------------------------------------------------- 5. subir o restante
python3 "$root/simulator/access_setup.py" keys "${team:-legacy}"
if [ "$CHANGED" -eq 1 ]; then
  info "Credenciais novas gravadas no .env (cópia anterior em .env.bak)."
  info "Recriando Kibana e Filebeat com as novas credenciais..."
  compose up -d --force-recreate kibana filebeat >/dev/null
else
  info "Garantindo que todos os serviços estejam no ar..."
  compose up -d >/dev/null
fi

echo
info "Pronto."
echo "    Kibana: http://localhost:${KIBANA_PORT} (pode levar 1 a 2 minutos para ficar disponível)"
echo "    Usuário: elastic | Senha: valor de ELASTIC_PASSWORD no arquivo .env"
