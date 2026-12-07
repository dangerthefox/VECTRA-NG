from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


class Driver4VRDiscovery:
    """Find a Driver4VR executable without assuming it is installed."""

    EXECUTABLE_NAMES = ("Driver4VR.exe", "Driver4VR")

    def __init__(self, configured_path: str | Path | None = None) -> None:
        self.configured_path = Path(configured_path).expanduser() if configured_path else None

    def find_executable(self) -> Path | None:
        candidates: list[Path] = []
        if self.configured_path is not None:
            candidates.append(self.configured_path)

        for name in self.EXECUTABLE_NAMES:
            located = shutil.which(name)
            if located:
                candidates.append(Path(located))

        if sys.platform == "win32":
            roots = [
                Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
                Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
                Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")),
            ]
            for root in roots:
                candidates.extend(
                    root / folder / executable
                    for folder in ("Driver4VR", "Driver4VR/Driver4VR")
                    for executable in self.EXECUTABLE_NAMES
                )

        for candidate in candidates:
            try:
                resolved = candidate.resolve()
                if resolved.is_file():
                    return resolved
            except OSError:
                continue
        return None
