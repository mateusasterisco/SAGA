"""Geometria conhecida, independência de seleção e persistência do relatório."""
from copy import deepcopy
import csv
from math import sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from saga_cotas import medir, salvar_csv, TOL_MM
from saga_editor import documento, forma, transformar, inserir
from saga_vetorial_svg import ler_svg


def caso(tipo="Retângulo", a=(2, 3), b=(12, 8)):
    doc = documento()
    item = forma(doc["layers"][0]["id"], tipo, a, b)
    doc["items"].append(item)
    return doc, item


class TestMedidas(TestCase):
    def test_linha_com_largura_e_fora(self):
        doc, item = caso("Linha", (-1, 1), (2, 5))
        item["width"] = 50
        r, = medir(doc)
        self.assertEqual(r["comprimento_mm"], 5)
        self.assertIsNone(r["area_mm2"])
        self.assertTrue(r["fora"])
        self.assertEqual(r["erro_mm"], 0)

    def test_retangulo_espelho_rotacao_e_translacao(self):
        doc, obj = caso()
        transformar([obj], dx=14, dy=15, sx=-1, graus=30)
        orig = deepcopy(doc)
        r, = medir(doc)
        self.assertAlmostEqual(r["area_mm2"], 50.)
        self.assertAlmostEqual(r["comprimento_mm"], 30.)
        self.assertFalse(r["fora"])
        self.assertEqual(orig, doc)

    def test_curva_com_integral_conhecida_e_subdivisao(self):
        # x=3t²-2t³, y=3t(1-t). Comprimento do arco 2 e área fechada 3/5.
        d = ler_svg('<svg width="1mm" height="1mm" viewBox="0 0 1 1">'
                    '<path d="M0 0 C0 1 1 1 1 0 Z"/></svg>')
        for _ in range(2):
            r, = medir(d)
            self.assertLessEqual(r["erro_mm"], TOL_MM+1e-12)
            self.assertLessEqual(abs(r["comprimento_mm"]-3), r["erro_mm"]+1e-12)
            self.assertAlmostEqual(r["area_mm2"], .6)
            inserir(d["items"][0], 0, .21)

    def test_comprimento_nao_confunde_retorno_colinear_com_reta(self):
        doc, obj = caso("Linha", (0,0), (1,0))
        obj["nodes"][0][4:] = [4.,0.]
        obj["nodes"][1][2:4] = [-3.,0.]
        r, = medir(doc)
        self.assertGreater(r["comprimento_mm"], 1.)
        self.assertLessEqual(r["erro_mm"], TOL_MM)

    def test_selecao_visibilidade_e_bloqueio(self):
        d, obj = caso()
        d["layers"].append(dict(name="Guia", id="guia", visible=False, locked=False))
        guia = forma("guia", "Linha", (0,0), (1,1))
        d["items"].append(guia)
        d["layers"][0]["locked"] = True
        a, = medir(d)
        self.assertTrue(a["bloqueada"])
        with self.assertRaises(ValueError):
            medir(d, {guia["id"]})
        d["layers"][1]["visible"] = True
        self.assertEqual(len(medir(d)), 2)
        b, = medir(d, {guia["id"]})
        self.assertAlmostEqual(b["comprimento_mm"], sqrt(2))

    def test_csv_unidades_e_nome_de_camada(self):
        d, _ = caso("Linha", (0,0), (0,25.4))
        d["layers"][0]["name"] = "=1+1"
        with TemporaryDirectory() as pasta:
            path = Path(pasta)/"medidas.csv"
            salvar_csv(path, medir(d))
            with path.open(encoding="utf-8-sig", newline="") as f:
                r, = csv.DictReader(f, delimiter=";")
            self.assertEqual(r["camada"], "'=1+1")
            self.assertEqual(r["area_mm2"], "")
            self.assertEqual(float(r["comprimento_mm"]), 25.4)
            with self.assertRaises(ValueError):
                salvar_csv(path.with_suffix(".svg"), medir(d))
            self.assertEqual(list(Path(pasta).iterdir()), [path])
