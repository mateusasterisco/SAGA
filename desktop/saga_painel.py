"""Navegação do SAGA e monitor independente. Esta camada só lê o estado local."""

from functools import lru_cache
from math import cos, pi, sin
import tkinter as tk
from tkinter import ttk

import numpy as np
from PIL import Image, ImageDraw, ImageTk

from saga_enlace import Enlace, _Painel
from saga_ciclo_tk import AgendaTk
import saga_acoes

from saga_visual import (FUNDO, BARRA, CARTAO, BORDA, TEXTO, APOIO, CIANO, AMBAR, VERDE,
                         estilos as aplicar_estilos, entradas as _entradas, Navegacao)
_TITULOS = ("Plotter", "LiteVNA 64", "Torres", "Ganho com duas antenas", "Ganho com três antenas",
            "Ganho por Friis", "Diagrama polar", "Sobre o SAGA", "Desenho vetorial", "Enlaces e ganho")

@lru_cache(maxsize=24)
def _icone(tipo, lado):
    """Símbolos traçados em uma grade 24 × 24, com suavização."""
    k = 5
    im = Image.new("RGBA", (24*k, 24*k))
    d = ImageDraw.Draw(im)

    def linha(*xy, cor=CIANO, w=1.7):
        d.line([(round(x*k), round(y*k)) for x, y in xy], fill=cor, joint="curve", width=round(k*w))

    def aro(x, y, r, cor=CIANO, fill=None):
        d.ellipse(((x-r)*k, (y-r)*k, (x+r)*k, (y+r)*k), fill=fill, outline=cor, width=8)

    def ret(a, b, c, e, cor=CIANO):
        d.rounded_rectangle((a*k, b*k, c*k, e*k), 2*k, outline=cor, width=9)

    def onda():
        linha((3, 13), (7, 13), (10, 7), (14, 17), (17, 11), (21, 11), cor=AMBAR)

    if tipo == 0:
        linha((2, 3), (2, 21), (22, 21))
        onda()
    elif tipo == 1:
        ret(1, 3, 23, 19)
        onda()
        for x in (5, 19):
            linha((x, 19), (x, 22))
    elif tipo == 2:
        for r in (6, 10):
            for inicio in (-42, 138):
                d.arc(((12-r)*k, (9-r)*k, (12+r)*k, (9+r)*k), inicio, inicio+84, CIANO, 8)
        linha((6, 22), (12, 9), (18, 22))
        linha((8, 18), (16, 18))
        aro(12, 9, 2, AMBAR, AMBAR)
    elif tipo in (3, 4, 5):
        if tipo == 4:
            linha((12, 4), (4, 19), (20, 19), (12, 4), cor=APOIO)
            for x,y,c in ((12,4,CIANO), (4,19,VERDE), (20,19,AMBAR)):
                aro(x, y, 3, c, BARRA)
        else:
            for x, cor in ((4, CIANO), (20, AMBAR)):
                linea = 1 if x == 4 else -1
                linha((x, 5), (x, 19), (x+3*linea, 19), cor=cor)
                linha((x-3*linea, 4), (x, 9), (x+3*linea, 4), cor=cor)
            if tipo == 3:
                linha((8, 12), (16, 12), cor=APOIO)
                linha((13, 9), (16, 12), (13, 15), cor=APOIO)
            else:
                for r in (4, 8):
                    d.arc(((6-r)*k, (11-r)*k, (6+r)*k, (11+r)*k), -42, 42, APOIO, 8)
    elif tipo == 6:
        aro(12, 12, 10, APOIO)
        linha((2, 12), (22, 12), cor=BORDA)
        linha((12, 2), (12, 22), cor=BORDA)
        aro(15, 9, 5, CIANO)
        aro(10, 14, 3, AMBAR)
    elif tipo == 14:
        linha((3,19),(4,5),(20,5),cor=AMBAR,w=1)
        linha(*[(3+2*t+15*t*t, 19-28*t+14*t*t) for t in np.linspace(0,1,25)])
        for x,y in ((3,19),(4,5),(20,5)):
            aro(x,y,2,AMBAR if x==4 else CIANO)
    elif tipo == 15:
        for x,c in ((4,CIANO),(20,AMBAR)):
            linha((x,11),(x,20),cor=c)
            aro(x,8,2,c)
            linha((x-3,20),(x+3,20),cor=c)
        linha((8,8),(16,8))
        linha((13,5),(16,8),(13,11))
    elif tipo == 13:
        for n in range(3):
            d.arc((k*(6-n*2),k*(8-n*3),k*(18+n*2),k*(16+n*3)), -66,66,CIANO,8)
            d.arc((k*(6-n*2),k*(8-n*3),k*(18+n*2),k*(16+n*3)), 114,246,CIANO,8)
        linha((12,3),(12,21),cor=AMBAR)
    elif tipo == 11:
        linha((2,7),(12,2),(22,7),(22,17),(12,22),(2,17),(2,7),(12,12),(22,7))
        linha((12,12),(12,22),cor=AMBAR)
    elif tipo == 12:
        for y,c in ((16,APOIO),(12,CIANO),(8,AMBAR)):
            linha((2,y),(12,y+5),(22,y),cor=c)
        linha((2,8),(12,3),(22,8),cor=AMBAR)
    elif tipo == 7:
        aro(12, 12, 10)
        linha((12, 11), (12, 18), cor=TEXTO, w=2.4)
        aro(12, 7, 1.2, TEXTO, TEXTO)
    elif tipo == 8:
        aro(12, 12, 10.7)
        onda()
    elif tipo == 9:
        for x in (2, 13):
            for y in (2, 13):
                ret(x, y, x+8.5, y+8.5, AMBAR if x+y==26 else CIANO)
    else:
        ret(1, 3, 23, 18)
        linha((12,18), (12,21))
        linha((7,21), (17,21))
        aro(12, 10.5, 3, VERDE, VERDE)
    return im.resize((lado, lado), getattr(Image, "Resampling", Image).LANCZOS)


