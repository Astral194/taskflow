#!/usr/bin/env bash
set -euo pipefail
umask 077

root="$HOME/taskflow-wsl"
mkdir -p "$root/releases"

docker_config=$(mktemp -d)
export DOCKER_CONFIG="$docker_config"
settings_file=''
trap 'rm -rf -- "$docker_config"; if [[ -n "$settings_file" ]]; then rm -f -- "$settings_file"; fi' EXIT

if [[ ! -f "$root/.env" ]]; then
  settings_file=$(mktemp "$root/.env.XXXXXXXX")
  .venv/bin/python - > "$settings_file" <<'PY'
from secrets import token_hex

print(f"POSTGRES_PASSWORD={token_hex(24)}")
print(f"GRAFANA_ADMIN_PASSWORD={token_hex(24)}")
print("API_PORT=8001")
print("PROMETHEUS_PORT=9091")
print("GRAFANA_PORT=3001")
PY
  mv -- "$settings_file" "$root/.env"
fi

printf '%s\n' "$GHCR_TOKEN" | docker login ghcr.io -u "$GHCR_USER" --password-stdin
release=$(mktemp -d "$root/releases/$COMMIT_SHA.XXXXXXXX")
cp -R docker-compose.yml monitoring scripts "$release/"
chmod -R a+rX "$release/monitoring"
bash "$release/scripts/deploy.sh" deploy "$TASKFLOW_GHCR_IMAGE:$COMMIT_SHA"
