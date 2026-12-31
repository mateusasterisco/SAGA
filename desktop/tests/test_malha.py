"""Fluxos de conversão, malha e antenas. Não usam hardware ou rede."""
import csv
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from unittest import TestCase, SkipTest
from unittest.mock import patch
import numpy as np
from PIL import Image
import shapely as geo
import saga_editor as ed
import saga_malha as m


def mascara():
    im=Image.new("RGBA",(48,40),(0,0,0,0))
    im.paste("black",(3,4,43,34))
    im.paste("white",(13,14,33,24))
    return im


class Geometria(TestCase):
    def test_imagem_com_recorte(self):
        g=m.vetorizar(mascara(),ruido=0,simplificar=0)
        self.assertEqual(g.area,1000)
        self.assertEqual(len(g.interiors),1)
        self.assertEqual(m.vetorizar(mascara(),inverter=True).area,200)
        self.assertEqual(m.dimensionar(g,80,(40,30)).bounds,(0,0,80,60))
        self.assertEqual(m.da_regiao("C",g,"Contorno").nos,8)
        self.assertEqual(m.da_regiao("C",g,"Cobre").nos,24)
        for n in (0,1,2):
            r=m.da_regiao("C",g,"Malha",n)
            self.assertEqual(len(r.faces),8*4**n)
            self.assertAlmostEqual(r.area,g.area)
            self.assertTrue(geo.union_all(geo.polygons(r.faces)).equals(g))
            f=m.da_regiao("F",g,"Fractalizar",n)
            self.assertEqual(len(f.faces),8*3**n)
            self.assertAlmostEqual(f.area,g.area*(3/4)**n)

    def test_uma_ilha_dentro_do_furo(self):
        im=mascara()
        im.paste("black",(20,16,24,22))
        g=m.vetorizar(im,ruido=0,simplificar=0)
        self.assertAlmostEqual(g.area,1024)
        self.assertEqual(len(g.geoms),2)
        self.assertEqual(len(m.triangular(g)),10)

    def test_formatos(self):
        with TemporaryDirectory() as d:
            for fmt in ("png","bmp","tiff","jpg","webp"):
                p=Path(d)/("teste."+fmt)
                mascara().convert("RGB").save(p)
                self.assertEqual(m.carregar(p).size,(48,40))
            im=Image.new("L",(1800,900))
            im.save(p.with_suffix(".png"))
            self.assertEqual(m.carregar(p.with_suffix(".png")).size,(1536,768))

    def test_mosaico(self):
        im=mascara()
        t,cores=m.mosaico(im,48,(24,20),120)
        self.assertEqual(len(t),234)
        self.assertGreater(len(set(cores)),1)
        self.assertAlmostEqual(m.da_malha("m",t,cores).area,48*40)
        self.assertTrue(np.array_equal(m.mosaico(im,48,(24,20),120)[0],t))

    def test_ilhas_e_vazios(self):
        for n in (0,1,3,4):
            g=m.tapete(n)
            self.assertAlmostEqual(g.area,(8/9)**n)
            self.assertAlmostEqual(m.da_regiao("T",g).area,g.area)
            k=m.koch(n)
            self.assertTrue(k.is_valid)
            self.assertEqual(len(m.triangular(k)),3*4**n-2)

    def test_triangular_nove_iteracoes(self):
        for n in (0,1,4,6,8,9):
            t=m.sierpinski(100,(105,74),n)
            r=m.da_malha("S",t)
            self.assertEqual(len(t),3**n)
            self.assertAlmostEqual(r.area,2500*math.sqrt(3)*.75**n)
            self.assertEqual((r.caixa[0],r.caixa[2]),(55,155))
        self.assertEqual(len(m.subdividir(t,1)),78732)
        with self.assertRaises(ValueError):
            m.subdividir(t,2)

    def test_ponte_e_folga(self):
        g=m.sierpinski(100,(0,0),3,.5)
        self.assertEqual(len(g.interiors),13)
        self.assertGreater(g.area,m.da_malha("S",m.sierpinski(100,(0,0),3)).area)
        b=m.sierpinski(100,(0,0),3,.5,True,2)
        self.assertEqual(len(b.geoms),2)
        self.assertAlmostEqual(b.geoms[0].distance(b.geoms[1]),2)
        self.assertEqual(len(m.sierpinski(100,(0,0),3,0,True,2)),54)
        self.assertAlmostEqual(m.da_regiao("B",b).area,b.area)

    def test_operacoes(self):
        itens=[ed.forma("L","Retângulo",(x,1),(x+10,11)) for x in (0,5)]
        for op,area in (("União",150),("Diferença",50),("Exclusão",100),("Interseção",50)):
            self.assertAlmostEqual(m.selecao(itens,op).area,area)
        self.assertAlmostEqual(m.selecao(itens,distancia=1).area,17*12)
        linha=ed.forma("L","Linha",(0,0),(10,0))
        linha["width"]=2
        self.assertAlmostEqual(m.selecao([linha],"Traço em área").area,20+math.pi,delta=.006)
        with self.assertRaises(ValueError):
            m.selecao([linha])
        elipse=ed.forma("L","Elipse",(0,0),(20,20))
        self.assertAlmostEqual(m.selecao([elipse],tolerancia=.01).area,100*math.pi,delta=.2)

    def test_exportar(self):
        r=m.da_regiao("Q",geo.box(0,0,2,3))
        with TemporaryDirectory() as d:
            p=Path(d)/"saida.csv"
            m.exportar(r,p,10)
            with p.open(encoding="utf-8-sig",newline="") as f:
                linhas=list(csv.DictReader(f))
            self.assertEqual(len(linhas),2)
            self.assertEqual(sum(float(l["area_mm2"]) for l in linhas),6)
            p=p.with_suffix(".obj")
            m.exportar(r,p,10)
            linhas=p.read_text().splitlines()
            pontos=[list(map(float,l.split()[1:])) for l in linhas if l.startswith("v ")]
            self.assertEqual(len(pontos),4)
            self.assertEqual({p[1] for p in pontos},{7,10})
            faces=[l.split()[1:] for l in linhas if l.startswith("f ")]
            self.assertEqual(len(faces),2)
            for f in faces:
                a,b,c=[np.array(pontos[int(i)-1]) for i in f]
                self.assertGreater(np.cross(b-a,c-a)[2],0)

    def test_preservar_faces(self):
        a=ed._item("L",[ed._no(x,y) for x,y in ((0,0),(1,0),(0,1))],True)
        a["fill"]="#112233"
        b=ed._item("L",[ed._no(x,y) for x,y in ((1,1),(1,0),(0,1))],True)
        b["fill"]="#445566"
        r=m.faces_atuais([a,b])
        self.assertEqual(r.cores,["#112233","#445566"])
        self.assertEqual(r.area,1)
        b["nodes"][0][2]=.7
        with self.assertRaises(ValueError):
            m.faces_atuais([a,b])

    def test_parametros_invalidos(self):
        for func,args in [(m.sierpinski,(20,(0,0),6,1)),(m.sierpinski,(20,(0,0),1,0,True,20)),
                          (m.mosaico,(mascara(),0,(0,0),20)),(m.vetorizar,(Image.new("L",(5,5),255),)),
                          (m.tapete,(5,)),(m.koch,(-1,)),(m.subdividir,([[(0,0),(0,0),(1,2)]],1))]:
            with self.assertRaises(ValueError):
                func(*args)


