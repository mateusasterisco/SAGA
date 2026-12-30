"""Fechamento de janelas secundárias do SAGA sem acessar equipamento."""
import tkinter as tk
from concurrent.futures import Future
from pathlib import Path
from tkinter import ttk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from saga_ciclo_tk import AgendaTk
from saga_cortes import Cortes
from saga_instrumento import MonitorInstrumento
from saga_janela_gate import JanelaGate
from saga_visor import VisorAoVivo
from saga_visual import TEMA


class TestJanelas(unittest.TestCase):
    def setUp(self):
        try:
            self.r = tk.Tk()
        except tk.TclError as exc:
            if "display" in str(exc).lower():
                self.skipTest(str(exc))
            raise
        self.addCleanup(self.r.destroy)
        self.r.withdraw()
        self.erros = []
        self.r.report_callback_exception = lambda tipo, exc, tb: self.erros.append(str(exc))
        self.r.tk.eval("set ::erros_saga {}; interp bgerror {} {lappend ::erros_saga}")
        self.r.update_idletasks()

    def tearDown(self):
        self.r.update()
        self.assertEqual(self.r.tk.eval("set ::erros_saga"), "")
        self.assertEqual(self.erros, [])

    def _pendentes(self):
        return set(self.r.tk.splitlist(self.r.tk.call("after", "info")))

    def _aba(self):
        aba = ttk.Frame(self.r)
        aba.aviso_serial = ""
        aba._vna = aba._encerrar = None
        aba._esta_conectado = lambda: False
        aba._status = tk.StringVar(aba)
        return aba

    def test_cortes_destruir_durante_consulta(self):
        with patch.object(Cortes, "_listar", return_value=None):
            janela = Cortes(self.r, TEMA, Path("teste.csv"))
        acao = Mock()
        janela._executar(lambda: {}, acao)
        chave = janela._agenda._ids["indice"]
        self.assertIn(chave, self._pendentes())
        janela.destroy()
        self.assertTrue(janela._agenda.fechada)
        self.assertNotIn(chave, self._pendentes())
        self.r.update()
        acao.assert_not_called()

    def test_gate_debounce_substitui_calculo_sem_cancelar_outros(self):
        janela = tk.Toplevel(self.r)
        a = AgendaTk(janela)
        gate = SimpleNamespace(_edicao=False, _agenda=a, _ver=Mock(), btn=ttk.Button(janela))
        outro = self.r.after(30000, lambda: None)
        try:
            JanelaGate._mudou(gate, False)
            antes = a._ids["calculo"]
            JanelaGate._mudou(gate, False)
            depois = a._ids["calculo"]
            self.assertNotEqual(antes, depois)
            self.assertNotIn(antes, self._pendentes())
            self.assertIn(depois, self._pendentes())
            janela.destroy()
            self.assertTrue(a.fechada)
            self.assertNotIn(depois, self._pendentes())
            self.assertIn(outro, self._pendentes())
            gate._ver.assert_not_called()
        finally:
            self.r.after_cancel(outro)

    def test_visor_reabrir_e_destruir_sem_porta(self):
        aba = self._aba()
        visor = VisorAoVivo(aba, TEMA)
        for _ in range(2):
            visor.abrir()
            visor._redesenhar()
            agenda = visor._tela_agenda
            ids = {agenda._ids["quadro"], visor._agenda._ids["visor"]}
            visor._janela.destroy()
            self.assertTrue(agenda.fechada)
            self.assertIsNone(visor._janela)
            self.assertFalse(ids.intersection(self._pendentes()))
            self.assertFalse(visor._agenda.pendente("visor"))
            self.r.update()
        aba.destroy()
        self.assertTrue(visor._agenda.fechada)

    def test_visor_recolhe_tarefa_sem_tocar_na_janela_fechada(self):
        aba = self._aba()
        visor = VisorAoVivo(aba, TEMA)
        visor.abrir()
        tarefa = visor.tarefa = Future()
        visor.fechar()
        self.assertTrue(visor._agenda.pendente("visor"))
        self.assertFalse(tarefa.cancelled())
        tarefa.set_result(None)
        visor._ciclo()
        self.assertIsNone(visor.tarefa)
        self.assertIsNone(visor._imagem)
        self.assertFalse(visor._agenda.pendente("visor"))
        self.assertEqual(visor.estado, "Fechado")

    def test_figuras_tk_juntas_cancelamento_seletivo(self):
        from matplotlib.figure import Figure
        from saga_canvas import CanvasSaga
        a = CanvasSaga(Figure(), master=self.r)
        b = CanvasSaga(Figure(), master=self.r)
        a.draw, b.draw = Mock(), Mock()
        for _ in range(5):
            a.draw_idle()
            b.draw_idle()
        ia, ib = (c._agenda_saga._ids["figura"] for c in (a, b))
        a.get_tk_widget().destroy()
        a.draw_idle()
        self.assertTrue(a._agenda_saga.fechada)
        self.assertNotIn(ia, self._pendentes())
        self.assertIn(ib, self._pendentes())
        self.r.update_idletasks()
        a.draw.assert_not_called()
        b.draw.assert_called_once_with()
        self.assertFalse(b._agenda_saga.pendente("figura"))

    def test_desenho_nao_reagenda_a_si_mesmo(self):
        from matplotlib.figure import Figure
        from saga_canvas import CanvasSaga
        c = CanvasSaga(Figure(), master=self.r)
        c.draw = Mock(side_effect=c.draw_idle)
        c.draw_idle()
        self.r.update_idletasks()
        c.draw.assert_called_once_with()
        self.assertFalse(c._agenda_saga.pendente("figura"))

    def test_monitor_e_visor_recusam_entrada_offline(self):
        aba = self._aba()
        aba.aviso_serial = "pyserial indisponível"
        monitor = MonitorInstrumento(aba, TEMA)
        for abrir in (monitor.abrir, monitor.abrir_visor):
            aba._status.set("")
            abrir()
            self.assertEqual(aba._status.get(), aba.aviso_serial)
            self.assertIsNone(monitor._janela)
            self.assertIsNone(monitor._ao_vivo._janela)
            self.assertIsNone(monitor.tarefa_visor)


if __name__ == "__main__":
    unittest.main()
