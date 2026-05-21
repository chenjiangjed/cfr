---
name: "cfr"
description: "Deploy CPU Flight Recorder for 7x24 continuous Linux CPU profiling with perf. Generates flame graphs on demand. Invoke when user needs CPU profiling, flame graph generation, perf analysis, or debugging Linux performance issues."
---

# CPU Flight Recorder (CFR)

A 7×24 continuous CPU profiling tool for Linux that acts like a flight recorder — `perf` runs persistently in the background as a Daemon, recording CPU samples in rolling time-slice rings. When a production issue occurs, simply query a time range to retrieve the sampling data and generate a flame graph for root cause analysis.

## When to Invoke This Skill

Invoke this skill when the user:
- Wants to deploy CPU profiling on a Linux server
- Needs to investigate a CPU spike or performance regression
- Asks for "flame graph", "CPU profiling", "perf analysis", or "performance debugging"
- Wants to set up continuous monitoring of CPU usage
- Needs to trace what code was running at a specific time in the past

## Architecture

```
perf record --switch-output → Ring Buffer (file slices) → cfr dump → FlameGraph SVG
       └── 99Hz system-wide         └── 5min slices × 288         └── Brendan Gregg scripts
```

## Requirements

- Linux kernel >= 4.x (for `--switch-output` support)
- `perf` installed (typically `linux-perf` or `linux-tools`)
- Docker (for containerized deployment)
- `perf_event_paranoid` <= 1 (or run as root / --privileged)

## Quick Start

### 1. Build and Deploy (Docker)

```bash
cd cfr/
docker compose up -d
```

### 2. Verify It's Running

```bash
docker exec cfr cfr status
```

### 3. Check Environment Compatibility

```bash
docker exec cfr cfr check
```

### 4. List Available Sampling Time Ranges

```bash
docker exec cfr cfr list
```

### 5. Generate a Flame Graph

```bash
# Export the last 15 minutes
docker exec cfr cfr dump --last 15m

# Export a specific time point ±2.5 minutes
docker exec cfr cfr dump --at "2026-05-21 14:27:30" --window 5m

# Export a specific time range
docker exec cfr cfr dump --from "2026-05-21 14:00:00" --to "2026-05-21 14:15:00"

# Export with custom title
docker exec cfr cfr dump --last 30m --title "Production CPU Spike - 14:00"
```

Flame graphs are saved to `/data/flamegraph/` inside the container.

### 6. Export Raw perf.data

```bash
docker exec cfr cfr export --from "2026-05-21 14:00:00" --to "2026-05-21 14:15:00" -o /data/exports/
```

## CLI Reference

| Command | Description |
|---------|-------------|
| `cfr start` | Start the profiling daemon (runs in foreground, Docker entrypoint) |
| `cfr stop` | Stop the daemon |
| `cfr status` | Show running status, slice count, disk usage |
| `cfr check` | Check perf compatibility and kernel settings |
| `cfr list` | List available sampling time ranges |
| `cfr dump --last 15m` | Dump last 15 minutes and generate flame graph |
| `cfr dump --at "..." --window 5m` | Dump centered on a time point |
| `cfr dump --from "..." --to "..."` | Dump a specific time range |
| `cfr export --from "..." --to "..." -o DIR` | Export raw perf.data only |
| `cfr cleanup` | Manually trigger disk cleanup |

## Configuration (Environment Variables)

| Variable | Default | Description |
|----------|---------|-------------|
| `CFR_DATA_DIR` | `/data` | Base data directory |
| `CFR_SLICE_DURATION` | `300` | Slice interval in seconds (5 min) |
| `CFR_MAX_SLICES` | `288` | Max slices to retain (24h at 5min) |
| `CFR_SAMPLING_FREQ` | `99` | perf sampling frequency (Hz) |
| `CFR_MAX_AGE_HOURS` | `24` | Max age before L1 cleanup |
| `CFR_MAX_DISK_GB` | `20` | Max disk quota before L2 cleanup |
| `CFR_STALE_THRESHOLD` | `600` | Stale slice threshold for health check |
| `CFR_HEARTBEAT_INTERVAL` | `30` | Heartbeat interval (sec) |
| `CFR_CLEANUP_INTERVAL` | `60` | Cleanup check interval (sec) |
| `CFR_HEALTH_CHECK_INTERVAL` | `30` | Health check interval (sec) |
| `CFR_RESTART_MAX_RETRIES` | `5` | Max auto-restart attempts |
| `CFR_FLAMEGRAPH_HOME` | `/opt/flamegraph` | FlameGraph scripts path |

## Common Workflows

### Workflow 1: CPU Spike Investigation

```
1. User reports: "The app was slow at 14:27"
2. docker exec cfr cfr dump --at "2026-05-21 14:27:00" --window 10m
3. Open the generated SVG flame graph in browser
4. Click on the widest horizontal bars to identify hot functions
5. Navigate call stack by clicking parent frames
```

### Workflow 2: Background Health Monitoring

```
1. cfr start (auto-starts via Docker)
2. cfr status (check periodically or via monitoring)
3. cfr check (verify environment on startup)
```

### Workflow 3: Export for External Analysis

```
1. docker exec cfr cfr export --from "..." --to "..." -o /data/exports/
2. Copy perf.data to local machine
3. Analyze with perf report, hotspot, or speedscope
```

## Disk Management

CFR implements a two-tier cleanup strategy:

- **L1 (Time-based)**: Every 60 seconds, remove slices older than `MAX_AGE_HOURS` (default 24h)
- **L2 (Space-based)**: When disk usage > 90% of `MAX_DISK_GB`, aggressively remove oldest slices until usage < 70%

## Troubleshooting

### perf not found
Ensure `linux-perf` is installed. The Docker image includes it automatically.

### Permission denied (perf_event_paranoid)
```bash
# On the host
echo -1 > /proc/sys/kernel/perf_event_paranoid
echo 0 > /proc/sys/kernel/kptr_restrict
```
Or use `--privileged` in Docker (default in docker-compose.yml).

### No call stacks in flame graph
Ensure the kernel was compiled with frame pointers or DWARF support. Run `cfr check` to verify.

### Disk quota exceeded
The L2 cleanup runs every 60 seconds. If disk fills faster, reduce `CFR_SLICE_DURATION` or increase `CFR_MAX_DISK_GB`.
