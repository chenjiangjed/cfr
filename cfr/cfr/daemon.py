import os
import sys
import time
import signal
import logging
import threading
from pathlib import Path

from .collector import start_collector, stop_collector, rotate_slices, PID_FILE
from .cleaner import run_cleanup
from .health import update_heartbeat, is_perf_alive, get_last_heartbeat_age

logger = logging.getLogger("cfr.daemon")

HEARTBEAT_INTERVAL_SEC = int(os.environ.get("CFR_HEARTBEAT_INTERVAL", "30"))
CLEANUP_INTERVAL_SEC = int(os.environ.get("CFR_CLEANUP_INTERVAL", "60"))
HEALTH_CHECK_INTERVAL_SEC = int(os.environ.get("CFR_HEALTH_CHECK_INTERVAL", "30"))
RESTART_MAX_RETRIES = int(os.environ.get("CFR_RESTART_MAX_RETRIES", "5"))

_running = threading.Event()
_restart_count = 0


def _health_check_loop():
    global _restart_count
    while _running.is_set():
        time.sleep(HEALTH_CHECK_INTERVAL_SEC)
        if not _running.is_set():
            break

        if not is_perf_alive():
            _restart_count += 1
            if _restart_count > RESTART_MAX_RETRIES:
                logger.critical(f"perf died {_restart_count} times, giving up")
                _running.clear()
                return
            logger.warning(f"perf process dead, restarting (attempt {_restart_count}/{RESTART_MAX_RETRIES})")
            try:
                proc = start_collector()
                logger.info(f"perf restarted, pid={proc.pid}")
            except Exception as e:
                logger.error(f"Failed to restart perf: {e}")


def _heartbeat_loop():
    while _running.is_set():
        update_heartbeat()
        time.sleep(HEARTBEAT_INTERVAL_SEC)


def _cleanup_loop():
    while _running.is_set():
        time.sleep(CLEANUP_INTERVAL_SEC)
        if not _running.is_set():
            break
        try:
            rotate_slices()
            run_cleanup()
        except Exception as e:
            logger.error(f"Cleanup error: {e}")


def _signal_handler(signum, frame):
    logger.info(f"Received signal {signum}, shutting down daemon")
    _running.clear()


def run_daemon():
    global _restart_count
    _running.set()

    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    logger.info("CFR daemon starting")

    proc = start_collector()
    _restart_count = 0

    heartbeat_thread = threading.Thread(target=_heartbeat_loop, daemon=True, name="cfr-heartbeat")
    cleanup_thread = threading.Thread(target=_cleanup_loop, daemon=True, name="cfr-cleanup")
    health_thread = threading.Thread(target=_health_check_loop, daemon=True, name="cfr-health")

    heartbeat_thread.start()
    cleanup_thread.start()
    health_thread.start()

    try:
        while _running.is_set():
            proc.poll()
            if proc.returncode is not None:
                logger.warning(f"perf exited with code {proc.returncode}")
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("KeyboardInterrupt received")
    finally:
        _running.clear()
        stop_collector(proc)
        heartbeat_thread.join(timeout=5)
        cleanup_thread.join(timeout=5)
        health_thread.join(timeout=5)
        logger.info("CFR daemon stopped")


def check_running() -> bool:
    return PID_FILE.exists() and _check_pid_running()


def _check_pid_running() -> bool:
    try:
        pid = int(PID_FILE.read_text().strip())
        os.kill(pid, 0)
        return True
    except (ValueError, OSError, ProcessLookupError, PermissionError):
        return False
