"""Regressão sem Tk nem hardware. Execute python -m unittest test_vetorial_svg."""
import copy
import unittest
from saga_vetorial_svg import gerar_svg, ler_svg, validar


def xml(content, dims='width="100mm" height="50mm" viewBox="0 0 100 50"'):
    return f"<svg {dims}>{content}</svg>"


class TestVetorialSVG(unittest.TestCase):
    def test_mm_e_curva_fechada(self):
        d = ler_svg(xml('<path fill="#417aba" stroke="#abc" stroke-width=".25" '
                        'd="M3,5 L6,9 C10,12 4,15 3,5 z"/>'))
        self.assertEqual(d["items"][0]["nodes"],
                         [[3,5,4,15,3,5], [6,9,6,9,10,12]])
        self.assertEqual((d["w"], d["h"]), (100,50))
        s = gerar_svg(d)
        self.assertIn('width="100.0mm"', s)
        self.assertEqual(ler_svg(s), d)

    def test_camadas_ordem_e_extremos_soltos(self):
        d = ler_svg(xml('<line x1="2" x2="4" stroke="#000"/>'
                        '<rect x="1" width="2" height="3"/><circle r="1"/>'))
        d["layers"].extend([
            dict(id="B", name='B & C "cobre"', visible=False, locked=True),
            dict(id="C", name="Cotas", visible=True, locked=False)])
        obj = d["items"][0]
        obj["layer"] = "B"
        obj["id"] = "x6"
        obj["nodes"][0][2:4] = [5.1, 9]
        obj["nodes"][-1][4:] = [7.2, 11]
        obj["width"] = 0
        old = copy.deepcopy(d)
        self.assertEqual(ler_svg(gerar_svg(d)), old)
        self.assertEqual(d, old)

    def test_unidades_e_viewbox(self):
        d = ler_svg(xml('<line x2="1in" y2="96px"/>', 'width="2in" height="3cm"'))
        self.assertAlmostEqual(d["w"], 50.8)
        self.assertAlmostEqual(d["h"], 30.)
        a = d["items"][0]["nodes"][-1]
        self.assertAlmostEqual(a[0], 25.4)
        self.assertAlmostEqual(a[1], 25.4)
        d = ler_svg(xml('<polyline points="10,20 30,40"/>',
                        'width="60mm" height="40mm" viewBox="10 20 20 20"'))
        self.assertEqual([n[:2] for n in d["items"][0]["nodes"]], [[10,0],[50,40]])

    def test_transformacoes_estilo_e_largura(self):
        d = ler_svg(xml('<g transform="translate(11,8) scale(2)" '
                        'style="stroke: #222; stroke-width: 0.4; fill:none">'
                        '<g transform="rotate(90)"><path d="m1 0 2 0 h1 v2"/></g></g>'))
        obj = d["items"][0]
        self.assertAlmostEqual(obj["width"], .8)
        self.assertEqual(obj["stroke"], "#222")
        self.assertEqual(obj["fill"], "none")
        self.assertAlmostEqual(obj["nodes"][-1][0], 7)
        self.assertAlmostEqual(obj["nodes"][-1][1], 16)

    def test_caminho_relativo_quadratico(self):
        d = ler_svg(xml('<path d="M1 1 q3 6 6 0 c1 0 2 3 4 0"/>'))
        self.assertEqual(d["items"][0]["nodes"],
                         [[1,1,1,1,3,5], [7,1,5,5,8,1], [11,1,9,4,11,1]])
        self.assertEqual(ler_svg(gerar_svg(d)), d)

    def test_reflexao_de_alcas(self):
        d = ler_svg(xml('<path d="M0 0 C1 0 3 1 5 2 s3 1 5 2"/>'
                        '<path d="M0 0 Q3 6 6 0 t6 0"/>'))
        p, q = (obj["nodes"] for obj in d["items"])
        self.assertEqual(p[1][4:], [7, 3])
        self.assertEqual(q[1][4:], [8, -4])
        self.assertEqual(ler_svg(gerar_svg(d)), d)

    def test_primitivas(self):
        d = ler_svg(xml('<rect width="30" height="1"/>'
                        '<rect x="32" width="30" height="1"/>'
                        '<ellipse cx="50" cy="25" rx="5" ry="3"/>'
                        '<polygon points="1,2 4,7 8,4"/>'))
        a,b,c,e = d["items"]
        self.assertEqual(b["nodes"][0][0] - a["nodes"][1][0], 2)
        self.assertEqual(c["nodes"][0][:2], [55,25])
        self.assertEqual(len(c["nodes"]), 4)
        self.assertTrue(e["closed"])
        self.assertEqual(ler_svg(gerar_svg(d)), d)

    def test_arcos_em_duas_direcoes_e_raio_pequeno(self):
        for sentido, altura in [(1, 5.), (0, 15.)]:
            caminho = f'M0 10 A2 2 0 0 {sentido} 10 10'
            d = ler_svg(xml(f'<path d="{caminho}"/>'))
            ns = d["items"][0]["nodes"]
            self.assertEqual(ns[0][:2], [0,10])
            self.assertEqual(ns[-1][:2], [10,10])
            self.assertAlmostEqual(ns[len(ns)//2][1], altura)
            self.assertEqual(ler_svg(gerar_svg(d)), d)

    def test_arco_relativo_longo_com_rotacao_e_fechamento(self):
        d = ler_svg(xml('<path d="M10 10 a10 5 90 1 1 5 10 l0 5 z"/>'))
        ns = d["items"][0]["nodes"]
        self.assertEqual(ns[-2][:2], [15,20])
        self.assertEqual(ns[-1][:2], [15,25])
        self.assertGreater(len(ns), 6)
        self.assertTrue(d["items"][0]["closed"])
        self.assertEqual(ler_svg(gerar_svg(d)), d)

    def test_arco_degenerado_repetido_e_flag_invalida(self):
        d = ler_svg(xml('<path d="M1 3 a0 4 0 1 0 4 3 5 5 0 0 1 0 0"/>'))
        self.assertEqual(d["items"][0]["nodes"], [[1,3]*3, [5,6]*3])
        for flag in ("01", "-1", "0.5", "2", "1e0"):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                ler_svg(xml(f'<path d="M0 0 A5 5 0 {flag} 0 5 5"/>'))

    def test_retangulo_arredondado_limites_e_raio_herdado(self):
        d = ler_svg(xml('<rect width="10" height="4" rx="5"/>'))
        ns = d["items"][0]["nodes"]
        self.assertEqual(ns[0][:2], [5,0])
        self.assertIn([10,2], [n[:2] for n in ns])
        self.assertIn([5,4], [n[:2] for n in ns])
        self.assertEqual(ler_svg(gerar_svg(d)), d)
        e = ler_svg(xml('<rect width="10" height="4" ry="1"/>'))
        self.assertEqual(e["items"][0]["nodes"][0][:2], [1,0])

    def test_sem_conteudo_externo_ou_perda_silenciosa(self):
        for s in ('<script/>', '<image href="a.png"/>', '<g onload="x"/>',
                  '<use href="#obj"/>', '<path d="M0 0 L10"/>',
                  '<path d="M0 0 L1 2 M3 4 H9"/>', '<path d="M0 0 A4 2 0 2 0 4 4"/>',
                  '<path d="M1 3 L1e309 0"/>', '<path d="M0 0 L9 0" fill="url(#x)"/>',
                  '<circle r="3" transform="scale(2,1)" stroke="black"/>',
                  '<rect width="1" height="2" rx="-0.5"/>',
                  '<line transform="matrix(1,2,3)"/>', '<g>'*41 + '</g>'*41):
            with self.subTest(s=s), self.assertRaises(ValueError):
                ler_svg(xml(s))
        with self.assertRaises(ValueError):
            ler_svg('<!DOCTYPE svg [<!ENTITY x "bad">]>' + xml(""))

    def test_validacao_sem_mutacao(self):
        d = ler_svg(xml('<line x2="4"/>'))
        for changes in (dict(layer="outro"), dict(width=-1), dict(width=float("nan")),
                        dict(closed=1), dict(nodes=[[0,1]]), dict(stroke="url(#x)")):
            bad = copy.deepcopy(d)
            bad["items"][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validar(bad)
        self.assertEqual(d, ler_svg(gerar_svg(d)))


if __name__ == "__main__":
    unittest.main()
