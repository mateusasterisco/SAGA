"""Testes da cópia 6.4. Não abre portas nem aciona motores."""
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock
import tkinter as tk
from tkinter import ttk

import numpy as np
import pandas as pd

from escolher_python import escolher, pasta_log, _ambiente
from saga_acoes import buscar, COMANDOS
from saga_ciclo_tk import observar_escrita
from saga_dados_polares import (ler_series_polares, ler_dados_polares,
                                 eixo_de_varredura, preparar_corte)
from saga_fluxo import salvar_cortes, salvar_ganho_csv
from saga_sobre import _SECOES, _ABAS_GUIA


def torre(angulos, valores=None):
    t = pd.DataFrame(dict(freq=450e6, fase=angulos, angulo=20.,
                          ganho=np.arange(len(angulos)) if valores is None else valores))
    t.attrs.update(coordenadas="az_elev", grandeza="S21_dB_relativo")
    return t


class TestAmbiente(unittest.TestCase):
    def test_escolhe_python_com_bibliotecas(self):
        def executar(args, prazo, pasta):
            saidas = {"incompleto": (1, ""), "sem_serial": (0, "SAGA_PY_OFFLINE\n"),
                      "completo": (0, "SAGA_PY_SERIAL\n")}
            rc, texto = saidas[args[0]]
            return SimpleNamespace(returncode=rc, stdout=texto, stderr="")
        opcoes = ["incompleto","sem_serial","completo"]
        for n, esperado in ((1,None), (2,"sem_serial"), (3,"completo")):
            with self.subTest(n=n):
                self.assertEqual(escolher(opcoes[:n],"abrir",Path.cwd(),StringIO(),executar), esperado)

    def test_falha_do_processo_nao_descarta_outros(self):
        op = Mock(side_effect=[FileNotFoundError(3, "Caminho ausente"),
                               SimpleNamespace(stdout="SAGA_PY_OFFLINE\n",stderr="",returncode=0)])
        log = StringIO()
        self.assertEqual(escolher(["a","b"],"abrir",Path.cwd(),log,op), "b")
        self.assertIn("Caminho ausente",log.getvalue())
        self.assertNotIn("PYLAUNCHER_ALLOW_INSTALL",_ambiente())
        self.assertEqual(_ambiente()["PYTHON_MANAGER_AUTOMATIC_INSTALL"], "false")

    def test_sem_processo_auxiliar_abre_uma_vez(self):
        import escolher_python as boot
        with TemporaryDirectory() as pasta:
            with patch.object(boot,"candidatos",return_value=[Path("indisponivel")]), \
                    patch.object(boot,"_comando",side_effect=FileNotFoundError(3,"Caminho ausente")), \
                    patch("iniciar_saga.iniciar",return_value=0) as direto, \
                    patch("subprocess.call") as chamado:
                self.assertEqual(boot.executar(pacote=Path(pasta)/"copia.pyz"),0)
                direto.assert_called_once_with()
                chamado.assert_not_called()

    def test_falha_da_aplicacao_nao_repete(self):
        import escolher_python as boot
        with TemporaryDirectory() as pasta:
            with patch.object(boot,"escolher",return_value=Path(pasta)/"outro.exe"), \
                    patch("iniciar_saga.iniciar") as direto, \
                    patch("subprocess.call",return_value=1) as chamado:
                self.assertEqual(boot.executar(pacote=Path(pasta)/"copia.pyz"),1)
                direto.assert_not_called()
                chamado.assert_called_once()

    def test_log_em_pasta_temporaria(self):
        with TemporaryDirectory() as pasta:
            with pasta_log("teste-saga-",Path(pasta)/"inexistente") as arq:
                arquivo = Path(arq.name)
                self.addCleanup(arquivo.unlink, missing_ok=True)
                arq.write("teste")
            self.assertEqual(arquivo.read_text(encoding="utf-8"),"teste")

    def test_busca_acentos_e_comandos_sem_acionar_hardware(self):
        self.assertEqual(buscar("programar automatico",0)[0][3],1)
        self.assertEqual(buscar("calibracao",2)[0][3],2)
        self.assertEqual(buscar("medir caminhos",0)[0][0],8)
        self.assertEqual({x[0] for x in COMANDOS},set(range(10)))
        self.assertFalse(any(x[3] in ("_iniciar","_medir_vna","_medir","_zero","_conectar_vna")
                             for x in COMANDOS))
        self.assertEqual(len(_SECOES),len(_ABAS_GUIA))
        self.assertEqual(_ABAS_GUIA[-2:],(8,9))


