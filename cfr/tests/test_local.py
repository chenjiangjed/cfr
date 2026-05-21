#!/usr/bin/env python3
r"""
CFR Local Test Suite
====================
模拟 perf 切片数据，验证核心查询逻辑与火焰图生成管线。

无需真实 perf / perl 环境即可运行：火焰图生成通过 mock 脚本注入。

用法:
    cd d:\test\cfr
    python tests\test_local.py

环境要求:
    - Python >= 3.8
    - (可选) click + rich — 启用 CLI 集成测试
"""

import os
import sys
import io
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timedelta
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PYTHON = sys.executable

HAS_CLICK = False
try:
    import click
    HAS_CLICK = True
except ImportError:
    pass

MOCK_SCRIPTS = ROOT / "tests" / "mock_scripts"


class TestParseFunctions(unittest.TestCase):

    def test_parse_time_full(self):
        from cfr.query import parse_time_arg
        dt = parse_time_arg("2026-05-21 14:25:00")
        self.assertEqual(dt.year, 2026)
        self.assertEqual(dt.hour, 14)
        self.assertEqual(dt.minute, 25)

    def test_parse_time_underscore(self):
        from cfr.query import parse_time_arg
        dt = parse_time_arg("2026-05-21_14:25:00")
        self.assertEqual(dt.hour, 14)

    def test_parse_time_iso(self):
        from cfr.query import parse_time_arg
        dt = parse_time_arg("2026-05-21T14:25:00")
        self.assertEqual(dt.minute, 25)

    def test_parse_time_only(self):
        from cfr.query import parse_time_arg
        dt = parse_time_arg("14:25:00")
        today = datetime.now().date()
        self.assertEqual(dt.date(), today)
        self.assertEqual(dt.hour, 14)

    def test_parse_time_invalid(self):
        from cfr.query import parse_time_arg
        with self.assertRaises(ValueError):
            parse_time_arg("not-a-time")

    def test_parse_duration_minutes(self):
        from cfr.query import parse_last_duration
        td = parse_last_duration("15m")
        self.assertEqual(td, timedelta(seconds=900))

    def test_parse_duration_hours(self):
        from cfr.query import parse_last_duration
        td = parse_last_duration("2h")
        self.assertEqual(td, timedelta(seconds=7200))

    def test_parse_duration_seconds(self):
        from cfr.query import parse_last_duration
        td = parse_last_duration("30s")
        self.assertEqual(td, timedelta(seconds=30))

    def test_parse_duration_full_word(self):
        from cfr.query import parse_last_duration
        td = parse_last_duration("5minutes")
        self.assertEqual(td, timedelta(seconds=300))

    def test_parse_duration_invalid(self):
        from cfr.query import parse_last_duration
        with self.assertRaises(ValueError):
            parse_last_duration("abc")

    def test_parse_slice_timestamp(self):
        from cfr.collector import parse_slice_timestamp
        p = Path("/data/ringbuf/slice_20260521_142500.perf")
        dt = parse_slice_timestamp(p)
        self.assertEqual(dt, datetime(2026, 5, 21, 14, 25, 0))


