import os
import time
import logging
import subprocess
from pathlib import Path
from typing import Optional

from .collector import (
    PID_FILE, RINGBUF_DIR, get_newest_slice_time, get_slice_count,
)

logger = logging.getLogger("cfr.health")

HEARTBEAT_FILE = Path("/var/run/cfr_heartbeat")

STALE_SLICE_THRESHOLD_SEC = int(os.environ.get("CFR_STALE_THRESHOLD", "600"))


def is_perf_alive() -> bool:
    if not PID_FILE.exists():
        return False
    try:
        pid = int(PID_FILE.read_text().strip())
    except (ValueError, OSError):
        return False

    try:
        os.kill(pid, 0)
        return True
    except (PermissionError, ProcessLookupError):
        return False


def is_collecting() -> bool:
    if not is_perf_alive():
        return False

    newest = get_newest_slice_time()
    if newest == 0.0:
        return False
    if time.time() - newest > STALE_SLICE_THRESHOLD_SEC:
        logger.warning(f"Last slice is {(time.time() - newest):.0f}s old (threshold: {STALE_SLICE_THRESHOLD_SEC}s)")
        return False

    return True


def get_health_report() -> dict:
    perf_alive = is_perf_alive()
    collecting = is_collecting()
    pid = None
    if PID_FILE.exists():
        try:
            pid = int(PID_FILE.read_text().strip())
        except (ValueError, OSError):
            pass

    return {
        "status": "healthy" if perf_alive and collecting else "unhealthy",
        "perf_alive": perf_alive,
        "collecting": collecting,
        "pid": pid,
        "slice_count": get_slice_count(),
        "last_slice_age_sec": round(time.time() - get_newest_slice_time(), 1) if get_newest_slice_time() > 0 else None,
    }


def update_heartbeat():
    HEARTBEAT_FILE.parent.mkdir(parents=True, exist_ok=True)
    HEARTBEAT_FILE.write_text(str(int(time.time())))


def get_last_heartbeat_age() -> Optional[float]:
    if not HEARTBEAT_FILE.exists():
        return None
    try:
        last = int(HEARTBEAT_FILE.read_text().strip())
        return time.time() - last
    except (ValueError, OSError):
        return None
