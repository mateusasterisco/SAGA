"""Regressões de processamento, preservação dos originais e geometria."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
import numpy as np

from saga_analise_rf import filtrar,Ajustes
from saga_calibracao import CalibracaoSAGA
from saga_editor import documento,forma,limites,matriz_polar
from saga_exportar_vna import exportar_dados
from saga_lote_vna import reabrir_lote,reabrir_usb
from saga_normalizacao import normalizar_s11,salvar_normalizacao_csv
from saga_perfis_vna import (aplicar_perfil,importar_padroes,conferir_instrumento,
                             salvar_perfil,carregar_perfil)
from saga_reabrir import abrir_medicao
from tests.test_lote_saga import medir,Fonte,curva


class Lote65(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz=Path(tmp.name)
        self.sol=CalibracaoSAGA(curva(1),curva(-1),curva(0))

    def ler(self,pasta,lista,ident="Unidade 01"):
        f=Fonte(lista)
        f.identificacao=ident
        d=self.raiz/pasta
        medir(f,len(lista),pasta=d)
        return next(d.rglob("registro.json"))

    def test_sol_reprocessa_as_leituras_antes_da_media(self):
        def fonte(g):
            return .01 + .7*g/(1-.15*g)
        p=CalibracaoSAGA(*(curva(fonte(g)) for g in (1,-1,0)))
        reg=self.ler("captura",[fonte(.6j),fonte(-.6j)])
        originais={a:a.read_bytes() for a in reg.parent.iterdir() if a.is_file()}
        bruto=reabrir_lote(reg)
        corr=aplicar_perfil(bruto,p)
        self.assertTrue(corr.attrs["reprocessado_por_leitura"])
        self.assertTrue((corr["S11_dB"]<-245).all())
        np.testing.assert_allclose(corr["S21_dB"],bruto["S21_dB"])
        self.assertAlmostEqual(corr.attrs["dispersao_lote"]["S11"]["sigma_max"],.6*np.sqrt(2))
        with self.assertRaises(ValueError):
            aplicar_perfil(corr,p)
        for a,b in originais.items():
            self.assertEqual(a.read_bytes(),b)

    def test_recusa_media_sem_registro_ou_alterada(self):
        reg=self.ler("medicao",[.1,.9])
        bruto=reabrir_lote(reg)
        reg.write_bytes(reg.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"mudou"):
            aplicar_perfil(bruto,self.sol)
        bruto.attrs.pop("registro_avg")
        with self.assertRaisesRegex(ValueError,"registro.json"):
            aplicar_perfil(bruto,self.sol)

    def test_recusa_misturar_npz(self):
        padroes={}
        for n,v in (("OPEN",1),("SHORT",-1),("LOAD",0)):
            p=self.ler(n,[v])
            padroes[n]=p.parent/"usb_000001.npz"
        self.assertEqual(reabrir_usb(padroes["LOAD"]).attrs["usb_modo"],0)
        perfil,grade=importar_padroes(padroes,media=2)
        arq=self.raiz/"perfil.sagacal"
        salvar_perfil(arq,perfil,grade)
        recuperado,_=carregar_perfil(arq)
        with self.assertRaisesRegex(ValueError,"instrumento"):
            conferir_instrumento(recuperado,"Unidade 02")
        padroes["LOAD"]=self.ler("outra",[0],"Unidade 02").parent/"usb_000001.npz"
        with self.assertRaisesRegex(ValueError,"instrumentos diferentes"):
            importar_padroes(padroes)

    def test_marca_ajustes_em_todos_os_formatos(self):
        d=filtrar(curva(.25,.45).para_dataframe(),Ajustes(atraso_ps=23,offset_s21=2))
        for ext in ("s1p","s2p","csv"):
            p=self.raiz/("processado."+ext)
            exportar_dados(d,p)
            lido=abrir_medicao(p)
            self.assertEqual(lido.attrs["ajustes_saga"],d.attrs["ajustes_saga"])
            with self.assertRaisesRegex(ValueError,"bruta"):
                aplicar_perfil(lido,self.sol)
            antes=p.read_bytes()
            with self.assertRaisesRegex(ValueError,"original"):
                exportar_dados(lido,p)
            self.assertEqual(p.read_bytes(),antes)

    def test_exportacao_de_avg_mantem_contagem_sem_recalibrar_media(self):
        bruto=reabrir_lote(self.ler("leituras",[.2,.4]))
        for ext in ("s1p","s2p","csv"):
            p=self.raiz/("avg."+ext)
            exportar_dados(bruto,p)
            d=abrir_medicao(p)
            self.assertEqual(d.attrs["media_lote"],2)
            with self.assertRaisesRegex(ValueError,"registro.json"):
                aplicar_perfil(d,self.sol)

    def test_sessao_portatil_entre_plotters(self):
        from saga_sessao_portatil import ler_sessao, salvar_sessao
        p=self.raiz/"teste.sagaview"
        d=curva(.125j,.75).para_dataframe()
        d.attrs["media_lote"]=4
        salvar_sessao(p,[("Referência",d),("Teste",d)])
        pares=ler_sessao(p)
        self.assertEqual(len(pares),2)
        nome,lido=pares[0]
        self.assertIn("Referência",nome)
        self.assertEqual(lido.attrs["media_lote"],4)
        np.testing.assert_allclose(d["S11_ang_deg"],lido["S11_ang_deg"])
        np.testing.assert_allclose(d["S21_dB"],lido["S21_dB"])
        with self.assertRaises(ValueError):
            salvar_sessao(p,pares)

    def test_sessao_rejeita_caminhos_e_identificadores_repetidos(self):
        from saga_sessao_portatil import ler_sessao
        import json
        p=self.raiz/"teste.sagaview"
        item=dict(name="a.s1p",id=1,data="# Hz S RI R 50\n1 0 0\n2 0 0\n")
        for entradas in ([dict(item,name="../nao.s1p")],[item,item]):
            p.write_text(json.dumps(dict(format="SAGA-VIEW-1",files=entradas)),encoding="utf-8")
            with self.assertRaises(ValueError):
                ler_sessao(p)
        self.assertFalse((self.raiz/"nao.s1p").exists())

    def test_normalizacao_protege_duas_fontes(self):
        ref,aut=self.raiz/"ref.csv",self.raiz/"aut.csv"
        curva(.9).salvar_csv(ref)
        curva(.4).salvar_csv(aut)
        n=normalizar_s11(abrir_medicao(aut),abrir_medicao(ref))
        for arq in (ref,aut):
            b=arq.read_bytes()
            with self.assertRaisesRegex(ValueError,"original"):
                salvar_normalizacao_csv(n,arq)
            self.assertEqual(arq.read_bytes(),b)


class Geometria65(unittest.TestCase):
    def setUp(self):
        self.doc=documento()
        s=forma(self.doc["layers"][0]["id"],"Retângulo",(14,9.5),(16,10.5))
        self.doc["items"].append(s)
        self.ids={s["id"]}

    def test_matriz_polar_sem_modificar_original(self):
        antes=deepcopy(self.doc)
        novo,ids=matriz_polar(self.doc,self.ids,4,10,10)
        self.assertEqual(len(ids),4)
        self.assertEqual(self.doc,antes)
        centros=[]
        for s in novo["items"]:
            x,y,X,Y=limites([s])
            centros.append(((x+X)/2,(y+Y)/2))
        np.testing.assert_allclose(centros,[(15,10),(10,15),(5,10),(10,5)])
        for girar,tamanho in ((False,2),(True,1)):
            doc,_=matriz_polar(antes,self.ids,4,10,10,girar)
            x,_,X,_=limites([doc["items"][1]])
            self.assertAlmostEqual(X-x,tamanho)

    def test_matriz_recusa_centro_contagem_e_bloqueio(self):
        for n,x,y in ((0,0,0),(True,0,0),(4,15,10),(12001,0,0),(3,np.nan,0)):
            with self.assertRaises(ValueError):
                matriz_polar(self.doc,self.ids,n,x,y)
        self.doc["layers"][0]["locked"]=True
        with self.assertRaises(ValueError):
            matriz_polar(self.doc,self.ids,4,10,10)