class TestSliceQuery(unittest.TestCase):

    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp(prefix="cfr_test_"))
        self.ringbuf = self.tmpdir / "ringbuf"
        self.snapshots = self.tmpdir / "snapshots"
        self.ringbuf.mkdir(parents=True)
        self.snapshots.mkdir(parents=True)

        self._orig_env = dict(os.environ)
        os.environ["CFR_DATA_DIR"] = str(self.tmpdir)
        os.environ["CFR_SLICE_DURATION"] = "300"

        import cfr.collector
        import cfr.query
        cfr.collector.DATA_DIR = self.tmpdir
        cfr.collector.RINGBUF_DIR = self.ringbuf
        cfr.collector.SLICE_DURATION_SEC = 300
        cfr.query.DATA_DIR = self.tmpdir
        cfr.query.RINGBUF_DIR = self.ringbuf
        cfr.query.SNAPSHOTS_DIR = self.snapshots

        self._make_slices()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._orig_env)
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _make_slices(self):
        base = datetime(2026, 5, 21, 14, 0, 0)
        for i in range(6):
            ts = base + timedelta(minutes=5 * i)
            name = f"slice_{ts.strftime('%Y%m%d_%H%M%S')}.perf"
            path = self.ringbuf / name
            content = f"MOCK PERF DATA {ts.isoformat()} slice={i}\n" * 10
            path.write_text(content)

    def test_find_slices_exact(self):
        from cfr.query import find_slices
        from_ts = datetime(2026, 5, 21, 14, 10, 0)
        to_ts = datetime(2026, 5, 21, 14, 15, 0)
        slices = find_slices(from_ts, to_ts)
        self.assertGreaterEqual(len(slices), 1)

    def test_find_slices_range(self):
        from cfr.query import find_slices
        from_ts = datetime(2026, 5, 21, 14, 0, 0)
        to_ts = datetime(2026, 5, 21, 14, 30, 0)
        slices = find_slices(from_ts, to_ts)
        self.assertEqual(len(slices), 6)

    def test_find_slices_single(self):
        from cfr.query import find_slices
        from_ts = datetime(2026, 5, 21, 14, 10, 0)
        to_ts = datetime(2026, 5, 21, 14, 10, 30)
        slices = find_slices(from_ts, to_ts)
        self.assertGreaterEqual(len(slices), 1)

    def test_find_slices_partial(self):
        from cfr.query import find_slices
        from_ts = datetime(2026, 5, 21, 14, 0, 0)
        to_ts = datetime(2026, 5, 21, 14, 12, 0)
        slices = find_slices(from_ts, to_ts)
        self.assertGreaterEqual(len(slices), 2)

    def test_find_slices_no_match(self):
        from cfr.query import find_slices
        from_ts = datetime(2026, 5, 20, 0, 0, 0)
        to_ts = datetime(2026, 5, 20, 1, 0, 0)
        with self.assertRaises(ValueError) as ctx:
            find_slices(from_ts, to_ts)
        self.assertIn("No slices found", str(ctx.exception))

    def test_list_available_ranges(self):
        from cfr.query import list_available_ranges
        ranges = list_available_ranges()
        self.assertEqual(len(ranges), 6)
        for r in ranges:
            self.assertIn("start", r)
            self.assertIn("end", r)
            self.assertIn("size_mb", r)
            self.assertIn("file", r)

    def test_dump_slices_creates_snapshot(self):
        from cfr.query import dump_slices
        from_ts = datetime(2026, 5, 21, 14, 10, 0)
        to_ts = datetime(2026, 5, 21, 14, 15, 0)
        slices, snap_dir = dump_slices(from_ts, to_ts)
        self.assertTrue(snap_dir.exists())
        self.assertIn("snap_", snap_dir.name)
        self.assertGreaterEqual(len(list(snap_dir.glob("*.perf"))), 1)

    def test_dump_slices_full_range(self):
        from cfr.query import dump_slices
        from_ts = datetime(2026, 5, 21, 14, 0, 0)
        to_ts = datetime(2026, 5, 21, 14, 25, 0)
        slices, snap_dir = dump_slices(from_ts, to_ts)
        self.assertEqual(len(slices), 6)
        self.assertEqual(len(list(snap_dir.glob("*.perf"))), 6)

    def test_parse_slice_timestamp_all(self):
        from cfr.collector import parse_slice_timestamp
        for i in range(6):
            ts = datetime(2026, 5, 21, 14, 0, 0) + timedelta(minutes=5 * i)
            name = f"slice_{ts.strftime('%Y%m%d_%H%M%S')}.perf"
            p = Path(self.ringbuf / name)
            dt = parse_slice_timestamp(p)
            self.assertEqual(dt, ts)