class TestCortes64(unittest.TestCase):
    def test_reabrir_csv_de_cortes_sem_mesclar(self):
        t = torre([0,90,180,270,360], [-2,-9,-13,-10,-3])
        u = torre([0,90,180,270,360], [-4,-8,-12,-9,-5])
        with TemporaryDirectory() as pasta:
            p = Path(pasta) / "cortes.csv"
            salvar_cortes(p, [("Torre A", t),("Torre B", u)])
            partes = ler_series_polares(p)
            self.assertEqual([nome for nome,_ in partes],["Torre A","Torre B"])
            for (_,d), base in zip(partes,(t,u)):
                self.assertEqual(d.attrs,base.attrs)
                np.testing.assert_allclose(d.to_numpy(), base.to_numpy())
            with self.assertRaises(ValueError):
                ler_dados_polares(p)
            salvar_cortes(p, [("Torre B",u)])
            self.assertEqual(ler_dados_polares(p).attrs,u.attrs)

    def test_eixo_automatico_e_fecho_da_volta(self):
        t = torre([0,90,180,270,360], [-2,-9,-13,-10,-4])
        origem = t.copy()
        self.assertEqual(eixo_de_varredura(t), "fase")
        a, g, x, y, volta = preparar_corte(t, "fase", 5)
        self.assertTrue(volta)
        self.assertEqual(len(a),4)
        self.assertEqual(g[np.argmin(abs(a))],-3)
        self.assertEqual(x[-1]-x[0],360)
        self.assertEqual(y[-1],y[0])
        pd.testing.assert_frame_equal(t,origem)

    def test_corte_na_costura_nao_inventa_volta(self):
        t = torre([160,170,180,190,200])
        _,_,x,y,volta = preparar_corte(t,"fase",1.)
        self.assertFalse(volta)
        self.assertAlmostEqual(x.max()-x.min(),40.)
        self.assertEqual(len(y),41)
        self.assertFalse(np.isnan(y).any())

    def test_lacuna_interna_distingue_marcadores(self):
        t = torre([0,10,20,80,90,100])
        a,_,x,y,volta = preparar_corte(t,"fase",1.)
        self.assertFalse(volta)
        self.assertEqual(len(a),6)
        self.assertTrue(np.isnan(y).any())
        self.assertNotIn(50.,x)

    def test_elevacao_fixa_e_limite_de_resolucao(self):
        t = torre([5,5,5])
        t["angulo"] = [-45,0,45]
        self.assertEqual(eixo_de_varredura(t), "angulo")
        self.assertEqual(eixo_de_varredura(t,"Azimute / φ"),"fase")
        self.assertFalse(preparar_corte(t,"angulo")[4])
        for valor in (0.,-1.,np.nan,np.inf):
            with self.assertRaises(ValueError):
                preparar_corte(t,"angulo", valor)

    def test_csv_ganho_preserva_origem(self):
        t = pd.DataFrame(dict(freq=[4e8,5e8],G_AUT_dB=[1.25,2.5]))
        with TemporaryDirectory() as pasta:
            p = Path(pasta)/"entrada.csv"
            p.write_bytes(b"original")
            with self.assertRaises(ValueError):
                salvar_ganho_csv(p,t,[p])
            self.assertEqual(p.read_bytes(),b"original")
            d = p.with_name("ganho.csv")
            salvar_ganho_csv(d,t,[p])
            np.testing.assert_equal(pd.read_csv(d)["freq_Hz"].to_numpy(),t.freq.to_numpy())
            self.assertIn("freq",t.columns)


