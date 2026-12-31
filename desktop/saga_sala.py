"""Editor de sala 3D, traçado de raios e previsão vetorial de S21."""

from dataclasses import asdict, dataclass, field, replace
import numpy as np
import json
import math
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from saga_canvas import CanvasSaga as FigureCanvasTkAgg
from matplotlib.figure import Figure
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

from saga_medicao import _escrita_atomica
from saga_hfss import abrir_projeto, contorno
from saga_reflexoes import Modelo, MATERIAIS, material, simular


_C = 0.299792458  # metros por ns no vácuo, aproximação para o ar
_EPS = 1e-9
_LADOS = (("Parede X−", "Parede X+"), ("Parede Y−", "Parede Y+"), ("Piso", "Teto"))
_FUNDO = "#10171C"
_CIANO = "#87BFF2"
_VERDE = "#58D5AF"
_AMBAR = "#FFB963"
_CORAL = "#FF927F"
_SUAVE = "#A7B4B8"


def _vetor(v):
    if not isinstance(v, (tuple, list)) or len(v) != 3 or any(type(n) not in (float, int) for n in v):
        raise ValueError("Preencha X, Y e Z em metros.")
    if not all(math.isfinite(n) for n in v):
        raise ValueError("Cada coordenada deve ser um número finito.")
    return tuple(map(float, v))


def _numero(valor):
    try:
        return float(valor.strip().replace(",", "."))
    except ValueError:
        raise ValueError("Preencha todos os valores em metros. Use ponto ou vírgula decimal.") from None


def _texto(valor):
    if not isinstance(valor, str) or not 1 <= len(valor.strip()) <= 45 or not valor.isprintable():
        raise ValueError("Informe nome e material com até 45 caracteres cada.")
    return valor.strip()


def _soma(a, b):
    return tuple(x + y for x, y in zip(a, b))


def _arestas(poly):
    return zip(poly, poly[1:] + poly[:1])


def _distancia(p, a, b):
    # Distância assinada, positiva à esquerda da reta orientada a → b.
    dx, dy = b[0]-a[0], b[1]-a[1]
    return ((p[1]-a[1])*dx-(p[0]-a[0])*dy)/math.hypot(dx,dy)


def _dentro(p, poly):
    """1 para interior, 0 para fronteira, −1 para exterior em planta."""
    interno = False
    for a,b in _arestas(poly):
        d = _distancia(p,a,b)
        if abs(d)<=_EPS and all(min(u,v)-_EPS <= x <= max(u,v)+_EPS for x,u,v in zip(p,a,b)):
            return 0
        if (a[1]>p[1]) != (b[1]>p[1]) and ((d>0) == (b[1]>a[1])):
            interno = not interno
    return 1 if interno else -1


def _cruzam(a, b, c, d):
    if any(min(x,y)>max(u,v)+_EPS or min(u,v)>max(x,y)+_EPS for x,y,u,v in zip(a,b,c,d)):
        return False
    for p,q,r,s in ((a,b,c,d),(c,d,a,b)):
        x,y = _distancia(p,r,s), _distancia(q,r,s)
        if min(x,y)>_EPS or max(x,y)<-_EPS:
            return False
    return True


def _formas_sobrepostas(p, q):
    """Procura sobreposição de área por faixas horizontais entre eventos.

    Basta uma varredura por faixa, pois a ordem das arestas pode mudar
    apenas na ordenada de um vértice ou de um cruzamento.
    """
    ys = {pt[1] for pt in (*p,*q)}
    for a,b in _arestas(p):
        for c,d in _arestas(q):
            if _cruzam(a,b,c,d):
                va,vb = _distancia(a,c,d), _distancia(b,c,d)
                if va*vb < 0:
                    ys.add(a[1]+(b[1]-a[1])*va/(va-vb))

    def cortes(poly, y):
        xs = sorted(a[0]+(b[0]-a[0])*(y-a[1])/(b[1]-a[1]) for a,b in _arestas(poly)
                    if (a[1]>y)!=(b[1]>y))
        return list(zip(xs[::2],xs[1::2]))

    ys = sorted(ys)
    for v,w in zip(ys,ys[1:]):
        if w-v>_EPS:
            y = (v+w)/2
            xp,xq = cortes(p,y),cortes(q,y)
            if any(min(b,d)-max(a,c)>_EPS for a,b in xp for c,d in xq):
                return True
    return False


def normalizar(perfil, rotacao=0):
    """Retorna o perfil unitário e as dimensões após uma rotação em XY."""
    if not math.isfinite(rotacao):
        raise ValueError("Use um ângulo finito.")
    r = math.radians(rotacao % 360)
    c,s = math.cos(r),math.sin(r)
    pts = [(c*x-s*y,s*x+c*y) for x,y in contorno(perfil)]
    x,y = [min(col) for col in zip(*pts)]
    l,h = max(p[0] for p in pts)-x, max(p[1] for p in pts)-y
    if min(l,h) <= _EPS:
        raise ValueError("O perfil precisa ter largura e comprimento.")
    return tuple(((px-x)/l,(py-y)/h) for px,py in pts), (l,h)


@dataclass(frozen=True)
class Objeto:
    """Prisma vertical de planta simples, perfil XY em frações da caixa envolvente."""
    nome: str
    material: str
    canto: tuple
    tamanho: tuple
    perfil: tuple = ()

    def __post_init__(self):
        object.__setattr__(self, "nome", _texto(self.nome))
        object.__setattr__(self, "material", _texto(self.material))
        object.__setattr__(self, "canto", _vetor(self.canto))
        object.__setattr__(self, "tamanho", _vetor(self.tamanho))
        if min(self.canto) < 0 or min(self.tamanho) <= _EPS:
            raise ValueError("Use coordenadas não negativas e dimensões positivas.")
        if not isinstance(self.perfil, (tuple,list)):
            raise ValueError("Confira o perfil do prisma.")
        perfil = contorno(self.perfil) if self.perfil else ()
        if perfil:
            if any(min(col)!=0. or max(col)!=1. for col in zip(*perfil)):
                raise ValueError("O perfil deve ocupar o intervalo de 0 a 1 em X e Y.")
            if sum(a[0]*b[1]-a[1]*b[0] for a,b in _arestas(perfil))<0:
                perfil = perfil[::-1]
        object.__setattr__(self,"perfil",perfil)
        if not all(math.isfinite(f) for f in self.fim):
            raise ValueError("Confira os limites do objeto.")
        if any(math.dist(a,b) <= _EPS for a,b in _arestas(self.planta)):
            raise ValueError("Alguma aresta do objeto é pequena demais.")

    @property
    def planta(self):
        x,y,_ = self.canto
        l,h,_ = self.tamanho
        perfil = self.perfil or ((0,0),(1,0),(1,1),(0,1))
        return tuple((x+l*u,y+h*v) for u,v in perfil)

    @property
    def fim(self):
        return _soma(self.canto, self.tamanho)

    def faces(self):
        lo, hi = self.canto[2], self.fim[2]
        planta = self.planta
        for z in (lo,hi):
            yield [(*p,z) for p in planta]
        for a,b in _arestas(planta):
            yield [(*a,lo),(*b,lo),(*b,hi),(*a,hi)]


