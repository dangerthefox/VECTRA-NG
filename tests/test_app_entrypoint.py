from __future__ import annotations

import sys

from vectra.app.main import main


def test_version_flag_does_not_require_desktop_runtime(
    monkeypatch: object,
    capsys: object,
) -> None:
    monkeypatch.setattr(sys, "argv", ["vectra-ng", "--version"])  # type: ignore[attr-defined]
    assert main() == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert "VECTRA-NG 0.1.0" in captured.out
