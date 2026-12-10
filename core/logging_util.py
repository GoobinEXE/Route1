"""Helpers de log compartilhados pelos módulos core/."""

from core.privacy import redact_text


def safe_print(msg) -> None:
    """``print`` que nunca derruba a operação.

    Se o app foi aberto por um terminal que depois foi fechado, stdout aponta
    para um tty revogado e cada ``print`` levanta ``OSError [Errno 5]``. Sem
    console, o eco local é dispensável: a UI recebe o log pelo callback.
    """
    try:
        print(msg, flush=True)
    except (OSError, ValueError):
        pass


def emit_log(log_callback, msg):
    """Imprime e, se houver callback, encaminha a mensagem para a UI (paths redigidos)."""
    safe = redact_text(msg)
    if log_callback:
        log_callback(safe)
    safe_print(safe)