@dataclass(frozen=True)
class Sala:
    """Dimensões e centros das antenas. A origem é o canto inferior X− e Y−."""
    dimensoes: tuple
    tx: tuple
    rx: tuple
    objetos: tuple = ()
    modelo: Modelo = Modelo()

    def __post_init__(self):
        for campo in ("dimensoes", "tx", "rx"):
            object.__setattr__(self, campo, _vetor(getattr(self, campo)))
        object.__setattr__(self, "objetos", tuple(self.objetos))
        if not isinstance(self.modelo, Modelo):
            raise ValueError("Confira os parâmetros da simulação.")
        if not all(isinstance(obj,Objeto) for obj in self.objetos):
            raise ValueError("Confira os objetos da sala.")
        if min(self.dimensoes) <= _EPS or not math.isfinite(math.hypot(*self.dimensoes) / _C):
            raise ValueError("Verifique as três dimensões da sala.")
        for nome, p in (("TX", self.tx), ("RX", self.rx)):
            if not all(_EPS < v < d - _EPS for v, d in zip(p, self.dimensoes)):
                raise ValueError(f"Posicione o centro de {nome} dentro da sala, sem tocar as paredes.")
        if math.dist(self.tx, self.rx) <= _EPS:
            raise ValueError("Os centros de TX e RX devem ocupar posições diferentes.")
        for i, obj in enumerate(self.objetos):
            if any(f > d + _EPS for f, d in zip(obj.fim, self.dimensoes)):
                raise ValueError(f"O objeto {obj.nome} ultrapassa os limites da sala.")
            for p in (self.tx, self.rx):
                if obj.canto[2]-_EPS <= p[2] <= obj.fim[2]+_EPS and _dentro(p[:2],obj.planta)>=0:
                    raise ValueError(f"O objeto {obj.nome} coincide com uma antena.")
            for outro in self.objetos[:i]:
                if obj.nome.casefold() == outro.nome.casefold():
                    raise ValueError("Use nomes distintos para os objetos.")
                if all(min(b, d) - max(a, c) > _EPS for a, b, c, d in
                       zip(obj.canto, obj.fim, outro.canto, outro.fim)):
                    if _formas_sobrepostas(obj.planta,outro.planta):
                        raise ValueError(f"Os objetos {obj.nome} e {outro.nome} se sobrepõem.")


@dataclass(frozen=True)
class Trajeto:
    nome: str
    pontos: tuple
    interceptado_por: tuple
    material: str = field(default="", compare=False)

    @property
    def comprimento_m(self):
        return sum(math.dist(a, b) for a, b in zip(self.pontos, self.pontos[1:]))

    @property
    def tempo_ns(self):
        return self.comprimento_m / _C


def exemplo():
    return Sala((3, 3, 5), (.5, 2, 1.2), (2.5, 2, 1.2),
                (Objeto("Bloco central", "Madeira", (1.15, 1.65, 0), (.7, .7, .65)),))


def _intersecta(a, b, caixa, proprio=False):
    """Recorta contra a envolvente e testa a planta, inclusive suas concavidades."""
    inicio, fim = 0., 1.
    if proprio:
        # Ignore só o ponto de incidência. Outra face do mesmo objeto pode
        # interceptar o raio quando a planta tem reentrâncias.
        if not caixa.perfil:
            return False
        inicio = min(.25, 32*_EPS/math.dist(a,b))
    z0,z1 = inicio,fim
    for k,(x, y, lo, hi) in enumerate(zip(a, b, caixa.canto, caixa.fim)):
        if abs(y-x) <= _EPS:
            if x < lo - _EPS or x > hi + _EPS:
                return False
            continue
        u, v = (lo-x)/(y-x), (hi-x)/(y-x)
        inicio, fim = max(inicio,min(u,v)), min(fim,max(u,v))
        if inicio > fim + _EPS:
            return False
        if k == 2:
            z0,z1 = max(z0,min(u,v)), min(z1,max(u,v))
    if not caixa.perfil:
        return True
    if z1<z0:
        return False
    poly = caixa.planta
    p,q = [tuple(x+(y-x)*u for x,y in zip(a[:2],b[:2])) for u in (z0,z1)]
    if _dentro(p,poly) >= 0 or _dentro(q,poly) >= 0:
        return True
    return math.dist(p,q)>_EPS and any(_cruzam(p,q,r,s) for r,s in _arestas(poly))


def _reflexoes_prisma(obj, tx, rx):
    """Método de imagem em planos verticais ou horizontais finitos."""
    poly = obj.planta
    lo,hi = obj.canto[2], obj.fim[2]
    for z,sinal in ((lo,-1),(hi,1)):
        a,b = (tx[2]-z)*sinal, (rx[2]-z)*sinal
        if min(a,b) > _EPS:
            q = tuple(tx[k]+a/(a+b)*(rx[k]-tx[k]) for k in range(2))
            if _dentro(q,poly) == 1:
                yield "Z+" if sinal>0 else "Z−", (*q,z)
    for i,(p,r) in enumerate(_arestas(poly),1):
        a,b = -_distancia(tx,p,r), -_distancia(rx,p,r)
        if min(a,b)<=_EPS:
            continue
        l = math.dist(p,r)
        dx,dy = (r[0]-p[0])/l, (r[1]-p[1])/l
        # A projeção tangencial da fonte imagem não se altera.
        u = a/(a+b)
        x,y,z = (x+(y-x)*u for x,y in zip(tx,rx))
        v = (x-p[0])*dx + (y-p[1])*dy
        if _EPS<v<l-_EPS and lo+_EPS<z<hi-_EPS:
            yield f"Face {i}", (p[0]+v*dx, p[1]+v*dy, z)


def previsao_gate(sala):
    direto,*ecos = trajetos(sala)
    if direto.interceptado_por:
        raise ValueError("Percurso direto obstruído por "+", ".join(direto.interceptado_por)+". Revise a posição das antenas.")
    livres = tuple((e.nome, e.tempo_ns-direto.tempo_ns) for e in ecos if not e.interceptado_por)
    if not livres:
        raise ValueError("Sem reflexões livres de primeira ordem. Confira a janela manualmente.")
    return livres


def trajetos(sala):
    """Percurso direto e candidatos especulares ordenados por atraso."""
    tx, rx = sala.tx, sala.rx

    def criar(nome, pontos, refletor=None):
        # Nos prismas, oriente os dois segmentos a partir do ponto de reflexão.
        pares = ((pontos[1],tx),(pontos[1],rx)) if len(pontos)==3 else ((tx,rx),)
        obstaculos = tuple(obj.nome for obj in sala.objetos
                          if any(_intersecta(a,b,obj,obj is refletor) for a,b in pares))
        return Trajeto(nome,pontos,obstaculos,refletor.material if refletor else "")

    ecos = []
    for obj in (None, *sala.objetos):
        if obj and obj.perfil:
            for face, q in _reflexoes_prisma(obj, tx, rx):
                ecos.append(criar(f"{obj.nome} · {face}",(tx,q,rx),obj))
            continue
        minimo, maximo = (obj.canto, obj.fim) if obj else ((0.,) * 3, sala.dimensoes)
        for k, nomes in enumerate(_LADOS):
            for lado, plano in enumerate((minimo[k], maximo[k])):
                sinal = (1 if lado else -1) if obj else (-1 if lado else 1)
                a, b = (tx[k] - plano) * sinal, (rx[k] - plano) * sinal
                if min(a, b) <= _EPS:
                    continue
                # A interseção do raio TX espelhado → RX com o plano tem
                # parâmetro a/(a+b), com a e b distâncias normais positivas.
                u = a / (a+b)
                q = tuple(plano if i == k else tx[i] + u * (rx[i] - tx[i]) for i in range(3))
                if any(not minimo[i] + _EPS < q[i] < maximo[i] - _EPS for i in range(3) if i != k):
                    continue
                nome = nomes[lado]
                if obj:
                    nome = f"{obj.nome} · {'XYZ'[k]}{'+' if lado else '−'}"
                ecos.append(criar(nome, (tx, q, rx), obj))
    return (criar("Direto", (tx, rx)), *sorted(ecos, key=lambda p: p.tempo_ns))


def salvar_sala(caminho, sala):
    with _escrita_atomica(Path(caminho), encoding="utf-8") as f:
        json.dump({"formato": "SAGA-Sala-2", "metros": asdict(sala)}, f,
                  indent=2, ensure_ascii=False, allow_nan=False)


def carregar_sala(caminho):
    try:
        cena = json.loads(Path(caminho).read_text(encoding="utf-8-sig"))
        if cena["formato"] not in ("SAGA-Sala-1","SAGA-Sala-2"):
            raise ValueError("Formato de sala incompatível.")
        d = cena["metros"]
        return Sala(d["dimensoes"], d["tx"], d["rx"], tuple(Objeto(**obj) for obj in d["objetos"]),
                    Modelo(**d.get("modelo",{})))
    except (KeyError, TypeError, OverflowError, RecursionError, json.JSONDecodeError) as erro:
        raise ValueError("Confira o arquivo JSON da sala do SAGA.") from erro


