"""Verificações do painel de bancada sem executar o CLI nem acessar portas."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import tkinter as tk
from unittest import TestCase, SkipTest
from unittest.mock import Mock, patch

import saga_bancada_ui as ui
import saga_esp32 as esp
import saga_firmware as fw


class Calibracao(TestCase):
    def test_dois_pontos_e_escala_invertida(self):
        self.assertEqual(ui.calibracao("10", "0", "20", "2,5"), (.25, -2.5))
        self.assertEqual(ui.calibracao(0, 20, 10, 0), (-2., 20.))
        for pontos in ((1, 2, 1, 3), (0, 9, 1, 9), (0, "inf", 1, 2), (0, 0, "nan", 40)):
            with self.assertRaises(ValueError):
                ui.calibracao(*pontos)

    def test_limite_em_graus(self):
        self.assertEqual(ui.alvo_mdeg("-10,125", 10.125), -10125)
        for valor in ("nan", "-inf", "", 90.0001, -91):
            with self.assertRaises(ValueError):
                ui.alvo_mdeg(valor, 90)


def quadro(perfil, ident=0, ref=False):
    def entrada():
        return dict(g=None, p=None, min=False, max=False, bruto=103, v=2.5)
    motor = dict(habilitado=True, independente=True, a=0, b=0, erro=0, id=ident,
                 ref=ref, movendo=False, min_a=-90000, max_a=90000, min_b=-90000, max_b=90000)
    return dict(saga=1, ms=125, A=entrada(), B=entrada(), motor=motor,
                perfil=esp.codigo_perfil(perfil))


class Painel(TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as erro:
            raise SkipTest(str(erro)) from erro
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.erros = []
        self.root.report_callback_exception = lambda tipo, valor, tb: self.erros.append(valor)
        self.t = SimpleNamespace(inicio=None, porta=None, demo=False, travar_sensores=Mock(),
            varredura=SimpleNamespace(ativa=False, giro=False, zero_pendente=None, _autorizar_giro=Mock()),
            vna=SimpleNamespace(aviso_serial="", livre=lambda: True, _esta_conectado=lambda: False,
                                _atualizar_botoes=Mock(), _firmware_ocupado=False))
        with patch.object(fw, "dispositivos", side_effect=AssertionError("USB na inicialização")):
            self.p = ui.PainelBancada(self.root, self.t)
            self.p.pack(fill="both", expand=True)
            self.root.update()
        self.addCleanup(self.p.fechar)

    def tearDown(self):
        self.root.update_idletasks()
        self.assertFalse(self.erros)

    def selecionar_placa(self):
        placa = fw.Dispositivo("COM7", "Teste local", "usb-simulado")
        self.p.modelo.set(ui._MODELO)
        with patch.object(fw, "dispositivos", return_value=[placa]):
            self.p._listar()
        self.p.porta.set(placa.rotulo)
        return placa

    def preparar_usb(self):
        self.selecionar_placa()
        self.p._vars["motores"].set(True)
        s = Mock(pronta=True, erro="")
        s.ler.return_value = [quadro(self.p._perfil_atual())]
        with patch.object(ui.bancada, "Sessao", return_value=s), patch.object(self.p, "_confirmar", return_value=True):
            self.p.conectar(real=True)
        return s

    def test_perfil_padrao_e_adxl(self):
        self.assertEqual(self.p._perfil_atual(), esp.perfil_padrao())
        self.assertTrue(self.p.gravar.instate(("disabled",)))
        self.assertTrue(self.p.stop.instate(("disabled",)))
        with patch.object(self.p, "_confirmar", return_value=True):
            self.p._torre()
        self.assertEqual(self.p._perfil_atual(), esp.perfil_torre())
        self.assertFalse(self.p._perfil_atual()["motores"])
        self.assertTrue(self.p._entradas["scl"].instate(("!disabled",)))
        self.p._entradas["mpu6050"].invoke()
        self.assertFalse(self.p._perfil_atual()["adxl345"])
        self.assertTrue(self.p._perfil_atual()["mpu6050"])

    def test_calibrar_aplica_somente_na_entrada_escolhida(self):
        p = self.p
        p._vars["B.sensor"].set("Analógico")
        p.eixo_cal.set("B")
        for campo, valor in zip(p.pontos, ("100", "0", "200", "20")):
            campo.set(valor)
        p._calibrar()
        perfil = p._perfil_atual()
        self.assertEqual(perfil["B"]["ganho"], .2)
        self.assertEqual(perfil["B"]["offset"], -20)
        self.assertEqual(perfil["A"], esp.perfil_padrao()["A"])

    def test_recusa_de_gravacao_e_perfil_modificado(self):
        p = self.p
        self.selecionar_placa()
        p.comp = Mock(selo="ok")
        p._perfil_compilado = p._perfil_atual()
        with patch.object(p, "_confirmar", return_value=False) as pergunta:
            p._gravar()
            pergunta.assert_called_once()
        p.comp.gravar.assert_not_called()
        p._vars["motores"].set(True)
        self.assertIsNone(p._perfil_compilado)
        with patch.object(p, "_confirmar", return_value=True):
            p._gravar()
        p.comp.gravar.assert_not_called()

    def test_cli_em_andamento_bloqueia_fechamento(self):
        p = self.p
        self.selecionar_placa()
        with patch.object(esp, "Compilacao") as classe:
            p._verificar()
            self.assertTrue(p.compilando)
            self.assertFalse(p.fechar())
            self.assertTrue(self.t.vna._firmware_ocupado)
            classe.return_value.consultar.return_value = "ok"
            p.agenda.cancelar("cli")
            p._consultar()
            self.assertFalse(self.t.vna._firmware_ocupado)
            self.assertTrue(p.fechar())

    def test_reserva_da_bancada_e_cancelamento(self):
        self.selecionar_placa()
        with patch.object(ui.bancada, "Sessao") as classe, patch.object(self.p, "_confirmar", return_value=False) as pergunta:
            self.t.demo = True
            self.p.conectar(real=True)
            pergunta.assert_not_called()
            self.t.demo = False
            self.p.conectar(real=True)
            pergunta.assert_called_once()
            classe.assert_not_called()

    def test_travas_referencia_parada_e_encerramento(self):
        p = self.p
        s = self.preparar_usb()
        self.assertEqual(p.perfil_validado, esp.codigo_perfil(p._perfil_atual()))
        self.assertTrue(p.ocupado)
        p._zero()
        s.pedir.assert_not_called()
        p.conferido.set(True)
        s.pedir.return_value = 1
        with patch.object(p, "_confirmar", return_value=True):
            p._mover("A")
            s.pedir.assert_not_called()
            p._zero()
            s.pedir.assert_called_once_with("ZERO")
            s.ler.return_value = [quadro(p._perfil_atual(), 1, True)]
            p._ler()
            p.alvos["A"].set("180")
            p._mover("A")
            self.assertEqual(s.pedir.call_count, 1)
            p.alvos["A"].set("12,5")
            p._mover("A")
            s.pedir.assert_called_with("GIRO", "A", 12500)
        p.parar()
        s.pedir.assert_called_with("STOP")
        self.assertFalse(p.conferido.get())
        self.assertTrue(p.fechar())
        s.fechar.assert_called_once()
        self.assertFalse(self.t.vna._firmware_ocupado)
        self.assertFalse(p.agenda.pendente("monitor"))

    def test_perfil_errado_desconecta(self):
        s = self.preparar_usb()
        s.ler.return_value = [quadro(esp.perfil_padrao())]
        self.p._ler()
        self.assertFalse(self.p.ocupado)
        self.assertIsNone(self.p.perfil_validado)
        s.fechar.assert_called_once()

    def test_simulador_real_sem_acessar_portas(self):
        p = self.p
        with patch.object(fw, "dispositivos", side_effect=AssertionError("Acesso serial indevido")):
            p.conectar(exemplo=True)
            self.assertTrue(p.sessao.simulada)
            self.assertIsNotNone(p.quadro["A"]["bruto"])
            p._zero()
            p._ler()
            self.assertTrue(p.quadro["motor"]["ref"])
            p.alvos["A"].set("45")
            p._mover("A")
            p._ler()
            self.assertEqual(p.quadro["motor"]["id"], 2)
            self.assertEqual(p.quadro["motor"]["b"], 0)
            p.parar()
            p._ler()
            self.assertFalse(p.quadro["motor"]["ref"])
            self.assertFalse(p.quadro["motor"]["movendo"])
            p.desconectar()
        self.assertTrue(p.csv.instate(("!disabled",)))
        self.assertFalse(p.ocupado)

    def test_somente_sensores_nao_libera_motores(self):
        p = self.p
        p._preencher(esp.perfil_torre())
        p.conectar()
        self.assertNotIn("motor", p.quadro)
        self.assertIsNotNone(p.quadro["B"]["g"])
        self.assertTrue(p.zero.instate(("disabled",)))
        self.assertTrue(p.giros["A"].instate(("disabled",)))
        p.desconectar()

    def test_exemplo_sem_usb_preserva_perfil_e_rotula_csv(self):
        p = self.p
        simulado = esp.perfil_padrao()
        simulado["motores"] = True
        simulado["A"]["sensor"], simulado["B"]["sensor"] = "analogico", "pulsos"
        s = Mock(pronta=True, erro="")
        s.ler.return_value = [quadro(simulado)]
        with patch.object(ui.bancada, "Sessao", return_value=s) as classe:
            p.conectar(exemplo=True)
            classe.assert_called_once_with(simulado, porta=None)
        self.assertEqual(p._perfil_atual(), esp.perfil_padrao())
        self.assertIsNone(p.perfil_validado)
        self.assertTrue(p.csv.instate(("disabled",)))
        p.desconectar()
        with TemporaryDirectory() as d:
            path = Path(d)/"dados.csv"
            with patch.object(ui.filedialog, "asksaveasfilename", return_value=str(path)):
                p._csv()
            with path.open("r", encoding="utf-8-sig", newline="") as entrada:
                dados = list(csv.DictReader(entrada, delimiter=";"))
            self.assertEqual(dados[0]["origem"], "EXEMPLO VIRTUAL")
            self.assertEqual(dados[0]["A_bruto"], "103")
            self.assertEqual(dados[0]["B_tipo"], "pulsos")
            self.assertEqual(dados[0]["A_azimute_mdeg"], "")
            with self.assertRaises(FileExistsError):
                ui.exportar_csv(path, p._amostras, p._origem, p._perfil)
