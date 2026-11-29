#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

release=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
root=$(cd -- "$release/../.." && pwd -P)
[[ -f "$root/.env" ]] || { echo "Missing $root/.env" >&2; exit 2; }
exec 9>"$root/deploy.lock"
flock -x 9

compose() {
  local directory=$1
  shift
  TASKFLOW_IMAGE="$(cat "$directory/.image")" docker compose \
    --env-file "$root/.env" -p "${root##*/}" -f "$directory/docker-compose.yml" "$@"
}

activate() {
  compose "$1" up -d --no-build --no-deps --wait --wait-timeout 150 api backup prometheus grafana
}

point() {
  local name=$1 destination=$2
  ln -sfn -- "$destination" "$root/.$name.next"
  mv -Tf -- "$root/.$name.next" "$root/$name"
}

current=$(readlink "$root/current" || true)
previous=$(readlink "$root/previous" || true)
case "${1:-}" in
  deploy)
    image=${2:-}
    [[ "$image" =~ ^[a-zA-Z0-9._:/-]+:[0-9a-f]{40}$ ]] || { echo "Expected a registry image tagged with a commit SHA" >&2; exit 2; }
    printf '%s\n' "$image" > "$release/.image"
    compose "$release" pull
    digest=$(docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$image" |
      awk -v prefix="${image%:*}@" 'index($0, prefix) == 1 { print; exit }')
    [[ -n "$digest" ]] || { echo "Could not resolve the release image digest" >&2; exit 1; }
    printf '%s\n' "$digest" > "$release/.image"
    compose "$release" up -d --no-build --wait --wait-timeout 120 db redis
    if [[ -n "$current" ]]; then
      compose "$current" exec -T backup /bin/sh /scripts/backup.sh --once
    fi
    compose "$release" run --rm --no-deps migrate
    if ! activate "$release"; then
      compose "$release" logs --tail 40 api backup
      if [[ -n "$current" ]]; then
        echo "New release failed health checks; restoring the previous release" >&2
        activate "$current"
      fi
      exit 1
    fi
    if [[ -n "$current" ]]; then point previous "$current"; fi
    point current "$release"
    ;;
  rollback)
    [[ -n "$previous" ]] || { echo "No previous release recorded" >&2; exit 2; }
    compose "$previous" pull api
    if ! activate "$previous"; then
      if [[ -n "$current" ]]; then activate "$current"; fi
      exit 1
    fi
    point previous "$current"
    point current "$previous"
    ;;
  *)
    echo "Usage: deploy.sh deploy <registry/image:sha> | rollback" >&2
    exit 2
    ;;
esac