class TestFlamegraphGeneration(unittest.TestCase):

    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp(prefix="cfr_fg_"))
        (self.tmpdir / "ringbuf").mkdir(parents=True)
        (self.tmpdir / "snapshots").mkdir(parents=True)
        (self.tmpdir / "flamegraph").mkdir(parents=True)

        self._orig_env = dict(os.environ)
        os.environ["CFR_DATA_DIR"] = str(self.tmpdir)
        os.environ["CFR_FLAMEGRAPH_HOME"] = str(MOCK_SCRIPTS)

        self.mock_perf = self.tmpdir / "mock.perf"
        self.mock_perf.write_text("MOCK PERF DATA\n" * 100)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._orig_env)
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _run_mock(self, script_name, *args):
        script_path = MOCK_SCRIPTS / script_name
        cmd = [PYTHON, str(script_path)] + list(args)
        return subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )

    def test_mock_scripts_exist(self):
        self.assertTrue((MOCK_SCRIPTS / "stackcollapse-perf.pl").exists())
        self.assertTrue((MOCK_SCRIPTS / "flamegraph.pl").exists())

    def test_mock_stackcollapse_output(self):
        script = str(MOCK_SCRIPTS / "stackcollapse-perf.pl")
        result = subprocess.run(
            [PYTHON, script, str(self.mock_perf)],
            capture_output=True, text=True, timeout=10
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("main;process_request", result.stdout)
        self.assertIn("kernel;entry_SYSCALL_64", result.stdout)
        self.assertIn("libc;malloc", result.stdout)
        self.assertIn("java;com.example.Service", result.stdout)
        self.assertIn("gc;G1ParScanThreadState", result.stdout)

    def test_mock_flamegraph_output(self):
        folded = self.tmpdir / "test.folded"
        folded.write_text(
            "main;handle;do_work 100\n"
            "kernel;sys_read;vfs_read 50\n"
            "idle;cpu_idle 200\n"
        )

        script = str(MOCK_SCRIPTS / "flamegraph.pl")
        result = subprocess.run(
            [PYTHON, script, "--title=Unit Test", "--width=800", str(folded)],
            capture_output=True, text=True, timeout=10
        )
        self.assertEqual(result.returncode, 0)
        svg = result.stdout
        self.assertIn("<svg", svg)
        self.assertIn("</svg>", svg)
        self.assertIn("Unit Test", svg)
        self.assertIn('width="800"', svg)
        self.assertIn("350 samples", svg)

    def test_mock_flamegraph_empty(self):
        script = str(MOCK_SCRIPTS / "flamegraph.pl")
        result = subprocess.run(
            [PYTHON, script, "--title=Empty"],
            capture_output=True, text=True, timeout=10
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("<svg", result.stdout)
        self.assertIn("0 samples", result.stdout)

    def test_generate_flamegraph_integration(self):
        import subprocess as real_sp

        def fake_popen(args, **kwargs):
            new_args = list(args)
            if "stackcollapse" in str(new_args[0]):
                new_args = [PYTHON, str(MOCK_SCRIPTS / "stackcollapse-perf.pl")] + new_args[1:]
            elif "flamegraph" in str(new_args[0]):
                for i, a in enumerate(new_args):
                    if "flamegraph" in str(a):
                        new_args = new_args[:i] + [PYTHON, str(MOCK_SCRIPTS / "flamegraph.pl")] + new_args[i + 1:]
                        break
            return real_sp.Popen(new_args, **kwargs)

        def fake_run(args, **kwargs):
            new_args = list(args)
            if "stackcollapse" in str(new_args[0]):
                new_args = [PYTHON, str(MOCK_SCRIPTS / "stackcollapse-perf.pl")] + new_args[1:]
            elif "flamegraph" in str(new_args[0]):
                for i, a in enumerate(new_args):
                    if "flamegraph" in str(a):
                        new_args = new_args[:i] + [PYTHON, str(MOCK_SCRIPTS / "flamegraph.pl")] + new_args[i + 1:]
                        break
            return real_sp.run(new_args, **kwargs)

        with patch("cfr.flamegraph.subprocess.Popen", side_effect=fake_popen), \
             patch("cfr.flamegraph.subprocess.run", side_effect=fake_run):
            from cfr.flamegraph import generate_flamegraph
            output = self.tmpdir / "output.svg"
            result = generate_flamegraph(
                perf_data_path=self.mock_perf,
                output_path=output,
                title="Integration Test Flame Graph",
                width=1200,
            )
            self.assertTrue(result.exists())
            svg = result.read_text()
            self.assertIn("<svg", svg)
            self.assertIn("Integration Test Flame Graph", svg)
            self.assertIn('width="1200"', svg)
            self.assertIn("Mock Flame Graph", svg)

    def test_generate_flamegraph_default_output(self):
        import subprocess as real_sp

        def fake_popen(args, **kwargs):
            new_args = list(args)
            if "stackcollapse" in str(new_args[0]):
                new_args = [PYTHON, str(MOCK_SCRIPTS / "stackcollapse-perf.pl")] + new_args[1:]
            elif "flamegraph" in str(new_args[0]):
                for i, a in enumerate(new_args):
                    if "flamegraph" in str(a):
                        new_args = new_args[:i] + [PYTHON, str(MOCK_SCRIPTS / "flamegraph.pl")] + new_args[i + 1:]
                        break
            return real_sp.Popen(new_args, **kwargs)

        with patch("cfr.flamegraph.subprocess.Popen", side_effect=fake_popen), \
             patch("cfr.flamegraph.subprocess.run", side_effect=fake_popen):
            from cfr.flamegraph import generate_flamegraph
            result = generate_flamegraph(
                perf_data_path=self.mock_perf,
            )
            self.assertTrue(result.exists())
            self.assertTrue(result.suffix == ".svg")
            self.assertIn("flame_mock", result.name)

    def test_generate_flamegraph_from_multiple(self):
        import subprocess as real_sp

        def fake_run(args, **kwargs):
            new_args = list(args)
            if "stackcollapse" in str(new_args[0]):
                new_args = [PYTHON, str(MOCK_SCRIPTS / "stackcollapse-perf.pl")] + new_args[1:]
            elif "flamegraph" in str(new_args[0]):
                for i, a in enumerate(new_args):
                    if "flamegraph" in str(a):
                        new_args = new_args[:i] + [PYTHON, str(MOCK_SCRIPTS / "flamegraph.pl")] + new_args[i + 1:]
                        break
            return real_sp.run(new_args, **kwargs)

        p2 = self.tmpdir / "mock2.perf"
        p2.write_text("MOCK PERF DATA 2\n" * 50)

        with patch("cfr.flamegraph.subprocess.run", side_effect=fake_run):
            from cfr.flamegraph import generate_flamegraph_from_multiple
            output = self.tmpdir / "merged.svg"
            result = generate_flamegraph_from_multiple(
                perf_data_paths=[self.mock_perf, p2],
                output_path=output,
                title="Merged Test Flame",
                width=1400,
            )
            self.assertTrue(result.exists())
            svg = result.read_text()
            self.assertIn("<svg", svg)
            self.assertIn("Merged Test Flame", svg)


class TestCleaner(unittest.TestCase):

    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp(prefix="cfr_clean_"))
        self.ringbuf = self.tmpdir / "ringbuf"
        self.ringbuf.mkdir(parents=True)

        self._orig_env = dict(os.environ)
        os.environ["CFR_DATA_DIR"] = str(self.tmpdir)
        os.environ["CFR_MAX_AGE_HOURS"] = "1"
        os.environ["CFR_MAX_DISK_GB"] = "0.01"

        import cfr.cleaner
        import cfr.collector
        cfr.collector.RINGBUF_DIR = self.ringbuf
        cfr.cleaner.RINGBUF_DIR = self.ringbuf
        cfr.cleaner.MAX_SLICE_AGE_HOURS = 1
        cfr.cleaner.MAX_DISK_GB = 0.01

        base = datetime.now() - timedelta(hours=2)
        for i in range(10):
            ts = base + timedelta(minutes=5 * i)
            name = f"slice_{ts.strftime('%Y%m%d_%H%M%S')}.perf"
            (self.ringbuf / name).write_text("X" * 50000)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._orig_env)
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_time_based_cleanup(self):
        from cfr.cleaner import enforce_time_based_cleanup
        count_before = len(list(self.ringbuf.glob("*.perf")))
        enforce_time_based_cleanup()
        count_after = len(list(self.ringbuf.glob("*.perf")))
        self.assertLess(count_after, count_before)

    def test_space_based_cleanup(self):
        from cfr.cleaner import enforce_space_based_cleanup
        enforce_space_based_cleanup()
        count = len(list(self.ringbuf.glob("*.perf")))
        self.assertGreaterEqual(count, 0)

    def test_run_cleanup_does_not_raise(self):
        from cfr.cleaner import run_cleanup
        run_cleanup()

    def test_get_status_shape(self):
        from cfr.cleaner import get_status
        status = get_status()
        for key in ["slice_count", "disk_usage_gb", "max_disk_gb", "max_age_hours", "ringbuf_dir"]:
            self.assertIn(key, status)
        self.assertIsInstance(status["slice_count"], int)
        self.assertIsInstance(status["disk_usage_gb"], float)