class OficinaTk(TestCase):
    def setUp(self):
        try:
            self.root=tk.Tk()
        except tk.TclError as exc:
            raise SkipTest(str(exc)) from exc
        self.addCleanup(self.root.destroy)
        self.root.geometry("1150x720")
        self.e=ed.EditorVetorial(self.root)
        self.e.pack(fill="both",expand=True)
        self.erros=[]
        self.root.report_callback_exception=lambda tipo,valor,tb:self.erros.append(valor)
        self.root.update()

    def tearDown(self):
        self.root.update()
        self.assertFalse(self.erros)

    def test_abrir_imagem_malha_selecao_desfazer(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"com vazios.png"
            mascara().save(p)
            with patch.object(ed.filedialog,"askopenfilename",return_value=str(p)):
                o=self.e.abrir()
            self.root.update()
            o.largura_i.set("40,0")
            o.tol.set("0")
            o.atualizar()
            self.assertEqual(len(o.resultado.faces),32)
            o.aplicar()
            self.root.update()
            self.assertEqual(len(self.e.sel),32)
            self.assertEqual(len(self.e.doc["layers"]),2)
            for ext in (".sagavec",".svg"):
                ed.gravar_documento(p.with_suffix(ext),self.e.doc)
                doc=ed.abrir_documento(p.with_suffix(ext))
                self.assertEqual(len(doc["items"]),32)
                self.assertAlmostEqual(m.selecao(doc["items"]).area,1000)
            o=self.e.malha()
            self.root.update()
            o.atualizar()
            self.assertTrue(o.inserir.instate(["disabled"]))
            self.assertEqual(len(o.resultado.faces),32)
            self.assertFalse(o.exportar.instate(["disabled"]))
            o.op.set("União")
            o.trocar.set(True)
            o.saida_s.set("Contorno")
            o.atualizar()
            self.assertEqual(o.resultado.area,1000)
            o.aplicar()
            self.assertEqual(len(self.e.sel),2)
            self.e.undo()
            self.assertEqual(len(self.e.doc["items"]),32)
            self.e.undo()
            self.assertFalse(self.e.doc["items"])

    def test_cancelar_e_limite(self):
        o=self.e.fractais()
        self.root.update()
        o.ordem.set("9")
        o.atualizar()
        self.assertTrue(o.inserir.instate(["disabled"]))
        self.assertFalse(o.exportar.instate(["disabled"]))
        o.largura_f.set("-10")
        o.atualizar()
        self.assertIsNone(o.resultado)
        self.assertTrue(o.exportar.instate(["disabled"]))
        o.destroy()
        self.assertTrue(o.agenda.fechada)
        self.assertFalse(self.e.hist.antes)

    def test_inkscape_apenas_copia(self):
        from saga_oficina import inkscape
        with TemporaryDirectory() as d:
            app=Path(d)/"inkscape.exe"
            destino=Path(d)/"com espaços.svg"
            app.touch()
            with patch("saga_oficina._localizar",return_value=str(app)), \
                 patch("saga_oficina.filedialog.asksaveasfilename",return_value=str(destino)), \
                 patch("saga_oficina.subprocess.Popen") as abrir:
                inkscape(self.e)
                # O Windows pode abreviar a pasta temporária com um nome 8.3.
                self.assertEqual(abrir.call_args.args[0],[str(app),str(destino.resolve())])
                self.assertTrue(destino.exists())
                self.assertIsNone(self.e.path)
