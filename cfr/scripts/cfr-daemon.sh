#!/bin/bash
set -euo pipefail

# CFR Daemon Bootstrap Script
# This script is called by the Docker entrypoint to start the perf collector.

DATA_DIR="${CFR_DATA_DIR:-/data}"
RINGBUF_DIR="${DATA_DIR}/ringbuf"

mkdir -p "${RINGBUF_DIR}"
mkdir -p "${DATA_DIR}/snapshots"
mkdir -p "${DATA_DIR}/flamegraph"
mkdir -p /var/run

echo "[cfr-daemon] Starting CFR daemon..."

exec python -m cfr.cli start
