"""Modelos independentes de tela, recortes e integração com SVG."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
import pandas as pd
from saga_fluxo import dispersao, para_plotter, salvar_cortes
from saga_geometrias import gerar, dimensoes_patch
from saga_vetorial_svg import gerar_svg, ler_svg, validar
from saga_enlaces_lote import copiar


class Geometria(unittest.TestCase):
    def test_patch(self):
        w, h = dimensoes_patch("2450", "4,4", 1.6)
        self.assertAlmostEqual(w, 37.23426118, places=6)
        self.assertAlmostEqual(h, 28.80929026, places=6)
        with self.assertRaises(ValueError):
            dimensoes_patch(2450, .7, 1.6)

    def test_dipolo_com_vao_e_unidade(self):
        a, b = gerar("Dipolo impresso", "cu", (100, 15), k=.96, mhz=1000, largura=2, gap=1)
        self.assertAlmostEqual(b["nodes"][0][0] - a["nodes"][1][0], 1)
        self.assertAlmostEqual(b["nodes"][1][0] - a["nodes"][0][0], 143.90037984)
        with self.assertRaises(ValueError):
            gerar("Dipolo por medidas", "cu", (50, 5), total=5, gap=5, largura=2)

    def test_svg_cobre(self):
        itens = gerar("Patch retangular", "cu", (40, 35), mhz=2450, er=4.4, h=1.6)
        doc = dict(w=80, h=70, layers=[dict(id="cu", name="Cobre", visible=True, locked=False)], items=itens)
        validar(doc)
        volta = ler_svg(gerar_svg(doc))
        np.testing.assert_allclose(volta["items"][0]["nodes"], itens[0]["nodes"], atol=1e-6)


class Fluxo(unittest.TestCase):
    def test_ganho_sem_alterar_original(self):
        df = pd.DataFrame({"freq": [1e8, 2e8], "G_AUT_dB": [-1., 2.]})
        novo = para_plotter(df, ["G_AUT_dB"])
        self.assertEqual(list(novo), ["freq_Hz", "G_AUT_dBi"])
        novo.iloc[0, 1] = 9
        self.assertEqual(df.iloc[0, 1], -1)
        self.assertIn("0.50 dBi", dispersao(df.G_AUT_dB))
        for valor in (np.inf, np.nan, -1, 1e8):
            df.iloc[1, 0] = valor
            with self.assertRaises(ValueError):
                para_plotter(df, ["G_AUT_dB"])

    def test_csv_preserva_costura(self):
        df = pd.DataFrame(dict(freq=[300e6]*3, fase=[0]*3, angulo=[-180, 0, 180], ganho=[-5, 0, -6]))
        df.attrs.update(grandeza="S21_dB_relativo")
        with TemporaryDirectory() as d:
            p = Path(d)/"cortes.csv"
            salvar_cortes(p, [("H", df)])
            saida = pd.read_csv(p)
            self.assertEqual(list(saida.valor_dB), [-5, 0, -6])
            self.assertEqual(list(saida.angulo_deg), [-180, 0, 180])
            self.assertEqual(saida.grandeza[0], "S21_dB_relativo")

    def test_impedancias_das_portas(self):
        df = pd.DataFrame({"freq_Hz": [1e8], "S21_dB": [-30.]})
        df.attrs["impedancias_ohm"] = (50, 75)
        with self.assertRaises(ValueError):
            copiar(df, "teste")


if __name__ == "__main__":
    unittest.main()