@unittest.skipUnless(HAS_CLICK, "click not installed — skip CLI integration tests")
class TestCLIDump(unittest.TestCase):

    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp(prefix="cfr_cli_"))
        for d in ["ringbuf", "snapshots", "flamegraph"]:
            (self.tmpdir / d).mkdir(parents=True)

        self._orig_env = dict(os.environ)
        os.environ["CFR_DATA_DIR"] = str(self.tmpdir)
        os.environ["CFR_FLAMEGRAPH_HOME"] = str(MOCK_SCRIPTS)
        os.environ["CFR_SLICE_DURATION"] = "300"

        self._make_slices()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._orig_env)
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _make_slices(self):
        base = datetime(2026, 5, 21, 14, 0, 0)
        ringbuf = self.tmpdir / "ringbuf"
        for i in range(6):
            ts = base + timedelta(minutes=5 * i)
            name = f"slice_{ts.strftime('%Y%m%d_%H%M%S')}.perf"
            (ringbuf / name).write_text(f"MOCK PERF DATA slice={i}\n" * 10)

    def test_cli_list_output(self):
        from click.testing import CliRunner
        from cfr.cli import cli

        import cfr.collector
        import cfr.query
        cfr.collector.DATA_DIR = self.tmpdir
        cfr.collector.RINGBUF_DIR = self.tmpdir / "ringbuf"
        cfr.query.DATA_DIR = self.tmpdir
        cfr.query.RINGBUF_DIR = self.tmpdir / "ringbuf"

        runner = CliRunner()
        result = runner.invoke(cli, ["list"], catch_exceptions=False)
        self.assertEqual(result.exit_code, 0)
        self.assertIn("slice_20260521_140000", result.output)
        self.assertIn("slice_20260521_142500", result.output)
        self.assertIn("MB", result.output)

    def test_cli_dump_end_to_end(self):
        import subprocess as real_sp
        from unittest.mock import patch
        from click.testing import CliRunner
        from cfr.cli import cli

        import cfr.collector
        import cfr.query
        cfr.collector.DATA_DIR = self.tmpdir
        cfr.collector.RINGBUF_DIR = self.tmpdir / "ringbuf"
        cfr.collector.SLICE_DURATION_SEC = 300
        cfr.query.DATA_DIR = self.tmpdir
        cfr.query.RINGBUF_DIR = self.tmpdir / "ringbuf"
        cfr.query.SNAPSHOTS_DIR = self.tmpdir / "snapshots"

        def fake_popen(args, **kwargs):
            new_args = list(args)
            if "stackcollapse" in str(new_args[0]):
                new_args = [PYTHON, str(MOCK_SCRIPTS / "stackcollapse-perf.pl")] + new_args[1:]
            elif "flamegraph" in str(new_args[0]):
                for i, a in enumerate(new_args):
                    if "flamegraph" in str(a):
                        new_args = new_args[:i] + [PYTHON, str(MOCK_SCRIPTS / "flamegraph.pl")] + new_args[i + 1:]
                        break
            return real_sp.Popen(new_args, **kwargs)

        def fake_run(args, **kwargs):
            new_args = list(args)
            if "stackcollapse" in str(new_args[0]):
                new_args = [PYTHON, str(MOCK_SCRIPTS / "stackcollapse-perf.pl")] + new_args[1:]
            elif "flamegraph" in str(new_args[0]):
                for i, a in enumerate(new_args):
                    if "flamegraph" in str(a):
                        new_args = new_args[:i] + [PYTHON, str(MOCK_SCRIPTS / "flamegraph.pl")] + new_args[i + 1:]
                        break
            return real_sp.run(new_args, **kwargs)

        output_svg = str(self.tmpdir / "test_flame.svg")

        with patch("cfr.flamegraph.subprocess.Popen", side_effect=fake_popen), \
             patch("cfr.flamegraph.subprocess.run", side_effect=fake_run):
            runner = CliRunner()
            result = runner.invoke(cli, [
                "dump",
                "--from", "2026-05-21 14:10:00",
                "--to", "2026-05-21 14:15:00",
                "--output", output_svg,
                "--title", "CLI Test Flame Graph",
                "--width", "1000",
            ], catch_exceptions=False)

        self.assertEqual(result.exit_code, 0)
        self.assertIn("Flamegraph:", result.output)

        svg_path = Path(output_svg)
        self.assertTrue(svg_path.exists(), f"SVG not found at {svg_path}")
        svg_text = svg_path.read_text()
        self.assertIn("<svg", svg_text)
        self.assertIn("CLI Test Flame Graph", svg_text)
        self.assertIn('width="1000"', svg_text)


