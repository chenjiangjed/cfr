import os
import sys
import logging
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional

import click

from . import __version__
from .compat import check_perf_compat, check_kernel_perf_paranoid, check_kptr_restrict
from .collector import DATA_DIR, RINGBUF_DIR, SAMPLING_FREQ, SLICE_DURATION_SEC, MAX_SLICES
from .query import (
    find_slices, dump_slices, export_perf_data, list_available_ranges,
    parse_time_arg, parse_last_duration, SNAPSHOTS_DIR,
)
from .flamegraph import generate_flamegraph, generate_flamegraph_from_multiple
from .cleaner import get_status, run_cleanup, MAX_DISK_GB, MAX_SLICE_AGE_HOURS
from .health import get_health_report


def _setup_logging(verbose: bool = False):
    level = logging.DEBUG if verbose else logging.INFO
    fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    logging.basicConfig(level=level, format=fmt, stream=sys.stderr)


@click.group()
@click.version_option(version=__version__, prog_name="cfr")
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose logging")
@click.pass_context
def cli(ctx, verbose):
    _setup_logging(verbose)
    ctx.ensure_object(dict)
    ctx.obj["verbose"] = verbose


@cli.command()
def start():
    """启动 CPU 采集 Daemon（后台运行）"""
    from .daemon import run_daemon, check_running

    if check_running():
        pid = Path("/var/run/cfr.pid").read_text().strip()
        click.echo(f"cfr daemon is already running (pid={pid})")
        sys.exit(1)

    click.echo("Starting CFR daemon...")
    click.echo(f"  Data dir:     {DATA_DIR}")
    click.echo(f"  Ring buffer:  {RINGBUF_DIR}")
    click.echo(f"  Sample freq:  {SAMPLING_FREQ}Hz")
    click.echo(f"  Slice window: {SLICE_DURATION_SEC}s")
    click.echo(f"  Max slices:   {MAX_SLICES} ({MAX_SLICE_AGE_HOURS}h retention)")

    run_daemon()


@cli.command()
def stop():
    """停止 CPU 采集 Daemon"""
    from .daemon import check_running
    from .collector import PID_FILE, stop_collector

    if not check_running():
        click.echo("cfr daemon is not running")
        return

    pid = PID_FILE.read_text().strip()
    click.echo(f"Stopping CFR daemon (pid={pid})...")

    import signal
    try:
        pgid = os.getpgid(int(pid))
        os.killpg(pgid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError) as e:
        click.echo(f"Warning: {e}")

    if PID_FILE.exists():
        PID_FILE.unlink()
    click.echo("CFR daemon stopped")


@cli.command()
def status():
    """查看采集器运行状态"""
    from .daemon import check_running
    from .health import get_health_report, get_last_heartbeat_age

    click.echo("=== CFR Status ===\n")

    health = get_health_report()
    click.echo(f"  Status:     {click.style(health['status'], fg='green' if health['status'] == 'healthy' else 'red')}")
    click.echo(f"  Perf alive: {health['perf_alive']}")
    click.echo(f"  Collecting: {health['collecting']}")
    click.echo(f"  PID:        {health['pid']}")

    heartbeat_age = get_last_heartbeat_age()
    click.echo(f"  Heartbeat:  {f'{heartbeat_age:.0f}s ago' if heartbeat_age else 'N/A'}")

    status_data = get_status()
    click.echo(f"  Slices:     {status_data['slice_count']}")
    click.echo(f"  Disk usage: {status_data['disk_usage_gb']}GB / {status_data['max_disk_gb']}GB")
    click.echo(f"  Retention:  {status_data['max_age_hours']}h")
    click.echo(f"  Data dir:   {status_data['ringbuf_dir']}")


@cli.command()
def check():
    """检测 perf 兼容性与系统环境"""
    click.echo("=== CFR Environment Check ===\n")

    click.echo("[perf version]")
    compat = check_perf_compat()
    click.echo(f"  Version:          {compat.version}")
    click.echo(f"  --switch-output:  {'OK' if compat.switch_output else 'MISSING'}")
    click.echo(f"  callgraph (fp):   {'OK' if compat.callgraph_fp else 'MISSING'}")
    click.echo(f"  callgraph (dwarf):{'OK' if compat.callgraph_dwarf else 'N/A'}")
    click.echo(f"  --timestamp:      {'OK' if compat.timestamp else 'N/A'}")
    click.echo(f"  --overwrite:      {'OK' if compat.overwrite else 'N/A'}")

    if compat.warnings:
        click.echo(f"\n  Warnings:")
        for w in compat.warnings:
            click.echo(f"    - {w}")

    click.echo(f"\n[kernel]")
    paranoid = check_kernel_perf_paranoid()
    kptr = check_kptr_restrict()
    click.echo(f"  perf_event_paranoid: {paranoid} {'(OK <2)' if paranoid < 2 else '(WARN: restrict unprivileged)'}")
    click.echo(f"  kptr_restrict:       {kptr} {'(OK=0)' if kptr == 0 else '(WARN: kernel ptr hidden)'}")

    click.echo(f"\n[config]")
    click.echo(f"  Sampling freq:   {SAMPLING_FREQ}Hz")
    click.echo(f"  Slice duration:  {SLICE_DURATION_SEC}s")
    click.echo(f"  Max slices:      {MAX_SLICES}")
    click.echo(f"  Max disk:        {MAX_DISK_GB}GB")
    click.echo(f"  Retention:       {MAX_SLICE_AGE_HOURS}h")

    if compat.ok:
        click.echo(f"\n{click.style('All checks passed. Ready to start.', fg='green')}")
    else:
        click.echo(f"\n{click.style('Some checks failed. Review warnings above.', fg='red')}")


