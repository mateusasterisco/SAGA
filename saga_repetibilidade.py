"""Repetibilidade de magnitudes de parâmetros S em frequências observadas.

Convenções, fontes e limites do estimador estão em Repetibilidade.txt.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog

import numpy as np
import pandas as pd
from saga_canvas import CanvasSaga as FigureCanvasTkAgg
from matplotlib.figure import Figure

from saga_medicao import _escrita_atomica
from saga_reabrir import abrir_medicao
from saga_visual import FUNDO, CARTAO, TEXTO, VERDE, AMBAR, APOIO, BORDA, AZUL


CANAIS = ("S11","S21","S12","S22")
_PISO = -6000.


def _curto(s):
    return " ".join(str(s or "").split())


def _ensaio(d, caminho):
    """Usa o registro de bancada só para arquivos com nomes da coleta."""
    ficha = caminho.with_name("ensaio.json")
    if caminho.stem.casefold() not in ("original","com_gate") or not ficha.is_file():
        return
    try:
        r = json.loads(ficha.read_text(encoding="utf-8-sig"))
        d.attrs["conferencia"] = r.get("conferencia")
        if "simula" in str(r.get("modo","")).casefold() or "simula" in str(r.get("perfil","")).casefold():
            d.attrs["simulacao_saga"] = True
        if r.get("perfil"):
            d.attrs["perfil_saga"] = r["perfil"]
        if "alvos" in r:
            angulos = tuple(float(r["alvos"][e][k]) for e in "AB" for k in ("az","el"))
        elif "ajustes" in r.get("inicio",{}):
            angulos = tuple(float(r["inicio"]["ajustes"][e][k]) for e in "AB"
                            for k in ("az_manual_deg","nominal_deg"))
        else:
            angulos = None
        if angulos is not None:
            if not all(math.isfinite(x) for x in angulos):
                raise ValueError
            d.attrs["orientacao_saga"] = angulos
        if caminho.stem.casefold() == "com_gate":
            gate = _curto(r.get("gate"))
            if gate and d.attrs.get("gate_saga") and gate != _curto(d.attrs["gate_saga"]):
                raise ValueError
            if gate:
                d.attrs["gate_saga"] = gate
            elif not d.attrs.get("gate_saga"):
                raise ValueError
    except (KeyError,TypeError,ValueError,AttributeError,OverflowError,RecursionError) as e:
        raise ValueError(f"Confira a ficha de {caminho.name} em {caminho.parent.name}.") from e


def ler(caminho):
    path = Path(caminho).resolve()
    antes = path.stat()
    d = abrir_medicao(path)
    _ensaio(d,path)
    digest = sha256()
    with path.open("rb") as arq:
        for bloco in iter(lambda:arq.read(262144),b""):
            digest.update(bloco)
    depois = path.stat()
    if (antes.st_size,antes.st_mtime_ns)!=(depois.st_size,depois.st_mtime_ns):
        raise ValueError("O arquivo mudou durante a leitura. Tente novamente.")
    d.attrs["sha256_saga"] = digest.hexdigest()
    return d


def _nome(d,i):
    return _curto(d.attrs.get("nome_arquivo")) or f"Captura {i}"


def _perfil(d):
    perfil = _curto(d.attrs.get("perfil_saga"))
    if perfil.lower().startswith("saga | calibrated saga | "):
        perfil = perfil.split(" | ",3)[2]
    return perfil


def _referencia(d, canal):
    valores = d.attrs.get("impedancias_ohm")
    if valores is None:
        return None
    try:
        z = tuple(float(v) for v in valores)
    except (ValueError, TypeError, OverflowError):
        raise ValueError("Impedância de referência inválida.") from None
    if len(z) not in (1,2) or not all(np.isfinite(v) and v>0 for v in z):
        raise ValueError("Confira as impedâncias de referência.")
    if canal=="S11":
        return z[:1]
    if canal=="S22":
        return z[-1:]
    return z*2 if len(z)==1 else z


def _vetores(d,canal):
    if d.attrs.get("normalizacao_s11") or "S11_relativo_dB" in d:
        raise ValueError("S11 relativo. Use a medição original sem normalização.")
    if d.attrs.get("simulacao_saga") or _perfil(d).casefold().startswith("simula") or (
        _curto(d.attrs.get("descricao_origem")).casefold().startswith(("saga | simula","simula"))):
        raise ValueError("Uma simulação não é uma repetição experimental.")
    if str(d.attrs.get("conferencia","")).upper()=="REVISAR":
        raise ValueError("Registro de bancada marcado REVISAR. Verifique o ensaio antes de prosseguir.")
    if "freq_Hz" not in d or d.empty or not d.columns.is_unique:
        raise ValueError("Tabela de frequências ausente ou inválida.")
    if canal in d.attrs.get("parametros_nao_medidos",()) or canal+"_dB" not in d:
        raise ValueError(f"Selecione um arquivo que tenha {canal} medido.")
    f = d["freq_Hz"].to_numpy(dtype=float)
    y = d[canal+"_dB"].to_numpy(dtype=float)
    if not np.isfinite(f).all() or min(f)<=0 or np.any(np.diff(f)<=0):
        raise ValueError("Use frequências positivas, crescentes, sem valores repetidos.")
    if not np.isfinite(y).all() or min(y)<=_PISO:
        raise ValueError(f"{canal} tem nulo, dado ausente ou piso artificial de −6000 dB.")
    ang = d.get(canal+"_ang_deg")
    if ang is not None:
        ang = ang.to_numpy(dtype=float)
        if not np.isfinite(ang).all():
            raise ValueError(f"Fase de {canal} inválida.")
    return f,y,ang


def _assinatura(f,y,ang):
    # A tolerância da impressão DB/MA/RI impede contar uma reexportação
    # do mesmo traço como uma observação independente.
    digest = sha256(np.asarray(f,dtype="<f8").tobytes())
    def incluir(v):
        x = np.round(v,10)
        x[x==0] = 0.
        digest.update(np.asarray(x,dtype="<f8").tobytes())
    incluir(y)
    if ang is not None:
        rad = np.deg2rad(ang)
        incluir(np.sin(rad))
        incluir(np.cos(rad))
    return digest.hexdigest()


def _triagem(amostras):
    """Z modificado, sem descarte. A escala nula não autoriza divisão."""
    n,m = amostras.shape
    marcados = np.zeros((n,m),dtype=bool)
    revisar = np.zeros(m,dtype=bool)
    if n>=5:
        desvios = abs(amostras-np.median(amostras,axis=0))
        mad = np.median(desvios,axis=0)
        ok = mad>0
        marcados[:,ok] = .6745*desvios[:,ok]>3.5*mad[ok]
        revisar = ~ok & np.any(desvios>0,axis=0)
    return marcados,revisar


def _lista(tabela):
    return [",".join("R"+str(i+1) for i in np.flatnonzero(col)) for col in tabela.T]


def _proteger(texto):
    return "'"+texto if texto.lstrip().startswith(("=","+","-","@")) else texto


@dataclass
class Resultado:
    canal: str
    k: float
    frequencias: np.ndarray
    media: np.ndarray
    desvio: np.ndarray
    u: np.ndarray
    amostras: np.ndarray
    alertas: np.ndarray
    revisar: np.ndarray
    avisos: tuple
    nomes: tuple
    fontes: tuple
    condicoes: tuple
    caminhos: tuple

    @property
    def n(self):
        return len(self.nomes)

    def tabela(self):
        faixa = self.k*self.u
        perfil,gate,z,angulos = self.condicoes
        campos = {
            "freq_Hz": self.frequencias,
            "canal": self.canal, "n": self.n, "graus_liberdade": self.n-1,
            "media_dB": self.media,"s_dB": self.desvio,"u_A_media_dB": self.u,
            "k_tipo_A": self.k, "media_menos_k_uA_dB": self.media-faixa,
            "media_mais_k_uA_dB": self.media+faixa,
            "triagem": "Z_modificado_abs_maior_3.5" if self.n>=5 else "n_menor_que_5",
            "revisar_R": _lista(self.alertas),"MAD_zero_com_diferencas": self.revisar,
            "perfil": _proteger(perfil or "desconhecido"),
            "gate": _proteger(gate or "sem registro"),
            "z0_ohm": str(z or "desconhecida"),
            "az_el_AB_deg": str(angulos or "sem registro")
        }
        for i,(nome,fonte) in enumerate(zip(self.nomes,self.fontes),1):
            campos[f"R{i}_dB | {nome} | {fonte}"] = self.amostras[i-1]
        return pd.DataFrame(campos)

    def salvar_csv(self,caminho):
        caminho = Path(caminho)
        if caminho.suffix.lower()!=".csv":
            raise ValueError("Use a extensão .csv para a tabela.")
        if caminho.resolve() in self.caminhos:
            raise ValueError("Escolha um nome diferente dos arquivos originais.")
        with _escrita_atomica(caminho,encoding="utf-8-sig") as f:
            self.tabela().to_csv(f,index=False,lineterminator="\n",float_format="%.17g")


def analisar(dados, canal="S21", k=1., *, comuns=False):
    """Calcula estatísticas por frequência com todas as observações.

    Cada DataFrame representa uma varredura. A interseção optativa usa
    igualdade de frequências em Hz e não interpola medições.
    """
    try:
        k = float(str(k).replace(",","."))
    except ValueError:
        raise ValueError("Informe um fator k positivo.") from None
    if not 0<k<=100:
        raise ValueError("Informe um fator k maior que 0 e até 100.")
    if canal not in CANAIS:
        raise ValueError("Escolha S11, S21, S12 ou S22.")
    dados = list(dados)
    if len(dados)<2:
        raise ValueError("Inclua pelo menos duas medições independentes.")
    nomes,vetores,meta = [],[],[]
    caminhos,arquivos = set(),set()
    for i,d in enumerate(dados,1):
        nome = _nome(d,i)
        try:
            path = d.attrs.get("caminho_local")
            if path:
                p = Path(path).resolve()
                if p in caminhos:
                    raise ValueError("O mesmo arquivo foi incluído duas vezes.")
                caminhos.add(p)
            sha = d.attrs.get("sha256_saga")
            if sha and sha in arquivos:
                raise ValueError("Conteúdo do arquivo repetido.")
            arquivos.add(sha)
            serie = _vetores(d,canal)
            condicao = (_perfil(d),_curto(d.attrs.get("gate_saga")),
                        _referencia(d,canal),d.attrs.get("orientacao_saga"))
            if meta:
                for chave,a,b in zip(("perfil de calibração","Time Gate","impedância de referência",
                                      "posição das torres"),meta[0],condicao):
                    if a!=b:
                        raise ValueError(f"A condição diverge de R1 ou só consta em um registro ({chave}).")
            nomes.append(nome)
            vetores.append(serie)
            meta.append(condicao)
        except (ValueError,TypeError,OverflowError) as e:
            raise ValueError(f"R{i} · {nome} — {e}") from e
    perfil,gate,z,orientacao = meta[0]
    avisos = []
    grade = vetores[0][0]
    if any(not np.array_equal(f,grade) for f,_,_ in vetores):
        if gate:
            raise ValueError("Com Time Gate, todas as grades de frequência devem ser idênticas.")
        if not comuns:
            raise ValueError("Grades diferentes. Confira a faixa ou ative Somente Hz comuns.")
        for f,_,_ in vetores[1:]:
            grade = np.intersect1d(grade,f,assume_unique=True)
        if not grade.size:
            raise ValueError("Nenhuma frequência em comum. Não há interpolação.")
        avisos.append("Apenas frequências comuns, sem interpolação.")
    fontes,series,tracos = [],[],{}
    for i,(f,y,a) in enumerate(vetores,1):
        indices = np.searchsorted(f,grade)
        h = _assinatura(grade,y[indices],a[indices] if a is not None else None)
        if h in tracos:
            raise ValueError(f"R{i} e R{tracos[h]} têm o mesmo traço de {canal} na grade usada. Confira se são cópias.")
        tracos[h] = i
        sha = dados[i-1].attrs.get("sha256_saga")
        fontes.append("SHA256 "+sha if sha else "traco_SHA256 "+h)
        series.append(y[indices])
    a = np.stack(series)
    with np.errstate(over="ignore",invalid="ignore"):
        media = np.mean(a,axis=0)
        s = np.std(a,axis=0,ddof=1)
    if not np.isfinite(media).all() or not np.isfinite(s).all():
        raise ValueError("Magnitude incompatível com o cálculo de dispersão.")
    marcados,revisar = _triagem(a)
    n = len(dados)
    if n<5:
        avisos.append("Poucas leituras. Triagem de discrepâncias disponível a partir de 5.")
    if revisar.any():
        avisos.append(f"MAD nulo com divergências em {revisar.sum()} frequências.")
    if marcados.any():
        avisos.append(f"Alertas na série {marcados.sum()}. Todos incluídos.")
    if not perfil:
        avisos.append("Perfil de calibração ausente.")
    if z is None:
        avisos.append("Impedância sem registro.")
    if gate:
        avisos.append("Time Gate presente. Confira a janela e a grade originais.")
    if np.any(s==0):
        avisos.append("Há dispersão nula. Confira a resolução.")
    return Resultado(canal,k,grade,media,s,s/math.sqrt(n),a,marcados,revisar,tuple(avisos),
                     tuple(nomes),tuple(fontes),meta[0],tuple(caminhos))

def _eixos(fig):
    fig.clear()
    p = fig.add_axes((.125,.42,.83,.46),facecolor="#0D1418")
    q = fig.add_axes((.125,.155,.83,.165),facecolor="#0D1418",sharex=p)
    for ax in (p,q):
        for b in ax.spines.values():
            b.set_color(BORDA)
        ax.grid(color=BORDA,alpha=.7,lw=.55)
        ax.tick_params(labelsize=8,colors=APOIO)
        ax.set_axisbelow(True)
        ax.margins(x=.005,y=.12)
        ax.ticklabel_format(axis="both",useOffset=False)
    p.tick_params(labelbottom=False)
    q.set_xlabel("Frequência (MHz)",fontsize=9,color=APOIO)
    return p,q


def _legenda(ax,cols):
    ax.legend(loc="lower left",bbox_to_anchor=(0,1.005),borderaxespad=0,frameon=False,
              ncol=cols,labelcolor=TEXTO,fontsize=8,columnspacing=1.1,handlelength=1.7)


def _desenhar(fig,r):
    p,q = _eixos(fig)
    if r is None:
        p.text(.5,.5,"Adicione duas ou mais medições do mesmo ensaio.",color=APOIO,
               fontsize=9,ha="center",va="center",transform=p.transAxes)
        return p,q
    p.set_ylabel(r.canal+" (dB)",color=APOIO,fontsize=9)
    q.set_ylabel("dB",color=APOIO,fontsize=9)
    x = r.frequencias/1e6
    ponto = len(x)==1
    marcador = "o" if ponto else None
    # O gráfico não altera a tabela nem o conjunto de valores usado pela triagem.
    lo,hi = r.media-r.k*r.u,r.media+r.k*r.u
    if not ponto:
        p.fill_between(x,lo,hi,color=VERDE,alpha=.19)
    p.plot(x,lo,lw=.8,alpha=.85,color=VERDE,ls="--",marker=marcador,label=f"± {r.k:g} uA")
    p.plot(x,hi,lw=.8,alpha=.85,color=VERDE,ls="--",marker=marcador)
    p.plot(x,r.media,lw=1.5,color=TEXTO,marker=marcador,label=f"Média    n = {r.n}")
    if r.alertas.any():
        linhas,colunas = np.nonzero(r.alertas)
        p.scatter(x[colunas],r.amostras[linhas,colunas],s=16,color=AMBAR,zorder=4,
                  label="Revisar",edgecolors="none")
    if r.revisar.any():
        p.plot(x[r.revisar],r.media[r.revisar],ls="none",marker="x",color=AZUL,label="MAD zero")
    q.plot(x,r.desvio,color=AZUL,lw=1.1,marker=marcador,label="s amostral")
    q.plot(x,r.u,color=VERDE,lw=1.35,marker=marcador,label="uA da média")
    q.set_ylim(bottom=0)
    if ponto:
        margem = max(1.e-6,x[0]*.002)
        p.set_xlim(x[0]-margem,x[0]+margem)
    _legenda(p,4)
    _legenda(q,2)
    return p,q


def salvar_grafico(r,caminho):
    caminho = Path(caminho)
    if caminho.suffix.lower()!=".png":
        raise ValueError("Use .png para salvar o gráfico.")
    if caminho.resolve() in r.caminhos:
        raise ValueError("Escolha um nome diferente dos arquivos originais.")
    fig = Figure(figsize=(11,6),facecolor=FUNDO)
    _desenhar(fig,r)
    fig.text(.125,.965,f"Repetibilidade de {r.canal}    /    Frequências observadas",
             fontsize=11,weight="bold",color=TEXTO)
    fig.text(.125,.022,"Faixa de dispersão estatística da média, apenas componente tipo A. "
             "Sem nível de confiança atribuído.",fontsize=9,color=APOIO)
    fig.savefig(caminho,dpi=160,format="png",facecolor=FUNDO)


def _lote(caminhos,atuais):
    vistos = set(atuais)
    entrada,problemas = [],[]
    for caminho in caminhos:
        try:
            p = Path(caminho).resolve()
            if p in vistos:
                raise ValueError("Esse arquivo já está na lista.")
            d = ler(p)
            if d.attrs.get("simulacao_saga"):
                raise ValueError("Simulação. Escolha uma medição física.")
            entrada.append(d)
            vistos.add(p)
        except (OSError,ValueError,TypeError,OverflowError,UnicodeError) as e:
            problemas.append(f"{Path(caminho).name} — {e}")
    return entrada,problemas


class Repetibilidade(tk.Toplevel):
    def __init__(self,parent,tema,dados=None):
        super().__init__(parent)
        self.withdraw()
        self.title("SAGA  ·  Repetibilidade por frequência")
        self.configure(bg=tema.get("fundo",FUNDO))
        self.geometry(f"{min(1120,self.winfo_screenwidth()-42)}x{min(668,self.winfo_screenheight()-90)}")
        self.minsize(900,508)
        self.atuais = []
        self.captura = dados.copy(deep=True) if dados is not None else None
        self.canal = tk.StringVar(self,"S21" if dados is None or "S21_dB" in dados else "S11")
        self.fator = tk.StringVar(self,"1")
        self.comuns = tk.BooleanVar(self)
        self.estado = tk.StringVar(self,"Adicione medições independentes. Confirme o mesmo arranjo, "
                                  "referência, calibração e processamento antes de calcular.")
        self.detalhe = tk.StringVar(self)
        self.leitura = tk.StringVar(self)
        self.resumo = tk.StringVar(self)
        self.busy = False
        self.resultado = None
        self._pool = ThreadPoolExecutor(max_workers=1,thread_name_prefix="Repetibilidade")
        self._apos = None
        self._indice = None
        self.columnconfigure(1,weight=1)
        self.rowconfigure(1,weight=1)
        topo = ttk.Frame(self,padding=(14,12,14,10))
        topo.grid(row=0,column=0,columnspan=2,sticky="ew")
        ttk.Label(topo,text="Repetibilidade",font=("Segoe UI",14,"bold")).pack(side="left")
        ttk.Label(topo,text="Canal").pack(side="left",padx=(21,5))
        self.escolher = ttk.Combobox(topo,textvariable=self.canal,values=CANAIS,state="readonly",width=5)
        self.escolher.pack(side="left")
        ttk.Label(topo,text="Fator k").pack(side="left",padx=(13,5))
        self.entrada = ttk.Entry(topo,textvariable=self.fator,width=5,style="White.TEntry")
        self.entrada.pack(side="left")
        self.opcao = ttk.Checkbutton(topo,text="Somente Hz comuns",variable=self.comuns)
        self.opcao.pack(side="left",padx=12)
        self.calculo = ttk.Button(topo,text="Calcular",style="BotaoAcento.TButton",command=self._calcular)
        self.calculo.pack(side="right")
        self.add = ttk.Button(topo,text="+ Medições…",command=self._adicionar)
        self.add.pack(side="right",padx=7)
        coluna = ttk.Frame(self,padding=(14,0,10,0))
        coluna.grid(row=1,column=0,sticky="ns")
        coluna.rowconfigure(1,weight=1)
        linha = ttk.Frame(coluna)
        linha.grid(row=0,column=0,sticky="ew",pady=(0,5))
        self.incluir = ttk.Button(linha,text="Usar curva atual",command=self._incluir)
        self.incluir.pack(side="left")
        self.remover = ttk.Button(linha,text="Remover",command=self._remover)
        self.remover.pack(side="right")
        bloco = ttk.Frame(coluna)
        bloco.grid(row=1,column=0,sticky="nsew")
        self.lista = ttk.Treeview(bloco,columns=("arquivo","pontos"),show="tree headings",height=5)
        for col,tit,w in (("#0","ID",42),("arquivo","Medição",147),("pontos","Pontos",65)):
            self.lista.column(col,width=w,minwidth=35,stretch=False)
            self.lista.heading(col,text=tit)
        barra = ttk.Scrollbar(bloco,command=self.lista.yview)
        barra.pack(side="right",fill="y")
        self.lista.configure(yscrollcommand=barra.set)
        self.lista.pack(side="left",fill="both",expand=True)
        self.lista.bind("<<TreeviewSelect>>",self._detalhar)
        self.lista.bind("<Delete>",lambda _:self._remover())
        self.lista.tag_configure("revisar",foreground=AMBAR)
        ttk.Label(coluna,textvariable=self.detalhe,foreground=APOIO,wraplength=254,
                  justify="left").grid(row=2,column=0,sticky="w",pady=6)
        ttk.Label(coluna,text="uA = s / √n",foreground=VERDE,font=("Segoe UI",12,"bold")).grid(
            row=3,column=0,sticky="w",pady=(4,0))
        ttk.Label(coluna,text="Média aritmética em dB. A faixa ± k uA cobre apenas a componente tipo A "
                  "da média. Sem nível de confiança atribuído. Os alertas preservam todas as leituras.",
                  foreground=APOIO,wraplength=262).grid(row=4,column=0,sticky="w",pady=(2,5))
        graf = ttk.Frame(self,padding=(0,0,14,0))
        graf.grid(row=1,column=1,sticky="nsew")
        graf.columnconfigure(0,weight=1)
        graf.rowconfigure(1,weight=1)
        ttk.Label(graf,textvariable=self.resumo,foreground=VERDE).grid(row=0,column=0,sticky="w")
        self.fig = Figure(figsize=(5,3.6),facecolor=FUNDO,dpi=100)
        self.ax,self.ax2 = _desenhar(self.fig,None)
        self.canvas = FigureCanvasTkAgg(self.fig,master=graf)
        self.canvas.get_tk_widget().grid(row=1,column=0,sticky="nsew")
        self.canvas.mpl_connect("motion_notify_event",self._cursor)
        ttk.Label(graf,textvariable=self.leitura,foreground=TEXTO,wraplength=565).grid(
            row=2,column=0,sticky="w",pady=4)
        fim = ttk.Frame(self,padding=(14,6,14,12))
        fim.grid(row=2,column=0,columnspan=2,sticky="ew")
        self.alerta = ttk.Label(fim,textvariable=self.estado,wraplength=865,foreground=AMBAR)
        self.alerta.pack(anchor="w",pady=(0,8))
        self.limpar = ttk.Button(fim,text="Limpar lista",command=self._limpar)
        self.limpar.pack(side="left")
        self.proximo = ttk.Button(fim,text="Próximo alerta",command=self._proximo)
        self.proximo.pack(side="left",padx=7)
        self.csv = ttk.Button(fim,text="Exportar CSV…",command=lambda:self._salvar(True))
        self.png = ttk.Button(fim,text="Salvar PNG…",command=lambda:self._salvar(False))
        self.csv.pack(side="right")
        self.png.pack(side="right",padx=7)
        self._controles()
        for v in (self.canal,self.fator,self.comuns):
            v.trace_add("write",self._invalidar)
        self.bind("<Escape>",lambda _:self.destroy())
        self.bind("<Destroy>",self._fechar,add="+")
        self.deiconify()

    def _fechar(self,e):
        if e.widget is self:
            if self._apos:
                self.after_cancel(self._apos)
            self._pool.shutdown(wait=False,cancel_futures=True)

    def _controles(self):
        def ativar(widget,pode=True):
            widget.state(["!disabled" if pode and not self.busy else "disabled"])
        for w in (self.add,self.entrada,self.escolher,self.opcao):
            ativar(w)
        ativar(self.incluir,self.captura is not None and not any(d is self.captura for d in self.atuais))
        ativar(self.remover,bool(self.atuais))
        ativar(self.limpar,bool(self.atuais))
        ativar(self.calculo,len(self.atuais)>=2)
        ativar(self.csv,self.resultado is not None)
        ativar(self.png,self.resultado is not None)
        ativar(self.proximo,self.resultado is not None and
               (self.resultado.alertas.any() or self.resultado.revisar.any()))

    def _invalidar(self,*_):
        if self.resultado is not None:
            self.resultado = None
            self.resumo.set("")
            self.leitura.set("")
            self.ax,self.ax2 = _desenhar(self.fig,None)
            self.canvas.draw_idle()
            for ident in self.lista.get_children():
                self.lista.item(ident,tags=())
        self._indice = None
        self.estado.set("Verifique as condições e calcule a série." if len(self.atuais)>=2 else
                        "Inclua pelo menos duas varreduras independentes do mesmo ensaio.")
        self._detalhar()
        self._controles()

    def _atualizar(self):
        self.lista.delete(*self.lista.get_children())
        for i,d in enumerate(self.atuais):
            self.lista.insert("","end",iid=str(i),text=f"R{i+1}",values=(_nome(d,i+1),len(d)))
        if self.atuais:
            self.lista.selection_set(str(len(self.atuais)-1))
            self.lista.see(str(len(self.atuais)-1))
        self._invalidar()

    def _detalhar(self,_=None):
        sel = self.lista.selection()
        if not sel:
            self.detalhe.set("Selecione uma linha para conferir a origem e o filtro.")
            return
        i = int(sel[0])
        d = self.atuais[i]
        path = d.attrs.get("caminho_local","Captura da aba LiteVNA")
        texto = str(path)
        if len(texto)>75:
            texto = "…"+texto[-74:]
        perfil = _perfil(d) or "Perfil ausente"
        gate = _curto(d.attrs.get("gate_saga")) or "Sem registro de gate"
        texto += "\n"+perfil[:58]+"  ·  "+gate[:80]
        if self.resultado is not None and self.resultado.n>=5:
            texto += f"\nR{i+1}   ·   Valores a conferir   {self.resultado.alertas[i].sum()}"
        self.detalhe.set(texto)

    def _executar(self,funcao,retorno,msg):
        if self.busy:
            return
        self.busy=True
        self._controles()
        self.estado.set(msg)
        f = self._pool.submit(funcao)
        def verificar():
            self._apos = None
            if not f.done():
                self._apos=self.after(60,verificar)
                return
            self.busy=False
            try:
                valor = f.result()
            except Exception as e:
                self.estado.set(str(e))
            else:
                retorno(valor)
            self._controles()
        self._apos=self.after(60,verificar)

    def _adicionar(self):
        caminhos=filedialog.askopenfilenames(parent=self,title="Repetições do mesmo ensaio",
            filetypes=[("Medições do VNA","*.csv *.s1p *.s2p")])
        if not caminhos:
            return
        atuais={Path(d.attrs["caminho_local"]).resolve() for d in self.atuais if d.attrs.get("caminho_local")}
        def pronto(lote):
            entrada,erros=lote
            if entrada:
                if not self.atuais and self.canal.get()+"_dB" not in entrada[0]:
                    for c in CANAIS:
                        if all(c+"_dB" in d for d in entrada):
                            self.canal.set(c)
                            break
                self.atuais.extend(entrada)
                self._atualizar()
            if erros:
                self.estado.set(f"{len(entrada)} incluídas e {len(erros)} recusadas. "+erros[0][:200])
        self._executar(lambda:_lote(caminhos,atuais),pronto,"Lendo as medições…")

    def _incluir(self):
        if self.captura is None or any(d is self.captura for d in self.atuais):
            return
        try:
            _vetores(self.captura,self.canal.get())
        except (ValueError,TypeError) as e:
            self.estado.set(str(e))
            return
        self.atuais.append(self.captura)
        self._atualizar()

    def _remover(self):
        if self.busy:
            return
        sel=self.lista.selection()
        if not sel:
            self.estado.set("Selecione as linhas a remover da análise.")
            return
        for i in sorted(map(int,sel),reverse=True):
            self.atuais.pop(i)
        self._atualizar()

    def _limpar(self):
        self.atuais.clear()
        self._atualizar()

    def _calcular(self):
        dados = list(self.atuais)
        canal,k,comuns = self.canal.get(),self.fator.get(),self.comuns.get()
        self._invalidar()
        self._executar(lambda:analisar(dados,canal,k,comuns=comuns),self._mostrar,
                       "Conferindo arquivos, grades e condições…")

    def _mostrar(self,r):
        self.resultado = r
        self.ax,self.ax2 = _desenhar(self.fig,r)
        self._guia = [ax.axvline(r.frequencias[0]/1e6,color=APOIO,lw=.7,ls=":") for ax in (self.ax,self.ax2)]
        self._pendencias = np.flatnonzero(r.alertas.any(axis=0)|r.revisar)
        self.resumo.set(f"{r.canal}    ·    n = {r.n}    ·    {len(r.media)} frequências    ·    "
                        f"Maior uA {max(r.u):.4g} dB    ·    Frequências a revisar   {len(self._pendencias)}")
        for i in range(r.n):
            if r.alertas[i].any():
                self.lista.item(str(i),tags=("revisar",))
        self._detalhar()
        self.estado.set(" ".join(r.avisos) or "Confira a independência das leituras e as condições da bancada.")
        self._ler(int(np.argmax(r.u)))
        self._controles()

    def _ler(self,i):
        if self._indice==i:
            return
        self._indice = i
        r = self.resultado
        for v in self._guia:
            v.set_xdata([r.frequencias[i]/1e6]*2)
        ler = (f"{r.frequencias[i]/1e6:.7g} MHz    ·    média {r.media[i]:.5g} dB    ·    "
               f"s {r.desvio[i]:.4g} dB    ·    uA {r.u[i]:.4g} dB")
        if r.revisar[i]:
            ler+="    ·    MAD zero com divergência"
        j = np.flatnonzero(r.alertas[:,i])
        if len(j):
            ler+="    ·    Revisar "+", ".join(f"R{n+1}" for n in j[:8])
        self.leitura.set(ler)
        self.canvas.draw_idle()

    def _cursor(self,e):
        r = self.resultado
        if r is None or e.inaxes not in (self.ax,self.ax2) or e.xdata is None:
            return
        freq = e.xdata*1e6
        i = min(int(np.searchsorted(r.frequencias,freq)),len(r.media)-1)
        if i and abs(r.frequencias[i-1]-freq)<abs(r.frequencias[i]-freq):
            i-=1
        self._ler(i)

    def _proximo(self):
        if self.resultado is None or not len(self._pendencias):
            return
        pos = self._pendencias.searchsorted(self._indice,side="right")%len(self._pendencias)
        self._ler(self._pendencias[pos])

    def _salvar(self,csv):
        r=self.resultado
        if r is None:
            return
        ext = ".csv" if csv else ".png"
        caminho = filedialog.asksaveasfilename(parent=self,title="Repetibilidade",
                    initialfile="Repetibilidade_"+r.canal+ext,defaultextension=ext,
                    filetypes=[(ext[1:].upper(),"*"+ext)])
        if not caminho:
            return
        def pronto(_):
            self.estado.set(f"{Path(caminho).name} salvo. "+" ".join(r.avisos))
        if csv:
            self._executar(lambda:r.salvar_csv(caminho),pronto,"Salvando tabela…")
        else:
            try:
                salvar_grafico(r,caminho)
                pronto(None)
            except (OSError,ValueError) as e:
                self.estado.set(str(e))


def abrir(parent,tema,dados=None):
    """Abre uma janela independente. A curva fornecida é opcional."""
    return Repetibilidade(parent,tema,dados)
