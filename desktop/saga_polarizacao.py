"""Ensaio de rotação de uma sonda linear em torno da linha de visada."""
from dataclasses import dataclass, asdict
from datetime import datetime
from hashlib import sha256
import csv
import math
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import numpy as np
from saga_medicao import _escrita_atomica
from saga_reabrir import abrir_medicao


def numero(texto):
    try:
        n = float(str(texto).strip().replace(",", "."))
        if math.isfinite(n):
            return n
    except ValueError:
        pass
    raise ValueError("Confira os valores numéricos.")


@dataclass(frozen=True)
class Amostra:
    giro_deg: float
    freq_Hz: float
    S21_dB: float
    origem: str
    grade: str
    gate: str
    calibracao: str
    instante_registro: str


def amostrar(dados, nome, giro, mhz):
    if dados is None or "S21_dB" not in dados or dados.attrs.get("normalizacao_s11"):
        raise ValueError("Use uma medição com S21 absoluto.")
    giro, hz = numero(giro), numero(mhz)*1e6
    if not 0 <= giro <= 180:
        raise ValueError("Use um giro entre 0 e 180 graus.")
    f = dados["freq_Hz"].to_numpy(dtype=float)
    if not len(f) or not np.isfinite(f).all() or not f.min() <= hz <= f.max():
        raise ValueError("A frequência solicitada está fora da faixa desta medição.")
    i = int(np.argmin(abs(f-hz)))
    db = numero(dados["S21_dB"].iloc[i])
    if db <= -1000:
        raise ValueError("Amostra nula. Verifique o nível de ruído e a conexão.")
    gate = " / ".join(s for s in str(dados.attrs.get("gate_saga","")).split(" / ") if "S21" in s)
    return Amostra(giro, float(f[i]), db, nome, sha256(f.astype("<f8").tobytes()).hexdigest(),
                   gate, str(dados.attrs.get("perfil_saga","")), datetime.now().astimezone().isoformat())


def avaliar(amostras):
    if not amostras:
        return "Faça uma captura nova em cada orientação da sonda."
    p = sorted(amostras, key=lambda a: a.giro_deg)
    if len({(a.freq_Hz, a.grade, a.gate, a.calibracao) for a in p}) != 1:
        raise ValueError("Mantenha a frequência efetiva, a grade, o perfil de calibração e o gate de S21.")
    if len({a.giro_deg for a in p}) != len(p):
        raise ValueError("Este ângulo já foi medido. Remova a linha para substituí-la.")
    dif = max(p, key=lambda a:a.S21_dB).S21_dB-min(a.S21_dB for a in p)
    cobertura = p[0].giro_deg==0 and p[-1].giro_deg==180
    texto = f"{p[0].freq_Hz/1e6:.9g} MHz efetivos   ·   {len(p)} posições"
    if not cobertura or max(b.giro_deg-a.giro_deg for a,b in zip(p,p[1:]))>15.00001:
        return texto + "   ·   Complete 0 a 180° com passos de até 15° para estimar os extremos."
    maximo = max(p,key=lambda a:a.S21_dB)
    fechamento = abs(p[0].S21_dB-p[-1].S21_dB)
    eixo = f"{maximo.giro_deg%180:g}°" if dif>1e-8 else "indefinido"
    texto += (f"\nPico amostrado em {eixo}   ·   Máx. − mín. {dif:.2f} dB   ·   "
              f"Diferença entre 0° e 180° de {fechamento:.2f} dB")
    if fechamento >= dif/2 and dif>0:
        texto += "\nA diferença de repetição é grande frente à variação observada. Confira a montagem."
    return texto


