import os
import subprocess
import time
import signal
import logging
from pathlib import Path
from datetime import datetime

from .compat import check_perf_compat, get_perf_bin

logger = logging.getLogger("cfr.collector")

DATA_DIR = Path(os.environ.get("CFR_DATA_DIR", "/data"))
RINGBUF_DIR = DATA_DIR / "ringbuf"
PID_FILE = Path("/var/run/cfr.pid")

SLICE_DURATION_SEC = int(os.environ.get("CFR_SLICE_DURATION", "300"))
MAX_SLICES = int(os.environ.get("CFR_MAX_SLICES", "288"))
SAMPLING_FREQ = int(os.environ.get("CFR_SAMPLING_FREQ", "99"))

PERF_OUTPUT_TEMPLATE = str(RINGBUF_DIR / "slice_%Y%m%d_%H%M%S.perf")


def ensure_dirs():
    RINGBUF_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "snapshots").mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "flamegraph").mkdir(parents=True, exist_ok=True)
    Path("/var/run").mkdir(parents=True, exist_ok=True)


def start_collector():
    ensure_dirs()

    compat = check_perf_compat()
    if not compat.ok:
        raise RuntimeError(
            f"perf compatibility check failed:\n"
            + "\n".join(f"  - {w}" for w in compat.warnings)
        )

    logger.info(f"perf version: {compat.version}")
    logger.info(f"perf binary: {get_perf_bin()}")
    logger.info(f"ring buffer dir: {RINGBUF_DIR}")
    logger.info(f"slice duration: {SLICE_DURATION_SEC}s, max slices: {MAX_SLICES}")

    cmd = [
        get_perf_bin(), "record",
        "-a",
        "-F", str(SAMPLING_FREQ),
        "-g",
        "--timestamp",
        "--switch-output", f"{SLICE_DURATION_SEC}s",
        "-o", PERF_OUTPUT_TEMPLATE,
    ]

    logger.info(f"launching perf: {' '.join(cmd)}")

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        preexec_fn=os.setsid,
    )

    PID_FILE.write_text(str(proc.pid))
    logger.info(f"perf collector started, pid={proc.pid}")

    return proc


def stop_collector(proc: subprocess.Popen = None):
    pid = None
    if proc:
        pid = proc.pid
    elif PID_FILE.exists():
        try:
            pid = int(PID_FILE.read_text().strip())
        except (ValueError, OSError):
            pass

    if pid:
        try:
            pgid = os.getpgid(pid)
            os.killpg(pgid, signal.SIGINT)
            logger.info(f"sent SIGINT to perf process group {pgid}")
            time.sleep(2)
            try:
                os.killpg(pgid, signal.SIGKILL)
                logger.info(f"sent SIGKILL to perf process group {pgid}")
            except ProcessLookupError:
                pass
        except (ProcessLookupError, PermissionError):
            logger.warning(f"perf process {pid} already gone")

    if PID_FILE.exists():
        PID_FILE.unlink()


def rotate_slices():
    slices = sorted(RINGBUF_DIR.glob("slice_*.perf"), key=os.path.getmtime)
    while len(slices) > MAX_SLICES:
        oldest = slices.pop(0)
        oldest.unlink()
        logger.debug(f"rotated out oldest slice: {oldest.name}")


def get_slice_count() -> int:
    return len(list(RINGBUF_DIR.glob("slice_*.perf")))


def get_newest_slice_time() -> float:
    slices = list(RINGBUF_DIR.glob("slice_*.perf"))
    if not slices:
        return 0.0
    return max(os.path.getmtime(p) for p in slices)


def parse_slice_timestamp(path: Path) -> datetime:
    name = path.stem
    ts_str = name.replace("slice_", "")
    return datetime.strptime(ts_str, "%Y%m%d_%H%M%S")
