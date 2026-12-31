import sys
from pathlib import Path

if __name__ == "__main__":
    if sys.platform == "win32" and len(sys.argv) == 1 and Path(sys.argv[0]).is_file():
        # Caminho simples no Python associado, mesmo quando não há pyserial.
        try:
            if sys.version_info < (3, 10):
                raise ImportError("Python incompatível")
            import saga, saga_editor, saga_enlaces_lote
        except (ImportError, OSError, SyntaxError):
            from escolher_python import executar
            raise SystemExit(executar(pacote=Path(sys.argv[0]).resolve()))
    from iniciar_saga import iniciar
    raise SystemExit(iniciar())
