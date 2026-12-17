"""Run the local simulator beside its own read-only IBKR recorder."""

import os
import signal
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path

from .ibkr import Settings as CaptureSettings
from .quotes import HEADER, parse_quote

_STARTUP_SECONDS = 45
_FRESH_SECONDS = 5
_SNAPSHOT_SECONDS = 15
_MAX_LINE_BYTES = 512


def _start(config: CaptureSettings):
    if config.output.exists() or config.output.is_symlink():
        raise FileExistsError("The paper run requires a new quotes.csv file.")
    command = [
        sys.executable,
        "-m",
        "quant.ibkr",
        "--month",
        config.month,
        "--output",
        str(config.output),
        "--port",
        str(config.port),
        "--client-id",
        str(config.client_id),
    ]
    # The parent owns Ctrl+C and signals the recorder during cleanup.
    if os.name == "nt":
        return subprocess.Popen(
            command, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
        )
    return subprocess.Popen(command, stdin=subprocess.DEVNULL, start_new_session=True)


def _reap(child):
    try:
        if child.poll() is None:
            child.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
            child.wait(timeout=3)
    except (subprocess.TimeoutExpired, OSError):
        pass
    finally:
        if child.poll() is None:
            child.kill()
        child.wait()


def _follow(engine, child, path: Path, should_stop: Callable[[], bool], snapshot):
    started = time.monotonic()
    deadline = started + _STARTUP_SECONDS
    next_snapshot = started + _SNAPSHOT_SECONDS
    previous = None
    pending = b""
    line_number = 0
    size = 0
    stream = None
    with ExitStack() as files:
        while not should_stop():
            code = child.poll()
            if code is not None:
                raise RuntimeError(f"IBKR recorder exited unexpectedly with code {code}.")
            now = time.monotonic()
            if now >= deadline:
                if pending:
                    raise RuntimeError(f"Incomplete quotes.csv line {line_number + 1}.")
                if previous is None:
                    raise RuntimeError("Timed out waiting for the first live quote.")
                raise RuntimeError("Stale recording. Five seconds without fresh quotes.")
            if now >= next_snapshot:
                snapshot("running" if previous else "waiting for live quotes")
                next_snapshot = time.monotonic() + _SNAPSHOT_SECONDS
                continue

            try:
                info = path.stat(follow_symlinks=False)
            except FileNotFoundError:
                if stream is not None:
                    raise RuntimeError("The recorder's quotes.csv disappeared.") from None
                time.sleep(0.01)
                continue
            if stream is None:
                if not stat.S_ISREG(info.st_mode):
                    raise RuntimeError("Expected a regular quotes.csv file.")
                stream = files.enter_context(path.open("rb"))
                original = os.fstat(stream.fileno())
            if not os.path.samestat(original, info) or info.st_size < size:
                raise RuntimeError("The recorder's quotes.csv was replaced or truncated.")
            size = info.st_size

            # A reader can reach the current EOF in the middle of a write.
            # Bound memory even if the writer never sends another newline.
            pending += stream.readline(_MAX_LINE_BYTES + 1)
            if len(pending) > _MAX_LINE_BYTES:
                raise RuntimeError(f"Oversized quotes.csv line {line_number + 1}.")
            if not pending.endswith(b"\n"):
                time.sleep(0.005)
                continue
            line_number += 1
            try:
                line = pending.decode("ascii")
                pending = b""
                if line_number == 1:
                    if line.removesuffix("\n").removesuffix("\r") != HEADER:
                        raise ValueError(f"expected header {HEADER}")
                    continue
                quote = parse_quote(line)
            except ValueError as exc:
                raise RuntimeError(f"Invalid quotes.csv line {line_number}. {exc}") from exc

            age = (datetime.now(UTC) - quote.ts).total_seconds()
            if not 0 <= age <= _FRESH_SECONDS:
                raise RuntimeError(f"Stale or future quote on line {line_number}.")
            if previous is not None and quote.ts < previous:
                raise RuntimeError(f"Quote time went backwards on line {line_number}.")
            # Measure the deadline from receipt, even when processing a backlog.
            deadline = time.monotonic() + _FRESH_SECONDS - age
            previous = quote.ts
            engine.on_quote(quote)


def run_paper(
    engine, out: Path, month: str, port: int, client_id: int, snapshot: Callable[[str], None]
) -> None:
    """Feed complete fresh rows to the engine. The caller owns the new run directory."""
    stop = out / "STOP"
    status = "stopped by STOP file"
    interrupted = False

    def request_stop(signum, _frame):
        nonlocal interrupted, status
        interrupted = True
        name = "Ctrl+C" if signum == signal.SIGINT else signal.Signals(signum).name
        status = f"stopped by {name}"

    def should_stop():
        return interrupted or stop.exists()

    try:
        with ExitStack() as cleanup:
            # Finish an in-flight engine update before stopping. Keep handlers
            # active until the child is reaped, including during its launch.
            if threading.current_thread() is threading.main_thread():
                for name in ("SIGINT", "SIGTERM", "SIGHUP"):
                    if hasattr(signal, name):
                        sig = getattr(signal, name)
                        if signal.getsignal(sig) is None:
                            continue
                        previous = signal.signal(sig, request_stop)
                        cleanup.callback(signal.signal, sig, previous)
            if not should_stop():
                config = CaptureSettings(month, out / "quotes.csv", port, client_id)
                child = _start(config)
                cleanup.callback(_reap, child)
                _follow(engine, child, config.output, should_stop, snapshot)
    except KeyboardInterrupt:
        status = "stopped by Ctrl+C"
    except Exception as exc:
        status = f"stopped after error. {exc or type(exc).__name__}"
        raise RuntimeError(status) from exc
    finally:
        try:
            snapshot(status)
        except Exception as exc:
            raise RuntimeError(
                f"{status.rstrip('.')}. Could not save the final report. {exc}"
            ) from exc
