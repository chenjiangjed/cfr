import os
import logging
import subprocess
from pathlib import Path
from datetime import datetime
from typing import Optional

from .compat import get_perf_bin

logger = logging.getLogger("cfr.flamegraph")

FLAMEGRAPH_HOME = Path(os.environ.get("CFR_FLAMEGRAPH_HOME", "/opt/flamegraph"))
STACK_COLLAPSE_SCRIPT = FLAMEGRAPH_HOME / "stackcollapse-perf.pl"
FLAMEGRAPH_SCRIPT = FLAMEGRAPH_HOME / "flamegraph.pl"


def _check_flamegraph_scripts() -> bool:
    if not STACK_COLLAPSE_SCRIPT.exists():
        logger.error(f"stackcollapse-perf.pl not found at {STACK_COLLAPSE_SCRIPT}")
        return False
    if not FLAMEGRAPH_SCRIPT.exists():
        logger.error(f"flamegraph.pl not found at {FLAMEGRAPH_SCRIPT}")
        return False
    return True


def generate_flamegraph(
    perf_data_path: Path,
    output_path: Optional[Path] = None,
    title: Optional[str] = None,
    width: int = 1600,
    min_width: float = 0.1,
    max_stack_depth: Optional[int] = None,
) -> Path:
    if not _check_flamegraph_scripts():
        raise RuntimeError(
            "FlameGraph scripts not found. "
            "Clone from https://github.com/brendangregg/FlameGraph to "
            f"{FLAMEGRAPH_HOME}"
        )

    if output_path is None:
        output_name = f"flame_{perf_data_path.stem}.svg"
        output_path = perf_data_path.parent / output_name
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if title is None:
        title = f"CPU Flame Graph - {perf_data_path.name}"

    file_size_mb = perf_data_path.stat().st_size / (1024 * 1024)
    logger.info(f"Generating flamegraph for {perf_data_path.name} ({file_size_mb:.1f}MB)")

    folded_path = output_path.with_suffix(".folded")

    stack_cmd = [
        str(STACK_COLLAPSE_SCRIPT),
        str(perf_data_path),
    ]
    logger.debug(f"Running: {' '.join(stack_cmd)}")

    with open(folded_path, "w") as out:
        proc = subprocess.Popen(
            stack_cmd,
            stdout=out,
            stderr=subprocess.PIPE,
            text=True,
        )
        _, stderr = proc.communicate(timeout=600)
        if proc.returncode != 0:
            raise RuntimeError(f"stackcollapse-perf.pl failed: {stderr}")

    flame_cmd = [
        str(FLAMEGRAPH_SCRIPT),
        f"--title={title}",
        f"--width={width}",
        f"--minwidth={min_width}",
        str(folded_path),
    ]
    if max_stack_depth:
        flame_cmd.insert(1, f"--maxdepth={max_stack_depth}")

    logger.debug(f"Running: {' '.join(flame_cmd)}")

    with open(output_path, "w") as out:
        proc = subprocess.Popen(
            flame_cmd,
            stdout=out,
            stderr=subprocess.PIPE,
            text=True,
        )
        _, stderr = proc.communicate(timeout=300)
        if proc.returncode != 0:
            raise RuntimeError(f"flamegraph.pl failed: {stderr}")

    folded_path.unlink(missing_ok=True)

    svg_size_kb = output_path.stat().st_size / 1024
    logger.info(f"Flamegraph generated: {output_path} ({svg_size_kb:.1f}KB)")

    return output_path


def generate_flamegraph_from_multiple(
    perf_data_paths: list,
    output_path: Optional[Path] = None,
    title: Optional[str] = None,
    width: int = 1600,
) -> Path:
    if not _check_flamegraph_scripts():
        raise RuntimeError("FlameGraph scripts not found")

    if output_path is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = Path(f"/data/flamegraph/flame_merged_{ts}.svg")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    if title is None:
        title = f"CPU Flame Graph - Merged ({len(perf_data_paths)} slices)"

    all_stacks = b""
    for p in perf_data_paths:
        result = subprocess.run(
            [str(STACK_COLLAPSE_SCRIPT), str(p)],
            capture_output=True,
            timeout=600,
        )
        if result.returncode != 0:
            logger.warning(f"stackcollapse failed for {p.name}: {result.stderr}")
            continue
        all_stacks += result.stdout

    folded_path = output_path.with_suffix(".folded")
    folded_path.write_bytes(all_stacks)

    flame_cmd = [
        str(FLAMEGRAPH_SCRIPT),
        f"--title={title}",
        f"--width={width}",
        str(folded_path),
    ]

    with open(output_path, "w") as out:
        subprocess.run(flame_cmd, stdout=out, check=True, timeout=300)

    folded_path.unlink(missing_ok=True)
    logger.info(f"Flamegraph generated: {output_path}")

    return output_path
