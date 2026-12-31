from copy import deepcopy
from unittest import TestCase

from saga_editor import documento, forma, limites, matriz, organizar, Historico, transformar
from saga_geometrias import parametrizar, regenerar, vinculo
from saga_vetorial_svg import validar, ler_svg


def ret(camada, x, largura):
    return forma(camada, "Retângulo", (x, 4), (x+largura, 6))


class Arranjos(TestCase):
    def test_intervalos_iguais_com_larguras_distintas(self):
        a,b,c = ret("cu", 0, 2), ret("cu", 4, 4), ret("cu", 21, 3)
        organizar([b,c,a], 0, "intervalo")
        self.assertEqual(limites([a]), (0,4,2,6))
        self.assertEqual(limites([b]), (9.5,4,13.5,6))
        self.assertEqual(limites([c]), (21,4,24,6))

    def test_distribuicao_sem_espaco_nao_muda_geometria(self):
        itens = [ret("cu", x, 10) for x in (0,3,6)]
        antes = deepcopy(itens)
        with self.assertRaises(ValueError):
            organizar(itens, 0, "intervalo")
        self.assertEqual(itens, antes)

    def test_centralizar_preserva_dimensoes(self):
        a,b = ret("cu", 0, 4), ret("cu", 10, 2)
        organizar([b,a], 0, "meio")
        self.assertEqual(limites([a]), (4,4,8,6))
        self.assertEqual(limites([b]), (5,4,7,6))

    def test_matriz_em_uma_operacao(self):
        doc = documento()
        l = doc["layers"][0]["id"]
        doc["items"] = [ret(l,0,2), ret(l,3,2)]
        hist = Historico(doc)
        grupo = {s["id"] for s in doc["items"]}
        novo, selecao = matriz(doc, grupo, 3, 2, 10, -10)
        validar(novo)
        self.assertEqual(len(selecao), 12)
        self.assertEqual(limites(novo["items"]), (0,-6,25,6))
        self.assertEqual(len(doc["items"]), 2)
        hist.aplicar(novo)
        hist.voltar()
        self.assertEqual(hist.doc, doc)
        hist.voltar(True)
        self.assertEqual(len(hist.doc["items"]),12)

    def test_matriz_limites_e_bloqueio(self):
        doc = documento()
        layer = doc["layers"][0]
        obj = ret(layer["id"], 2, 2)
        doc["items"].append(obj)
        for n,p in ((0, 1), (4000, 1), (3, 0), (2, float("nan"))):
            with self.assertRaises(ValueError):
                matriz(doc, {obj["id"]}, n, 1, p, 0)
        layer["locked"] = True
        with self.assertRaises(ValueError):
            matriz(doc, {obj["id"]}, 2, 1, 1, 0)


class ModelosVinculados(TestCase):
    def setUp(self):
        d = self.doc = documento()
        self.p = dict(total=60, gap=2, largura=4)
        d["items"] = parametrizar("Dipolo por medidas", d["layers"][0]["id"], (80, 80), **self.p)
        self.parte = {d["items"][0]["id"]}

    def test_alterar_preserva_giro_e_centro(self):
        transformar(self.doc["items"], dx=8, dy=-2, graus=90)
        novo, ids = regenerar(self.doc, self.parte, dict(self.p, total=80))
        self.assertEqual(len(ids), 2)
        for x,v in zip(limites(novo["items"]), (86,38,90,118)):
            self.assertAlmostEqual(x, v)
        self.assertEqual(self.doc["items"][0]["antena"]["valores"]["total"], 60)

    def test_matriz_de_modelos_independentes(self):
        ids = {s["id"] for s in self.doc["items"]}
        d,_ = matriz(self.doc, ids, 1, 2, 0, 12)
        alvo = {d["items"][-1]["id"]}
        novo,_ = regenerar(d, alvo, dict(self.p, gap=4))
        self.assertEqual(novo["items"][0]["antena"]["valores"]["gap"], 2)
        self.assertEqual(novo["items"][2]["antena"]["valores"]["gap"], 4)
        self.assertEqual(len(vinculo(novo, alvo)[0]), 2)

    def test_edicao_manual_ou_camada_bloqueada(self):
        doc = deepcopy(self.doc)
        doc["items"][1]["nodes"][0][4] += .01
        with self.assertRaisesRegex(ValueError, "alterado"):
            regenerar(doc, self.parte, self.p)
        self.doc["layers"][0]["locked"] = True
        with self.assertRaises(ValueError):
            regenerar(self.doc, self.parte, self.p)

    def test_espelho_e_modelo_incompleto(self):
        transformar(self.doc["items"], sx=-1)
        novo, _ = regenerar(self.doc, self.parte, dict(self.p, total=90))
        self.assertEqual(limites(novo["items"]), (35,78,125,82))
        self.assertGreater(novo["items"][0]["nodes"][0][0],80)
        novo["items"].pop()
        with self.assertRaisesRegex(ValueError, "incompleto"):
            regenerar(novo, self.parte, self.p)


class ModelosPorMedidas(TestCase):
    def test_gravata_vao_rotacao_espelho_e_edicao(self):
        d = documento()
        params = dict(total=60, altura=18, ponta=2, gap=4)
        itens = parametrizar("Gravata-borboleta", d["layers"][0]["id"], (50,40), **params)
        d["items"] = itens
        a,b = itens
        self.assertEqual(limites(itens), (20,31,80,49))
        self.assertEqual(a["nodes"][1][:2], [48,39])
        self.assertEqual(b["nodes"][3][:2], [52,41])
        transformar(itens, sx=-1, graus=90)
        novo, ids = regenerar(d, {a["id"]}, dict(params, total=80, gap=8))
        self.assertEqual(ids, {a["id"],b["id"]})
        for v, esperado in zip(limites(novo["items"]), (41,0,59,80)):
            self.assertAlmostEqual(v,esperado)
        self.assertEqual(len(vinculo(novo, ids)[0]), 2)
        self.assertEqual(a["antena"]["valores"]["gap"],4)

    def test_recusa_gravata_sem_vao_e_faces_invertidas(self):
        p = dict(total=42, altura=26, ponta=2, gap=1)
        for dados in (dict(p,gap=0),dict(p,gap=42),dict(p,ponta=26)):
            with self.assertRaises(ValueError):
                parametrizar("Gravata-borboleta","a",(0,0),**dados)

    def test_patch_por_medidas_preserva_referencia(self):
        d = documento()
        d["items"] = parametrizar("Patch por medidas",d["layers"][0]["id"], (60,20), w=18,l=8)
        novo,_ = regenerar(d, {d["items"][0]["id"]}, dict(w=20,l=6))
        self.assertEqual(limites(novo["items"]), (50,17,70,23))


class Intercambio(TestCase):
    def abrir(self, s):
        return ler_svg('<svg width="100mm" height="100mm" viewBox="0 0 100 100">'+s+'</svg>')

    def test_reserva_ids_importados(self):
        doc = self.abrir('<path d="M0 0L2 2" data-saga-id="S2"/><rect width="1" height="2"/>')
        self.assertEqual(len({s["id"] for s in doc["items"]}), 2)

    def test_ranks_com_lacuna(self):
        doc = self.abrir('<path d="M0 0L2 2" data-saga-rank="2"/>'
                         '<path d="M1 1L2 2" data-saga-rank="0"/>')
        self.assertEqual(doc["items"][0]["nodes"][0][:2], [1,1])

    def test_rejeita_achatamento(self):
        with self.assertRaises(ValueError):
            self.abrir('<rect width="12" height="3" transform="matrix(1 1 2 2 0 0)"/>')
