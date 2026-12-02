#!/usr/bin/env bash
# Hardware-free smoke tests for rid2all's container + discovery.
#   T2: with ultrafeeder -> rid2all auto-discovers it, drone lands in aircraft.json
#   T3: without ultrafeeder -> rid2all falls back to serving SBS on 30003
# Usage: tests/smoke/run.sh   (needs docker; ~2 min, pulls ultrafeeder once)
set -euo pipefail
cd "$(dirname "$0")"
DC="${COMPOSE:-docker compose} -f compose.yml"
fail() { echo "FAIL: $*" >&2; $DC --profile ultrafeeder logs --tail 30 >&2 || true; exit 1; }
wait_for() {  # wait_for <seconds> <description> <command...>
    local secs=$1 what=$2; shift 2
    for _ in $(seq "$secs"); do "$@" >/dev/null 2>&1 && { echo "ok: $what"; return 0; }; sleep 1; done
    fail "$what (after ${secs}s)"
}
cleanup() { $DC --profile ultrafeeder down -v --remove-orphans >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker build -q -t rid2all:smoke ../.. >/dev/null
cleanup

echo "== T3: standalone (no ultrafeeder) -> listen,30003"
$DC up -d rid2all fake-dronescout
wait_for 20 "fallback to listen,30003 logged" \
    sh -c "docker logs rid2all-smoke-rid2all 2>&1 | grep -q 'no ultrafeeder found -> listen,30003'"
wait_for 30 "SBS drone lines served on 30003" \
    sh -c "docker run --rm --network rid2all-smoke_default busybox timeout 5 nc rid2all 30003 | grep -q '^MSG,3,.*,FF'"
cleanup

echo "== T2: with ultrafeeder -> auto-discovery + drone in aircraft.json"
$DC --profile ultrafeeder up -d ultrafeeder
wait_for 120 "ultrafeeder writing aircraft.json" \
    docker exec rid2all-smoke-ultrafeeder test -s /run/readsb/aircraft.json
$DC --profile ultrafeeder up -d rid2all fake-dronescout
wait_for 20 "rid2all auto-discovered ultrafeeder" \
    sh -c "docker logs rid2all-smoke-rid2all 2>&1 | grep -q 'auto-discovered: ultrafeeder found -> sbs,ultrafeeder,32006'"
wait_for 60 "sbs push connected to ultrafeeder:32006" \
    sh -c "docker logs rid2all-smoke-rid2all 2>&1 | grep -q 'sbs push connected ultrafeeder:32006'"
wait_for 60 "drone (ff... hex) in ultrafeeder aircraft.json" \
    sh -c "docker exec rid2all-smoke-ultrafeeder cat /run/readsb/aircraft.json | grep -qi '\"hex\":\"ff'"
docker exec rid2all-smoke-ultrafeeder cat /run/readsb/aircraft.json \
    | python3 -c "import json,sys; [print('   ', a['hex'], a.get('flight','').strip(), a.get('lat'), a.get('lon'), a.get('alt_baro', a.get('alt_geom'))) for a in json.load(sys.stdin)['aircraft'] if a['hex'].startswith('ff')]"

echo "PASS"
