"""Ensaios locais sem USB ou placa física."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch, Mock
from types import SimpleNamespace
import json

import saga_firmware as fw
from saga_painel_firmware import PainelFirmware
from saga_sensores import LeitorSensores


class LocalizarCli(TestCase):
    def test_pula_diretorio_sem_permissao(self):
        base = Path.cwd()
        nome = "arduino-cli.exe" if fw.os.name == "nt" else "arduino-cli"
        with patch.dict(fw.os.environ, {"ProgramFiles": str(base)}, clear=True), \
             patch.object(fw.os, "get_exec_path", return_value=[]), \
             patch.object(Path, "is_file", side_effect=[PermissionError(), True]):
            esperado = base / "Arduino IDE/resources/app/lib/backend/resources" / nome
            self.assertEqual(fw.localizar_cli(), str(esperado))

    def test_sem_instalacao_acessivel(self):
        with patch.dict(fw.os.environ, {"ProgramFiles": str(Path.cwd())}, clear=True), \
             patch.object(fw.os, "get_exec_path", return_value=[]), \
             patch.object(Path, "is_file", side_effect=PermissionError()):
            self.assertEqual(fw.localizar_cli(), "")


class Treino(TestCase):
    def setUp(self):
        self.s = fw.Simulador()

    def test_referencia(self):
        with self.assertRaisesRegex(ValueError,"Zerar"):
            self.s.girar("A",90,200,8,1)
        self.assertEqual(self.s.zero(),"SAGA ZERO 1")
        self.assertEqual(self.s.girar("A",90,200,8,1),("SAGA GIRO 2 A 90000",400,90.))
        for i in range(30):
            self.s.avancar()
        self.assertIsNone(self.s.em_curso)
        self.assertEqual(self.s.angulos,dict(A=90.,B=0.))
        self.assertEqual(self.s.girar("A",45,200,8,1)[1],-200)

    def test_reducao(self):
        self.s.zero()
        self.assertEqual(self.s.girar("B","-45",200,8,"2,5")[1],-500)
        for i in range(18):
            self.s.avancar()
        self.assertEqual(self.s.angulos,dict(A=0.,B=-45.))
        with self.assertRaises(ValueError):
            self.s.girar("A",90,200,8,2)

    def test_parar(self):
        self.s.zero()
        self.s.girar("A",-90,200,8,1)
        self.s.avancar()
        with self.assertRaises(ValueError):
            self.s.zero()
        with self.assertRaises(ValueError):
            self.s.girar("B",90,200,8,1)
        self.assertEqual(self.s.parar(),"SAGA STOP 3")
        self.s.avancar()
        self.assertEqual(self.s.angulos['A'],-3.)
        self.assertFalse(self.s.referencia)

    def test_limites(self):
        self.s.zero()
        for ang in ["nan","inf",-181,180.1,""]:
            with self.assertRaises(ValueError):
                self.s.girar("A",ang,200,8,1)
        for cfg in [(0,1,1),(200,0,1),(200,8,"nan"),(200,8,-1),(200,8,0)]:
            with self.assertRaises(ValueError):
                fw.pulsos_por_volta(*cfg)

    def test_resolucao(self):
        self.s.zero()
        _,n,pos=self.s.girar("B",0.2,200,8,1)
        self.assertEqual(n,1)
        self.assertAlmostEqual(pos,0.225)


class USB(TestCase):
    def test_ler_diagnostico(self):
        l=LeitorSensores()
        evento=Event()
        l._parada=evento
        t=dict(g=None,p=None,min=None,max=None)
        def linha(i):
            return (json.dumps(dict(saga=1,perfil='SAGA_USB_66',A=t,B=t,ms=i))+"\r\n").encode()
        def ler(quadros):
            canal=Mock(in_waiting=250)
            def read(n):
                evento.set()
                return b"boot\n"+b"".join(map(linha,quadros))
            canal.read.side_effect=read
            evento.clear()
            l._fluxo(canal,evento,l._controle)
            canal.write.assert_not_called()
        # A parada durante a leitura descarta até os quadros válidos.
        ler([1,126,251])
        self.assertIsNone(l.estado().ms)
        def injetar(*valores):
            evento.clear()
            canal=Mock(in_waiting=150)
            partes=iter([linha(i) for i in valores])
            def read(n):
                try:
                    return next(partes)
                except StopIteration:
                    evento.set()
                    return b""
            canal.read.side_effect=read
            l._fluxo(canal,evento,l._controle)
            canal.write.assert_not_called()
        injetar(1,1,126)
        self.assertNotIn("confirmado",l.estado().mensagem)
        injetar(251)
        self.assertIn("confirmado",l.estado().mensagem)
        self.assertIsNone(l.estado().motor)
        self.assertFalse(l.estado().a.estavel)
        injetar(2000)
        self.assertNotIn("confirmado",l.estado().mensagem)

    def test_exportacao(self):
        with TemporaryDirectory() as local:
            path=fw.exportar(local)
            self.assertEqual(path.read_text(), fw.FONTE)
            self.assertNotIn("digitalWrite(",fw.FONTE)
            with self.assertRaises(FileExistsError):
                fw.exportar(local)

    def test_travas(self):
        t=SimpleNamespace(inicio=None, porta=None,demo=False,
              varredura=SimpleNamespace(ativa=False,giro=False,zero_pendente=None),
              vna=SimpleNamespace(livre=lambda:True,_esta_conectado=lambda:False))
        tela=SimpleNamespace(ocupado=False,dono=t,perfil=SimpleNamespace(get=lambda:"ESP32 Dev Module (WROOM)"))
        PainelFirmware._permitir(tela)
        for obj,nome in [(t,"inicio"),(t,"porta"),(t,"demo"),(t.varredura,"ativa"),(t.varredura,"giro"),
                         (t.varredura,"zero_pendente"),(tela,"ocupado")]:
            with patch.object(obj,nome,True), self.assertRaises(ValueError):
                PainelFirmware._permitir(tela)
        t.vna._esta_conectado=lambda:True
        with self.assertRaises(ValueError):
            PainelFirmware._permitir(tela)

    def test_confirmacao_cancelada(self):
        d=fw.Dispositivo("COM7","teste","1")
        p=Mock()
        p.opcoes={d.rotulo:d}
        p.porta.get.return_value=d.rotulo
        with patch("saga_painel_firmware.messagebox.askyesno",return_value=False):
            PainelFirmware._gravar(p)
        p.comp.gravar.assert_not_called()


class Ferramenta(TestCase):
    def setUp(self):
        pasta=TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        cli=Path(pasta.name)/"arduino-cli.exe"
        cli.write_bytes(b"simulado")
        self.c=fw.Compilacao(cli)
        self.addCleanup(self.c.temp.cleanup)
        self.alvo=fw.Dispositivo("COM8","ESP32","ID-1")
        mock=patch('saga_firmware.subprocess.Popen')
        self.exec=mock.start()
        self.addCleanup(mock.stop)
        self.exec.return_value.poll.return_value=0

    def verificar(self):
        self.c.verificar()
        self.c.build.mkdir()
        (self.c.build/"SAGA_USB.ino.bin").write_bytes(b"test")
        self.c.consultar()

    def test_sem_confirmacao(self):
        self.verificar()
        with self.assertRaises(ValueError):
            self.c.gravar(self.alvo)
        self.assertEqual(self.exec.call_count,1)
        self.assertNotIn("--port",self.exec.call_args.args[0])
        self.assertNotIn("--upload",self.exec.call_args.args[0])

    def test_troca_de_placa(self):
        self.verificar()
        with patch.object(fw,"dispositivos",return_value=[fw.Dispositivo("COM8","ESP32","ID-2")]),self.assertRaises(ValueError):
            self.c.gravar(self.alvo,confirmado=True)
        self.assertEqual(self.exec.call_count,1)

    def test_alteracao_binario(self):
        self.verificar()
        (self.c.build/"SAGA_USB.ino.bin").write_bytes(b"outro")
        with self.assertRaises(ValueError):
            self.c.gravar(self.alvo,confirmado=True)
        self.assertEqual(self.exec.call_count,1)

    def test_gravar_uma_vez(self):
        self.verificar()
        with patch.object(fw,"dispositivos",return_value=[self.alvo]):
            self.c.gravar(self.alvo,confirmado=True)
            self.assertEqual(self.exec.call_args.args[0][1],"upload")
            self.assertEqual(self.exec.call_args.args[0][-3:-1],["--port","COM8"])
            self.c.consultar()
            with self.assertRaises(ValueError):
                self.c.gravar(self.alvo,confirmado=True)
        raiz=self.c.raiz
        self.c.fechar()
        self.assertFalse(raiz.exists())

    def test_compilacao_falhou(self):
        self.c.verificar()
        self.exec.return_value.poll.return_value=None
        self.assertIsNone(self.c.consultar())
        with self.assertRaises(ValueError):
            self.c.fechar()
        self.exec.return_value.poll.return_value=1
        with self.assertRaises(ValueError):
            self.c.consultar()
        self.assertIsNone(self.c.selo)

    def test_sem_binario(self):
        self.c.verificar()
        with self.assertRaises(ValueError):
            self.c.consultar()
        self.assertIsNone(self.c.selo)
