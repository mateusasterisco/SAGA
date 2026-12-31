import json
from pathlib import Path
from tempfile import TemporaryDirectory
from queue import Queue, Empty
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import patch

from saga_bancada import Sessao, ler_perfil, salvar_perfil
from saga_esp32 import perfil_padrao, codigo_perfil
from saga_firmware import Dispositivo
from saga_sensores import LeitorSensores


class Bancada(TestCase):
    def setUp(self):
        self.t = 0.
        self.p = perfil_padrao()
        self.p.update(motores=True, adxl345=True)
        self.p["A"].update(sensor="analogico", ganho=.5, offset=-4)
        self.p["B"]["sensor"] = "pulsos"
        self.s = Sessao(self.p, relogio=lambda: self.t)
        self.addCleanup(self.s.fechar)

    def tick(self, dt=.1):
        self.t += dt
        return self.s.ler()[0]

    def test_giro_independente_e_referencia(self):
        with self.assertRaises(ValueError):
            self.s.pedir("GIRO", "A", 100)
        self.s.pedir("ZERO")
        for args in (("GIRO", "A", 90001), ("GIRO", "B", 1.1), ("ZERO", 1), ("OUTRO",)):
            with self.assertRaises(ValueError):
                self.s.pedir(*args)
        ordem = self.s.pedir("GIRO", "A", 90000)
        for _ in range(41):
            m = self.tick()["motor"]
        self.assertEqual((m["id"], m["movendo"], m["a"], m["b"]), (ordem, False, 90000, 0))
        self.assertEqual(self.s._virtual.pos, {"A": 400, "B": 0})
        self.s.pedir("MOVE", 0, -45000)
        self.tick()
        self.s.pedir("STOP")
        m = self.tick()["motor"]
        self.assertFalse(m["movendo"] or m["ref"])
        self.assertLess(m["b"], 0)

    def test_timeout_e_fim_aberto(self):
        self.s.pedir("ZERO")
        self.s.pedir("MOVE", 90000, 45000)
        self.assertEqual(self.tick(.8)["motor"]["erro"], 2)
        self.s.pedir("ZERO")
        self.s._virtual.fins["B"][0] = True
        self.assertEqual(self.tick()["motor"]["erro"], 1)
        with self.assertRaises(ValueError):
            self.s.pedir("ZERO")
        self.s._virtual.fins["B"][0] = False
        self.s.pedir("ZERO")
        self.assertFalse(self.tick(31)["motor"]["ref"])
        self.s.fechar()
        self.assertFalse(self.s.pronta)
        with self.assertRaises(ValueError):
            self.s.pedir("ZERO")

    def test_canais_e_inatividade_usb(self):
        with patch("saga_bancada.fw.dispositivos", side_effect=AssertionError):
            a = self.s.ler()[0]["A"]
            self.assertEqual((a["bruto"], a["v"], a["g"]), (2048, 1020., [0, 0, 1]))
            self.assertEqual(self.tick(1)["B"]["p"], 25)
            p = perfil_padrao()
            p["A"]["sensor"] = "digital"
            s = Sessao(p, relogio=lambda: self.t)
            self.assertEqual(s.ler()[0]["A"]["bruto"], 0)
            with self.assertRaises(ValueError):
                s.pedir("ZERO")
            s.fechar()

    def test_perfil_local_e_json_ambiguo(self):
        with TemporaryDirectory() as d:
            f = Path(d) / "teste.json"
            salvar_perfil(f, self.p)
            self.assertEqual(ler_perfil(f), self.p)
            self.p["A"]["offset"] = -2
            salvar_perfil(f, self.p)
            self.assertEqual(ler_perfil(f), self.p)
            for texto in ('{"versao":1,"versao":2}', '[]', ' ' * 32769):
                f.write_text(texto, encoding="utf-8")
                with self.assertRaises(ValueError):
                    ler_perfil(f)

    def test_validacao_antes_de_aceitar_motor(self):
        codigo = codigo_perfil(self.p)
        novo = LeitorSensores(perfil_esperado=codigo, coletar=True, relogio=lambda: self.t)
        antigo = LeitorSensores(relogio=lambda: self.t)
        for i in range(3):
            quadro = self.tick()
            linha = json.dumps(quadro, separators=(",", ":"))
            self.assertTrue(novo.alimentar(linha))
            self.assertFalse(novo.alimentar(linha))
            antigo.alimentar(linha)
            self.assertIsNone(antigo.estado().motor)
            self.assertEqual(novo.estado().motor is not None, i == 2)
        self.assertEqual(len(novo.consumir()), 3)
        self.assertEqual(novo.consumir(), [])
        self.assertEqual(novo.estado().a.valor, quadro["A"]["v"])
        quadro["perfil"] = "BANCADA_INCORRETA"
        with self.assertRaises(ValueError):
            novo.alimentar(json.dumps(quadro, separators=(",", ":")))
        self.assertEqual(novo.consumir(), [])
        # O bloqueio de comandos é mais rápido que a expiração do mostrador.
        self.tick(.4)
        with self.assertRaisesRegex(ValueError, "atrasada"):
            novo._controle.pedir("ZERO", (), self.t)
        self.assertIsNotNone(novo.estado().motor)
        self.tick(1.2)
        self.assertIsNone(novo.estado().motor)

    def test_usb_simulada_sem_escrita_antes_de_confirmar(self):
        canal = PortaSimulada()
        alvo = Dispositivo("COM8", "Teste", "placa-1")
        def abrir(**kw):
            return LeitorSensores(abrir=lambda porta: canal, **kw)
        with patch("saga_bancada.fw.dispositivos", return_value=[alvo]), \
                patch("saga_bancada.LeitorSensores", side_effect=abrir):
            s = Sessao(self.p, alvo, relogio=lambda: self.t)
        self.addCleanup(s.fechar)
        with self.assertRaises(ValueError):
            s.pedir("ZERO")
        self.assertTrue(canal.saida.empty())
        for _ in range(3):
            canal.enviar(self.tick())
        fim = monotonic()+2
        while not s.pronta and monotonic() < fim:
            sleep(.01)
        self.assertTrue(s.pronta)
        self.assertEqual(len(s.ler()), 3)
        pedido = s.pedir("ZERO")
        self.assertEqual(canal.saida.get(timeout=2), f"SAGA ZERO {pedido}\n".encode())
        self.s.pedir("ZERO")
        q = self.tick()
        q["motor"]["id"] = pedido
        canal.enviar(q)
        fim = monotonic()+2
        while not s.ler() and monotonic() < fim:
            sleep(.01)
        giro = s.pedir("GIRO", "B", -2000)
        self.assertEqual(canal.saida.get(timeout=2), f"SAGA GIRO {giro} B -2000\n".encode())
        # Uma placa de outro perfil encerra a sessão e libera os eixos.
        q = self.tick()
        q["perfil"] = "BANCADA_TROCADA"
        canal.enviar(q)
        self.assertTrue(canal.saida.get(timeout=2).startswith(b"SAGA STOP "))
        fim = monotonic()+2
        while not s.erro and monotonic() < fim:
            s.ler()
            sleep(.01)
        self.assertIn("perfil", s.erro)
        self.assertFalse(s.pronta)


class PortaSimulada:
    in_waiting = 1024

    def __init__(self):
        self.entrada, self.saida = Queue(), Queue()

    def enviar(self, quadro):
        self.entrada.put((json.dumps(quadro, separators=(",", ":"))+"\n").encode())

    def read(self, n):
        try:
            return self.entrada.get(timeout=.01)
        except Empty:
            return b""

    def write(self, dados):
        self.saida.put(dados)
        return len(dados)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass
