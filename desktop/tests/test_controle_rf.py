"""Controle externo de fasores. Sem acesso ao LiteVNA e sem alterar perfis."""
import csv
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal

from saga_controle_rf import comparar, exportar


def curva(fase=(179., 0.), db=(0., 0.)):
    d = pd.DataFrame(dict(freq_Hz=[300e6, 400e6], S11_dB=db, S11_ang_deg=fase,
                          S21_dB=(-6.,-6.), S21_ang_deg=(0.,90.)))
    d.attrs.update(impedancias_ohm=(50,50), nome_arquivo="medida.s2p")
    return d


class TestControleRF(TestCase):
    def test_fase_no_corte_e_limite_linear(self):
        m, alvo = curva(), curva((-179., 0.))
        original = m.copy(deep=True)
        r, texto = comparar(m, alvo, "S11", .02)
        self.assertAlmostEqual(r.delta_fase_deg[0], -2.)
        self.assertAlmostEqual(r.erro_linear[0], 2*math.sin(math.radians(1)))
        self.assertEqual(r.acima.tolist(), [True,False])
        self.assertIn("300 MHz", texto)
        self.assertIn("P95", texto)
        assert_frame_equal(m, original)
        self.assertEqual(m.attrs, original.attrs)

    def test_modulo_zero_fica_sem_fase_e_sem_delta_db(self):
        r, texto = comparar(curva(db=(-6000.,0.)), curva(), "S11")
        self.assertAlmostEqual(r.erro_linear[0], 1.)
        self.assertTrue(np.isnan(r.delta_fase_deg[0]))
        self.assertTrue(np.isnan(r.delta_dB[0]))
        self.assertNotIn("acima", r)
        self.assertIn("zero", texto)

    def test_identicos_e_mesmo_arquivo(self):
        d = curva()
        self.assertIn("idênticos", comparar(d, d.copy(), "S21")[1])
        d.attrs["caminho_local"] = "padrao.s2p"
        with self.assertRaisesRegex(ValueError, "mesmo arquivo"):
            comparar(d, d.copy(), "S11")

    def test_rejeita_grade_fase_impedancia_e_processamento(self):
        for attr in (dict(impedancias_ohm=(75,75)), dict(impedancias_ohm=()),
                     dict(simulacao_saga=True), dict(gate_saga=True),
                     dict(normalizacao_s11=True), dict(parametros_nao_medidos=("S11",))):
            alterada = curva()
            alterada.attrs.update(attr)
            with self.subTest(atributos=attr), self.assertRaises(ValueError):
                comparar(curva(), alterada, "S11")
        for alterada in (curva().assign(freq_Hz=[300e6,401e6]), curva().drop(columns="S11_ang_deg")):
            with self.assertRaises(ValueError):
                comparar(alterada, curva(), "S11")
        for invalido in (-1., True, np.inf, np.nan):
            with self.assertRaises(ValueError):
                comparar(curva(), curva(), "S11", invalido)
        with self.assertRaises(ValueError):
            comparar(curva(), curva(), "S12")

    def test_referencia_touchstone_e_saida_sem_sobrescrever_entrada(self):
        with TemporaryDirectory() as pasta:
            ref, saida = (Path(pasta)/nome for nome in ("controle.s1p","resultado.csv"))
            ref.write_text("# MHz S DB R 50\n300 0 -179\n400 0 0\n", encoding="ascii")
            dados = curva()
            dados.attrs["nome_arquivo"] = "=medida.csv"
            exportar(dados, ref, saida, "S11", .02)
            with saida.open(encoding="utf-8-sig", newline="") as fp:
                linhas = list(csv.DictReader(fp))
            self.assertEqual(len(linhas), 2)
            self.assertEqual(linhas[0]["leitura"], "'=medida.csv")
            self.assertEqual(linhas[0]["referencia"], "controle.s1p")
            self.assertAlmostEqual(float(linhas[0]["delta_fase_deg"]), -2.)
            antes = saida.read_bytes()
            with self.assertRaises(ValueError):
                exportar(dados, ref, saida, "S21")
            dados.attrs["caminho_local"] = str(saida)
            with self.assertRaises(ValueError):
                exportar(dados, ref, saida, "S11")
            self.assertEqual(antes, saida.read_bytes())
