"""Testes do iniciador sem compilar C# e sem conectar ao instrumento."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from gerar_iniciador import montar_pyz, MODULOS, NOME


class TestIniciador(TestCase):
    def test_pyz_contem_apenas_aplicacao_e_inicializacao(self):
        origem = Path(__file__).resolve().parent.parent
        self.assertIn(NOME+".pyz", (origem/"IniciadorSaga.cs").read_text(encoding="utf-8"))
        with TemporaryDirectory() as pasta:
            destino = Path(pasta)/(NOME+".pyz")
            montar_pyz(origem, destino)
            with ZipFile(destino) as z:
                self.assertEqual(set(z.namelist()), set(MODULOS) |
                    {"__main__.py", "iniciar_saga.py", "conferir_inicio.py", "escolher_python.py"})
                self.assertIsNone(z.testzip())
                for nome in z.namelist():
                    self.assertEqual(z.read(nome), (origem/nome).read_bytes())
            with self.assertRaises(FileExistsError):
                montar_pyz(origem, destino)

    def test_pasta_incompleta_nao_gera_iniciador(self):
        with TemporaryDirectory() as pasta:
            origem = Path(pasta)
            destino = origem/"vazio.pyz"
            with self.assertRaises(ValueError):
                montar_pyz(origem, destino)
            self.assertFalse(destino.exists())
