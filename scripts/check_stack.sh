#!/bin/sh
set -eu

# Run only against a disposable Compose project.
compose() {
  docker compose -f docker-compose.yml "$@"
}

compose exec -T api python - http://127.0.0.1:8000 < scripts/smoke.py
project_id=$(compose exec -T api python - <<'PY'
from urllib.request import Request, urlopen
import json

request = Request(
    "http://127.0.0.1:8000/api/v1/projects",
    data=b'{"name":"Backup recovery CI"}',
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urlopen(request, timeout=5) as response:
    print(json.load(response)["id"])
PY
)
dump=$(compose exec -T backup /bin/sh /scripts/backup.sh --once | awk '/^Backup created / {print $3}')
[ -n "$dump" ]
compose exec -T api python - "$project_id" <<'PY'
from urllib.request import Request, urlopen
import sys

request = Request(f"http://127.0.0.1:8000/api/v1/projects/{sys.argv[1]}", method="DELETE")
with urlopen(request, timeout=5) as response:
    assert response.status == 204
PY
compose stop api
compose exec -T backup /bin/sh /scripts/restore.sh --confirm "${dump##*/}"
compose up -d --no-build --no-deps --wait api
compose exec -T api python - "$project_id" <<'PY'
from urllib.request import urlopen
import json
import sys

with urlopen(f"http://127.0.0.1:8000/api/v1/projects/{sys.argv[1]}", timeout=5) as response:
    assert json.load(response)["name"] == "Backup recovery CI"
PY
compose exec -T prometheus promtool check config /etc/prometheus/prometheus.yml
compose exec -T grafana wget -q -O /dev/null http://127.0.0.1:3000/api/health
echo "Compose, smoke test, and backup recovery verified"
