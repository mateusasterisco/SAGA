"""Seleção local do Python para o SAGA. Não baixa nem instala componentes."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback

ACOES = {"abrir": "iniciar_saga.py", "diagnostico": "diagnosticar_saga.py",
         "exe": "gerar_exe.py", "iniciador": "gerar_iniciador.py"}
SONDA = """
import sys
if sys.version_info < (3, 10):
    raise SystemExit('Necessário Python 3.10 ou mais recente')
import tkinter as tk
import numpy, pandas, matplotlib
from PIL import Image, ImageFont, ImageTk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
if sys.argv[1] == 'exe':
    import PyInstaller, openpyxl
r = tk.Tk()
r.withdraw()
r.update_idletasks()
r.destroy()
try:
    from serial import Serial
    from serial.tools.list_ports import comports
    ok = callable(Serial) and callable(comports)
except (ImportError, OSError, AttributeError):
    ok = False
print('SAGA_PY_SERIAL' if ok else 'SAGA_PY_OFFLINE')
"""


def pasta_log(prefixo, pasta):
    for onde in (pasta, None):
        try:
            return tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=onde, delete=False,
                                               prefix=prefixo, suffix=".txt")
        except OSError:
            continue
    raise OSError("Nenhuma pasta gravável para o relatório de abertura.")


def avisar(texto):
    if sys.stderr is not None:
        print(texto, file=sys.stderr)
    elif sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, texto, "SAGA 15.2 · 6.7", 16)


def _ambiente():
    env = dict(os.environ, PYTHONUTF8="1", PYTHON_MANAGER_AUTOMATIC_INSTALL="false")
    for nome in ("PYLAUNCHER_ALLOW_INSTALL", "PYLAUNCHER_ALWAYS_INSTALL"):
        env.pop(nome, None)
    return env


def _comando(args, prazo, pasta):
    return subprocess.run(args, cwd=pasta, env=_ambiente(), capture_output=True,
                          encoding="utf-8", errors="replace", timeout=prazo,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def candidatos(pasta):
    vistos = set()
    def opcoes():
        ativo = os.environ.get("VIRTUAL_ENV")
        if ativo:
            yield Path(ativo) / "Scripts" / "python.exe"
        p = Path(sys.executable)
        yield p.with_name("python.exe") if p.name.lower() == "pythonw.exe" else p
        if sys.platform != "win32":
            return
        py = shutil.which("py.exe")
        if py:
            try:
                lista = _comando([py, "-0p"], 8, pasta)
                for linha in lista.stdout.splitlines():
                    m = re.search(r"([a-zA-Z]:\\.+?\\python(?:\d+(?:\.\d+)*)?\.exe)\s*$", linha, re.I)
                    if m:
                        yield Path(m.group(1))
            except (OSError, subprocess.TimeoutExpired):
                pass
        for nome in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
            if not os.environ.get(nome):
                continue
            raiz = Path(os.environ[nome])
            if nome == "LOCALAPPDATA":
                raiz = raiz / "Programs" / "Python"
            for item in sorted(raiz.glob("Python*/python.exe"), reverse=True):
                yield item
        achado = shutil.which("python.exe")
        if achado and "microsoft\\windowsapps\\" not in achado.lower():
            yield Path(achado)

    for path in opcoes():
        chave = os.path.normcase(os.path.abspath(path))
        if chave not in vistos and path.is_file():
            vistos.add(chave)
            yield path


def escolher(opcoes, acao, pasta, log, executar=None, falhas_criacao=None):
    if executar is None:
        executar = _comando
    offline = None
    for path in opcoes:
        log.write("Conferindo " + str(path) + "\n")
        log.flush()
        try:
            p = executar([str(path), "-B", "-c", SONDA, acao], 45, pasta)
        except (OSError, subprocess.TimeoutExpired) as exc:
            if isinstance(exc, OSError) and falhas_criacao is not None:
                falhas_criacao.append(exc)
            log.write(str(exc)+"\n")
            continue
        log.write(p.stdout+"\n"+p.stderr+"\n")
        if p.returncode != 0:
            continue
        if "SAGA_PY_SERIAL" in p.stdout.splitlines():
            return path
        if "SAGA_PY_OFFLINE" in p.stdout.splitlines() and offline is None:
            offline = path
    return offline


def _direto(log):
    log.write("Abrindo no processo atual · " + sys.executable + "\n")
    log.flush()
    from iniciar_saga import iniciar
    return iniciar()


def executar(acao="abrir", pacote=None):
    if acao not in ACOES:
        raise ValueError("Ação desconhecida.")
    pasta = Path(pacote).resolve().parent if pacote else Path(__file__).resolve().parent
    try:
        arquivo = pasta_log("abertura-SAGA-", pasta)
    except OSError as exc:
        avisar(str(exc))
        return 1
    with arquivo as log:
        try:
            log.write("SAGA 15.2 | lote 6.7 | " + acao + "\n")
            falhas = []
            path = escolher(candidatos(pasta), acao, pasta, log, falhas_criacao=falhas)
            if path is None:
                if acao == "abrir" and falhas:
                    return _direto(log)
                extra = " e PyInstaller com openpyxl" if acao == "exe" else ""
                raise RuntimeError("Nenhum Python disponível com Tk, numpy, pandas, Matplotlib e Pillow"
                                   + extra + ". Confira o primeiro erro de cada ambiente no relatório.")
            log.write("Python escolhido "+str(path)+"\n")
            if sys.stdout is not None:
                print("Python escolhido", path, flush=True)
            elif acao == "abrir" and path.with_name("pythonw.exe").is_file():
                path = path.with_name("pythonw.exe")
            if acao == "abrir" and Path(sys.executable) == path:
                return _direto(log)
            args = [str(path), "-B"]
            if pacote:
                args.extend((str(pacote), "--abrir-direto"))
            else:
                args.append(str(pasta/ACOES[acao]))
            log.flush()
            # Depois do pré-teste, inicie a aplicação apenas uma vez.
            try:
                codigo = subprocess.call(args, cwd=pasta, env=_ambiente())
            except OSError as exc:
                if acao != "abrir" or not isinstance(exc, (FileNotFoundError, PermissionError)):
                    raise
                log.write(str(exc)+"\n")
                return _direto(log)
            log.write("Retorno "+str(codigo)+"\n")
            if codigo and sys.stdout is not None:
                print("Consulte", log.name, flush=True)
            return codigo
        except Exception as exc:
            traceback.print_exc(file=log)
            log.flush()
            avisar(str(exc)+"\nRelatório em "+log.name)
            return 1


if __name__ == "__main__":
    raise SystemExit(executar(sys.argv[1] if len(sys.argv)>1 else "abrir"))
