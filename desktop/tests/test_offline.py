"""Regressões para Python sem pyserial, Tcl assíncrono e encerramento da bancada."""
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import tkinter as tk
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from saga_aquisicao import diagnostico_serial, listar_portas
from saga_ciclo_tk import AgendaTk


class TestAgenda(unittest.TestCase):
    def test_rearmar_cancelar_fechar(self):
        dono = Mock()
        ids = iter(("a", "b", "c"))
        fila = {}

        def criar(fn):
            ident = next(ids)
            fila[ident] = fn
            return ident

        dono.after_idle.side_effect = criar
        dono.after.side_effect = lambda ms, fn: criar(fn)
        agenda = AgendaTk(dono)
        disparou = []
        acao = lambda: disparou.append("timer")
        self.assertEqual(agenda.agendar("x", lambda: agenda.agendar("x", acao, 10)), "a")
        self.assertEqual(agenda.agendar("x", acao), "a")
        fila["a"]()
        self.assertTrue(agenda.pendente("x"))
        agenda.cancelar("x")
        dono.after_cancel.assert_called_once_with("b")
        self.assertEqual(agenda.agendar("x", acao), "c")
        fila["b"]()  # A referência antiga não pode remover o timer novo.
        self.assertTrue(agenda.pendente("x"))
        destruir = dono.bind.call_args.args[1]
        destruir(SimpleNamespace(widget=object()))
        self.assertFalse(agenda.fechada)
        destruir(SimpleNamespace(widget=dono))
        agenda.fechar()
        self.assertEqual(dono.after_cancel.call_count, 2)
        dono.after_cancel.assert_called_with("c")
        fila["c"]()
        self.assertEqual(disparou, [])
        self.assertIsNone(agenda.agendar("y", acao))

    def test_dependencia_ausente(self):
        with patch.dict(sys.modules, {"serial": None, "serial.tools": None,
                                     "serial.tools.list_ports": None}):
            self.assertIn("pyserial", diagnostico_serial())
            self.assertEqual(listar_portas(), {})

    def test_sem_portas_nao_significa_sem_driver(self):
        serial = ModuleType("serial")
        serial.Serial = Mock(side_effect=AssertionError("não abrir porta"))
        tools = ModuleType("serial.tools")
        portas = ModuleType("serial.tools.list_ports")
        portas.comports = Mock(return_value=[])
        with patch.dict(sys.modules, {"serial": serial, "serial.tools": tools,
                                     "serial.tools.list_ports": portas}):
            self.assertEqual(diagnostico_serial(), "")
            portas.comports.assert_not_called()
            self.assertEqual(listar_portas(), {})
            serial.Serial.assert_not_called()
            serial.Serial = None
            self.assertIn("incompatível", diagnostico_serial())
            self.assertEqual(listar_portas(), {})
            portas.comports.assert_called_once_with()


class TestProcessoTk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            r = tk.Tk()
        except tk.TclError as exc:
            if "display" in str(exc).lower():
                raise unittest.SkipTest(str(exc)) from exc
            raise
        r.withdraw()
        r.update_idletasks()
        r.destroy()

    def _rodar(self, *comando):
        proc = subprocess.run([sys.executable, "-B", *comando],
                              cwd=Path(__file__).resolve().parent.parent,
                              env=dict(os.environ, PYTHONUTF8="1", PYTHONOPTIMIZE="0"),
                              capture_output=True, encoding="utf-8", errors="replace", timeout=100)
        log = proc.stdout + "\n" + proc.stderr
        self.assertEqual(proc.returncode, 0, log)
        self.assertNotRegex(log, r'(?i)invalid command name|exception in tkinter callback|'
                                 r'error in background error handler|couldn.t invoke .*application has been destroyed')
        return log

    def test_stderr_do_editor_em_outro_processo(self):
        casos = ("test_bezier_cancelamento_e_bloqueio", "test_documento_fica_em_mm",
                 "test_destruir_imediatamente_nao_deixa_erros_tcl")
        log = self._rodar("-m", "unittest", "-v", *("tests.test_editor.TestEditorTk." + c for c in casos))
        self.assertNotIn("skipped", log.lower())
        for c in casos:
            self.assertIn(c, log)

    def test_saga_main_sem_serial(self):
        log = self._rodar("-c", textwrap.dedent("""
            import sys
            from unittest.mock import patch
            import tkinter as tk
            sys.modules.update({n: None for n in ('serial', 'serial.tools', 'serial.tools.list_ports')})
            import saga

            def inspecionar(root):
                root.withdraw()
                root.update_idletasks()
                b = root.bancada
                v, t, enlaces = b.vna, b.torre, b.paginas[9]
                assert 'pyserial' in v.aviso_serial
                assert any(isinstance(w, tk.Label) and v.aviso_serial == w.cget('text')
                           for w in root.winfo_children())
                assert len(b.paginas) == 10
                t.travar_sensores(True)
                t.travar_sensores(False)
                t.varredura._autorizar_giro()
                v._atualizar_portas()
                v._atualizar_botoes()
                enlaces._liberar_botoes()
                assert len(enlaces._medidores) == 3
                for w in (v._medir, v._porta, v._tcp, v._usb, v._conectar, v._calibrar,
                          b.botao_visor, t.varredura.iniciar, t.varredura.zerar,
                          *enlaces._medidores, *t._fisicos):
                    assert w.instate(['disabled']), str(w)
                assert not v._reabrir.instate(['disabled'])
                assert not root.bind('<Control-Shift-V>')
                erros = []
                v._medir_vna(ao_falhar=erros.append)
                assert len(erros) == 1 and 'pyserial' in str(erros[0])
                enlaces._medir(0)
                t.varredura._iniciar()
                assert v._dados_capturados is None and v._tarefa is None
                assert not t.demo and not t.varredura.ativa and not v._esta_conectado()
                root.update()
                b.paginas[8]._draw()
                donos = (b, b.paginas[8], v, t, t.varredura)
                pendentes = {ident for dono in donos for ident in dono._agenda._ids.values()}
                assert pendentes
                root.tk.call(root.protocol('WM_DELETE_WINDOW'))
                assert b._agenda.fechada
                restantes = set(root.tk.splitlist(root.tk.call("after", "info")))
                assert not restantes.intersection(pendentes), restantes.intersection(pendentes)
                assert v._agenda.fechada and t._agenda.fechada and t.varredura._agenda.fechada
                assert b.paginas[8]._agenda.fechada
                print("SAGA_OFFLINE_OK")

            with patch.object(tk.Tk, 'mainloop', inspecionar):
                saga.main()
            """))
        self.assertIn("SAGA_OFFLINE_OK", log)
