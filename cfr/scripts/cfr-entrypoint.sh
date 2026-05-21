#!/bin/bash
set -euo pipefail

# CFR Container Entrypoint

export CFR_DATA_DIR="${CFR_DATA_DIR:-/data}"
export CFR_FLAMEGRAPH_HOME="${CFR_FLAMEGRAPH_HOME:-/opt/flamegraph}"

mkdir -p "${CFR_DATA_DIR}/ringbuf"
mkdir -p "${CFR_DATA_DIR}/snapshots"
mkdir -p "${CFR_DATA_DIR}/flamegraph"
mkdir -p /var/run

exec "$@"