class TestCompat(unittest.TestCase):

    def test_perf_compat_default(self):
        from cfr.compat import PerfCompat
        c = PerfCompat()
        self.assertFalse(c.switch_output)
        self.assertFalse(c.callgraph_fp)
        self.assertFalse(c.ok)
        self.assertEqual(c.warnings, [])

    def test_perf_compat_checks_available(self):
        from cfr.compat import check_perf_compat, check_kernel_perf_paranoid, check_kptr_restrict
        compat = check_perf_compat()
        self.assertIsNotNone(compat.version)
        paranoid = check_kernel_perf_paranoid()
        self.assertIsInstance(paranoid, int)
        kptr = check_kptr_restrict()
        self.assertIsInstance(kptr, int)

    def test_get_perf_bin(self):
        from cfr.compat import get_perf_bin
        result = get_perf_bin()
        self.assertIsInstance(result, str)
        self.assertTrue(len(result) > 0)


def print_banner():
    print("""
╔══════════════════════════════════════════════════════════╗
║           CFR - CPU Flight Recorder Local Test            ║
║        Simulated perf slices | Flamegraph verification     ║
╚══════════════════════════════════════════════════════════╝
""")


if __name__ == "__main__":
    print_banner()
    suite = unittest.TestLoader().loadTestsFromModule(sys.modules[__name__])
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    print("\n" + "=" * 60)
    print(f"Tests run:   {result.testsRun}")
    print(f"Successes:   {result.testsRun - len(result.failures) - len(result.errors)}")
    print(f"Failures:    {len(result.failures)}")
    print(f"Errors:      {len(result.errors)}")
    print(f"Skipped:     {len(result.skipped)}")
    if not HAS_CLICK:
        print("  (CLI tests skipped: pip install click rich to enable)")
    print("=" * 60)

    sys.exit(0 if result.wasSuccessful() else 1)
