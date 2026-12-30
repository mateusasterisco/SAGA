"""SAGA 15.2, lote 6.5. Ponto de entrada do ZIP e do empacotamento Windows."""
import sys
import traceback


def iniciar():
    if sys.argv[1:] == ["--verificar-inicio"]:
        from conferir_inicio import executar
        return executar()
    if sys.argv[1:] == ["--verificar-janela"]:
        from conferir_inicio import executar, verificar_janela
        return executar(verificar_janela)
    if sys.argv[1:] == ["--verificar-imports-serial"]:
        from conferir_inicio import executar, conferir_serial
        return executar(conferir_serial)
    try:
        if sys.version_info < (3, 10):
            raise RuntimeError("Use Python 3.10 ou posterior.")
        from saga import main
        main()
    except Exception as exc:
        from pathlib import Path
        from escolher_python import pasta_log
        registro = ""
        try:
            with pasta_log("falha-SAGA-", Path(sys.argv[0]).resolve().parent) as log:
                log.write("SAGA 15.2 | 6.5\n" + sys.executable + "\n" + sys.version + "\n")
                traceback.print_exc(file=log)
                registro = "\nRelatório em " + log.name
        except OSError:
            pass
        if sys.stderr is not None:
            traceback.print_exc()
            print(registro, file=sys.stderr)
        try:
            from tkinter import messagebox
            mensagem = f"{type(exc).__name__} · {exc}"
            if isinstance(exc, ImportError):
                mensagem += "\nConfira as dependências do Python usado para abrir o SAGA."
            messagebox.showerror("SAGA 15.2 · lote 6.5", mensagem+registro)
        except Exception:
            if sys.platform == "win32" and sys.stderr is None:
                import ctypes
                ctypes.windll.user32.MessageBoxW(None, str(exc)+registro, "SAGA 15.2", 16)
        return 1
    return 0


if __name__ == "__main__":
    from multiprocessing import freeze_support
    freeze_support()
    raise SystemExit(iniciar())