class Polarizacao(ttk.Frame):
    def __init__(self, parent, vna, medir):
        super().__init__(parent, padding=10)
        self.vna=vna
        self.amostras=[]
        self.usadas=set()
        self._chaves=[]
        self.mhz=tk.StringVar(self)
        self.giro=tk.StringVar(self)
        self.texto=tk.StringVar(self, avaliar([]))
        self.mensagem=tk.StringVar(self)
        ttk.Label(self, text="Polarização por rotação de uma referência linear",
                  font=("Segoe UI",13,"bold")).pack(anchor="w")
        ttk.Label(self,wraplength=900,justify="left",text=(
            "Fixe o apontamento e a frequência. Gire a referência em torno da linha entre as antenas. "
            "Use 0° para a referência vertical e 90° para horizontal. Mantenha altura, centro, cabos e distância. "
            "Esta rotação é manual e independente do azimute e da elevação.")).pack(anchor="w",pady=5)
        linha=ttk.Frame(self)
        linha.pack(fill="x")
        for rot,var in (("Frequência (MHz)",self.mhz),("Giro da sonda (°)",self.giro)):
            ttk.Label(linha,text=rot).pack(side="left")
            ttk.Entry(linha,width=9,style="White.TEntry",textvariable=var).pack(side="left",padx=(4,9))
        self.botao_medir=ttk.Button(linha,text="Medir e incluir",style="BotaoAcento.TButton",
                                   command=lambda:medir(self))
        self.botao_medir.pack(side="left",padx=3)
        ttk.Button(linha,text="Usar curva do VNA",command=self.atual).pack(side="left",padx=3)
        ttk.Button(linha,text="Usar arquivo…",command=self.arquivo).pack(side="left",padx=3)
        ttk.Label(self,textvariable=self.mensagem,foreground="#ffc16a",wraplength=850).pack(anchor="w",pady=4)
        centro=ttk.Frame(self)
        centro.pack(fill="x")
        tabela=ttk.Frame(centro)
        tabela.pack(side="left",fill="y")
        self.lista=ttk.Treeview(tabela,show="headings",columns=("g","s","n"),height=8)
        for c,t,w in (("g","Giro (°)",75),("s","S21 (dB)",92),("n","Medição",165)):
            self.lista.heading(c,text=t)
            self.lista.column(c,width=w,anchor="center")
        barra=ttk.Scrollbar(tabela,command=self.lista.yview)
        self.lista.configure(yscrollcommand=barra.set)
        self.lista.pack(side="left",fill="y")
        barra.pack(side="left",fill="y")
        self.cv=tk.Canvas(centro,width=395,height=218,bg="#101923",highlightthickness=0)
        self.cv.pack(side="left",padx=(8,0),fill="both",expand=True)
        self.cv.bind("<Configure>",self._grafico)
        ttk.Label(self,textvariable=self.texto,foreground="#65d5ff",wraplength=890).pack(anchor="w",pady=6)
        linha=ttk.Frame(self)
        linha.pack(fill="x")
        ttk.Button(linha,text="Remover seleção",command=self._remover).pack(side="left")
        ttk.Button(linha,text="Limpar série",command=self._limpar).pack(side="left",padx=5)
        ttk.Button(linha,text="Exportar CSV…",command=self._salvar).pack(side="left")
        ttk.Label(self,wraplength=880,text=(
            "Um máximo nítido e um mínimo perto de 90° dele sugerem polarização predominantemente linear. "
            "Variação pequena é compatível com polarização próxima da circular. "
            "Com sonda linear ideal e caminho direto isolado, a diferença dos extremos em dB estima a razão "
            "axial aparente. Verifique o piso de ruído, a resolução angular e as reflexões. A magnitude sozinha "
            "não distingue o sentido de rotação da polarização circular.")).pack(anchor="w",pady=(10,0))

    def _grafico(self,_=None):
        cv=self.cv
        cv.delete("all")
        w,h=cv.winfo_width(),cv.winfo_height()
        if w<150:return
        def txt(x,y,t,cor="#a7bed1"):
            cv.create_text(x,y,text=t,fill=cor,font=("Segoe UI",9))
        if not self.amostras:
            x,y=w/2,h/2-5
            for r in (32,63):
                cv.create_oval(x-r,y-r,x+r,y+r,outline="#385570")
            for i,rotulo in ((0,"0°"),(90,"90°"),(180,"180°")):
                a=math.radians(i)
                txt(x+80*math.sin(a),y-80*math.cos(a),rotulo)
            cv.create_line(x,y-58,x,y+58,fill="#65d5ff",width=3)
            cv.create_line(x,y,x+58,y,fill="#ffc16a",dash=(4,3))
            cv.create_arc(x-46,y-46,x+46,y+46,start=0,extent=90,style="arc",outline="#ffc16a",width=2)
            txt(w/2,h-10,"Giro visto ao longo do enlace")
            return
        dados=sorted(self.amostras,key=lambda a:a.giro_deg)
        alto=max(a.S21_dB for a in dados)+1
        baixo=min(a.S21_dB for a in dados)-1
        for i in range(5):
            y=18+i*(h-48)/4
            cv.create_line(58,y,w-22,y,fill="#2b4154")
            txt(28,y,f"{alto-(alto-baixo)*i/4:.1f}")
        for i in range(7):
            txt(58+i*(w-80)/6,h-15,f"{30*i}°")
        coords=[(58+a.giro_deg*(w-80)/180,18+(alto-a.S21_dB)*(h-48)/(alto-baixo)) for a in dados]
        if len(coords)>1:cv.create_line(coords,fill="#65d5ff",width=2)
        for x,y in coords:cv.create_oval(x-3,y-3,x+3,y+3,fill="#ffc16a",outline="")
        txt(w/2,8,"S21 (dB) por giro da referência")

    def _atualizar(self):
        self.lista.delete(*self.lista.get_children())
        for i,a in enumerate(self.amostras):
            self.lista.insert("","end",iid=str(i),values=(f"{a.giro_deg:g}",f"{a.S21_dB:.3f}",a.origem))
        self.texto.set(avaliar(self.amostras))
        self._grafico()

    def incluir(self,dados,nome,origem,ang=None,freq=None):
        try:
            if origem in self.usadas:
                raise ValueError("Esta medição já foi incluída. Faça nova captura depois de girar a sonda.")
            a=amostrar(dados,nome,self.giro.get() if ang is None else ang,
                       self.mhz.get() if freq is None else freq)
            avaliar(self.amostras+[a])
        except (ValueError,TypeError,KeyError) as erro:
            self.mensagem.set(str(erro))
            return
        self.amostras.append(a)
        self.usadas.add(origem)
        self._chaves.append(origem)
        self.mensagem.set(f"Registrado em {a.giro_deg:g}°. " + ("Confira a repetição e exporte a série." if a.giro_deg==180 else "Gire a referência antes da próxima captura."))
        self._atualizar()

    def atual(self):
        v=self.vna
        self.incluir(v._dados_exibidos,getattr(v,"_nome_exibido",""),self.chave_vna())

    def chave_vna(self):
        dados=self.vna._fonte_gate()[0] if self.vna._dados_exibidos is not None else None
        if dados is None:return None
        nome=dados.attrs.get("caminho_local")
        return ("arquivo",Path(nome)) if nome else ("curva",self.vna._fonte_gate()[1])

    def arquivo(self):
        p=filedialog.askopenfilename(parent=self,filetypes=[("S21","*.s2p *.csv")])
        if not p:return
        try:
            caminho=Path(p).resolve()
            self.incluir(abrir_medicao(p),str(Path(caminho.parent.name)/caminho.name),("arquivo",caminho))
        except (OSError,ValueError) as erro:
            self.mensagem.set(str(erro))

    def _remover(self):
        ids=sorted(map(int,self.lista.selection()),reverse=True)
        for i in ids:
            self.amostras.pop(i)
            self.usadas.remove(self._chaves.pop(i))
        self.mensagem.set("")
        self._atualizar()

    def _limpar(self):
        if self.amostras and messagebox.askyesno("Polarização","Limpar as medições da série atual?",parent=self):
            self.amostras.clear()
            self.usadas.clear()
            self._chaves.clear()
            self.mensagem.set("")
            self._atualizar()

    def _salvar(self):
        if not self.amostras:return
        p=filedialog.asksaveasfilename(parent=self,defaultextension=".csv",initialfile="polarizacao.csv")
        if not p:return
        try:
            with _escrita_atomica(Path(p),encoding="utf-8-sig") as f:
                w=csv.DictWriter(f,fieldnames=list(asdict(self.amostras[0])),lineterminator="\n")
                w.writeheader()
                for a in sorted(self.amostras,key=lambda a:a.giro_deg):
                    w.writerow(asdict(a))
            self.mensagem.set("Série exportada.")
        except OSError as erro:
            self.mensagem.set(str(erro))