class TestInterface64(unittest.TestCase):
    def setUp(self):
        try:
            self.r = tk.Tk()
        except tk.TclError as exc:
            if "display" in str(exc).lower():
                self.skipTest(str(exc))
            raise
        self.r.withdraw()
        self.addCleanup(self.r.destroy)
        self.erros = []
        self.r.report_callback_exception = lambda tipo, erro, tb: self.erros.append(str(erro))
        self.r.update_idletasks()

    def tearDown(self):
        self.r.update()
        self.assertEqual(self.erros, [])

    def test_trace_desvinculado_ao_recriar_cor(self):
        cor = tk.StringVar(self.r,"#112233")
        ativo = Mock()
        observar_escrita(self.r,cor,ativo)
        for i in range(5):
            tela = tk.Canvas(self.r)
            observar_escrita(tela,cor,lambda *_, w=tela: w.configure(bg=cor.get()))
            tela.destroy()
            cor.set("#556677")
            self.assertEqual(len(cor.trace_info()),1)
        self.assertEqual(ativo.call_count,5)

    def test_resultado_desatualizado_bloqueado(self):
        from saga import _guardar_ganho, _resultado_atual
        frame = ttk.Frame(self.r)
        distancia = ttk.Entry(frame)
        distancia.insert(0,"3.4")
        marcador = tk.BooleanVar(self.r, False)
        ttk.Checkbutton(frame,variable=marcador)
        estado = dict(limpar=Mock())
        df = pd.DataFrame(dict(freq=[1e9]))
        _guardar_ganho(estado,df,frame)
        self.assertIs(_resultado_atual(estado),df)
        distancia.insert("end","1")
        self.assertIsNone(_resultado_atual(estado))
        _guardar_ganho(estado,df,frame)
        marcador.set(True)
        self.assertIsNone(_resultado_atual(estado))
        self.assertEqual(estado["limpar"].call_count,2)

    def test_copiar_colar_recortar_com_historico(self):
        from saga_editor import EditorVetorial, forma
        e = EditorVetorial(self.r)
        e._inserir([forma(e.layer,"Linha",(2.,4.),(8.,4.))])
        original = e.doc["items"][0]
        e.copiar()
        e.colar()
        copia = e.doc["items"][1]
        self.assertNotEqual(copia["id"],original["id"])
        self.assertEqual(copia["nodes"][0][:2],[3.,5.])
        self.assertEqual(original["nodes"][0][:2],[2.,4.])
        e.copiar(True)
        self.assertEqual(len(e.doc["items"]),1)
        e.undo()
        self.assertEqual(len(e.doc["items"]),2)
        e.colar(True)
        self.assertEqual(e.doc["items"][-1]["nodes"],copia["nodes"])
        e.doc["layers"][0]["locked"] = True
        e.colar()
        self.assertEqual(len(e.doc["items"]),3)

    def test_polar_importacao_automatica_e_reabertura(self):
        from saga import aba_plot_polar
        caderno = ttk.Notebook(self.r)
        aba = aba_plot_polar(caderno)
        caderno.add(aba)
        with TemporaryDirectory() as pasta:
            arq = Path(pasta)/"cortes.csv"
            t = torre([0,90,180,270])
            salvar_cortes(arq,[("Teste", t)])
            with patch("tkinter.filedialog.askopenfilenames", return_value=(str(arq),)), \
                    patch("tkinter.messagebox.showinfo", side_effect=AssertionError("Seleção vazia")), \
                    patch("tkinter.messagebox.showwarning", side_effect=AssertionError("Importação inválida")):
                aba.abrir_cortes()
                self.assertEqual([w.size() for w in aba.seletores_cortes],[1,1,1])
                aba.tracar_cortes()
                self.assertEqual(len(aba.cortes_ativos),1)
                self.assertEqual(aba.cortes_ativos[0]["eixo"],"fase")
                self.assertEqual(len(aba.cortes_ativos[0]["df"]),4)
                aba.tracar_cortes()
                self.r.update_idletasks()
        caderno.destroy()


if __name__ == "__main__":
    unittest.main()
