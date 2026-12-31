"""Testes do editor. Casos Tk requerem um ambiente gráfico local."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main, SkipTest
from unittest.mock import patch
import tkinter as tk

import saga_editor as ed


class TestModeloVetorial(TestCase):
    def test_limites_de_curva_sao_da_geometria(self):
        s = ed._item("L", [[0,0,0,0,0,10], [10,0,10,10,10,0]])
        self.assertEqual(ed.limites([s]), (0,0,10,7.5))
        original = next(ed.segmentos(s))
        ed.inserir(s, 0)
        self.assertEqual(s["nodes"][1][:2], [5,7.5])
        self.assertEqual(ed.limites([s]), (0,0,10,7.5))
        for parte, curva in enumerate(ed.segmentos(s)):
            for t in (0, .25, .5, .75, 1):
                p = ed.subdividir(original, (t+parte)/2)[0][-1]
                q = ed.subdividir(curva, t)[0][-1]
                for a, b in zip(p, q):
                    self.assertAlmostEqual(a, b)

    def test_janela_usa_extremos_e_respeita_camadas(self):
        doc = ed.documento()
        livre = doc["layers"][0]["id"]
        s = ed._item(livre, [[0,0,0,0,0,10], [10,0,10,10,10,0]])
        doc["items"].append(s)
        for chave in ("locked", "visible"):
            layer = ed._camada(chave)
            layer[chave] = not layer[chave]
            doc["layers"].append(layer)
            doc["items"].append(ed.forma(layer["id"], "Linha", (1,1), (2,2)))
        self.assertEqual(ed.selecionaveis(doc), {s["id"]})
        self.assertEqual(ed.selecionaveis(doc, (10,7.5), (0,0)), {s["id"]})
        self.assertFalse(ed.selecionaveis(doc, (0,0), (10,7.49)))

    def test_vista_objeto_vertical_horizontal_ponto(self):
        for a,b,c,d in [(1,2,30,2), (-5,-7,-5,100), (1,1,1,1)]:
            z,ox,oy = ed.vista(600, 400, (a,b,c,d))
            self.assertTrue(0 < z <= 200)
            self.assertAlmostEqual(ox+(a+c)*z/2,321.)
            self.assertAlmostEqual(oy+(b+d)*z/2,212.)
            self.assertGreaterEqual(ox+a*z, 58)
            self.assertLessEqual(oy+d*z, 382)
        self.assertIsNone(ed.vista(50,50,(0,0,10,10)))

    def test_fecho_e_elipse(self):
        s = ed.forma("L", "Elipse", (3,5), (23,15))
        self.assertEqual(ed.limites([s]), (3,5,23,15))
        ed.inserir(s, 3)
        self.assertEqual(len(list(ed.segmentos(s))), 5)
        self.assertEqual(ed.limites([s]), (3,5,23,15))

    def test_transformar_conjunto_no_centro(self):
        itens = [ed.forma("L", "Linha", (0,y), (10,y)) for y in (0,2)]
        ed.transformar(itens, 5, 4, 2, 1, 90)
        for r, e in zip(ed.limites(itens), (9,-5,11,15)):
            self.assertAlmostEqual(r, e)
        with self.assertRaises(ValueError):
            ed.transformar(itens, sx=0)

    def test_entrada_em_unidades(self):
        self.assertAlmostEqual(ed.numero(" 1,50 ") * ed.UNIDADES["pol"], 38.1)
        self.assertAlmostEqual(1000 * ed.UNIDADES["mil"], 25.4)
        for x in ("nan", "inf", "", "1e3000"):
            with self.assertRaises(ValueError):
                ed.numero(x)

    def test_historico_e_invalido(self):
        h = ed.Historico(ed.documento())
        d = deepcopy(h.doc)
        d["w"] = 123
        h.aplicar(d)
        h.voltar()
        self.assertEqual(h.doc, h.salvo)
        self.assertEqual(len(h.depois), 1)
        h.voltar(True)
        self.assertEqual(h.doc["w"], 123)
        h.voltar()
        h.aplicar(dict(h.doc, w=42.))
        self.assertFalse(h.depois)
        with self.assertRaises(ValueError):
            h.aplicar(dict(h.doc, h=-1))
        self.assertEqual(h.doc["w"], 42.)

    def test_gravacao_atomica_e_reabertura(self):
        d = ed.documento()
        d["items"].append(ed.forma(d["layers"][0]["id"], "Retângulo", (3,5), (83,40)))
        with TemporaryDirectory() as base:
            path = Path(base)/"placa.sagavec"
            ed.gravar_documento(path, d)
            self.assertEqual(ed.abrir_documento(path), d)
            with patch.object(ed.os, "replace", side_effect=PermissionError("ocupado")):
                with self.assertRaises(PermissionError):
                    ed.gravar_documento(path, dict(d, w=501))
            self.assertEqual(ed.abrir_documento(path), d)
            self.assertEqual(list(Path(base).iterdir()), [path])
            svg = path.with_suffix(".svg")
            ed.gravar_documento(svg, d)
            for x, y in zip(ed.limites(ed.abrir_documento(svg)["items"]), (3,5,83,40)):
                self.assertAlmostEqual(x, y)

    def test_formato_desconhecido(self):
        with TemporaryDirectory() as base:
            path = Path(base)/"legado.sagavec"
            path.write_text('{"formato":"SAGA-VETOR-444"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                ed.abrir_documento(path)


class TestEditorTk(TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise SkipTest(str(exc)) from exc
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.e = ed.EditorVetorial(self.root)
        self.e.pack(fill="both", expand=True)
        self.root.update_idletasks()
        self.e.z, self.e.ox, self.e.oy = 4., 100., 60.
        self.e._render()

    def evento(self, x, y, shift=False):
        return SimpleNamespace(x=100+x*4, y=60+y*4, state=int(shift))

    def arrastar(self, x, y, X, Y):
        self.e._down(self.evento(x, y))
        for i in range(1, 6):
            self.e._motion(self.evento(x+(X-x)*i/5, y+(Y-y)*i/5))
        self.e._up(self.evento(X, Y))
        self.root.update_idletasks()

    def test_arraste_uma_entrada_e_grade(self):
        e = self.e
        e.modo.set("Retângulo")
        self.arrastar(1.25, 2.25, 15.25, 10.25)
        self.assertEqual(len(e.hist.antes), 1)
        self.assertEqual(ed.limites(e.doc["items"]), (1,2,15,10))
        e.modo.set("Selecionar")
        self.arrastar(6, 2, 10, 4)
        self.assertEqual(len(e.hist.antes), 2)
        self.assertEqual(ed.limites(e.doc["items"]), (5,4,19,12))
        e.undo()
        self.assertEqual(ed.limites(e.doc["items"]), (1,2,15,10))
        e.undo(True)
        self.assertEqual(ed.limites(e.doc["items"]), (5,4,19,12))
        with patch.object(ed.messagebox, "askyesnocancel", return_value=None):
            self.assertFalse(e.confirmar_saida())

    def test_cercar_somar_cancelar_e_deslocar(self):
        e = self.e
        e.modo.set("Retângulo")
        self.arrastar(5,5,10,10)
        self.arrastar(20,5,25,10)
        e.modo.set("Selecionar")
        self.arrastar(1,1,13,13)
        self.assertEqual(len(e.sel), 1)
        e._down(self.evento(17,1,True))
        e._up(self.evento(30,13,True))
        self.assertEqual(len(e.sel), 2)
        e._down(self.evento(0,0))
        e._motion(self.evento(2,2))
        e.cancelar()
        self.assertEqual(len(e.sel), 2)
        self.assertEqual(len(e.hist.antes), 2)
        e.passo.set("0,5")
        e._deslocar(1,0,True)
        self.assertEqual(ed.limites(e.doc["items"]), (10,5,30,10))
        e.undo()
        self.assertEqual(ed.limites(e.doc["items"]), (5,5,25,10))
        e._layer("locked")
        e.selecionar_tudo()
        self.assertFalse(e.sel)

    def test_abrir_medidas_preserva_undo_e_documento(self):
        e = self.e
        self.assertTrue(e.comandos["Medidas…"].instate(["disabled"]))
        e.modo.set("Retângulo")
        self.arrastar(3, 7, 13, 14)
        self.assertFalse(e.comandos["Medidas…"].instate(["disabled"]))
        antes = e.doc
        j = e.relatorio_cotas()
        self.root.update_idletasks()
        self.assertTrue(j.winfo_exists())
        j.destroy()
        self.assertIs(e.doc, antes)
        e.undo()
        self.assertFalse(e.doc["items"])
        self.assertTrue(e.comandos["Medidas…"].instate(["disabled"]))

    def test_comandos_seguem_o_estado_do_documento(self):
        e = self.e
        self.assertTrue(e.comandos["Desfazer"].instate(["disabled"]))
        self.assertTrue(e.comandos["Editar modelo…"].instate(["disabled"]))
        e.modo.set("Bézier")
        self.arrastar(1,1,1,1)
        self.arrastar(21,1,21,1)
        self.assertFalse(e.comandos["Concluir"].instate(["disabled"]))
        self.assertTrue(e.comandos["Fechar"].instate(["disabled"]))
        e.concluir()
        self.assertTrue(e.comandos["Concluir"].instate(["disabled"]))
        self.assertFalse(e.comandos["Desfazer"].instate(["disabled"]))
        e.undo()
        self.assertFalse(e.comandos["Refazer"].instate(["disabled"]))

    def test_ampliar_e_voltar_preserva_modelo(self):
        e = self.e
        e.modo.set("Linha")
        self.arrastar(5,5,10,5)
        e.selecionar_tudo()
        original = deepcopy(e.doc)
        e._encaixar = False
        antes = (e.z,e.ox,e.oy)
        with patch.object(e.cv, "winfo_width", return_value=400), patch.object(
                e.cv, "winfo_height", return_value=350):
            e.ver_selecao()
        self.assertGreater(e.z, antes[0])
        e.vista_anterior()
        self.assertEqual(antes, (e.z,e.ox,e.oy))
        self.assertEqual(original, e.doc)
        self.assertEqual(len(e.hist.antes), 1)

    def test_bezier_cancelamento_e_bloqueio(self):
        e = self.e
        e.modo.set("Bézier")
        self.arrastar(0, 0, 5, 5)
        self.arrastar(20, 0, 25, -5)
        self.assertEqual(e.hist.doc["items"], [])
        e.concluir()
        self.assertEqual(e.doc["items"][0]["nodes"][0][4:], [5,5])
        self.assertEqual(e.doc["items"][0]["nodes"][1][2:4], [15,5])
        e._layer("locked")
        self.assertFalse(e.sel)
        self.arrastar(30, 20, 40, 30)
        self.assertFalse(e.rascunho)
        e._layer("locked")
        self.arrastar(30, 20, 40, 30)
        self.assertTrue(e.rascunho)
        e.cancelar()
        self.assertEqual(len(e.hist.antes), 3)

    def test_destruir_imediatamente_nao_deixa_erros_tcl(self):
        # Um erro de comando Tcl deletado não chega a report_callback_exception.
        r, t = self.root, self.root.tk
        erros = []
        anterior_py = r.report_callback_exception
        anterior_tcl = t.call("interp", "bgerror", "")
        r.report_callback_exception = lambda tipo, erro, tb: erros.append(repr(erro))
        try:
            t.eval("set ::saga_bg {}; interp bgerror {} {lappend ::saga_bg}")
            r.update()
            self.assertEqual(t.eval("set ::saga_bg"), "")
            # Controle positivo. A captura precisa funcionar no intérprete sob teste.
            t.eval("after idle {error SAGA_SONDA}")
            r.update()
            self.assertEqual(t.eval("lindex $::saga_bg 0"), "SAGA_SONDA")
            t.eval("set ::saga_bg {}")
            for imediato in (True, False, False):
                w = ed.EditorVetorial(r)
                if not imediato:
                    r.update()
                    w._draw()
                    w._render()
                    w._draw()
                w.destroy()
                r.update()
                self.assertEqual(t.eval("set ::saga_bg"), "")
                self.assertEqual(erros, [])
        finally:
            t.call("interp", "bgerror", "", anterior_tcl)
            t.eval("unset -nocomplain ::saga_bg")
            r.report_callback_exception = anterior_py

    def test_pintura_agrupada_e_sincrona(self):
        e, r = self.e, self.root
        with patch.object(e, "_render", wraps=e._render) as render:
            for _ in range(10):
                e._draw()
            r.update_idletasks()
            self.assertEqual(render.call_count, 1)
            e._draw()
            e._hit(self.evento(8, 4))
            r.update_idletasks()
            self.assertEqual(render.call_count, 2)
            e._draw()
            r.update_idletasks()
            self.assertEqual(render.call_count, 3)

    def test_nao_cancela_tarefas_de_outra_aba(self):
        r, e = self.root, self.e
        outros = []
        e._draw()
        ids = tuple(e._agenda._ids.values())
        self.assertTrue(ids)
        r.after_idle(lambda: outros.append("ok"))
        e.destroy()
        e._agenda.fechar()
        e._draw()
        pendentes = set(r.tk.splitlist(r.tk.call("after", "info")))
        self.assertFalse(pendentes.intersection(ids))
        r.update()
        self.assertEqual(outros, ["ok"])

    def test_documento_fica_em_mm(self):
        e = self.e
        antes = deepcopy(e.doc)
        e.unidade.set("pol")
        e._unidades(None)
        self.assertEqual(e.doc, antes)
        self.assertAlmostEqual(float(e.passo.get()), 1/25.4)
        self.assertAlmostEqual(e._valor("Largura página")*25.4, 210.)
        self.assertFalse(e.hist.antes)


if __name__ == "__main__":
    main()
