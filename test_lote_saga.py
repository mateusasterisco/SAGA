"""Testes de bancada determinísticos. Não abre porta nem usa Tk."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from saga_calibracao import CalibracaoSAGA
from saga_litevna import CapturaCancelada, Varredura
from saga_lote_vna import ControleAVG, medir_media, reabrir_usb, abrir_serie
from saga_medicao import MedicaoVNA
from saga_perfis_vna import carregar_perfil, dados_de_bancada, salvar_perfil, importar_padroes

F = [300_000_000, 400_000_000, 500_000_000]
GRADE = Varredura(F[0], F[-1], 3, media=2)


class Fonte:
    identificacao = "Fonte sintética"

    def __init__(self, valores, ao_ler=None):
        self.valores = iter(valores)
        self.n = 0
        self.ao_ler = ao_ler
        self.freq = F

    def medir(self, grade, cancelado, progresso):
        self.n += 1
        x = next(self.valores)
        if self.ao_ler:
            self.ao_ler(self)
        progresso(3, 3)
        return self.freq, [x]*3, [1j*x]*3


def medir(fonte, n=1, grade=GRADE, cancelar=lambda: False, correcao=None,
          progresso=lambda x: None, **opcoes):
    return medir_media(fonte, grade, "teste", correcao, n, cancelar, progresso, **opcoes)


def curva(x, y=0):
    return MedicaoVNA(F, [x]*3, [y]*3, "laboratório")


class Lotes(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.arquivo = self.raiz / "teste.sagacal"

    def test_fase_oposta_e_progresso(self):
        progresso = []
        resultado = medir(Fonte([1j, -1j]), 2, progresso=progresso.append)
        np.testing.assert_array_equal(resultado.s11, np.zeros(3))
        np.testing.assert_array_equal(resultado.s21, np.zeros(3))
        self.assertFalse(resultado.s21.flags.writeable)
        self.assertEqual(progresso, [(3, 6), (6, 6)])

    def test_reinicio_durante_segunda_leitura(self):
        ctrl = ControleAVG(2)
        fonte = Fonte([9, 10, 1, 3], lambda v: ctrl.reiniciar() if v.n == 2 else None)
        m = medir(fonte, 2, controle=ctrl, pasta=self.raiz)
        np.testing.assert_allclose(m.s11, 2)
        np.testing.assert_allclose(m.s21, 2j)
        self.assertEqual(ctrl.estado(), (1, 2, True))
        self.assertTrue(ctrl.registro.is_file())
        self.assertFalse(ctrl.reiniciar())
        p = next(self.raiz.iterdir())
        self.assertEqual(len(list(p.glob("*.npz"))), 4)
        meta = json.loads((p / "registro.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["intervalo_inclusivo"], [3, 4])
        df = reabrir_usb(p / "usb_000002.npz")
        np.testing.assert_allclose(df.S11_dB, 20)
        np.testing.assert_allclose(df.S21_ang_deg, 90)
        volta = abrir_serie(p / "registro.json")
        np.testing.assert_allclose(volta.S21_ang_deg, 90)
        np.testing.assert_allclose(volta.S11_dB, 20*np.log10(2))

    def test_cancelamento_preserva_quadro_sem_resultado(self):
        v = Fonte([.2])
        with self.assertRaises(CapturaCancelada):
            medir(v, 2, cancelar=lambda: v.n > 0, pasta=self.raiz)
        p = next(self.raiz.iterdir())
        self.assertTrue((p / "usb_000001.npz").exists())
        meta = json.loads((p / "registro.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["estado"], "cancelado")
        self.assertNotIn("intervalo_inclusivo", meta)

    def test_grade_errada_no_primeiro_ou_segundo_ponto(self):
        for n in (1, 2):
            def trocar(v):
                if v.n == n:
                    v.freq = np.array(F) + 1
            with self.assertRaises(ValueError):
                medir(Fonte([1, 1], trocar), 2)

    def test_usb3_identificado_sem_afirmar_correcao(self):
        grade = Varredura(F[0], F[-1], 3, calibracao_aparelho=True)
        medir(Fonte([.25]), grade=grade, pasta=self.raiz)
        dados = reabrir_usb(next(self.raiz.rglob("*.npz")))
        self.assertIn("não verificada", dados.attrs["descricao_origem"])

    def test_piso_de_espaco(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from saga_lote_vna import conferir_espaco
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=999)):
            self.assertEqual(conferir_espaco(self.raiz, 3, 2, 4), 960)
            with self.assertRaisesRegex(OSError, "Espaço"):
                conferir_espaco(self.raiz, 3, 2, 5)

    def test_limites(self):
        for n in (False, 0, 257, 2.0):
            with self.assertRaises(ValueError):
                ControleAVG(n)

    def test_npz_estranho(self):
        p = self.raiz / "falso.npz"
        np.savez(p, freq_Hz=F)
        with self.assertRaises(ValueError):
            reabrir_usb(p)

    def test_sol_nao_corrige_s21(self):
        perfil = CalibracaoSAGA(curva(1), curva(-1), curva(0))
        m = perfil.aplicar(curva(.3j, .2j))
        np.testing.assert_allclose(m.s21, .2j)
        np.testing.assert_allclose(m.s11, .3j)
        self.assertFalse(perfil.tem_thru)

    def test_correcao_antes_da_media_e_preservacao(self):
        def sistema(gamma):
            return .01 + .7 * gamma / (1 - .15 * gamma)
        perfil = CalibracaoSAGA(*(curva(sistema(g)) for g in (1, -1, 0)))
        m = medir(Fonte([sistema(.6j), sistema(-.6j)]), 2, pasta=self.raiz, correcao=perfil)
        np.testing.assert_allclose(m.s11, 0, atol=1e-12)
        with np.load(next(self.raiz.rglob("usb_000001.npz")), allow_pickle=False) as z:
            np.testing.assert_allclose(z["s11"], sistema(.6j))
        self.assertTrue(next(self.raiz.rglob("perfil.sagacal")).is_file())

    def test_sol_thru_isolacao_e_perfil(self):
        p = CalibracaoSAGA(curva(1), curva(-1), curva(0), curva(0, .51), isolacao=curva(0, .01))
        p.metadados = dados_de_bancada("Kit B", "SMA", "VNA teste", 3, p.padroes)
        salvar_perfil(self.arquivo, p, GRADE)
        volta, grade = carregar_perfil(self.arquivo)
        self.assertEqual(grade, GRADE)
        self.assertEqual(volta.metadados, p.metadados)
        np.testing.assert_allclose(volta.aplicar(curva(0, .11)).s21, .2)

    def test_dispersao_usa_apenas_ultima_epoca(self):
        ctrl = ControleAVG(2)
        origem = Fonte([50, -5, 1j, -1j], lambda v: ctrl.reiniciar() if v.n == 2 else None)
        medir(origem, 2, controle=ctrl, pasta=self.raiz)
        volta = abrir_serie(ctrl.registro)
        for canal in ("S11","S21"):
            detalhe = volta.attrs["dispersao_lote"][canal]
            self.assertAlmostEqual(detalhe["sigma_max"], np.sqrt(2))
            self.assertEqual(detalhe["f_Hz"], F[0])

    def test_dispersao_csv_por_frequencia_apos_reset(self):
        import csv
        from saga_lote_vna import exportar_dispersao
        ctrl = ControleAVG(2)
        medir(Fonte([50, -5, 1j, -1j], lambda v: ctrl.reiniciar() if v.n == 2 else None),
              2, controle=ctrl, pasta=self.raiz)
        saida = self.raiz / "dispersao.csv"
        self.assertEqual(exportar_dispersao(ctrl.registro, saida), (3, 2))
        with saida.open(encoding="utf-8-sig", newline="") as fp:
            linhas = list(csv.DictReader(fp))
        self.assertEqual([float(r["freq_Hz"]) for r in linhas], F)
        for r in linhas:
            self.assertEqual(int(r["AVG_reinicios"]), 1)
            self.assertEqual(int(r["AVG_n"]), 2)
            for canal in ("S11","S21"):
                self.assertEqual(float(r[canal+"_real"]), 0.)
                self.assertEqual(float(r[canal+"_imag"]), 0.)
                self.assertAlmostEqual(float(r[canal+"_sigma_linear"]), np.sqrt(2))
        self.assertNotIn("S11_sigma_linear", abrir_serie(ctrl.registro))

    def test_csv_preservado_se_avg_incompleto_ou_corrompido(self):
        from saga_lote_vna import exportar_dispersao
        saida = self.raiz / "anterior.csv"
        saida.write_bytes(b"preservar")
        for n in (1, 2):
            ctrl = ControleAVG(n)
            medir(Fonte([1j, -1j]), n, controle=ctrl, pasta=self.raiz)
            if n == 2:
                (ctrl.registro.parent / "usb_000001.npz").write_bytes(b"invalido")
            with self.assertRaises(ValueError):
                exportar_dispersao(ctrl.registro, saida)
            self.assertEqual(saida.read_bytes(), b"preservar")

    def test_sem_dispersao_para_um_quadro(self):
        ctrl = ControleAVG(1)
        medir(Fonte([.5j]), controle=ctrl, pasta=self.raiz)
        self.assertNotIn("dispersao_lote", abrir_serie(ctrl.registro).attrs)

    def test_controle_de_padrao_vetorial(self):
        from saga_perfis_vna import verificar_padrao
        df = curva(1j).para_dataframe()
        texto = verificar_padrao(df, "OPEN")
        self.assertIn("1.414", texto)
        df.attrs["gate_saga"] = "Time Gate S11"
        with self.assertRaisesRegex(ValueError, "gate"):
            verificar_padrao(df, "OPEN")

    def test_antigo_sem_kit(self):
        salvar_perfil(self.arquivo, CalibracaoSAGA(curva(1), curva(-1), curva(0)), GRADE)
        p, _ = carregar_perfil(self.arquivo)
        self.assertIsNone(getattr(p, "metadados", None))

    def test_rejeita_perfil_invalido(self):
        p = CalibracaoSAGA(curva(1), curva(-1), curva(0))
        p.metadados = dados_de_bancada("Kit B", "SMA", "VNA teste", 1, p.padroes)
        salvar_perfil(self.arquivo, p, GRADE)
        base = self.arquivo.read_text(encoding="utf-8")
        for chave, v in (("kit", " "), ("modelo", "real"), ("padroes", ["OPEN"]),
                         ("avg", True), ("plano", 0), ("utc", "hoje")):
            doc = json.loads(base)
            doc["metadados"][chave] = v
            self.arquivo.write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaises(ValueError):
                carregar_perfil(self.arquivo)
        for v in ("1", True, float("inf")):
            doc = json.loads(base)
            doc["padroes_ri"]["OPEN"][0][0] = v
            self.arquivo.write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaises(ValueError):
                carregar_perfil(self.arquivo)
        self.arquivo.write_text('{"origem":"extra",' + base[1:], encoding="utf-8")
        with self.assertRaises(ValueError):
            carregar_perfil(self.arquivo)

    def test_reconstrucao_apos_correcao_complexa(self):
        p = CalibracaoSAGA(curva(1), curva(-1), curva(0), curva(0,.21), isolacao=curva(0,.01))
        m = medir(Fonte([.5-.1j, .2+.3j]), 2, correcao=p, pasta=self.raiz)
        registro = next(self.raiz.rglob("registro.json"))
        volta = abrir_serie(registro)
        for coluna in m.para_dataframe():
            np.testing.assert_allclose(volta[coluna], m.para_dataframe()[coluna], atol=1e-11)
        self.assertIn("THRU", volta.attrs["perfil_saga"])

    def test_arquivo_trocado_ou_ausente(self):
        medir(Fonte([.1, .2]), 2, pasta=self.raiz)
        registro = next(self.raiz.rglob("registro.json"))
        a,b = sorted(self.raiz.rglob("*.npz"))
        a.write_bytes(b.read_bytes())
        with self.assertRaisesRegex(ValueError, "alterada"):
            abrir_serie(registro)
        a.unlink()
        with self.assertRaises(OSError):
            abrir_serie(registro)

    def test_perfil_fora_do_lote(self):
        p = CalibracaoSAGA(curva(1), curva(-1), curva(0))
        medir(Fonte([.2]), correcao=p, pasta=self.raiz)
        registro = next(self.raiz.rglob("registro.json"))
        perfil = registro.with_name("perfil.sagacal")
        perfil.write_bytes(perfil.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError, "perfil"):
            abrir_serie(registro)

    def test_cancelamento_impede_reconstrucao(self):
        fonte = Fonte([.2])
        with self.assertRaises(CapturaCancelada):
            medir(fonte, 2, cancelar=lambda: fonte.n > 0, pasta=self.raiz)
        with self.assertRaisesRegex(ValueError, "concluído"):
            abrir_serie(next(self.raiz.rglob("registro.json")))

    def test_calibracao_por_lotes_com_rotulos(self):
        arquivos = {}
        for nome,x in (("OPEN",1),("SHORT",-1),("LOAD",0)):
            d = self.raiz / nome
            dispositivo = Fonte([x])
            # Fixture de leitura de rótulos, sem indicação de simulação no arquivo.
            dispositivo.identificacao = "Unidade de teste 01"
            medir_media(dispositivo, GRADE, nome, None, 1, lambda:False, lambda _:None, pasta=d)
            arquivos[nome] = next(d.rglob("registro.json"))
        p, grade = importar_padroes(arquivos)
        self.assertEqual(grade, GRADE)
        self.assertFalse(p.tem_thru)
        arquivos["SHORT"] = arquivos["OPEN"]
        with self.assertRaisesRegex(ValueError, "atribuído"):
            importar_padroes(arquivos)

    def test_recusa_simulacao_como_padrao_inclusive_por_descricao(self):
        from saga_perfis_vna import verificar_padrao, _exigir_bruta
        medir(Fonte([1]), pasta=self.raiz)
        r = next(self.raiz.rglob("registro.json"))
        with self.assertRaisesRegex(ValueError, "Simulação"):
            importar_padroes({"OPEN": r})
        with self.assertRaises(ValueError):
            verificar_padrao(abrir_serie(r), "OPEN")
        for marca in ("simulacao_saga", "gate_saga", "normalizacao_s11", "perfil_saga"):
            df = curva(1).para_dataframe()
            df.attrs[marca] = True
            with self.assertRaises(ValueError):
                _exigir_bruta(df)

    def test_reinicio_antes_de_iniciar_e_controle_de_uso_unico(self):
        ctrl = ControleAVG(2)
        self.assertTrue(ctrl.reiniciar())
        m = medir(Fonte([.3, .7]), 2, controle=ctrl, pasta=self.raiz)
        np.testing.assert_allclose(m.s11, .5)
        self.assertEqual(ctrl.estado(), (1,2,True))
        self.assertEqual(ctrl.dispersao, abrir_serie(ctrl.registro).attrs["dispersao_lote"])
        self.assertAlmostEqual(ctrl.dispersao["S11"]["sigma_max"], np.sqrt(.08))
        with self.assertRaises(ValueError):
            medir(Fonte([1,2]), 2, controle=ctrl)

    def test_previa_e_progresso_nao_reciclam_quadro_antigo(self):
        ctrl, eventos = ControleAVG(2), []

        class Parcial(Fonte):
            def medir(self, grade, cancelado, progresso, parcial):
                f, a, b = super().medir(grade, cancelado, progresso)
                parcial([0,1,2], a, b)
                if self.n == 1:
                    ctrl.reiniciar()
                    parcial([0,1,2], a, b)
                    progresso(3,3)
                return f,a,b

        m = medir(Parcial([90,1,3]), 2, controle=ctrl, progresso=eventos.append,
                  parcial=eventos.append, identificar_epoca=True, pasta=self.raiz)
        np.testing.assert_allclose(m.s11, 2)
        self.assertEqual([v for v, dados in eventos], [0,0,1,1,1,1])
        atual = [dados for v, dados in eventos if v == ctrl.estado()[0]]
        self.assertEqual([p for p in atual if len(p)==2], [(3,6),(6,6)])
        self.assertEqual([p[1][0] for p in atual if len(p)==3], [1,3])
        self.assertEqual(len(list(self.raiz.rglob("*.npz"))), 3)
        self.assertAlmostEqual(ctrl.dispersao["S21"]["sigma_max"], np.sqrt(2))

    def test_perfil_e_identificacao_do_aparelho(self):
        from saga_perfis_vna import conferir_instrumento
        p = CalibracaoSAGA(curva(1), curva(-1), curva(0))
        self.assertFalse(conferir_instrumento(p, "B"))
        p.metadados = dados_de_bancada("Kit", "SMA", "A", 2, p.padroes)
        self.assertTrue(conferir_instrumento(p, "A"))
        with self.assertRaisesRegex(ValueError, "instrumento"):
            conferir_instrumento(p, "B")

    def test_rejeita_troca_do_rotulo_e_utc_invalido(self):
        medir(Fonte([.25]), pasta=self.raiz)
        arq = next(self.raiz.rglob("registro.json"))
        doc = json.loads(arq.read_text(encoding="utf-8"))
        for campo, valor in (("modo","OPEN"),("atualizado_utc","hoje"),("inicio_utc","")):
            alterado = dict(doc)
            alterado[campo] = valor
            arq.write_text(json.dumps(alterado), encoding="utf-8")
            with self.assertRaises(ValueError):
                abrir_serie(arq)

    def test_npz_anterior_sem_modo_aceito(self):
        medir(Fonte([.25]), pasta=self.raiz)
        bruto = next(self.raiz.rglob("usb_*.npz"))
        with np.load(bruto, allow_pickle=False) as z:
            legado = {k:z[k] for k in z.files if k != "modo"}
        outro = self.raiz / "legado.npz"
        np.savez(outro, **legado)
        df = reabrir_usb(outro)
        np.testing.assert_allclose(df["S11_dB"], 20*np.log10(.25))
        self.assertIsNone(df.attrs["origem_lote"])

    def test_torre_nao_herda_avg_manual_ou_ponto_rejeitado(self):
        from csv import DictReader
        from types import SimpleNamespace
        from threading import Event
        from unittest.mock import Mock
        from saga_aquisicao import AbaLiteVNA, _VNAParaTorre
        from saga_coleta import Coleta, GUIADO
        from saga_relatorio import conferir_sessao

        dispositivo = Fonte([.2,.4,.5,.9])
        dispositivo.identificacao = "Teste local de associação"
        modo = "Sem calibração do usuário"
        fonte = _VNAParaTorre(dispositivo,modo,None,2)
        j = SimpleNamespace(cfg=SimpleNamespace(modo=GUIADO, s2p=False, ambas=True),
                            modelo_mom=None, pare=Event(), _ver=Mock(), _status=Mock(),
                            leitor=SimpleNamespace(estado=lambda:SimpleNamespace(ms=2)),
                            _acomodar=lambda:{"ms_esp":1}, _registro=lambda *args:{"ms_esp":2},
                            fonte=fonte, sessao=self.raiz, concluidos=0, _texto=lambda:"teste",
                            grade=GRADE, freq=np.array(F), gate=None, perfil=modo, az=15,el=5,
                            alvos={"A":(0,0), "B":(15,5)})
        Coleta._capturar(j)
        aceito = j.ultimo_avg_confirmado
        self.assertIsNotNone(aceito.registro)
        # A aquisição ainda termina, mas a conferência da grade da posição falha.
        j.freq = np.array(F)+1
        with self.assertRaisesRegex(ValueError, "REVISAR"):
            Coleta._capturar(j)
        self.assertIsNot(fonte.ultimo_avg, aceito)
        self.assertIs(j.ultimo_avg_confirmado,aceito)
        self.assertEqual(j.concluidos,1)
        aba = SimpleNamespace(_avg=ControleAVG(7), _numero=0, _status=Mock(),
                              _mostrar_captura=Mock(), _contador=Mock())
        AbaLiteVNA._medicao_concluida(aba,j.ultimos[0],modo,"torre",controle=aceito)
        self.assertEqual(aba._ultimo_lote,aceito.registro)
        self.assertEqual(aba._dados_capturados.attrs["media_lote"],2)
        self.assertEqual(aba._dados_capturados.attrs["lote_saga"],aceito.registro.parent.name)
        self.assertEqual(aba._dados_capturados.attrs["dispersao_lote"],aceito.dispersao)
        saida,ok,revisar = conferir_sessao(self.raiz,self.raiz)
        self.assertEqual((ok,revisar),(1,1))
        with saida.open(encoding="utf-8-sig",newline="") as fp:
            primeira, segunda = list(DictReader(fp))
        self.assertEqual(primeira["alvo_az_B_deg"],"15")
        self.assertEqual(primeira["AVG"],"2")
        self.assertEqual(segunda["estado"],"REVISAR")
        self.assertEqual(segunda["S21_max_dB"],"")
        AbaLiteVNA._medicao_concluida(aba,j.ultimos[0],modo,"torre")
        self.assertNotIn("lote_saga",aba._dados_capturados.attrs)
        self.assertIsNone(aba._ultimo_lote)

    def test_padrao_indistinto_e_thru_singular(self):
        for padroes in ((curva(1), curva(1), curva(0)),
                        (curva(1), curva(-1), curva(0), curva(0, 0))):
            with self.assertRaises(ValueError):
                CalibracaoSAGA(*padroes)


if __name__ == "__main__":
    unittest.main()
