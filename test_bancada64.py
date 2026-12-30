"""Regressões offline. Não reproduzem som nem acessam dispositivos."""
import csv
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import wave

import numpy as np
import pandas as pd
from PIL import Image
from saga_animacoes import quadro, TITULOS, salvar_gif, TOTAL
from saga_saidas import catalogar, nome, INDICE, CAMPOS
from saga_sons import gerar, codificar, ler_wav, EVENTOS, evento_serie
from saga_limites import avaliar


class TestBancada64(TestCase):
    def test_avisos_sem_dispositivo(self):
        self.assertEqual(evento_serie("giro_ok",False,False),"giro")
        self.assertEqual(evento_serie("ponto",False,False),"ponto")
        for acao in ("ponto","giro_ok"):
            self.assertIsNone(evento_serie(acao,True,False))
            self.assertIsNone(evento_serie(acao,False,True))
        for acao in ("estado","medindo","parada","confirmar"):
            self.assertIsNone(evento_serie(acao,False,False))

    def test_wav_silencio_e_formato(self):
        with TemporaryDirectory() as d:
            path=Path(d)/"teste.wav"
            sons=set()
            for k in EVENTOS:
                dados=codificar(gerar(k),35)
                sons.add(dados)
                path.write_bytes(dados)
                taxa, y=ler_wav(path)
                self.assertEqual(taxa,22050)
                self.assertGreater(np.max(abs(y)),0)
                self.assertLess(len(y),taxa)
                path.write_bytes(codificar((taxa,y),0))
                self.assertFalse(ler_wav(path)[1].any())
            self.assertEqual(len(sons),len(EVENTOS))
            with wave.open(str(path),"wb") as w:
                w.setparams((1,2,8000,0,"NONE","not compressed"))
                w.writeframes(bytes(18000))
            with self.assertRaises(ValueError):
                ler_wav(path)

    def test_aulas_e_gif(self):
        for k in range(len(TITULOS)):
            a,b=quadro(k,0),quadro(k,37)
            self.assertEqual(a.size,(800,306))
            self.assertNotEqual(a.crop((0,0,800,300)).tobytes(),b.crop((0,0,800,300)).tobytes())
        with TemporaryDirectory() as d:
            path=Path(d)/"enlace.gif"
            salvar_gif(path,2)
            with Image.open(path) as g:
                self.assertEqual(g.n_frames,TOTAL)
                self.assertEqual(g.info["loop"],0)
                g.seek(TOTAL-1)
                g.load()

    def test_identificacao_e_indice(self):
        ids=("Campanha / 1","R1","=Bruno")
        f=[300e6,1600e6]
        arq=nome("S11-S21",ids,f,4,datetime(2026,12,18,17,30,20))
        self.assertIn("TX-R1_RX-Bruno_300-1600MHz_AVG4",arq)
        self.assertNotIn("/",arq)
        with TemporaryDirectory() as d:
            folder=Path(d)
            path=folder/"original.csv"
            path.write_bytes(b"inalterado")
            for i in (1,2):
                aviso=catalogar(folder,"Torres",ids,f,"perfil",arquivos={"csv":path},
                                alvos={"A":(0,0),"B":(i,-5)},numero=i)
                self.assertEqual(aviso,"")
            with (folder/INDICE).open(encoding="utf-8-sig",newline="") as stream:
                dados=list(csv.DictReader(stream,delimiter=";"))
            self.assertEqual(len(dados),2)
            self.assertEqual(tuple(dados[0]),CAMPOS)
            self.assertEqual(dados[1]["P2_RX"],"'=Bruno")
            self.assertEqual(dados[1]["az_B_deg"],"2")
            self.assertEqual(dados[1]["el_B_deg"],"-5")
            self.assertEqual(dados[1]["original_CSV"],path.name)
            self.assertFalse(dados[1]["gate_S2P"])
            self.assertEqual(path.read_bytes(),b"inalterado")

    def test_limites_ondulacao_e_frequencias(self):
        d=pd.DataFrame(dict(freq_Hz=[1e6,2e6,3e6,4e6],S21_dB=[-20.,-25.,-22.,-40.]))
        r=avaliar(d,"S21",1e6,3e6,minimo=-25,maximo=-20,ondulacao=5)
        self.assertEqual(r["resultado"],"PASSOU")
        self.assertEqual(r["freq_min_Hz"],2e6)
        self.assertEqual(r["freq_max_Hz"],1e6)
        s=avaliar(d,"S21",1e6,3e6,ondulacao=4)
        self.assertEqual(s["resultado"],"FALHOU")
        self.assertEqual(s["pontos_fora_min_max"],0)
        self.assertTrue(s["excedeu_ondulacao"])
        self.assertEqual(avaliar(d,"S21",1e6,4e6,maximo=-23)["pontos_fora_min_max"],2)

    def test_limites_nao_aprovam_canal_ausente_nem_faixa_incompleta(self):
        d=pd.DataFrame(dict(freq_Hz=[1e6,2e6,3e6],S11_dB=[-11.,-12.,-13.]))
        for a,b in [(1,3e6),(1.5e6,2.5e6),(3e6,2e6),(1e6,4e6)]:
            with self.assertRaises(ValueError):
                avaliar(d,"S11",a,b,maximo=-10)
        for k,v in (("normalizacao_s11",True),("parametros_nao_medidos",("S11",))):
            d.attrs={k:v}
            with self.assertRaises(ValueError):
                avaliar(d,"S11",1e6,3e6,maximo=-10)