def _vetores(pai, linhas):
    pai.columnconfigure((1, 2, 3), weight=1)
    for i, rotulo in enumerate("XYZ", 1):
        ttk.Label(pai, text=rotulo, foreground=_CIANO).grid(row=0, column=i)
    saida = []
    for linha, (nome, pos) in enumerate(linhas, 1):
        ttk.Label(pai, text=nome).grid(row=linha, column=0, sticky="w", padx=(0, 5))
        campos = []
        for i, n in enumerate(pos, 1):
            var = tk.StringVar(pai, value=str(n).removesuffix(".0").replace(".", ","))
            ttk.Entry(pai, textvariable=var, width=7, style="White.TEntry").grid(
                row=linha, column=i, padx=2, pady=2, sticky="ew")
            campos.append(var)
        saida.append(tuple(campos))
    return tuple(saida)


def _ler_campos(campos):
    return tuple(tuple(_numero(v.get()) for v in linha) for linha in campos)


def _faces(minimo, maximo):
    for eixo in range(3):
        for plano in (minimo[eixo], maximo[eixo]):
            face = []
            for a, b in ((0, 0), (1, 0), (1, 1), (0, 1)):
                p = [plano] * 3
                for j, t in zip(((eixo+1) % 3, (eixo+2) % 3), (a, b)):
                    p[j] = (minimo, maximo)[t][j]
                face.append(p)
            yield face


def _fmt(v):
    return f"{v:.3f}".replace(".", ",")


def _mapa(ax, sala, raio=None, objeto=None, mini=False):
    ax.clear()
    ax.set_facecolor("#182127")
    ax.set_aspect("equal",adjustable="box")
    ax.set_axisbelow(True)
    for b in ax.spines.values():
        b.set_color("#52636C")
    dx,dy,_ = sala.dimensoes
    ax.set_xlim(0,dx)
    ax.set_ylim(0,dy)
    if mini:
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_title("PLANTA  XY",fontsize=8,color=_SUAVE,loc="left",pad=9)
        ax.set_xlabel(f"{dx:g} × {dy:g} m",fontsize=8,color=_SUAVE,labelpad=6)
    else:
        ax.tick_params(colors=_SUAVE,labelsize=9)
        ax.set_xlabel("X  (m)",fontsize=9,color=_SUAVE)
        ax.set_ylabel("Y  (m)",fontsize=9,color=_SUAVE)
        ax.grid(color="#344149",lw=.65)
    for obj in sala.objetos:
        ativo = objeto==obj.nome
        ax.fill(*zip(*obj.planta),facecolor="#365A62" if ativo else "#344149",
                edgecolor=_CIANO if ativo else "#7E96A0",lw=1.5 if ativo else .9)
        if not mini:
            x,y,z = obj.canto
            l,h,_ = obj.tamanho
            ax.text(x+l/2,y+h/2,obj.nome[:18],color=_SUAVE,fontsize=8,
                    ha="center",va="center",clip_on=True,parse_math=False)
    cor = _CORAL if raio and raio.interceptado_por else _AMBAR
    ax.plot(*zip(sala.tx[:2],sala.rx[:2]),color=_CORAL if raio and len(raio.pontos)==2 and raio.interceptado_por else _VERDE,
            ls="--",lw=1.25)
    if raio and len(raio.pontos)==3:
        ax.plot(*zip(*(p[:2] for p in raio.pontos)),marker="o",markevery=[1],ms=3.5,color=cor,lw=1.4)
    for nome,p,c in (("TX",sala.tx,_VERDE),("RX",sala.rx,_AMBAR)):
        ax.plot(*p[:2],marker="o",ms=5 if mini else 8,mec=_FUNDO,color=c,clip_on=False)
        if not mini:
            ax.annotate(nome,p[:2],xytext=(0,-16 if p[1]>.85*dy else 10),textcoords="offset points",
                        va="center",ha="center",color=c,fontsize=9,weight="bold")


def reposicionar(sala, indice, x, y):
    """−2 é TX, −1 é RX e valores não negativos selecionam o objeto."""
    if indice in (-2,-1):
        chave = "tx" if indice==-2 else "rx"
        return replace(sala,**{chave:(x,y,getattr(sala,chave)[2])})
    if not 0<=indice<len(sala.objetos):
        raise ValueError("Escolha um elemento da sala.")
    lista = list(sala.objetos)
    obj = lista[indice]
    lista[indice] = replace(obj,canto=(x,y,obj.canto[2]))
    return replace(sala,objetos=lista)


class Planta(tk.Toplevel):
    def __init__(self,aba):
        super().__init__(aba)
        self.aba = aba
        self.sala = aba._sala
        self.title("SAGA  ·  Posições em planta")
        self.transient(aba.winfo_toplevel())
        self.columnconfigure(0,weight=1)
        self.rowconfigure(1,weight=1)
        self.geometry(f"{min(740,self.winfo_screenwidth()-50)}x{min(602,self.winfo_screenheight()-90)}")
        self.configure(bg=_FUNDO)
        self.arrasto = None
        self.espacar = tk.BooleanVar(self)
        self.aviso = tk.StringVar(self,"Arraste TX, RX ou um objeto. A altura de cada elemento permanece fixa.")
        topo = ttk.Frame(self,padding=12)
        topo.grid(row=0,column=0,sticky="ew")
        valores = ("TX","RX",*(f"{i+1} · {o.nome}" for i,o in enumerate(self.sala.objetos)))
        self.alvo = ttk.Combobox(topo,state="readonly",values=valores,width=27)
        self.alvo.current(0)
        self.alvo.pack(side="left")
        self.alvo.bind("<<ComboboxSelected>>",lambda e:self._mostrar())
        ttk.Checkbutton(topo,text="Ajustar a cada 5 cm",variable=self.espacar).pack(side="right")
        self.fig = Figure(figsize=(5,3),dpi=100,facecolor=_FUNDO)
        self.ax = self.fig.add_axes((.12,.14,.79,.82))
        self.canvas = FigureCanvasTkAgg(self.fig,master=self)
        self.canvas.get_tk_widget().grid(row=1,column=0,sticky="nsew")
        self.canvas.mpl_connect("button_press_event",self._inicio)
        self.canvas.mpl_connect("motion_notify_event",self._mover)
        self.canvas.mpl_connect("button_release_event",self._soltar)
        ttk.Label(self,textvariable=self.aviso,wraplength=560,foreground=_AMBAR).grid(
            row=2,column=0,sticky="w",padx=12,pady=5)
        fim = ttk.Frame(self,padding=(12,4,12,12))
        fim.grid(row=3,column=0,sticky="ew")
        ttk.Button(fim,text="Cancelar",command=self.destroy).pack(side="left")
        ttk.Button(fim,text="Aplicar posições",style="BotaoAcento.TButton",command=self._usar).pack(side="right")
        self.bind("<Escape>",lambda e:self.destroy())
        self._mostrar()
        self.grab_set()

    def _mostrar(self):
        i = self.alvo.current()-2
        _mapa(self.ax,self.sala,objeto=self.sala.objetos[i].nome if i>=0 else None)
        self.canvas.draw_idle()

    def _inicio(self,e):
        if e.inaxes is not self.ax or e.button!=1:
            return
        p = e.xdata,e.ydata
        opcoes = []
        for i,centro in ((-2,self.sala.tx),(-1,self.sala.rx)):
            if math.dist(self.ax.transData.transform(centro[:2]),(e.x,e.y))<=12:
                opcoes.append(i)
        opcoes.extend(i for i,o in enumerate(self.sala.objetos) if _dentro(p,o.planta)>=0)
        if not opcoes:
            self.aviso.set("Pressione sobre TX, RX ou um objeto e arraste até a nova posição.")
            return
        i = self.alvo.current()-2
        if i not in opcoes:
            i = opcoes[0]
            self.alvo.current(i+2)
        origem = self.sala.objetos[i].canto if i>=0 else (self.sala.tx,self.sala.rx)[i]
        self.arrasto = i,origem[0]-p[0],origem[1]-p[1]
        self._mostrar()

    def _mover(self,e):
        if not self.arrasto or e.inaxes is not self.ax:
            return
        i,dx,dy = self.arrasto
        x,y = e.xdata+dx,e.ydata+dy
        if self.espacar.get():
            x,y = round(x*20)/20,round(y*20)/20
        try:
            self.sala = reposicionar(self.sala,i,x,y)
        except ValueError as erro:
            self.aviso.set(str(erro)+" Última posição válida mantida.")
            return
        self.aviso.set(f"{self.alvo.get()}    ·    X  {x:.3f} m    ·    Y  {y:.3f} m")
        self._mostrar()

    def _soltar(self,e):
        self.arrasto = None

    def _usar(self):
        self.aba._apresentar(self.sala)
        self.destroy()


