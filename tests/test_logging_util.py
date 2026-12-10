"""Eco no console não pode derrubar operações quando o terminal foi fechado."""

import builtins

from core import logging_util


def _dead_tty_print(*_args, **_kwargs):
    raise OSError(5, "Input/output error")


def test_emit_log_survives_closed_terminal(monkeypatch):
    monkeypatch.setattr(builtins, "print", _dead_tty_print)
    got = []
    logging_util.emit_log(got.append, "Capas: 2 gravada(s)")
    assert got == ["Capas: 2 gravada(s)"]


def test_safe_print_swallows_closed_stdout(monkeypatch):
    def closed(*_a, **_k):
        raise ValueError("I/O operation on closed file.")

    monkeypatch.setattr(builtins, "print", closed)
    logging_util.safe_print("ok")
