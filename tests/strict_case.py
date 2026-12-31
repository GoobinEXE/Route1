"""Simula, em qualquer sistema, um sistema de arquivos que diferencia maiúsculas."""

from __future__ import annotations

import os


def make_case_sensitive(monkeypatch) -> None:
    """exists/isfile/isdir passam a exigir a grafia exata de cada componente do caminho."""
    real = {n: getattr(os.path, n) for n in ("exists", "isfile", "isdir")}

    def exact(path) -> bool:
        path = os.fspath(path)
        while True:
            parent, name = os.path.split(path)
            if not name or parent == path:
                return True
            try:
                if name not in os.listdir(parent or "."):
                    return False
            except OSError:
                return False
            path = parent

    for name, fn in real.items():
        monkeypatch.setattr(os.path, name, lambda p, fn=fn: fn(p) and exact(p))
