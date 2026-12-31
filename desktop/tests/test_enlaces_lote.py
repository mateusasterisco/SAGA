"""Regressões de Enlaces sem porta serial e sem inicializar Tk."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from saga_enlaces_lote import calcular, copiar, exportar


class TestEnlaces(unittest.TestCase):
    def setUp(self):
        f = np.array([433e6, 800e6, 915e6, 1.2e9])
        perda = 20 * np.log10(4 * np.pi * 3.4 * f / 299792458.)
        # R1 = 3, R2 = 1, AUT = −2 dBi
        self.dfs = [pd.DataFrame({"freq_Hz": f, "S21_dB": g - perda})
                    for g in (4, 1, -1)]

    def amostras(self):
        return [copiar(df, str(i)) for i, df in enumerate(self.dfs)]

    def test_friis_e_diferenca_das_referencias(self):
        dados = calcular(self.amostras(), "3,4", 700, 915)
        for campo, esperado in (("G_R1_dBi", 3), ("G_R2_dBi", 1), ("G_AUT_3_dBi", -2),
                                ("G_comum_dBi", 2), ("G_AUT_por_R1_dBi", -1),
                                ("G_AUT_por_R2_dBi", -3), ("diferenca_absoluta_dB", 2)):
            np.testing.assert_allclose(dados[campo], esperado, atol=1e-10)
        self.assertEqual(dados.no_resumo.tolist(), [False, True, True, False])

    def test_nao_altera_a_origem(self):
        itens = self.amostras()
        self.dfs[1].iloc[0, 1] = -77
        self.assertNotEqual(itens[1].s[0], -77)
        with self.assertRaises(ValueError):
            itens[1].s[0] = 1
        self.assertAlmostEqual(calcular(itens, 3.4).G_AUT_3_dBi[0], -2)

    def test_mistura_de_origens(self):
        for chave, val in (("simulacao_saga", True), ("perfil_saga", "SOL + THRU"),
                           ("gate_saga", "Time Gate S21 | manter 10 a 15 ns | borda 15%")):
            self.dfs[1].attrs = {chave: val}
            with self.subTest(chave=chave), self.assertRaises(ValueError):
                calcular(self.amostras(), 3.4)

    def test_janela_comum_na_transmissao(self):
        gate = "Time Gate S21 | manter 10 a 15 ns | borda 15%"
        for df in self.dfs:
            df.attrs["gate_saga"] = gate
        self.dfs[1].attrs["gate_saga"] = "Time Gate S11 | manter 0 a 4 ns / " + gate
        self.assertEqual(len(calcular(self.amostras(), 3.4)), 4)
        self.dfs[2].attrs["gate_saga"] = gate.replace("15 ns", "16 ns")
        with self.assertRaisesRegex(ValueError, "gate"):
            calcular(self.amostras(), 3.4)

    def test_invalidos(self):
        for d, lo, hi in (("", "", ""), (0, "", ""), (3.4, 10, 1),
                           (3.4, 1800, ""), ("nan", "", ""), (3.4, -1, "")):
            with self.assertRaises(ValueError):
                calcular(self.amostras(), d, lo, hi)
        df = self.dfs[2].copy()
        for k, v in (("freq_Hz", 800e6), ("S21_dB", np.nan), ("S21_dB", -6000.)):
            errado = df.copy()
            errado.at[0, k] = v
            with self.assertRaises(ValueError):
                copiar(errado, "inválido")
        for attrs in (dict(missing=["S21"]), dict(nao_medidos=["S21"]),
                      dict(normalizacao_s11=True),
                      dict(gate_saga=True), dict(z0_ohm=75)):
            df.attrs = attrs
            with self.assertRaises(ValueError):
                copiar(df, "inválido")
        self.dfs[2].at[0, "freq_Hz"] += 1
        with self.assertRaisesRegex(ValueError, "Grades"):
            calcular(self.amostras(), 3.4)

    def test_gate_invertido_e_s21_ausente(self):
        df = self.dfs[0].copy()
        with self.assertRaises(ValueError):
            copiar(df.drop(columns="S21_dB"), "só reflexão")
        df.attrs["gate_saga"] = "Time Gate S21 | manter 15 a 10 ns"
        with self.assertRaises(ValueError):
            copiar(df, "janela invertida")

    def test_csv_contexto_e_protecao(self):
        with TemporaryDirectory() as tmp:
            entrada = Path(tmp) / "entrada.csv"
            destino = Path(tmp) / "ganhos.csv"
            entrada.write_text("preservar", encoding="utf-8")
            itens = self.amostras()
            itens[0] = copiar(self.dfs[0], entrada.name, entrada)
            t = calcular(itens, 3.4, 700, 900)
            with self.assertRaises(ValueError):
                exportar(entrada, t, itens)
            self.assertEqual(entrada.read_text(encoding="utf-8"), "preservar")
            exportar(destino, t, itens)
            dados = pd.read_csv(destino)
            self.assertEqual(len(dados), 4)
            self.assertEqual(dados.no_resumo.sum(), 1)
            meta = json.loads(dados.contexto_json.iloc[0])
            self.assertEqual(meta["distancia_m"], 3.4)
            self.assertEqual(len(meta["pares"]), 3)


if __name__ == "__main__":
    unittest.main()