@cli.command()
def list():
    """列出当前可用的采样时间区间"""
    ranges = list_available_ranges()
    if not ranges:
        click.echo("No sampling data available")
        return

    click.echo(f"{'Start':<22} {'End':<22} {'Size':>10}  {'File'}")
    click.echo("-" * 70)
    for r in ranges:
        click.echo(f"{r['start']:<22} {r['end']:<22} {r['size_mb']:>8.2f}MB  {r['file']}")


@cli.command()
@click.option("--from", "from_str", help="开始时间 (YYYY-MM-DD HH:MM:SS)")
@click.option("--to", "to_str", help="结束时间 (YYYY-MM-DD HH:MM:SS)")
@click.option("--at", "at_str", help="指定时间点 (YYYY-MM-DD HH:MM:SS)")
@click.option("--window", "-w", "window_str", default="5m", help="时间窗口大小 (默认: 5m)")
@click.option("--last", "last_str", help="最近 N 分钟/小时 (如: 15m, 1h)")
@click.option("--output", "-o", "output_path", type=click.Path(), help="火焰图输出路径")
@click.option("--title", "-t", help="火焰图标题")
@click.option("--width", default=1600, help="火焰图宽度 (px)")
@click.option("--max-depth", type=int, help="最大调用栈深度")
@click.option("--keep-raw", is_flag=True, help="保留原始 perf.data 文件")
def dump(
    from_str: str,
    to_str: str,
    at_str: str,
    window_str: str,
    last_str: str,
    output_path: str,
    title: str,
    width: int,
    max_depth: Optional[int],
    keep_raw: bool,
):
    """导出指定时间范围的采样数据并生成火焰图"""
    now = datetime.now()

    if last_str:
        duration = parse_last_duration(last_str)
        from_ts = now - duration
        to_ts = now
    elif at_str and not from_str and not to_str:
        at_ts = parse_time_arg(at_str)
        window_dur = parse_last_duration(window_str)
        half_window = window_dur / 2
        from_ts = at_ts - half_window
        to_ts = at_ts + half_window
    elif from_str and to_str:
        from_ts = parse_time_arg(from_str)
        to_ts = parse_time_arg(to_str)
    elif from_str and not to_str:
        from_ts = parse_time_arg(from_str)
        window_dur = parse_last_duration(window_str)
        to_ts = from_ts + window_dur
    else:
        raise click.UsageError(
            "Must specify one of: --from/--to, --at/--window, or --last"
        )

    if from_ts >= to_ts:
        raise click.BadParameter("from time must be before to time")

    click.echo(f"Query range: [{from_ts.strftime('%Y-%m-%d %H:%M:%S')}, {to_ts.strftime('%Y-%m-%d %H:%M:%S')}]")
    click.echo(f"Duration:    {(to_ts - from_ts).total_seconds():.0f}s")

    click.echo("Finding matching slices...")
    slices, snapshot_dir = dump_slices(from_ts, to_ts)

    if not slices:
        click.echo("No matching slices found", err=True)
        sys.exit(1)

    click.echo(f"Found {len(slices)} slice(s)")

    click.echo("Generating flamegraph...")
    try:
        if len(slices) > 1:
            svg_path = generate_flamegraph_from_multiple(
                [snapshot_dir / s.name for s in slices],
                output_path=Path(output_path) if output_path else None,
                title=title,
                width=width,
            )
        else:
            svg_path = generate_flamegraph(
                perf_data_path=snapshot_dir / slices[0].name,
                output_path=Path(output_path) if output_path else None,
                title=title,
                width=width,
                max_stack_depth=max_depth,
            )
    except Exception as e:
        click.echo(f"Error generating flamegraph: {e}", err=True)
        click.echo(f"Raw perf data saved in: {snapshot_dir}")
        sys.exit(1)

    click.echo(f"\nFlamegraph: {click.style(str(svg_path), fg='green')}")

    if not keep_raw:
        click.echo("Cleaning up temporary files...")
        import shutil
        shutil.rmtree(snapshot_dir, ignore_errors=True)
    else:
        click.echo(f"Raw data kept in: {snapshot_dir}")


@cli.command()
@click.option("--from", "from_str", required=True, help="开始时间 (YYYY-MM-DD HH:MM:SS)")
@click.option("--to", "to_str", required=True, help="结束时间 (YYYY-MM-DD HH:MM:SS)")
@click.option("--output", "-o", "output_dir", required=True, type=click.Path(), help="导出目录")
def export(from_str: str, to_str: str, output_dir: str):
    """导出原始 perf.data 数据（不生成火焰图）"""
    from_ts = parse_time_arg(from_str)
    to_ts = parse_time_arg(to_str)

    click.echo(f"Exporting data for range: [{from_ts}, {to_ts}]")

    output = Path(output_dir)
    export_perf_data(from_ts, to_ts, output)

    click.echo(f"Data exported to: {output}")


@cli.command()
def cleanup():
    """手动触发磁盘清理"""
    click.echo("Running cleanup...")
    run_cleanup()
    status_data = get_status()
    click.echo(f"  Slices:     {status_data['slice_count']}")
    click.echo(f"  Disk usage: {status_data['disk_usage_gb']}GB")


def main():
    cli()


if __name__ == "__main__":
    main()
