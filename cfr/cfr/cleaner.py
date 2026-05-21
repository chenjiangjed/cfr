import os
import logging
import shutil
from pathlib import Path
from datetime import datetime, timedelta

from .collector import DATA_DIR, RINGBUF_DIR, parse_slice_timestamp

logger = logging.getLogger("cfr.cleaner")

MAX_SLICE_AGE_HOURS = int(os.environ.get("CFR_MAX_AGE_HOURS", "24"))
MAX_DISK_GB = float(os.environ.get("CFR_MAX_DISK_GB", "20"))

DISK_WARN_RATIO = 0.90
DISK_SAFE_RATIO = 0.70


def _get_dir_size(path: Path) -> int:
    total = 0
    for f in path.rglob("*"):
        if f.is_file():
            total += f.stat().st_size
    return total


def _get_ringbuf_size_gb() -> float:
    return _get_dir_size(RINGBUF_DIR) / (1024 ** 3)


def enforce_time_based_cleanup():
    cutoff = datetime.now() - timedelta(hours=MAX_SLICE_AGE_HOURS)
    removed = 0
    for f in sorted(RINGBUF_DIR.glob("slice_*.perf"), key=os.path.getmtime):
        try:
            ts = parse_slice_timestamp(f)
        except ValueError:
            continue
        if ts < cutoff:
            f.unlink()
            removed += 1
            logger.debug(f"L1 removed aged slice: {f.name} (ts={ts.isoformat()})")

    if removed:
        logger.info(f"L1 cleanup: removed {removed} slices older than {MAX_SLICE_AGE_HOURS}h")


def enforce_space_based_cleanup():
    warn_threshold = MAX_DISK_GB * DISK_WARN_RATIO
    safe_threshold = MAX_DISK_GB * DISK_SAFE_RATIO

    current_gb = _get_ringbuf_size_gb()
    if current_gb < warn_threshold:
        return

    logger.warning(
        f"L2 cleanup triggered: {current_gb:.2f}GB > {warn_threshold:.2f}GB (warn threshold)"
    )

    slices = sorted(RINGBUF_DIR.glob("slice_*.perf"), key=os.path.getmtime)
    removed = 0
    for s in slices:
        s.unlink()
        removed += 1
        current_gb = _get_ringbuf_size_gb()
        if current_gb < safe_threshold:
            break

    logger.info(
        f"L2 cleanup: removed {removed} slices, "
        f"current usage: {current_gb:.2f}GB, target: <{safe_threshold:.2f}GB"
    )


def run_cleanup():
    enforce_time_based_cleanup()
    enforce_space_based_cleanup()


def get_status():
    slice_count = len(list(RINGBUF_DIR.glob("slice_*.perf")))
    disk_usage_gb = _get_ringbuf_size_gb()
    return {
        "slice_count": slice_count,
        "disk_usage_gb": round(disk_usage_gb, 2),
        "max_disk_gb": MAX_DISK_GB,
        "max_age_hours": MAX_SLICE_AGE_HOURS,
        "ringbuf_dir": str(RINGBUF_DIR),
    }
