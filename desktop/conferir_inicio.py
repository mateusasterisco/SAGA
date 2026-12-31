"""Teste em processo dedicado. Não enumera portas, abre USB ou dispara varreduras."""
import sys
import traceback


def verificar(janela=False):
    if "saga" in sys.modules:
        raise RuntimeError("Inicie o teste em um processo novo.")
    for nome in ("serial", "serial.tools", "serial.tools.list_ports"):
        sys.modules[nome] = None
    import tkinter as tk
    from tkinter import messagebox
    from unittest.mock import patch
    import saga

    erros = []
    final = []

    def falha(root, tipo, erro, tb):
        erros.append("".join(traceback.format_exception(tipo, erro, tb)))

    def dialogo(*args, **kwargs):
        raise RuntimeError("Diálogo não esperado na abertura offline. " + str(args[:2]))

    def ciclo(root, *args, **kwargs):
        if not janela:
            root.withdraw()
        t = root.tk
        antigo = t.call("interp", "bgerror", "")
        t.eval("set ::saga_inicio {}; interp bgerror {} {lappend ::saga_inicio}")
        try:
            root.update()
            if janela:
                titulo = root.title()
                if not root.winfo_viewable() or min(root.winfo_width(), root.winfo_height()) < 100:
                    raise RuntimeError("O Windows não exibiu a janela principal.")
                if "SAGA 15.2" not in titulo or "Lote 6.8" not in titulo:
                    raise RuntimeError("Título inesperado na abertura.")
                print("Janela visível", titulo, root.geometry(), flush=True)
            b = root.bancada
            if len(b.paginas) != 10 or not b.vna.aviso_serial:
                raise RuntimeError("As dez abas e o modo offline não foram confirmados.")
            for i, item in enumerate(b.paginas):
                b.caderno.select(item)
                root.update()
                if str(b.caderno.select()) != str(item) or b.nav.atual != i:
                    raise RuntimeError(f"A navegação não acompanhou a aba {i+1}.")
                if erros:
                    raise RuntimeError(erros[0])
            painel = b.torre.firmware
            b.caderno.select(b.torre)
            b.torre.abas.select(painel)
            painel.zerar()
            painel.alvo.set("90")
            painel.girar()
            root.update()
            if "400 pulsos" not in painel.resultado or painel.ocupado or b.torre.porta:
                raise RuntimeError("Falha no exercício de giro local.")
            painel.parar()
            for i in (1,2,0):
                painel.paginas.select(i)
                root.update()
            if not painel.gravar.instate(["disabled"]) or painel.sim.em_curso:
                raise RuntimeError("Estado inicial incorreto no painel ESP32.")
            print("SAGA_ESP32_OK · treino 90 graus · 400 pulsos · sem USB",flush=True)
            bancada = painel.abrir_bancada()
            bancada.conectar(exemplo=True)
            root.update()
            if not bancada.sessao or not bancada.sessao.simulada or b.torre.porta:
                raise RuntimeError("Falha na bancada virtual.")
            bancada.parar()
            painel.fechar_bancada()
            root.update()
            if painel.bancada or painel.programando:
                raise RuntimeError("Falha no encerramento da bancada.")
            print("SAGA_BANCADA_OK", flush=True)
            import saga_acoes
            for i, nome, _, destino in saga_acoes.COMANDOS:
                if isinstance(destino, int):
                    aba = b.vna._abas if i == 1 else b.torre.abas
                    if not 0 <= destino < len(aba.tabs()):
                        raise RuntimeError("Subaba ausente em " + nome)
                elif not callable(getattr(b.paginas[i], destino, None)):
                    raise RuntimeError("Comando ausente em " + nome)
            saga_acoes.abrir(b)
            b.busca.campo.insert(0, "varredura")
            root.update()
            b.busca.destroy()
            root.update()
            editor = b.paginas[8]
            b.caderno.select(editor)
            root.update()
            editor._draw()
            from PIL import Image
            import saga_malha as malha
            foto = Image.new("RGBA",(36,36),"white")
            foto.paste("black",(3,3,33,33))
            foto.paste("white",(12,12,24,24))
            g = malha.vetorizar(foto,ruido=0,simplificar=0)
            if abs(g.area - 756)>1e-8 or len(malha.triangular(g))!=8:
                raise RuntimeError("Falha no traçado de contorno com furo.")
            oficina = editor.fractais()
            root.update()
            oficina.atualizar()
            if not oficina.resultado or len(oficina.resultado.caminhos)!=81:
                raise RuntimeError("Falha ao gerar a antena de Sierpinski.")
            oficina.aplicar()
            root.update()
            if len(editor.sel)!=81:
                raise RuntimeError("Falha na inserção vetorial.")
            editor.undo()
            root.update()
            print("SAGA_DESENHO_OK · VTracer · GEOS · 81 faces · desfazer", flush=True)
            if b.torre.demo or b.torre.varredura.ativa or b.vna._tarefa is not None:
                raise RuntimeError("Abertura iniciou uma operação inesperada.")
            if not b.vna._medir.instate(["disabled"]) or b.vna._reabrir.instate(["disabled"]):
                raise RuntimeError("Confira os controles de hardware e arquivo offline.")
            donos = (b, editor, b.vna, b.torre, b.torre.varredura)
            ids = {i for d in donos for i in d._agenda._ids.values()}
            root.tk.call(root.protocol("WM_DELETE_WINDOW"))
            restantes = set(t.splitlist(t.call("after", "info")))
            if restantes & ids:
                raise RuntimeError(f"Temporizadores não cancelados {sorted(restantes & ids)}")
            t.call("update")
            if not painel.agenda.fechada or not all(d._agenda.fechada for d in donos):
                raise RuntimeError("Agenda de eventos aberta após encerrar.")
            if t.eval("set ::saga_inicio"):
                erros.append(t.eval("set ::saga_inicio"))
            final.append(True)
        finally:
            t.call("interp", "bgerror", "", antigo)
            t.eval("unset -nocomplain ::saga_inicio")

    with patch.object(tk.Tk, "mainloop", ciclo), patch.object(tk.Tk, "report_callback_exception", falha), \
            patch.object(messagebox, "_show", dialogo):
        saga.main()
    if erros or final != [True]:
        raise RuntimeError("\n".join(erros) or "Ciclo de abertura incompleto.")
    print("SAGA_INICIO_OK · dez abas · sem serial · encerramento concluído", flush=True)


def verificar_janela():
    verificar(janela=True)
    print("SAGA_JANELA_OK", flush=True)


def conferir_serial():
    from serial import Serial, serial_for_url
    from serial.tools.list_ports import comports
    from serial.urlhandler import protocol_socket
    from serial.tools import list_ports_windows
    if not all(callable(f) for f in (Serial, serial_for_url, comports, protocol_socket.Serial,
                                     list_ports_windows.comports)):
        raise RuntimeError("Biblioteca serial incompleta.")
    print("SAGA_IMPORTS_OK · sem enumerar ou abrir portas", flush=True)


def executar(teste=verificar):
    from pathlib import Path
    from contextlib import redirect_stdout, redirect_stderr
    from tempfile import NamedTemporaryFile
    # Em EXE sem console, o registro é criado na pasta da compilação.
    if getattr(sys, "frozen", False):
        with NamedTemporaryFile("w", encoding="utf-8", suffix=".log", prefix="inicio-",
                               dir=Path(sys.executable).parent, delete=False) as out:
            with redirect_stdout(out), redirect_stderr(out):
                try:
                    teste()
                except Exception:
                    traceback.print_exc()
                    return 1
                return 0
    teste()
    return 0
