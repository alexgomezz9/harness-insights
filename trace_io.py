"""Read JSONL rollouts from a file or a streaming Zstandard decoder."""

from contextlib import contextmanager
import os
import shutil
import subprocess


def _decoded_lines(process):
    yield from process.stdout
    if process.wait():
        raise OSError("Could not decode the compressed Codex trace")


@contextmanager
def trace_lines(path):
    if path.suffix != ".zst":
        with path.open("rb") as stream:
            yield stream
        return

    decoder = os.environ.get("HARNESS_INSIGHTS_ZSTD") or shutil.which("zstd")
    if not decoder:
        raise OSError("zstd is required to read compressed Codex traces")
    with subprocess.Popen(
        [decoder, "-d", "-q", "-c", "--", str(path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        try:
            yield _decoded_lines(process)
        finally:
            if process.poll() is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