class AbaAmbiente(tk.Frame):
    def __init__(self, parent, tema, *, enviar=None):
        super().__init__(parent)
        self.configure(bg=tema["fundo"])
        self.columnconfigure(1, weight=1)
        self.rowconfigure(1, weight=1)
        self._sala = self._gravada = exemplo()
        self.para_analise = enviar
        self._tracos = []
        self._pendente = False
        self._todos = tk.BooleanVar(self, False)
        self._aviso = tk.StringVar(self)
        self._titulo = tk.StringVar(self)
        self._detalhe = tk.StringVar(self)
        self._cabecalho()
        self._ajustes(tema)
        self._grafico()
        self._apresentar(self._sala)
        def confirmar(e):
            if str(e.widget).startswith(str(self)+".") and e.widget.winfo_toplevel()==self.winfo_toplevel():
                self._atualizar()
        self.winfo_toplevel().bind("<Return>",confirmar,add="+")

    def percursos_gate(self):
        """Recalcula os percursos com os campos atuais, sem salvar alterações."""
        return previsao_gate(Sala(*_ler_campos(self._campos), self._sala.objetos, self._sala.modelo))

    def geometria_enlace(self):
        """Distância direta 3D e alturas TX e RX em metros, incluindo os campos editados."""
        sala = Sala(*_ler_campos(self._campos), self._sala.objetos, self._sala.modelo)
        return math.dist(sala.tx, sala.rx), sala.tx[2], sala.rx[2]

    def resumo_visual(self):
        n=len(self._sala.objetos)
        s=" · Edite e atualize" if self._pendente else ""
        return dict(texto=f"Direto {self._trajetos[0].tempo_ns:.2f} ns · {n} objeto{'s' if n!=1 else ''}{s}",ativo=not self._pendente)

    def _cabecalho(self):
        topo = ttk.Frame(self, padding=(13, 8))
        topo.grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Label(topo, text="Enlace na sala", font=("Segoe UI", 14, "bold"), foreground="#EFF2ED").pack(side="left")
        ttk.Label(topo, text="Raios de 1ª ordem", foreground=_SUAVE).pack(side="left", padx=14)
        ttk.Button(topo,text="Simular S21…",command=self._simular,
                   style="BotaoAcento.TButton").pack(side="right", padx=(9,0))
        for texto, acao in (("Salvar sala…", self._salvar), ("Abrir…", self._abrir), ("Exemplo", self._exemplo)):
            ttk.Button(topo, text=texto, command=acao).pack(side="right", padx=3)
        ttk.Label(self, textvariable=self._aviso, wraplength=780, foreground=_AMBAR).grid(
            row=2, column=0, columnspan=2, padx=13, pady=(5, 8), sticky="w")

    def _ajustes(self, tema):
        bloco = ttk.Frame(self, padding=(10, 0, 0, 0))
        bloco.grid(row=1, column=0, sticky="ns")
        rolo = tk.Canvas(bloco, width=315, highlightthickness=0, bg=tema["fundo"])
        sb = ttk.Scrollbar(bloco, command=rolo.yview)
        rolo.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        rolo.pack(fill="both", expand=True)
        painel = ttk.Frame(rolo, padding=(0, 0, 6, 0))
        item = rolo.create_window(0, 0, window=painel, anchor="nw")

        def ajustar(_):
            w = max(313, painel.winfo_reqwidth())
            rolo.configure(width=w)
            rolo.itemconfigure(item, width=w)
            rolo.configure(scrollregion=rolo.bbox("all"))

        def rolar(e):
            if str(e.widget).startswith(str(painel)) and e.widget != self._lista:
                rolo.yview_scroll(-int(e.delta/120), "units")

        painel.bind("<Configure>", ajustar)
        self.winfo_toplevel().bind("<MouseWheel>", rolar, add="+")
        dimensoes = ttk.LabelFrame(painel, text="Montagem em metros", style="Card.TLabelframe", padding=8)
        dimensoes.pack(fill="x", pady=(0, 9))
        ttk.Label(dimensoes, text="Origem no canto do piso. X é a largura, Y o comprimento e Z a altura.",
                  wraplength=272, foreground=_SUAVE).pack(anchor="w")
        dados = ttk.Frame(dimensoes)
        dados.pack(fill="x", pady=4)
        sala = self._sala
        self._campos = _vetores(dados, (("Sala", sala.dimensoes), ("TX", sala.tx), ("RX", sala.rx)))
        for linha in self._campos:
            for v in linha:
                v.trace_add("write", self._mudou)
        ttk.Button(dimensoes, text="Atualizar percursos", command=self._atualizar,
                   style="BotaoAcento.TButton").pack(fill="x", pady=(4, 0))
        caixas = ttk.LabelFrame(painel, text="Objetos da sala", style="Card.TLabelframe", padding=8)
        caixas.pack(fill="x", pady=(0, 9))
        quadro = ttk.Frame(caixas)
        quadro.pack(fill="x")
        self._lista = ttk.Treeview(quadro, columns=("nome", "material"), show="headings", height=4, selectmode="browse")
        for c, w in (("nome", 125), ("material", 110)):
            self._lista.heading(c, text=c.capitalize())
            self._lista.column(c, width=w, minwidth=40)
        barra = ttk.Scrollbar(quadro, command=self._lista.yview)
        barra.pack(side="right", fill="y")
        self._lista.configure(yscrollcommand=barra.set)
        self._lista.pack(fill="x", expand=True)
        self._lista.bind("<Double-Button-1>", lambda _: self._objeto(True))
        acoes = ttk.Frame(caixas)
        acoes.pack(fill="x", pady=(6, 0))
        for texto, acao in (("+ Novo", self._objeto), ("Editar", lambda: self._objeto(True)), ("Remover", self._remover)):
            ttk.Button(acoes, text=texto, command=acao, width=7).pack(side="left", expand=True, fill="x", padx=1)
        ttk.Label(caixas, text="Use Novo para caixas, prismas ou contornos do CAD. Dê dois cliques para editar o material.",
                  wraplength=270, foreground=_SUAVE).pack(anchor="w", pady=(8, 0))
        ttk.Label(painel, text="Leitura dos raios", foreground=_CIANO, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        ttk.Label(painel, text="Clique num percurso para localizar sua reflexão. Δt é o atraso extra sobre a linha direta. "
                  "O traço coral indica uma obstrução. Esse raio fica fora da soma de S21.\n\n"
                  "O modelo considera ar e superfícies lisas. Compare os atrasos com os picos do Time Gate. "
                  "Cabos, difração e múltiplas reflexões podem alterar a medição.",
                  wraplength=282, justify="left", foreground=_SUAVE).pack(anchor="w", pady=4)

    def _grafico(self):
        area = ttk.Frame(self, padding=(9, 0, 10, 0))
        area.grid(row=1, column=1, sticky="nsew")
        area.columnconfigure(0, weight=1)
        area.rowconfigure(2, weight=1)
        controles = ttk.Frame(area)
        controles.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        for texto, el, az in (("Perspectiva", 23, -54), ("Planta", 90, -90), ("Frente", 0, -90)):
            ttk.Button(controles, text=texto, style="VNA.TButton",
                       command=lambda e=el, a=az: self._vista(e, a)).pack(side="left", padx=2)
        ttk.Button(controles,text="Editar planta…",style="VNA.TButton",command=self._editar_planta).pack(side="left",padx=2)
        ttk.Checkbutton(controles, text="Todos os raios", variable=self._todos,
                        command=self._destacar).pack(side="left", padx=7)
        ttk.Label(area, textvariable=self._titulo, foreground=_VERDE, font=("Segoe UI", 10, "bold")).grid(
            row=1, column=0, sticky="w", pady=(0, 4))
        self._fig = Figure(figsize=(4, 3), dpi=100, facecolor=_FUNDO)
        self._ax = self._fig.add_axes((0, 0, 1, 1), projection="3d", facecolor=_FUNDO)
        self._ax.view_init(elev=23, azim=-54)
        self._mapa = self._fig.add_axes((.77,.21,.205,.58),visible=False)
        self._mapa.set_navigate(False)
        self._canvas = FigureCanvasTkAgg(self._fig, master=area)
        self._canvas.get_tk_widget().grid(row=2, column=0, sticky="nsew")
        self._canvas.mpl_connect("scroll_event", self._zoom)
        self._legenda = [self._fig.text(.025, y, "", color=cor, fontsize=9, va="top",
                                        parse_math=False, visible=False)
                         for y, cor in ((.92, _SUAVE), (.81, _CIANO), (.71, _AMBAR),
                                        (.42, _SUAVE), (.31, _VERDE), (.21, _AMBAR))]
        self._canvas.mpl_connect("resize_event", self._ajustar_legenda)
        ttk.Label(area, text="Arraste para girar    ·    Roda para ampliar    ·    Selecione um raio na tabela",
                  foreground=_SUAVE, wraplength=620).grid(row=3, column=0, sticky="w", pady=4)
        quadro = ttk.Frame(area)
        quadro.grid(row=4, column=0, sticky="ew")
        self._tabela = ttk.Treeview(quadro, columns=("c", "m", "ns", "dt","estado"), show="headings", height=5,
                                    selectmode="browse")
        for c, titulo, w in (("c", "Percurso", 155), ("m", "Dist. (m)", 82), ("ns", "t (ns)", 78), ("dt", "Δt (ns)", 78), ("estado", "Superfície", 126)):
            self._tabela.heading(c, text=titulo)
            self._tabela.column(c, width=w, minwidth=55, anchor="w" if c == "c" else "e")
        barra = ttk.Scrollbar(quadro, command=self._tabela.yview)
        barra.pack(side="right", fill="y")
        self._tabela.configure(yscrollcommand=barra.set)
        self._tabela.pack(side="left", fill="x", expand=True)
        self._tabela.tag_configure("direto", foreground=_VERDE)
        self._tabela.tag_configure("interceptado", foreground=_CORAL)
        self._tabela.bind("<<TreeviewSelect>>", self._destacar)
        ttk.Label(area, textvariable=self._detalhe, foreground=_AMBAR, wraplength=585).grid(
            row=5, column=0, sticky="w", pady=(4, 0))

    def _ajustar_legenda(self, evento):
        # Em janelas largas, use a margem livre fora do quadrado do Axes3D.
        espaco = (evento.width-evento.height)/2
        lateral = espaco>177 and evento.height>=198
        for rotulo in self._legenda:
            rotulo.set_visible(lateral)
        if lateral:
            self._mapa.set_position((1-(espaco-12)/evento.width,.215,(espaco-36)/evento.width,.57))
        self._mapa.set_visible(lateral)

    def _vista(self, el, az):
        self._ax.set_proj_type("ortho" if el == 90 or el == 0 else "persp")
        self._ax.view_init(elev=el, azim=az)
        self._limites()
        self._canvas.draw_idle()

    def _limites(self):
        ax = self._ax
        dims = self._sala.dimensoes
        ax.set_box_aspect(dims, zoom=1.02)
        for d, escala in zip(dims, (ax.set_xlim, ax.set_ylim, ax.set_zlim)):
            escala(-.04*d, d*1.04)

    def _zoom(self, e):
        if e.inaxes is not self._ax:
            return
        ax = self._ax
        fator = .82 if e.step > 0 else 1/.82
        for obter, aplicar, d in zip((ax.get_xlim, ax.get_ylim, ax.get_zlim),
                                    (ax.set_xlim, ax.set_ylim, ax.set_zlim), self._sala.dimensoes):
            lo, hi = obter()
            meio = (lo + hi) / 2
            raio = min(d * 2, max(d * .05, (hi-lo)*fator/2))
            aplicar(meio-raio, meio+raio)
        self._canvas.draw_idle()

    def _desenhar(self):
        sala = self._sala
        ax = self._ax
        vista = ax.elev, ax.azim
        ax.clear()
        ax.view_init(*vista)
        ax.set_axis_off()
        self._limites()
        ax.computed_zorder = False
        dx, dy, dz = sala.dimensoes
        piso = [[(0,0,0),(dx,0,0),(dx,dy,0),(0,dy,0)]]
        ax.add_collection3d(Poly3DCollection(piso, facecolors="#182127", edgecolors="none", zorder=-1))
        for face in _faces((0, 0, 0), sala.dimensoes):
            ax.plot(*zip(*(face + [face[0]])), lw=.85, color="#52636C", zorder=1)
        for i in range(1, 8):
            ax.plot((0, dx), [dy*i/8]*2, (0, 0), color="#344149", lw=.75, zorder=0)
            ax.plot([dx*i/8]*2, (0, dy), (0, 0), color="#344149", lw=.75, zorder=0)
        for x, y, z, nome in ((dx, 0, 0, "X"), (0, dy, 0, "Y"), (0, 0, dz, "Z")):
            ax.text(x, y, z, " "+nome, color=_SUAVE, fontsize=9, zorder=8)
        for obj in sala.objetos:
            col = Poly3DCollection(list(obj.faces()), facecolors="#57788B", alpha=.34,
                                   edgecolors="#ACCDDC", linewidths=.85, zorder=2)
            ax.add_collection3d(col)
        # Os tripés são símbolos gráficos. Não introduzem novos refletores.
        escala = min(dx,dy,dz)
        for (x, y, z), rotulo, cor in ((sala.tx, "TX", _VERDE), (sala.rx, "RX", _AMBAR)):
            r = min(escala*.055,x,y,dx-x,dy-y,z*.24)
            for ang in (0,2*math.pi/3,4*math.pi/3):
                ax.plot([x,x+r*math.cos(ang)],[y,y+r*math.sin(ang)],[z*.45,0],
                        lw=1.4,color=cor,alpha=.8,zorder=3)
            ax.plot([x,x],[y,y],[z*.45,z],lw=1.85,color=cor,zorder=4)
            ax.scatter([x],[y],[z],s=50,color=cor,edgecolors=_FUNDO,zorder=7)
            ax.text(x,y,z,"   "+rotulo,color=cor,fontsize=10,weight="bold",zorder=8)
        self._tracos = []
        for p in self._trajetos:
            linha, = ax.plot(*zip(*p.pontos), zorder=5, ls="--" if p.interceptado_por else "-")
            self._tracos.append(linha)
        self._destacar()

    def _destacar(self, _evento=None):
        sel = self._tabela.selection()
        if not sel or not self._tracos:
            return
        ativo = int(sel[0])
        for i, (p, linha) in enumerate(zip(self._trajetos, self._tracos)):
            linha.set_visible(i in (0, ativo) or self._todos.get())
            linha.set_alpha(1 if i in (0, ativo) else .45)
            linha.set_linewidth(2.4 if i == ativo else 1.7 if i == 0 else .9)
            linha.set_color(_CORAL if p.interceptado_por else _VERDE if i == 0 else _AMBAR if i == ativo else _SUAVE)
            linha.set_marker("o" if i == ativo and i > 0 else "")
            linha.set_markevery([1])
        p = self._trajetos[ativo]
        t0 = self._trajetos[0].tempo_ns
        frases = ("Altura das antenas", f"TX     {_fmt(self._sala.tx[2])} m", f"RX     {_fmt(self._sala.rx[2])} m",
                  "Tempo de percurso", f"Direto     {_fmt(t0)} ns", f"Δt     {_fmt(p.tempo_ns - t0)} ns")
        for rotulo, frase in zip(self._legenda, frases):
            rotulo.set_text(frase)
        self._legenda[1].set_color(_VERDE)
        self._legenda[4].set_color(self._tracos[0].get_color())
        self._legenda[5].set_color(self._tracos[ativo].get_color())
        detalhe = p.nome
        if len(p.pontos) == 3:
            detalhe += "   ·   XYZ (m)  " + "  /  ".join(map(_fmt, p.pontos[1]))
        if p.interceptado_por:
            detalhe += "   ·   Interseção com " + ", ".join(p.interceptado_por[:3])
        _mapa(self._mapa,self._sala,p,mini=True)
        self._detalhe.set(detalhe)
        self._canvas.draw_idle()

    def _mudou(self, *_):
        self._pendente = True
        self._aviso.set("Valores alterados. Clique em Atualizar percursos para redesenhar a sala.")

    def _atualizar(self):
        try:
            sala = Sala(*_ler_campos(self._campos), self._sala.objetos, self._sala.modelo)
        except ValueError as erro:
            self._aviso.set(f"{erro} Mantida a última cena válida.")
            return False
        self._apresentar(sala)
        return True

    def _apresentar(self, sala):
        self._sala = sala
        for linha, pos in zip(self._campos, (sala.dimensoes, sala.tx, sala.rx)):
            for campo, v in zip(linha, pos):
                campo.set(str(v).removesuffix(".0").replace(".", ","))
        self._pendente = False
        self._lista.delete(*self._lista.get_children())
        for i, obj in enumerate(sala.objetos):
            self._lista.insert("", "end", iid=str(i), values=(obj.nome, obj.material))
        self._trajetos = trajetos(sala)
        self._tabela.delete(*self._tabela.get_children())
        t0 = self._trajetos[0].tempo_ns
        for i, p in enumerate(self._trajetos):
            tag = "interceptado" if p.interceptado_por else "direto" if i == 0 else "livre"
            self._tabela.insert("", "end", iid=str(i), tags=(tag,), values=(
                p.nome, _fmt(p.comprimento_m), _fmt(p.tempo_ns), _fmt(p.tempo_ns-t0),
                "Bloqueado" if p.interceptado_por else p.material or sala.modelo.superficie(p) or "Ar"))
        primeiro = next((i for i, p in enumerate(self._trajetos) if i and not p.interceptado_por), 0)
        self._tabela.selection_set(str(primeiro))
        if primeiro < int(self._tabela["height"]):
            self._tabela.yview_moveto(0)
        else:
            self._tabela.see(str(primeiro))
        self._titulo.set(f"TX → RX   {_fmt(self._trajetos[0].comprimento_m)} m   ·   {_fmt(t0)} ns"
                         f"     |     ΔZ   {_fmt(sala.rx[2]-sala.tx[2])} m")
        self._aviso.set("O trajeto direto cruza um objeto. O tempo em linha reta é apenas uma referência."
                        if self._trajetos[0].interceptado_por else
                        "Use Simular S21 para comparar o trajeto direto com a soma dos raios livres.")
        self._desenhar()

    def _editar_planta(self):
        if not self._pendente or self._atualizar():
            Planta(self)

    def _simular(self):
        if not self._pendente or self._atualizar():
            AnaliseSala(self)

    def _objeto(self, editar=False):
        if self._pendente and not self._atualizar():
            return
        sel = self._lista.selection()
        if editar and not sel:
            self._aviso.set("Selecione um objeto para editar.")
            return
        i = int(sel[0]) if editar else None
        obj = self._sala.objetos[i] if editar else Objeto(
            "Objeto "+str(len(self._sala.objetos)+1), "Madeira", (0., 0., 0.),
            tuple(min(.5, d/5) for d in self._sala.dimensoes))
        modal = tk.Toplevel(self)
        modal.title("Editar objeto" if editar else "Novo objeto")
        modal.transient(self.winfo_toplevel())
        caixa = ttk.Frame(modal, padding=14)
        caixa.pack(fill="both", expand=True)
        nome, mat = tk.StringVar(modal, obj.nome), tk.StringVar(modal, obj.material)
        rot = tk.StringVar(modal,"0")
        rotulo = "Perfil atual" if obj.perfil else "Caixa"
        forma = tk.StringVar(modal,rotulo)
        perfis = {
            "Caixa": (),
            "Triângulo": ((0,0),(1,0),(0,1)),
            "Canto em L": ((0,0),(1,0),(1,.35),(.35,.35),(.35,1),(0,1)),
            "Coluna · 24 faces": tuple((.5+.5*math.cos(i*math.pi/12),.5+.5*math.sin(i*math.pi/12))
                                          for i in range(24))
        }
        if obj.perfil:
            perfis[rotulo] = obj.perfil
        dados_cad = {}
        def linha(texto):
            item = ttk.Frame(caixa)
            item.pack(fill="x",pady=3)
            ttk.Label(item, text=texto,width=14).pack(side="left")
            return item

        ttk.Entry(linha("Nome"),textvariable=nome,width=28,style="White.TEntry").pack(side="left",fill="x",expand=True)
        ttk.Combobox(linha("Material"),textvariable=mat,values=MATERIAIS,
                     width=27).pack(side="left",fill="x",expand=True)
        selecionador = ttk.Combobox(linha("Planta XY"),textvariable=forma,values=tuple(perfis),
                                     width=28,state="readonly")
        selecionador.pack(side="left",fill="x",expand=True)
        botoes = ttk.Frame(caixa)
        botoes.pack(fill="x",pady=(3,6))
        ttk.Button(botoes,text="Importar contorno do CAD…",command=lambda:importar()).pack(side="right")
        ttk.Label(caixa, text="Canto inferior e dimensões em metros. A altura Z define a extrusão.",
                  wraplength=365, foreground=_SUAVE).pack(anchor="w", pady=5)
        grade = ttk.Frame(caixa)
        grade.pack(fill="x")
        campos = _vetores(grade, (("Canto", obj.canto), ("Dimensões", obj.tamanho)))
        ttk.Entry(linha("Giro (°)"),textvariable=rot,width=8,style="White.TEntry").pack(side="left")
        cv = tk.Canvas(caixa,width=358,height=112,bg="#182127",highlightthickness=0)
        cv.pack(fill="x",pady=6)
        aviso = tk.StringVar(modal)
        ttk.Label(caixa,textvariable=aviso,wraplength=355,foreground=_SUAVE).pack(anchor="w")

        def carregar_perfil(_=None):
            if forma.get() in dados_cad:
                dimensoes,m = dados_cad[forma.get()]
                for var,v in zip(campos[1],dimensoes):
                    var.set(f"{v:.12g}")
                mat.set(material(m) or m[:45])
                rot.set("0")
            prever()

        def importar():
            path = filedialog.askopenfilename(parent=modal, title="Contorno do CAD do SAGA",
                                               filetypes=[("Projeto SAGA","*.json *.sagacad"),("Todos","*.*")])
            if not path:
                return
            try:
                novos = {}
                for c in abrir_projeto(path):
                    for n,pts in enumerate(c.formas,1):
                        chave = f"{len(perfis)+len(novos)+1} · {c.nome} · {n}"
                        pf,(dx,dy) = normalizar(pts)
                        novos[chave] = pf
                        dados_cad[chave] = ((dx/1000,dy/1000,c.espessura/1000),c.material)
                if not novos:
                    raise ValueError("O projeto não contém polígonos para extrudar.")
            except (ValueError, OSError) as exc:
                messagebox.showerror("Contorno",str(exc),parent=modal)
                return
            perfis.update(novos)
            selecionador.configure(values=tuple(perfis))
            forma.set(next(iter(novos)))
            carregar_perfil()

        def montar():
            canto, tam = _ler_campos(campos)
            pf = perfis[forma.get()]
            perfil = Objeto(nome.get(),mat.get(),canto,tam,pf)
            ang = _numero(rot.get())
            if ang%360:
                pts = [(x-canto[0],y-canto[1]) for x,y in perfil.planta]
                novo,(dx,dy) = normalizar(pts,ang)
                perfil = Objeto(nome.get(),mat.get(),canto,(dx,dy,tam[2]),novo)
            return perfil

        def prever(*args):
            cv.delete("all")
            try:
                alvo = montar()
            except ValueError as erro:
                aviso.set(str(erro))
                return
            x,y,_ = alvo.canto
            dx,dy,dz = alvo.tamanho
            w = max(358,cv.winfo_width())
            r = min((w-36)/dx,92/dy)
            pts = [(w/2+(u-x-dx/2)*r,56-(v-y-dy/2)*r) for u,v in alvo.planta]
            cv.create_polygon(*pts,outline=_VERDE,fill="#28554D",width=2)
            cv.create_text(10,10,text="Y ↑",fill=_SUAVE,anchor="nw")
            cv.create_text(w-10,102,text="X →",fill=_SUAVE,anchor="se")
            dica = ("Selecione um material da lista para calcular S21." if material(mat.get()) is None else
                    "O canto é o mínimo XYZ após o giro. O CAD fornece um contorno por objeto.")
            aviso.set(f"{dx:.4g} × {dy:.4g} × {dz:.4g} m   ·   {dica}")

        def guardar(_=None):
            itens = list(self._sala.objetos)
            try:
                nova = montar()
                if editar:
                    itens[i] = nova
                else:
                    itens.append(nova)
                sala = replace(self._sala, objetos=itens)
            except ValueError as erro:
                messagebox.showerror("Objeto", str(erro), parent=modal)
                return
            modal.destroy()
            self._apresentar(sala)
            chave = str(i if editar else len(itens)-1)
            self._lista.selection_set(chave)
            self._lista.see(chave)

        for v in (*campos[0],*campos[1],nome,mat,rot):
            v.trace_add("write",prever)
        selecionador.bind("<<ComboboxSelected>>",carregar_perfil)
        cv.bind("<Configure>",prever)
        ttk.Button(caixa, text="Aplicar objeto", style="BotaoAcento.TButton", command=guardar).pack(
            fill="x", pady=(12, 0))
        modal.bind("<Return>", guardar)
        modal.bind("<Escape>", lambda _: modal.destroy())
        modal.grab_set()

    def _remover(self):
        sel = self._lista.selection()
        if not sel:
            self._aviso.set("Selecione um objeto para remover.")
            return
        itens = list(self._sala.objetos)
        itens.pop(int(sel[0]))
        try:
            self._apresentar(Sala(*_ler_campos(self._campos), itens, self._sala.modelo))
        except ValueError as erro:
            self._aviso.set(str(erro))

    def _salvar(self):
        if self._pendente and not self._atualizar():
            return False
        caminho = filedialog.asksaveasfilename(parent=self, title="Salvar sala", defaultextension=".json",
                                              filetypes=[("Sala do SAGA", "*.json")], initialfile="Sala_SAGA.json")
        if not caminho:
            return False
        try:
            salvar_sala(caminho, self._sala)
        except OSError as erro:
            messagebox.showerror("Salvar sala", str(erro), parent=self)
            return False
        self._gravada = self._sala
        self._aviso.set(f"Sala salva em {Path(caminho).name}.")
        return True

    def _substituir(self):
        if self._pendente or self._sala != self._gravada:
            escolha = messagebox.askyesnocancel("Sala 3D", "Salvar alterações da sala?", parent=self)
            return escolha is False or (escolha is True and self._salvar())
        return True

    def _exemplo(self):
        if self._substituir():
            self._gravada = exemplo()
            self._apresentar(self._gravada)
            self._vista(23, -54)

    def _abrir(self):
        caminho = filedialog.askopenfilename(parent=self, title="Abrir sala", filetypes=[("Sala do SAGA", "*.json")])
        if not caminho:
            return
        try:
            sala = carregar_sala(caminho)
        except (OSError, ValueError) as erro:
            messagebox.showerror("Abrir sala", str(erro), parent=self)
            return
        if self._substituir():
            self._gravada = sala
            self._apresentar(sala)
            self._vista(23, -54)

    def pode_fechar(self):
        return self._substituir()

class AnaliseSala(tk.Toplevel):
    """Simulação local sem enviar comandos ao instrumento."""
    def __init__(self, aba):
        super().__init__(aba)
        self.aba = aba
        self.title("SAGA  ·  S21 na sala")
        self.transient(aba.winfo_toplevel())
        self.configure(bg=_FUNDO)
        self.geometry(f"{min(1050,self.winfo_screenwidth()-40)}x{min(572,self.winfo_screenheight()-80)}")
        self.minsize(825,466)
        self.columnconfigure(1,weight=1)
        self.rowconfigure(1,weight=1)
        self.resultado = None
        self.arquivo = None
        self.entradas = {}
        self.aviso = tk.StringVar(self)
        self.comparacao = tk.StringVar(self)
        self.leitura = tk.StringVar(self)
        topo = ttk.Frame(self,padding=(16,14,16,10))
        topo.grid(row=0,column=0,columnspan=2,sticky="ew")
        ttk.Label(topo,text="Transmissão na sala",font=("Segoe UI",14,"bold")).pack(side="left")
        ttk.Label(topo,text="Simulação  /  1ª ordem",foreground=_VERDE).pack(side="left",padx=14)
        ttk.Button(topo,text="Comparar arquivo…",command=self._comparar).pack(side="right")
        self.limpar = ttk.Button(topo,text="Remover",command=self._limpar,state="disabled")
        self.limpar.pack(side="right",padx=5)
        painel = ttk.Frame(self,padding=(14,3,12,0))
        painel.grid(row=1,column=0,sticky="ns")
        modelo = aba._sala.modelo
        def campo(chave,nome,opcoes=None):
            v = tk.StringVar(self,str(getattr(modelo,chave)).removesuffix(".0").replace(".",","))
            linha = ttk.Frame(painel)
            linha.pack(fill="x",pady=2)
            ttk.Label(linha,text=nome,width=13).pack(side="left")
            if opcoes:
                entrada = ttk.Combobox(linha,textvariable=v,values=opcoes,state="readonly",width=14)
            else:
                entrada = ttk.Entry(linha,textvariable=v,width=16,style="White.TEntry")
            entrada.pack(side="right",fill="x",expand=True)
            self.entradas[chave] = v
            v.trace_add("write",self._alterar)

        campo("inicio_mhz","Início (MHz)")
        campo("fim_mhz","Fim (MHz)")
        campo("pontos","Pontos")
        ttk.Separator(painel).pack(fill="x",pady=8)
        campo("eixo_tx","Eixo TX",tuple("XYZ"))
        campo("eixo_rx","Eixo RX",tuple("XYZ"))
        ttk.Separator(painel).pack(fill="x",pady=8)
        campo("paredes","Paredes",MATERIAIS)
        campo("piso","Piso",MATERIAIS)
        campo("teto","Teto",MATERIAIS)
        ttk.Button(painel,text="Calcular e usar na sala",style="BotaoAcento.TButton",
                   command=self._calcular).pack(fill="x",pady=(10,6))
        ttk.Label(painel,text="Dipolos curtos ideais em campo distante. Reflexão de Fresnel em superfícies lisas. "
                  "Materiais da UIT-R P.2040-4 ou metal ideal.",
                  wraplength=218,foreground=_SUAVE,justify="left").pack(anchor="w",pady=(3,0))
        painel_plot = ttk.Frame(self,padding=(4,0,15,0))
        painel_plot.grid(row=1,column=1,sticky="nsew")
        painel_plot.columnconfigure(0,weight=1)
        painel_plot.rowconfigure(1,weight=1)
        ttk.Label(painel_plot,textvariable=self.leitura,foreground=_VERDE).grid(row=0,column=0,sticky="w",pady=(4,6))
        self.fig = Figure(figsize=(4,2.8),dpi=100,facecolor=_FUNDO)
        self.ax = self.fig.add_subplot(111,facecolor="#0D1418")
        self.canvas = FigureCanvasTkAgg(self.fig,master=painel_plot)
        self.canvas.get_tk_widget().grid(row=1,column=0,sticky="nsew")
        self.canvas.mpl_connect("motion_notify_event",self._cursor)
        ttk.Label(painel_plot,textvariable=self.comparacao,wraplength=536,foreground=_SUAVE).grid(
            row=2,column=0,sticky="w",pady=4)
        ttk.Label(painel_plot,textvariable=self.aviso,wraplength=545,foreground=_AMBAR).grid(
            row=3,column=0,sticky="w",pady=2)
        rodape = ttk.Frame(self,padding=(14,10,14,14))
        rodape.grid(row=2,column=0,columnspan=2,sticky="ew")
        ttk.Button(rodape,text="Fechar",command=self.destroy).pack(side="left")
        self.exportar = ttk.Button(rodape,text="CSV de S21…",command=lambda:self._salvar(False))
        self.exportar.pack(side="left",padx=(12,5))
        self.raios = ttk.Button(rodape,text="CSV dos raios…",command=lambda:self._salvar(True))
        self.raios.pack(side="left")
        self.enviar = ttk.Button(rodape,text="Abrir na Análise do LiteVNA",command=self._abrir,
                                 style="BotaoAcento.TButton")
        self.enviar.pack(side="right")
        self._calcular()
        self.bind("<Return>",lambda e:self._calcular())
        self.bind("<Escape>",lambda e:self.destroy())
        self.grab_set()

    def _alterar(self,*_):
        self.resultado = None
        for w in (self.raios,self.exportar,self.enviar):
            w.state(["disabled"])
        self.aviso.set("Parâmetros alterados. Calcule a nova curva para atualizar a sala.")
        self.leitura.set("Prévia anterior")

    def _calcular(self):
        args = {k:v.get().strip() for k,v in self.entradas.items()}
        self._alterar()
        try:
            for k in ("inicio_mhz","fim_mhz"):
                args[k] = float(args[k].replace(",","."))
            args["pontos"] = int(args["pontos"])
        except ValueError:
            self.aviso.set("Confira os limites em MHz e a quantidade inteira de pontos.")
            return
        try:
            modelo = Modelo(**args)
            self.resultado = simular(self.aba._trajetos,modelo)
        except (ValueError, OverflowError) as erro:
            self.aviso.set(str(erro))
            return
        if modelo != self.aba._sala.modelo:
            self.aba._apresentar(replace(self.aba._sala,modelo=modelo))
        self.exportar.state(["!disabled"])
        self.raios.state(["!disabled"])
        if callable(self.aba.para_analise):
            self.enviar.state(["!disabled"])
        self.aviso.set(" ".join(self.resultado.avisos))
        self._desenhar()

    def _cursor(self,e):
        if self.resultado is not None and e.inaxes is self.ax and e.xdata is not None:
            i = np.abs(self.resultado.hz*1e-6-e.xdata).argmin()
            self._ler(i)

    def _ler(self,i):
        p = self.resultado
        def valor(amostra):
            return f"{20*math.log10(abs(amostra)):.2f} dB" if amostra else "nulo"
        fase = f"   ·   {np.angle(p.s21[i],deg=True):+.1f}°" if p.s21[i] else ""
        self.leitura.set(f"{p.hz[i]/1e6:.3f} MHz   ·   S21 {valor(p.s21[i])}{fase}   ·   Direto {valor(p.direto[i])}")

    def _desenhar(self):
        if self.resultado is None:
            return
        p = self.resultado
        ax = self.ax
        ax.clear()
        ax.set_facecolor("#0D1418")
        for borda in ax.spines.values():
            borda.set_color("#344149")
        ax.tick_params(labelsize=9,colors=_SUAVE)
        ax.grid(color="#344149",linewidth=.6,alpha=.75)
        ax.set_axisbelow(True)
        ax.set_xlabel("Frequência (MHz)",color=_SUAVE,fontsize=9)
        ax.set_ylabel("S21 (dB)",color=_SUAVE,fontsize=9)
        x = p.hz/1e6
        y = p.dados()["S21_dB"].to_numpy()
        if np.any(p.direto):
            ax.plot(x,20*np.log10(np.maximum(abs(p.direto),1e-9)),
                    lw=1.3,ls="--",label="Direto",color=_AMBAR)
        ax.plot(x,np.maximum(y,-180.),lw=1.35,label="Soma dos raios",color=_VERDE)
        self.comparacao.set("Mova o cursor no gráfico para ler frequência, magnitude e fase. "
                            "A visualização limita valores abaixo de −180 dB.")
        if self.arquivo is not None:
            d = self.arquivo
            f = d["freq_Hz"].to_numpy()
            a = d["S21_dB"].to_numpy()
            faixa = (f>=p.hz[0]) & (f<=p.hz[-1])
            if not faixa.any():
                self.comparacao.set("O arquivo não tem pontos na faixa atual.")
            else:
                v = f[faixa]
                a = a[faixa]
                ax.plot(v/1e6,np.maximum(a,-180.),color=_CIANO,lw=1.3,label="Arquivo",
                        marker="." if len(v)==1 else None)
                s = np.interp(v,p.hz,y)
                bons = (a>=-180)&(s>=-180)
                resumo = "Sem pontos comparáveis acima do piso de −180 dB."
                if bons.any():
                    erro = np.sqrt(np.mean((a[bons]-s[bons])**2))
                    resumo = f"Erro RMS de {erro:.2f} dB em {bons.sum()} pontos ≥ −180 dB, com interpolação em dB."
                self.comparacao.set(f"{d.attrs['nome_arquivo'][:42]}  ·  {resumo}")
        ax.set_xlim(x[0],x[-1])
        ax.legend(loc="lower left",bbox_to_anchor=(0,1.01),borderaxespad=0,frameon=False,
                  labelcolor="#EFF2ED",fontsize=8,ncol=3)
        self.fig.subplots_adjust(left=.135,bottom=.20,right=.955,top=.87)
        self.canvas.draw_idle()
        self._ler(len(x)//2)

    def _comparar(self):
        from saga_reabrir import abrir_medicao
        path = filedialog.askopenfilename(parent=self,title="Comparar S21 na mesma faixa",
                                         filetypes=[("S21 em CSV ou Touchstone","*.csv *.s2p")])
        if not path:
            return
        try:
            dados = abrir_medicao(path)
            if "S21_dB" not in dados:
                raise ValueError("O arquivo não contém S21.")
            self.arquivo = dados
            self.limpar.state(["!disabled"])
            self._desenhar()
        except (ValueError,OSError) as erro:
            messagebox.showerror("Comparar S21",str(erro),parent=self)

    def _limpar(self):
        self.arquivo = None
        self.limpar.state(["disabled"])
        self._desenhar()

    def _salvar(self,raios):
        if self.resultado is None:
            return
        nome = "raios" if raios else "S21"
        path = filedialog.asksaveasfilename(parent=self,title="Exportar simulação",
                initialfile=f"SIMULACAO_sala_{nome}.csv",defaultextension=".csv",filetypes=[("CSV","*.csv")])
        if path:
            try:
                salvar = self.resultado.salvar_raios if raios else self.resultado.salvar_csv
                salvar(path)
            except OSError as erro:
                messagebox.showerror("Salvar simulação",str(erro),parent=self)

    def _abrir(self):
        if self.resultado is None or not callable(self.aba.para_analise):
            return
        self.grab_release()
        try:
            if self.aba.para_analise(self.resultado.dados(),"SIMULAÇÃO · Ambiente 3D") is not False:
                self.destroy()
        finally:
            if self.winfo_exists():
                self.grab_set()
