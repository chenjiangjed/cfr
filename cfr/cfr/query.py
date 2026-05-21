import os
import logging
import shutil
import subprocess
from pathlib import Path
from datetime import datetime, timedelta
from typing import List, Tuple, Optional

from .collector import RINGBUF_DIR, DATA_DIR, SLICE_DURATION_SEC, parse_slice_timestamp
from .compat import get_perf_bin

logger = logging.getLogger("cfr.query")

SNAPSHOTS_DIR = DATA_DIR / "snapshots"


def find_slices(from_ts: datetime, to_ts: datetime) -> List[Path]:
    margin = timedelta(seconds=SLICE_DURATION_SEC)
    extended_from = from_ts - margin
    extended_to = to_ts + margin

    slices = []
    for f in sorted(RINGBUF_DIR.glob("slice_*.perf"), key=os.path.getmtime):
        try:
            ts = parse_slice_timestamp(f)
        except ValueError:
            continue
        if extended_from <= ts <= extended_to:
            slices.append(f)

    if not slices:
        all_slices = sorted(RINGBUF_DIR.glob("slice_*.perf"), key=os.path.getmtime)
        if all_slices:
            raise ValueError(
                f"No slices found for range [{from_ts}, {to_ts}]. "
                f"Available range: [{parse_slice_timestamp(all_slices[0])}, "
                f"{parse_slice_timestamp(all_slices[-1]) + timedelta(seconds=SLICE_DURATION_SEC)}]"
            )
        raise ValueError(f"No slices available at all in {RINGBUF_DIR}")

    logger.info(
        f"Found {len(slices)} slices covering [{slices[0].name}, {slices[-1].name}]"
    )
    return slices


def _copy_slices_to_snapshots(slices: List[Path], snapshot_id: str) -> Path:
    snapshot_dir = SNAPSHOTS_DIR / snapshot_id
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    for s in slices:
        shutil.copy2(s, snapshot_dir / s.name)
    logger.info(f"Copied {len(slices)} slices to {snapshot_dir}")
    return snapshot_dir


def export_perf_data(
    from_ts: datetime,
    to_ts: datetime,
    output_dir: Path,
) -> Path:
    slices = find_slices(from_ts, to_ts)

    output_dir.mkdir(parents=True, exist_ok=True)

    if len(slices) == 1:
        dst = output_dir / "perf.data"
        shutil.copy2(slices[0], dst)
        logger.info(f"Single slice exported to {dst}")
        return dst
    else:
        for i, s in enumerate(slices):
            dst = output_dir / f"slice_{i:04d}.perf"
            shutil.copy2(s, dst)

        merged = output_dir / "merged.perf"
        input_args = []
        for s in sorted(output_dir.glob("slice_*.perf")):
            input_args.extend(["-i", str(s)])

        cmd = [get_perf_bin(), "data", "convert"] + input_args + ["--to-ctf", str(output_dir / "ctf")]
        logger.info(f"Merging slices: {' '.join(cmd)}")

        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=300)
        except subprocess.CalledProcessError as e:
            logger.warning(f"perf data convert failed: {e.stderr}")
            logger.info("Falling back to perf script concatenation")
            cat_cmd = [get_perf_bin(), "script"] + input_args
            with open(merged.with_suffix(".txt"), "w") as out:
                subprocess.run(cat_cmd, stdout=out, check=True, timeout=300)

        return merged if merged.exists() else (merged.with_suffix(".txt"))


def dump_slices(
    from_ts: datetime,
    to_ts: datetime,
) -> Tuple[List[Path], Path]:
    slices = find_slices(from_ts, to_ts)
    snapshot_id = f"snap_{from_ts.strftime('%Y%m%d_%H%M%S')}_{to_ts.strftime('%Y%m%d_%H%M%S')}"
    snapshot_dir = _copy_slices_to_snapshots(slices, snapshot_id)
    return slices, snapshot_dir


def list_available_ranges() -> List[dict]:
    slices = sorted(RINGBUF_DIR.glob("slice_*.perf"), key=os.path.getmtime)
    if not slices:
        return []

    ranges = []
    for s in slices:
        try:
            ts = parse_slice_timestamp(s)
        except ValueError:
            continue
        ranges.append({
            "start": ts.isoformat(),
            "end": (ts + timedelta(seconds=SLICE_DURATION_SEC)).isoformat(),
            "size_mb": round(s.stat().st_size / (1024 * 1024), 2),
            "file": s.name,
        })
    return ranges


def parse_time_arg(time_str: str) -> datetime:
    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d_%H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%H:%M:%S",
    ]
    for fmt in formats:
        try:
            dt = datetime.strptime(time_str, fmt)
            if fmt == "%H:%M:%S":
                today = datetime.now().date()
                dt = datetime.combine(today, dt.time())
            return dt
        except ValueError:
            continue
    raise ValueError(f"Cannot parse time: {time_str}")


def parse_last_duration(dur_str: str) -> timedelta:
    dur_str = dur_str.strip().lower()
    multiplier = {
        "s": 1, "sec": 1, "second": 1, "seconds": 1,
        "m": 60, "min": 60, "minute": 60, "minutes": 60,
        "h": 3600, "hour": 3600, "hours": 3600,
    }
    for unit, mult in multiplier.items():
        if dur_str.endswith(unit):
            val = float(dur_str[: -len(unit)].strip())
            return timedelta(seconds=val * mult)
    raise ValueError(f"Cannot parse duration: {dur_str}")
