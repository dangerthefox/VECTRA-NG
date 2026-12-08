from __future__ import annotations

import csv
import io
import subprocess
import sys
from pathlib import Path
from subprocess import Popen


class SystemProcessController:
    """Small OS process controller; only terminates processes it launched."""

    def __init__(self) -> None:
        self._owned_process: Popen[bytes] | None = None

    def is_running(self, executable: Path | None) -> bool:
        if sys.platform == "win32":
            try:
                result = subprocess.run(
                    ["tasklist", "/FO", "CSV", "/NH"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=5,
                )
            except (OSError, subprocess.TimeoutExpired):
                return False
            names = {
                row[0].casefold()
                for row in csv.reader(io.StringIO(result.stdout))
                if row
            }
            return "driver4vr.exe" in names

        try:
            result = subprocess.run(
                ["pgrep", "-f", r"(^|/)Driver4VR$"],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return result.returncode == 0

    def launch(self, executable: Path) -> None:
        if self._owned_process is not None and self._owned_process.poll() is None:
            return
        self._owned_process = subprocess.Popen(
            [str(executable)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )

    def stop_owned(self) -> None:
        process = self._owned_process
        if process is None or process.poll() is not None:
            self._owned_process = None
            return
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        self._owned_process = None
