"""Verificações da abertura de bancada, sem comunicação física."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from zipfile import ZipFile

from saga_aquisicao import AbaLiteVNA
from saga_arquivo import salvar
from saga_programacao import PainelVarredura
from saga_roteiro import PASSOS
from saga_sobre import _SECOES
from saga_visual import _GRUPOS, _NOMES


def campo(valor):
    return SimpleNamespace(get=lambda: valor)


class TestBancada(TestCase):
    def test_atalhos_das_paginas_ativas(self):
        ids = [i for _,grupo in _GRUPOS for i in grupo]
        self.assertEqual(sorted(ids), list(range(10)))
        self.assertEqual(_NOMES[7], "Sobre e roteiro")
        self.assertEqual(_NOMES[8:], ("Desenho", "Enlaces"))
        self.assertTrue(all(i in ids for _, i, *_ in PASSOS))
        self.assertEqual(tuple(secao[0] for secao in _SECOES),
                         ("inicio", "litevna", "torre", "duas", "tres", "friis", "polar", "desenho", "enlaces"))
        self.assertFalse({"ambiente","cad","mom"} & {item[0] for item in _SECOES})

    def test_grade_incompleta(self):
        v = SimpleNamespace(_inicio=campo(""),_fim=campo(""),_pontos=campo(""),_media=campo(""))
        with self.assertRaisesRegex(ValueError, "Informe início"):
            AbaLiteVNA._configurar_varredura(v)
        v._inicio = campo("2200")
        v._fim = campo("2600")
        v._pontos = campo("501")
        grade = AbaLiteVNA._configurar_varredura(v)
        self.assertEqual((grade.inicio_hz,grade.passo_hz,grade.pontos),(2200000000,800000,501))

    def test_percurso_vazio(self):
        p = SimpleNamespace(planos={k:{"az_inicio":campo("")} for k in "AB"})
        with self.assertRaisesRegex(ValueError,"torre A"):
            PainelVarredura._cfg(p)

    def test_ficha_sem_projetos(self):
        with TemporaryDirectory() as d:
            arquivo=Path(d)/"ensaio.zip"
            salvar(arquivo,dict(gate=None,calibracao=(None,None),torres={},medicoes={},etiquetas={}),{},"")
            with ZipFile(arquivo) as z:
                indice = json.loads(z.read("Indice.json"))
                self.assertEqual(set(indice["sha256"]),{"ficha.json","Roteiro.txt","Plano das torres.json"})
                self.assertEqual(indice["versao"], "15.2")