@lru_cache(maxsize=24)
def _esquema(indice, pares=(), distancia=""):
    """Desenho de cada montagem. As curvas em miniatura aqui são símbolos."""
    w, h = 246, 62
    p = _Painel(w, h)
    if indice in (3,5):
        for x, az, cor in ((25, 180, CIANO), (220, 0, AMBAR)):
            p.tripe(x, 28, .39, cor)
            p.parabola(x, 28, .39, az, 0, cor)
        for u in range(58, 190, 9):
            p.linha([(u, 25), (u+4,25)], "#457493", 1.2)
        p.linha([(120,21),(125,25),(120,29)],CIANO,1.8)
        if indice==5:
            p.linha([(58,40),(58,48),(58,44),(188,44),(188,40),(188,48)],APOIO)
            p.texto(123, 13, "R = " + (distancia[:10] or "—") + " m", TEXTO, 12, True)
        else:
            for x, label, cor, ok in zip((88,157),("REF","AUT"),(CIANO,AMBAR),pares):
                p.circulo((x-18,42),3, cor, cor if ok else None)
                p.texto(x+3,42,label,cor,11,True)
            p.texto(123,12,"Substituição",APOIO,11)
    elif indice==8:
        p.linha([(22,49),(53,6),(184,56),(222,10)],APOIO,1)
        p.linha([(22*(1-t)**3 + 159*t*(1-t)**2 + 552*t*t*(1-t) + 222*t**3,
                  49*(1-t)**3 + 18*t*(1-t)**2 + 168*t*t*(1-t) + 10*t**3)
                 for t in np.linspace(0,1,65)], CIANO, 2)
        for x,y,c in ((22,49,CIANO),(53,6,AMBAR),(184,56,AMBAR),(222,10,CIANO)):
            p.circulo((x,y),3,c,c)
    elif indice==9:
        for x,rotulo in ((48,"R1"),(123,"R2"),(198,"AUT")):
            p.circulo((x,22),8,CIANO)
            p.texto(x,47,rotulo,APOIO,12,True)
        p.linha([(57,22),(114,22)],AMBAR,2)
        p.linha([(132,22),(189,22)],AMBAR,2)
    elif indice==4:
        for (x1,x2,label),ok in zip(((17,74,"A–B"),(94,151,"A–C"),(171,228,"B–C")),pares):
            c=VERDE if ok else APOIO
            p.linha([(x1, 24), (x2,24)],c,1.2)
            for x,ang in ((x1,180), (x2,0)):
                p.tripe(x,24,.26,c)
                p.parabola(x,24,.26,ang,0,c)
            p.texto((x1+x2)/2,48,label,c,11,True)
    elif indice==1:
        p.linha([(70,10),(176,10),(176,50),(70,50),(70,10)],CIANO,1.8)
        p.linha([(80,29),(88,29),(94,37),(100,24),(111,27),(121,18),(130,33),(139,22),(149,26)],AMBAR,1.6)
        p.linha([(80,43),(80,17)],APOIO)
        p.linha([(80,43),(148,43)],APOIO)
        for x,c,etiqueta,sg in ((70,CIANO,"P1",-1),(176,AMBAR,"P2",1)):
            p.linha([(x,30),(x+sg*12,30),(x+sg*12,41),(x+sg*40,41)],c,2)
            p.linha([(x+sg*33,37),(x+sg*33,45)],c,3)
            p.texto(x+sg*30,20,etiqueta,c,11,True)
        for y in (21,31,41):
            p.circulo((162,y),2.3,APOIO)
    elif indice==2:
        for x,angulo,c,etiqueta in ((60,pares[0],CIANO,"A"),(169,pares[1],AMBAR,"B")):
            a=(0 if etiqueta=="A" else pi)-(angulo or 0)*pi/180
            p.circulo((x,31),22,BORDA)
            for i in range(16):
                t=2*pi*i/16
                p.linha([(x+18*cos(t),31+18*sin(t)),(x+21*cos(t),31+21*sin(t))],APOIO)
            if angulo is not None:
                p.linha([(x,31),(x+17*cos(a),31+17*sin(a))],c,2)
            p.circulo((x,31),2,c,c)
            p.texto(x+39,31,etiqueta,c,11,True)
    elif indice==6:
        for j,x in enumerate((74,169)):
            for raio in (12,24):
                p.circulo((x,31),raio,BORDA)
            p.linha([(x-29,31),(x+29,31)],BORDA)
            p.linha([(x,4),(x,58)],BORDA)
            pts=[]
            for a in np.linspace(0,2*pi,181):
                r=24*abs(cos(a-j*pi/2))**2
                pts.append((x+r*cos(a),31+r*sin(a)))
            p.linha(pts,(CIANO,AMBAR)[j],1.7)
    else:
        for x in range(14,241,22):
            p.linha([(x,9),(x,53)],"#28363C")
        for y in range(9,54,11):
            p.linha([(14,y),(234,y)],"#28363C")
        for sign, cor in ((1, CIANO),(-1,AMBAR)):
            p.linha([(x,31+sign*16*sin(x/18)*sin(x/60)) for x in range(14,235)],cor,1.7)
        p.circulo((109,31+16*sin(109/18)*sin(109/60)),3,CIANO,CIANO)
    return p.imagem.resize((w,h),getattr(Image, "Resampling", Image).LANCZOS)


