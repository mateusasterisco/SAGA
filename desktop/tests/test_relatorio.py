from csv import DictReader
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import pandas as pd

from saga_relatorio import resumir, relatorio


class TestRelatorio(TestCase):
    def setUp(self):
        self.df = pd.DataFrame(dict(freq_Hz=[1e6,2e6,3e6,4e6,5e6,6e6],
                                    S11_dB=[-11,-5,-12,-20,-10,-6],
                                    S21_dB=[-7,-5,-3,-2,-1,-6]))

    def test_contigua_exclui_banda_isolada(self):
        r = resumir(self.df, -10)
        self.assertEqual(r["f_S11_min_Hz"], 4e6)
        self.assertEqual(r["f_S21_max_Hz"], 5e6)
        self.assertEqual(r["inicio_amostrado_Hz"], 3e6)
        self.assertEqual(r["fim_amostrado_Hz"], 5e6)
        self.assertEqual(r["largura_amostrada_Hz"], 2e6)
        self.assertEqual(r["limite_na_borda"], "não")

    def test_ponto_unico_e_borda(self):
        r = resumir(self.df, -19)
        self.assertNotIn("largura_amostrada_Hz", r)
        self.assertEqual(r["inicio_amostrado_Hz"],r["fim_amostrado_Hz"])
        self.assertEqual(resumir(self.df,-5)["limite_na_borda"],"sim")
        self.assertNotIn("inicio_amostrado_Hz", resumir(self.df, -25))

    def test_nao_inventa_canal(self):
        self.df.attrs.update(parametros_nao_medidos=("S21",), gate_saga="janela", simulacao_saga=True)
        r = resumir(self.df)
        self.assertNotIn("S21_max_dB", r)
        self.assertEqual(r["tipo"], "simulação")
        self.assertEqual(r["gate"], "janela")
        self.df.attrs["normalizacao_s11"] = True
        with self.assertRaises(ValueError):
            resumir(self.df)

    def test_preserva_parcial_e_identifica_invalido(self):
        with TemporaryDirectory() as d:
            destino = Path(d)/"relatorio.csv"
            with patch("saga_relatorio.abrir_serie", side_effect=[self.df, ValueError("grade")]):
                r = relatorio([Path(d)/"a.s2p",Path(d)/"b.s2p"], destino)
            self.assertEqual(r, (1,1))
            with destino.open(encoding="utf-8-sig", newline="") as fp:
                linhas = list(DictReader(fp))
            self.assertEqual([s["estado"] for s in linhas],["OK","REVISAR"])
            self.assertEqual(linhas[1]["S11_min_dB"], "")

    def test_multibanda_uma_linha_por_faixa_conta_arquivos(self):
        with TemporaryDirectory() as d:
            destino = Path(d)/"relatorio.csv"
            self.df.attrs.update(lote_saga="lote42", media_lote=4, reinicios_lote=2)
            with patch("saga_relatorio.abrir_serie", return_value=self.df):
                contagem = relatorio([Path(d)/"a.s2p"], destino, -10, todas_bandas=True)
            self.assertEqual(contagem, (1,0))
            with destino.open(encoding="utf-8-sig", newline="") as fp:
                a, b = list(DictReader(fp))
            self.assertEqual(a["bandas_S11"], "2")
            self.assertEqual(a["largura_amostrada_Hz"], "")
            self.assertEqual(a["limite_na_borda"], "sim")
            self.assertEqual(a["contem_minimo_global"], "não")
            self.assertEqual(b["contem_minimo_global"], "sim")
            self.assertEqual(b["pontos_banda"], "3")
            self.assertEqual(b["observacao"], "")
            self.assertEqual(b["reinicios_AVG"], "2")
            self.assertEqual(float(b["S11_min_banda_dB"]), -20)

    def test_multibanda_empate_e_sem_limiar_atingido(self):
        self.df["S11_dB"] = [-10,-4,-10,-9,-8,-10]
        r = resumir(self.df,-10)
        self.assertEqual(r["bandas_S11"],3)
        self.assertEqual(r["banda"],1)
        self.assertEqual(r["f_min_banda_Hz"], 1e6)
        self.assertEqual(resumir(self.df,-12)["bandas_S11"],0)
        self.assertNotIn("bandas_S11",resumir(self.df))

    def test_sessao_recusa_vinculo_externo_e_simulacao(self):
        import json
        from saga_coleta import GUIADO, SIM
        from saga_relatorio import conferir_sessao
        with TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            for i, modo in enumerate((GUIADO,SIM,GUIADO),1):
                p = raiz / f"{i:06d}_A0_0_B0_0"
                p.mkdir()
                ref = "../outro/registro.json" if i == 1 else "usb/000002/lote/registro.json"
                (p/"ensaio.json").write_text(json.dumps(dict(
                    modo=modo,lote_usb=ref,conferencia="Dentro da tolerância")),encoding="utf-8")
            with patch("saga_relatorio.abrir_serie") as ler:
                arq,ok,erros = conferir_sessao(raiz,raiz)
                ler.assert_not_called()
            self.assertEqual((ok,erros),(0,3))
            self.assertTrue(arq.is_file())

    def test_nao_sobrescreve_fonte(self):
        with TemporaryDirectory() as d:
            p = Path(d)/"entrada.csv"
            p.write_bytes(b"preservar")
            with self.assertRaises(ValueError):
                relatorio([p], p)
            self.assertEqual(p.read_bytes(), b"preservar")
