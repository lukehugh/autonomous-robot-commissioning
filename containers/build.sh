#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p containers/cache
uv export --locked --no-dev --no-emit-workspace -o containers/cache/world.txt >/dev/null
uv export --locked --package arc-robot-sdk --group runtime --no-dev --no-emit-workspace -o containers/cache/offline.txt >/dev/null
if [ "$#" -eq 0 ]; then set -- world offline agent proxy; fi
for stage in "$@"; do
    case "$stage" in
        world|offline|agent|proxy) ;;
        *) echo "Unknown ARC image $stage" >&2; exit 2 ;;
    esac
    docker build --network="${BUILD_NETWORK:-default}" -f containers/Dockerfile --target "$stage" --tag "arc-$stage:0.1.0" .
done