def quantidade(n, singular, plural):
    return f"{n} {singular if n == 1 else plural}"


def _curto(valor, limite):
    valor = " ".join(str(valor).split())
    return valor if len(valor) <= limite else valor[:limite-1] + "…"


def _label(pai, texto="", cor=TEXTO, tamanho=10, forte=False, bg=CARTAO, **kw):
    return tk.Label(pai, text=texto, bg=bg, fg=cor, anchor="w", bd=0, highlightthickness=0,
                    font=("Segoe UI", tamanho, "bold" if forte else "normal"), **kw)


def _dados_resumo(pagina):
    resumo = pagina.resumo_visual()
    df = resumo.get("df")
    if df is not None:
        resumo["texto"] += f"    ·    Último cálculo  {len(df)} pontos"
    return resumo


class MiniTracos(tk.Canvas):
    """Espelho da última curva anterior aos ajustes de tela, sem nova aquisição."""

    def __init__(self, parent):
        super().__init__(parent, width=300, height=96, background=BARRA, highlightthickness=0)
        self._dados = self._chave = None
        self._tracos = []
        self.bind("<Configure>", lambda _: self.desenhar(self._dados))
        self.bind("<Motion>", self._ler)
        self.bind("<Leave>", lambda _: self.delete("cursor"))

    def desenhar(self, dados):
        largura, altura = self.winfo_width(), self.winfo_height()
        chave = (id(dados), largura, altura)
        if self._chave == chave:
            return
        self._dados, self._chave = dados, chave
        self.delete("all")
        self._tracos.clear()
        if largura < 100 or altura < 40:
            return
        for i in range(1, 8):
            x=largura*i/8
            self.create_line(x, 0, x, altura, fill="#1f3141")
        for i in range(1,4):
            y=altura*i/4
            self.create_line(0,y,largura,y,fill="#1f3141")
        if dados is not None and not dados.empty:
            for canal, cor in (("S11", CIANO), ("S21", AMBAR)):
                if canal+"_dB" in dados:
                    y=dados[canal+"_dB"].to_numpy(dtype=float)
                    if np.isfinite(y).any():
                        self._tracos.append((canal, cor, y))
        if not self._tracos:
            self.create_text(largura/2, altura/2, text="Sem curva disponível",
                             fill=APOIO, font=("Segoe UI", 10))
            return
        freq=dados["freq_Hz"].to_numpy(dtype=float)/1e6
        self._freq=freq
        alto=max(np.nanmax(y) for _, _, y in self._tracos)
        baixo=max(alto-125, min(np.nanmin(y) for _, _, y in self._tracos))
        limite=max(1, alto-baixo)
        x=6+(freq-freq[0])*(largura-12)/max(1e-15, freq[-1]-freq[0])
        for c, cor, y in self._tracos:
            yy=22+(alto-np.clip(y, baixo, alto))*(altura-45)/limite
            # Inclui ambos os extremos por coluna para manter vales estreitos.
            ids=np.flatnonzero(np.isfinite(yy))
            if len(ids)>2*largura:
                blocos=np.array_split(ids, largura)
                ids=np.sort([b[j] for b in blocos for j in (np.argmin(y[b]),np.argmax(y[b]))])
            if len(ids)>1:
                self.create_line(*np.column_stack((x[ids],yy[ids])).ravel(),fill=cor,width=1.5)
            else:
                self.create_oval(largura/2-3,yy[ids[0]]-3,largura/2+3,yy[ids[0]]+3,fill=cor)
        for i,(c,cor,y) in enumerate(self._tracos):
            self.create_text(8+i*168, 3, text=f"{c}   {np.nanmin(y):.1f} a {np.nanmax(y):.1f} dB",
                             anchor="nw",font=("Segoe UI",9,"bold"),fill=cor)
        for px, hz, anchor in ((7, freq[0], "sw"), (largura-7, freq[-1], "se")):
            self.create_text(px, altura-3, text=f"{hz:.6g} MHz", anchor=anchor,fill=APOIO,font=("Segoe UI",8))

    def _ler(self, e):
        self.delete("cursor")
        if not self._tracos:
            return
        w=self.winfo_width()
        v=np.clip((e.x-6)/max(w-12,1),0,1)
        f=self._freq
        i=np.searchsorted(f,f[0]+v*(f[-1]-f[0]))
        i=min(int(i),len(f)-1)
        if i>0 and (f[i]+f[i-1])/2>f[0]+v*(f[-1]-f[0]):
            i-=1
        x=(6+(w-12)*(f[i]-f[0])/(f[-1]-f[0])) if f[-1]!=f[0] else w/2
        self.create_line(x,18,x,self.winfo_height()-17,fill=TEXTO,tags="cursor")
        t=f"{f[i]:.6g} MHz    " + "   ".join(f"{c} {y[i]:.2f} dB" for c,_,y in self._tracos)
        self.create_rectangle(0,0,w,19,fill=BORDA,width=0,tags="cursor")
        self.create_text(w/2,9,text=t,fill=TEXTO,font=("Segoe UI",9),tags="cursor")


