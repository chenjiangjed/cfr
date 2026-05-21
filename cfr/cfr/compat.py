import os
import subprocess
import shutil
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class PerfCompat:
    version: str = ""
    version_major: int = 0
    version_minor: int = 0
    switch_output: bool = False
    callgraph_fp: bool = False
    callgraph_dwarf: bool = False
    timestamp: bool = False
    overwrite: bool = False
    warnings: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.switch_output and self.callgraph_fp


def check_perf_compat() -> PerfCompat:
    compat = PerfCompat()

    perf_bin = shutil.which("perf")
    if not perf_bin:
        compat.warnings.append("perf binary not found in PATH")
        return compat

    try:
        result = subprocess.run(
            [perf_bin, "--version"],
            capture_output=True, text=True, timeout=5
        )
        compat.version = result.stdout.strip()
        parts = compat.version.replace("perf version ", "").split(".")
        if len(parts) >= 2:
            try:
                compat.version_major = int(parts[0].split()[-1])
                compat.version_minor = int(parts[1])
            except ValueError:
                pass
    except Exception as e:
        compat.warnings.append(f"Failed to detect perf version: {e}")
        return compat

    try:
        result = subprocess.run(
            [perf_bin, "record", "--switch-output", "help"],
            capture_output=True, text=True, timeout=5
        )
        compat.switch_output = result.returncode == 0 or "switch-output" in result.stderr.lower()
        if not compat.switch_output:
            compat.warnings.append("perf --switch-output not supported (need perf >= 4.x)")
    except Exception:
        compat.warnings.append("Failed to probe --switch-output")

    try:
        result = subprocess.run(
            [perf_bin, "record", "-e", "cpu-clock", "-F", "99", "-a", "--true", "sleep", "0.001"],
            capture_output=True, text=True, timeout=5
        )
        compat.callgraph_fp = True
    except Exception:
        compat.warnings.append("Callgraph (fp) sampling may not work")

    try:
        result = subprocess.run(
            [perf_bin, "record", "--call-graph", "dwarf", "-e", "cpu-clock", "-F", "99", "-a", "--true", "sleep", "0.001"],
            capture_output=True, text=True, timeout=5
        )
        compat.callgraph_dwarf = True
    except Exception:
        pass

    try:
        result = subprocess.run(
            [perf_bin, "record", "--timestamp", "--help"],
            capture_output=True, text=True, timeout=5
        )
        compat.timestamp = "timestamp" in (result.stdout + result.stderr).lower()
    except Exception:
        pass

    try:
        result = subprocess.run(
            [perf_bin, "record", "--overwrite", "--help"],
            capture_output=True, text=True, timeout=5
        )
        compat.overwrite = "overwrite" in (result.stdout + result.stderr).lower()
    except Exception:
        pass

    if not compat.ok:
        compat.warnings.append("Minimum requirements not met: need --switch-output and callgraph support")

    return compat


def check_kernel_perf_paranoid() -> int:
    path = Path("/proc/sys/kernel/perf_event_paranoid")
    if path.exists():
        return int(path.read_text().strip())
    return -1


def check_kptr_restrict() -> int:
    path = Path("/proc/sys/kernel/kptr_restrict")
    if path.exists():
        return int(path.read_text().strip())
    return -1


def get_perf_bin() -> str:
    return shutil.which("perf") or "perf"