class VisaoGeral(tk.Toplevel):
    def __init__(self, dono):
        super().__init__(dono.raiz)
        self.dono = dono
        self.title("SAGA   ·   Visão geral")
        self.configure(background=BARRA)
        self.geometry(f"494x{min(730,self.winfo_screenheight()-90)}")
        self.minsize(390, 380)
        self.fixar = tk.BooleanVar(self, True)
        self._acima = None
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _:self.destroy())
        topo=tk.Frame(self,bg=BARRA,padx=12,pady=8)
        topo.pack(fill="x")
        _label(topo,"Visão geral",TEXTO,13,True,BARRA).pack(side="left")
        ttk.Checkbutton(topo,text="Sempre visível",variable=self.fixar,style="Monitor.TCheckbutton",
                        command=self._fixar).pack(side="right")
        self._fixar()
        canvas=tk.Canvas(self,background=BARRA,bd=0,highlightthickness=0)
        sb=ttk.Scrollbar(self,command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right",fill="y")
        canvas.pack(fill="both",expand=True)
        corpo=tk.Frame(canvas,bg=BARRA,padx=10)
        obj=canvas.create_window(0,0,window=corpo,anchor="nw")
        corpo.bind("<Configure>",lambda _: canvas.configure(scrollregion=canvas.bbox(obj)))
        canvas.bind("<Configure>",lambda e: canvas.itemconfigure(obj,width=e.width))
        self.bind("<MouseWheel>",lambda e: canvas.yview_scroll(-int(e.delta/120),"units"))

        def secao(i):
            card=tk.Frame(corpo,bg=CARTAO,padx=10,pady=6,highlightthickness=1,highlightbackground=BORDA)
            card.pack(fill="x",pady=(0,7))
            titulo=tk.Frame(card,bg=CARTAO)
            titulo.pack(fill="x")
            ttk.Button(titulo,text=" "+_TITULOS[i]+"   ›",image=dono.icones_abas[i],compound="left",
                       style="Linha.TButton",command=lambda:self._abrir(i)).pack(side="left")
            estado=_label(titulo,cor=APOIO,tamanho=9)
            estado.pack(side="right")
            return card,estado

        vna,self.conexao=secao(1)
        self.curva=_label(vna,cor=APOIO,tamanho=9)
        self.curva.pack(fill="x",pady=(0,4))
        self.tracos=MiniTracos(vna)
        self.tracos.pack(fill="x")
        self.detalhe=_label(vna,tamanho=9)
        self.detalhe.pack(fill="x",pady=(4,0))
        self.prog_vna=ttk.Progressbar(vna,maximum=1)
        self.prog_vna.pack(fill="x",pady=3)
        linha=tk.Frame(vna,bg=CARTAO)
        linha.pack(fill="x")
        ttk.Button(linha,text="Visor ao vivo",style="VNA.TButton",
                   state="disabled" if dono.vna.aviso_serial else "normal",
                   command=dono.vna._monitor.abrir_visor).pack(side="left")
        self.visor=_label(linha,cor=APOIO,tamanho=9)
        self.visor.pack(side="left",padx=8)
        self.gate=_label(linha,cor=CIANO,tamanho=9)
        self.gate.pack(side="right")
        torre,self.rotulo=secao(2)
        self.enlace=Enlace(torre,dono.tema,compacto=True)
        self.enlace.configure(height=133)
        self.enlace.pack(fill="x")
        self.prog=ttk.Progressbar(torre,maximum=1)
        self.prog.pack(fill="x",pady=(5,2))
        self.estado=_label(torre,tamanho=9)
        self.estado.pack(fill="x")
        self.linhas={}
        self.ganhos={}
        for i in (0,3,4,5,6,8,9,7):
            linha=tk.Frame(corpo,bg=CARTAO)
            linha.pack(fill="x",pady=(0,2))
            ttk.Button(linha,text=" "+_TITULOS[i],image=dono.icones_abas[i],width=15,
                       style="Linha.TButton",compound="left",command=lambda j=i:self._abrir(j)).pack(side="left")
            label=_label(linha,cor=APOIO,tamanho=9)
            label.configure(cursor="hand2")
            label.bind("<Button-1>",lambda _,j=i:self._abrir(j))
            label.pack(side="left",padx=(6,0),fill="both",expand=True)
            self.linhas[i]=label

    def _abrir(self,i):
        self.dono.caderno.select(i)
        self.dono.raiz.lift()
        self.lift()

    def _fixar(self):
        try:
            ativo=self.fixar.get() and self.grab_current() is None
        except (KeyError,tk.TclError):
            ativo=False
        if self._acima!=ativo:
            self.attributes("-topmost",ativo)
            self._acima=ativo

    def atualizar(self, torre):
        self._fixar()
        v=self.dono.vna
        dados=v._dados_exibidos
        painel=self.dono.torre.varredura
        job=painel.job if painel.ativa else None
        if job:
            dados=job.ultimos[1] if job.ultimos else None
        limite=max(35,(self.winfo_width()-62)//7)
        compacto=max(24,limite-21)
        self.tracos.desenhar(dados)
        self.conexao.configure(text="Conectado" if v._esta_conectado() else "Desconectado",
                               fg=VERDE if v._esta_conectado() else APOIO)
        nome=getattr(v,"_nome_exibido","Sem medição")
        if job:
            nome=f"{job.cfg.modo}   ·   {job.concluidos} posições salvas"
        elif dados is not None:
            nome = f"{len(dados)} pontos   ·   {nome}"
        self.curva.configure(text=_curto(nome,limite))
        self.detalhe.configure(text=_curto(v._status.get(),limite))
        self.prog_vna.configure(value=torre["progresso"] if job else float(v._barra["value"])/max(1,float(v._barra["maximum"])))
        self.visor.configure(text=v._monitor.estado_visor())
        if v.gate is None:
            filtro = ""
        elif len(v.gate.janelas) == 1:
            filtro = f"{v.gate.canal} × 1"
        else:
            filtro = v.resumo_gate()
        self.gate.configure(text=filtro)
        self.enlace.atualizar(torre["az_b"],torre["el_b"],rotulo=torre["rotulo"],
                              az_tx=torre["az_a"],el_tx=torre["el_a"])
        self.rotulo.configure(text=torre["rotulo"],
                              fg=VERDE if torre["conectado"] else APOIO)
        self.prog.configure(value=torre["progresso"])
        self.estado.configure(text=_curto(torre["status"],limite))
        for i,label in self.linhas.items():
            dados=self.dono.resumo(i,torre)
            df=dados.get("df")
            txt=dados["texto"]
            if df is not None and len(df):
                if self.ganhos.get(i,(None,))[0] is not df:
                    colunas=["G_AUT_dB"] if i!=4 else ["G_A_dB","G_B_dB","G_C_dB"]
                    vals=[df[c].max() for c in colunas if c in df]
                    self.ganhos[i]=(df,"Máx. "+" / ".join(f"{n:.2f}" for n in vals)+" dB")
                txt=self.ganhos[i][1]
            elif i in self.ganhos:
                del self.ganhos[i]
            label.configure(text=_curto(txt,compacto),fg=VERDE if dados.get("ativo") else APOIO)


class Bancada:
    """Barra persistente e atualização compartilhada entre as páginas."""

    def __init__(self, raiz, caderno, vna, torre, tema):
        self.raiz, self.caderno, self.tema = raiz, caderno, tema
        self.vna, self.torre = vna, torre
        self.paginas = [caderno.nametowidget(w) for w in caderno.tabs()]
        self.nomes = [caderno.tab(i, "text") for i in range(len(self.paginas))]
        self.painel = self._marca = self._layout = None
        self._agenda = AgendaTk(raiz)
        self._encerrando = False
        _entradas(ttk.Style(raiz))
        self.icones = [ImageTk.PhotoImage(_icone(i, 34 if i == 8 else 19),master=raiz) for i in range(16)]
        self.icones_abas = [self.icones[i] for i in (0,1,2,3,4,5,6,7,14,15)]
        self._icone_app=ImageTk.PhotoImage(_icone(8,64),master=raiz)
        raiz.iconphoto(True, self._icone_app)
        self.nav=Navegacao(raiz,self)
        self.nav.pack(side="left",fill="y",before=caderno)
        tk.Frame(raiz,bg=BORDA,width=1).pack(side="left",fill="y",before=caderno)
        topo=tk.Frame(raiz,background=FUNDO,padx=15,pady=6)
        topo.pack(side="top",before=caderno,fill="x")
        tk.Frame(raiz,bg=BORDA,height=1).pack(side="top",fill="x",before=caderno)
        topo.columnconfigure(2,weight=1)
        self.titulo=_label(topo,"",TEXTO,13,True,FUNDO)
        self.titulo.grid(row=0,column=2,sticky="sw")
        self.subtitulo=_label(topo,"",APOIO,9,False,FUNDO)
        self.subtitulo.grid(row=1,column=2,sticky="nw")
        self.ilustracao=_label(topo,bg=FUNDO)
        self.ilustracao.grid(row=0,column=3,rowspan=2,padx=9)
        estado=tk.Frame(topo,bg=FUNDO)
        estado.grid(row=0,column=4,rowspan=2,padx=9)
        self.estado=estado
        self.s_vna=_label(estado,"●  LiteVNA",APOIO,9,True,FUNDO)
        self.s_torre=_label(estado,"●  ESP32",APOIO,9,True,FUNDO)
        for lab,idx in ((self.s_vna,1),(self.s_torre,2)):
            lab.pack(anchor="w")
            lab.configure(cursor="hand2")
            lab.bind("<Button-1>",lambda _,i=idx:caderno.select(i))
        self.busca=None
        self.botao_busca=ttk.Button(topo,text="Ações   Ctrl+K",style="Barra.TButton",
                                     command=lambda: saga_acoes.abrir(self))
        self.botao_busca.grid(row=0,column=1,rowspan=2,padx=(0,12))
        self.botao_painel=ttk.Button(topo,text="  Visão geral",image=self.icones[9],compound="left",
                                     style="Barra.TButton",command=self.abrir)
        self.botao_visor=ttk.Button(topo,text="  Visor ao vivo",image=self.icones[10],compound="left",
                                    style="Barra.TButton",command=self.vna._monitor.abrir_visor)
        self.botao_painel.grid(row=0,column=5,rowspan=2,padx=(5,7))
        self.botao_visor.grid(row=0,column=6,rowspan=2)
        if self.vna.aviso_serial:
            self.botao_visor.state(["disabled"])
        caderno.bind("<Configure>",self._redimensionar,add="+")
        caderno.bind("<<NotebookTabChanged>>",self._trocar,add="+")
        raiz.bind("<Control-m>",lambda _:self.abrir(),add="+")
        raiz.bind("<Control-k>",lambda _:saga_acoes.abrir(self),add="+")
        raiz.bind("<F1>",lambda _:saga_acoes.ajuda(self),add="+")
        if not self.vna.aviso_serial:
            raiz.bind("<Control-Shift-V>",lambda _:self.vna._monitor.abrir_visor(),add="+")
        self._redimensionar()
        self._ciclo()

    def _redimensionar(self,evento=None):
        w=evento.width if evento else self.raiz.winfo_screenwidth()
        self.nav.ajustar()
        nivel=0 if w>=1280 else 1 if w>=1170 else 2 if w>=980 else 3 if w>=800 else 4
        if nivel==self._layout: return
        self._layout=nivel
        for alvo,visivel in ((self.ilustracao,nivel<=1),(self.estado,nivel<=2),(self.subtitulo,nivel<4)):
            if visivel:
                alvo.grid()
            else:
                alvo.grid_remove()
        self.botao_busca.configure(text="Ações   Ctrl+K" if nivel<2 else "Ações", width=12 if nivel<2 else 6)
        self.botao_painel.configure(text="  Visão geral" if nivel<3 else "", width=-1)
        self.botao_visor.configure(text="  Visor ao vivo" if nivel<3 else "", width=-1)
        self._marca=None
        self._trocar()

    def resumo(self,i,torre):
        if i==1:
            dados=self.vna._dados_exibidos
            if self.vna._capturando or self.vna._reserva_torre:
                texto=self.vna._status.get()
                if self.vna._capturando:
                    texto=f"{self.vna._contador.get()}   ·   {texto}"
            elif dados is None:
                texto="Aquisição, calibração e análise de sinais"
            else:
                texto=f"{len(dados)} pontos  ·  {self.vna._nome_exibido}"
            return {"texto":texto}
        if i==2:
            return {"texto":torre["texto"],"pares":(torre["az_a"],torre["az_b"])}
        if i == 8:
            editor = self.paginas[i]
            qtd = len(editor.doc["items"])
            return {"texto":f"{qtd} objeto(s) · {editor.caminho.get()}", "ativo":bool(qtd)}
        if i == 9:
            enlaces = self.paginas[i]
            n = sum(x is not None for x in enlaces.entradas)
            return {"texto":f"{n}/3 pares · {enlaces.status.get()}", "ativo":enlaces.tabela is not None}
        if i==7:
            return {"texto":"Procedimento experimental, guia e equações"}
        return _dados_resumo(self.paginas[i])

    def _trocar(self,_=None,torre=None):
        if self._encerrando or not self.caderno.select():
            return
        i=self.caderno.index("current")
        self.nav.selecionar(i)
        resumo=self.resumo(i,torre if torre is not None else self.torre.resumo_visual())
        chave=(i,resumo.get("pares",()),resumo.get("distancia",""))
        if self._marca!=chave:
            self._marca=chave
            self.titulo.configure(text=_TITULOS[i])
            if self._layout<=1:
                self._arte=ImageTk.PhotoImage(_esquema(*chave).resize((175,41),getattr(Image, "Resampling", Image).LANCZOS),master=self.raiz)
                self.ilustracao.configure(image=self._arte)
        largura=(67,54,54,34,20)[self._layout]
        texto=_curto(resumo["texto"],largura)
        if self.subtitulo.cget("text")!=texto:
            self.subtitulo.configure(text=texto)

    def _ciclo(self):
        if self._encerrando:
            return
        try:
            torre=self.torre.resumo_visual()
            self._trocar(torre=torre)
            for lab,ativo,ocupado in (
                (self.s_vna,self.vna._esta_conectado(),self.vna._capturando or self.vna._reserva_torre),
                (self.s_torre,torre["conectado"],torre["em_varredura"])
            ):
                cor=AMBAR if ocupado else VERDE if ativo else APOIO
                if lab.cget("fg")!=cor:
                    lab.configure(fg=cor)
            if self.painel is not None and self.painel.winfo_exists():
                self.painel.atualizar(torre)
        finally:
            if not self._encerrando:
                self._agenda.agendar("painel", self._ciclo, 350)

    def abrir(self):
        if self._encerrando:
            return
        if self.painel is None or not self.painel.winfo_exists():
            self.painel=VisaoGeral(self)
        self.painel.deiconify()
        self.painel.lift()
        self.painel.atualizar(self.torre.resumo_visual())

    def fechar(self):
        self._encerrando=True
        self._agenda.fechar()
        if self.busca is not None and self.busca.winfo_exists():
            self.busca.destroy()
        if self.painel is not None and self.painel.winfo_exists():
            self.painel.destroy()
        self.vna._monitor.fechar_visor()
