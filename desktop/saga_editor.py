"""Editor 2D da bancada. O documento usa mm, Y para baixo e alças absolutas.

O Canvas mostra uma aproximação adaptativa das cúbicas. As operações, cotas,
projetos e arquivos SVG usam os nós e as alças originais.
"""
from copy import deepcopy
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

from saga_vetorial_svg import validar, ler_svg, gerar_svg
from saga_ciclo_tk import AgendaTk

UNIDADES = {"mm": 1., "cm": 10., "m": 1000., "pol": 25.4, "mil": .0254, "µm": .001}
FUNDO, FOLHA, TEXTO = "#0a1015", "#121e26", "#bfd0d7"
VERDE, OURO = "#58d5af", "#ffb963"
MAX_INTERATIVO = 30000
MAX_BYTES = 16 * 1024 * 1024


def _id():
    return "v" + uuid4().hex


def _camada(nome):
    return dict(id=_id(), name=nome, visible=True, locked=False)


def documento():
    return dict(w=210., h=148., layers=[_camada("Cobre")], items=[])


def numero(s):
    try:
        n = float(str(s).strip().replace(",", "."))
    except (ValueError, OverflowError):
        n = math.nan
    if not math.isfinite(n):
        raise ValueError("Preencha os campos com números finitos.")
    return n


def _no(x, y):
    return [x, y] * 3


def _item(layer, nodes, closed=False):
    return dict(id=_id(), layer=layer, closed=closed, nodes=nodes,
                stroke=OURO, width=.2, fill="none")


def forma(layer, modo, a, b):
    x, y = a
    X, Y = b
    if modo == "Linha":
        return _item(layer, [_no(x, y), _no(X, Y)])
    if modo == "Retângulo":
        return _item(layer, [_no(x, y), _no(X, y), _no(X, Y), _no(x, Y)], True)
    if modo != "Elipse":
        raise ValueError("Forma desconhecida.")
    cx, cy = (x+X)/2, (y+Y)/2
    k = 4*(math.sqrt(2)-1)/3
    u, v = (X-cx)*k, (Y-cy)*k
    return _item(layer, [[X,cy, X,cy-v, X,cy+v], [cx,Y, cx+u,Y, cx-u,Y],
                         [x,cy, x,cy+v, x,cy-v], [cx,y, cx-u,y, cx+u,y]], True)


def segmentos(s):
    n = s["nodes"]
    for i in range(len(n) if s["closed"] else len(n)-1):
        a, b = n[i], n[(i+1) % len(n)]
        yield a[:2], a[4:], b[2:4], b[:2]


def _lerp(a, b, t):
    return [p+(q-p)*t for p, q in zip(a, b)]


def subdividir(curva, t):
    a, b, c, d = curva
    p, q, r = _lerp(a, b, t), _lerp(b, c, t), _lerp(c, d, t)
    g, h = _lerp(p, q, t), _lerp(q, r, t)
    m = _lerp(g, h, t)
    return (a, p, g, m), (m, h, r, d)


def inserir(s, i, t=.5):
    """Insere um nó sem deslocar a curva, inclusive no trecho de retorno."""
    if not 0 < t < 1:
        raise ValueError("O nó deve ficar dentro do segmento.")
    a, b = subdividir(list(segmentos(s))[i], t)
    n = s["nodes"]
    n[i][4:] = a[1]
    n[(i+1) % len(n)][2:4] = b[2]
    n.insert(i+1, a[3] + a[2] + b[1])


def _extremos(a, b, c, d):
    yield a
    yield d
    # Zeros da derivada dividida por três.
    u, v, w = d-3*c+3*b-a, 2*(c-2*b+a), b-a
    disc = v*v-4*u*w
    if abs(u) < 1e-12:
        roots = [-w/v] if abs(v) > 1e-12 else []
    elif disc >= 0:
        roots = [(-v+h*math.sqrt(disc))/(2*u) for h in (-1, 1)]
    else:
        roots = []
    for t in roots:
        if 0 < t < 1:
            yield (1-t)**3*a + 3*(1-t)**2*t*b + 3*(1-t)*t*t*c + t**3*d


def limites(items):
    """Caixa da geometria real, sem a espessura visual do traço."""
    x, y, X, Y = math.inf, math.inf, -math.inf, -math.inf
    for s in items:
        if all(n[0]==n[2]==n[4] and n[1]==n[3]==n[5] for n in s["nodes"]):
            for n in s["nodes"]:
                x,y,X,Y=min(x,n[0]),min(y,n[1]),max(X,n[0]),max(Y,n[1])
            continue
        for seg in segmentos(s):
            xx, yy = (tuple(_extremos(*vs)) for vs in zip(*seg))
            x, y, X, Y = min(x, *xx), min(y, *yy), max(X, *xx), max(Y, *yy)
    if x == math.inf:
        raise ValueError("Selecione um caminho.")
    return x, y, X, Y


def selecionaveis(doc, a=None, b=None):
    """Caminhos inteiros na janela, em quaisquer camadas visíveis desbloqueadas."""
    livres = {l["id"] for l in doc["layers"] if l["visible"] and not l["locked"]}
    if a is not None:
        x, X = sorted((a[0], b[0]))
        y, Y = sorted((a[1], b[1]))
    ids = set()
    for s in doc["items"]:
        if s["layer"] not in livres:
            continue
        if a is not None:
            u, v, U, V = limites([s])
            if u < x or v < y or U > X or V > Y:
                continue
        ids.add(s["id"])
    return ids


def vista(w, h, caixa):
    """Retorna zoom e origem em px. Reserva espaço para as réguas e as margens."""
    x, y, X, Y = caixa
    if w < 90 or h < 80 or x > X or y > Y:
        return None
    escala = min(200., (w-76)/max(X-x, 1e-9), (h-62)/max(Y-y, 1e-9))
    return escala, (w+42-(x+X)*escala)/2, (h+24-(y+Y)*escala)/2


def transformar(items, dx=0., dy=0., sx=1., sy=1., graus=0.):
    """Escala local dos eixos da página, rotação no centro do grupo e translação."""
    if not all(math.isfinite(v) for v in (dx, dy, sx, sy, graus)) or not sx or not sy:
        raise ValueError("Confira a escala e o deslocamento. Escala zero é inválida.")
    a, b, c, d = limites(items)
    cx, cy = (a+c)/2, (b+d)/2
    u, v = math.cos(math.radians(graus)), math.sin(math.radians(graus))
    for s in items:
        for n in s["nodes"]:
            for j in (0, 2, 4):
                x, y = (n[j]-cx)*sx, (n[j+1]-cy)*sy
                n[j], n[j+1] = cx+dx+u*x-v*y, cy+dy+v*x+u*y


def _pontos(seg, tol, depth=0):
    a, b, c, d = seg
    # Erro em relação aos controles de uma reta, inclusive em curvas colineares.
    if depth >= 9 or (a == b and c == d) or (
            math.dist(b, _lerp(a, d, 1/3)) <= tol and math.dist(c, _lerp(a, d, 2/3)) <= tol):
        yield d
    else:
        for meio in subdividir(seg, .5):
            yield from _pontos(meio, tol, depth+1)


def _conferir(doc):
    validar(doc)
    if not doc["layers"]:
        raise ValueError("Falta uma camada.")
    if sum(len(s["nodes"]) for s in doc["items"]) > MAX_INTERATIVO:
        raise ValueError("Esta edição interativa admite até 30 000 nós.")


def abrir_documento(path):
    path = Path(path)
    with path.open("rb") as fp:
        data = fp.read(MAX_BYTES+1)
    if len(data) > MAX_BYTES:
        raise ValueError("Documento maior que 16 MiB.")
    texto = data.decode("utf-8-sig")
    if path.suffix.lower() == ".svg":
        doc = ler_svg(texto)
    elif path.suffix.lower() == ".sagavec":
        obj = json.loads(texto)
        if not isinstance(obj, dict) or obj.get("formato") != "SAGA-VETOR-1":
            raise ValueError("Versão de desenho incompatível.")
        doc = obj["documento"]
    else:
        raise ValueError("Escolha um arquivo SVG ou SAGAVEC.")
    _conferir(doc)
    return doc


def gravar_documento(path, doc):
    path = Path(path)
    _conferir(doc)
    if path.suffix.lower() == ".svg":
        data = gerar_svg(doc)
    elif path.suffix.lower() == ".sagavec":
        data = json.dumps({"formato": "SAGA-VETOR-1", "documento": doc},
                          ensure_ascii=False, allow_nan=False)
    else:
        raise ValueError("A extensão deve ser .sagavec ou .svg.")
    conteudo = data.encode("utf-8")
    if len(conteudo) > MAX_BYTES:
        raise ValueError("Documento maior que 16 MiB.")
    tmp = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as fp:
            tmp = Path(fp.name)
            fp.write(conteudo)
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def organizar(itens, eixo, modo):
    """Alinhamento pela caixa exata, ou distribuição pelas folgas entre caixas."""
    if len(itens) < 2 or eixo not in (0, 1):
        raise ValueError("Selecione pelo menos dois contornos com Shift.")
    caixas = [limites([obj]) for obj in itens]
    minimo = min(c[eixo] for c in caixas)
    maximo = max(c[eixo+2] for c in caixas)
    larguras = [c[eixo+2]-c[eixo] for c in caixas]
    deslocamentos = [0.0]*len(itens)
    if modo == "intervalo":
        if len(itens) < 3:
            raise ValueError("Distribuir requer pelo menos três contornos.")
        ordem = sorted(range(len(itens)), key=lambda i: caixas[i][eixo] + larguras[i]/2)
        inicio, fim = caixas[ordem[0]][eixo], caixas[ordem[-1]][eixo+2]
        folga = (fim - inicio - sum(larguras))/(len(itens)-1)
        if folga < -1e-9:
            raise ValueError("Afaste os objetos externos para evitar sobreposição.")
        pos = inicio
        for i in ordem:
            deslocamentos[i] = pos - caixas[i][eixo]
            pos += larguras[i]+folga
    elif modo in ("min", "meio", "max"):
        fator = {"min": 0., "meio": .5, "max": 1.}[modo]
        for i, c in enumerate(caixas):
            deslocamentos[i] = minimo-c[eixo] + fator*(maximo-minimo-larguras[i])
    else:
        raise ValueError("Operação de alinhamento desconhecida.")
    for delta, obj in zip(deslocamentos, itens):
        if abs(delta) > 1e-12:
            transformar([obj], dx=delta if eixo == 0 else 0., dy=delta if eixo else 0.)


def _renovar_ids(copias):
    grupos = {}
    for obj in copias:
        obj["id"] = _id()
        meta = obj.get("antena")
        if isinstance(meta, dict) and isinstance(meta.get("grupo"), str):
            meta["grupo"] = grupos.setdefault(meta["grupo"], _id())


def matriz(doc, selecao, colunas, linhas, px, py):
    """Replica o grupo mantendo as camadas de origem. A primeira célula já existe."""
    if any(type(n) is not int or n < 1 for n in (colunas, linhas)) or colunas*linhas < 2:
        raise ValueError("Use contagens inteiras positivas e pelo menos duas células.")
    if any(not math.isfinite(p) or (n > 1 and not p) for n,p in ((colunas,px),(linhas,py))):
        raise ValueError("Informe passo centro a centro não nulo nos eixos repetidos.")
    editaveis = {c["id"] for c in doc["layers"] if c["visible"] and not c["locked"]}
    grupo = [s for s in doc["items"] if s["id"] in selecao]
    if not grupo or any(s["layer"] not in editaveis for s in grupo):
        raise ValueError("Selecione contornos visíveis e desbloqueados.")
    copias = colunas*linhas-1
    total = sum(len(s["nodes"]) for s in doc["items"]) + copias*sum(len(s["nodes"]) for s in grupo)
    if total > 12000 or len(doc["items"])+copias*len(grupo) > 10000:
        raise ValueError("Matriz muito grande. Reduza o número de células ou nós.")
    novo = deepcopy(doc)
    novos = set(selecao)
    for j in range(linhas):
        for i in range(colunas):
            if i == j == 0:
                continue
            bloco = deepcopy(grupo)
            transformar(bloco, dx=i*px, dy=j*py)
            _renovar_ids(bloco)
            novos.update(obj["id"] for obj in bloco)
            novo["items"].extend(bloco)
    _conferir(novo)
    return novo, novos


def parametros_polares(doc, selecao, n, cx, cy):
    """Ângulos horários na tela. Medidas na unidade nativa do desenho, em mm."""
    if type(n) is not int or not 2 <= n <= 10000 or not all(map(math.isfinite,(cx,cy))):
        raise ValueError("Informe o centro e uma quantidade inteira de 2 a 10000.")
    grupo = [s for s in doc["items"] if s["id"] in selecao]
    if not grupo or not set(selecao) <= selecionaveis(doc):
        raise ValueError("Selecione os elementos em camadas visíveis e desbloqueadas.")
    def modelo(s):
        m = s.get("antena")
        return m.get("grupo") if isinstance(m,dict) else None
    modelos = {modelo(s) for s in grupo if isinstance(modelo(s),str)}
    if any(s["id"] not in selecao and modelo(s) in modelos for s in doc["items"]):
        raise ValueError("Selecione todos os braços da antena paramétrica.")
    nos = sum(len(s["nodes"]) for s in doc["items"]) + (n-1)*sum(len(s["nodes"]) for s in grupo)
    if nos>12000 or len(doc["items"])+(n-1)*len(grupo)>10000:
        raise ValueError("A matriz excede os limites do editor. Reduza a quantidade.")
    x,y,X,Y = limites(grupo)
    a,b = (x+X)/2-cx,(y+Y)/2-cy
    raio = math.hypot(a,b)
    if not math.isfinite(raio) or raio<1e-9:
        raise ValueError("Afaste a seleção do centro da matriz circular.")
    return grupo,a,b,raio,2*raio*math.sin(math.pi/n)


def matriz_polar(doc, selecao, n, cx, cy, girar=True):
    grupo,a,b,_,_ = parametros_polares(doc,selecao,n,cx,cy)
    novo, ids = deepcopy(doc),set(selecao)
    for i in range(1,n):
        t=math.tau*i/n
        u,v=math.cos(t),math.sin(t)
        bloco=deepcopy(grupo)
        transformar(bloco,dx=u*a-v*b-a,dy=v*a+u*b-b,graus=360*i/n if girar else 0)
        _renovar_ids(bloco)
        novo["items"].extend(bloco)
        ids.update(s["id"] for s in bloco)
    _conferir(novo)
    return novo,ids


class Historico:
    def __init__(self, doc):
        _conferir(doc)
        self.doc = deepcopy(doc)
        self.salvo = deepcopy(doc)
        self.antes, self.depois = [], []

    def aplicar(self, doc):
        """O chamador transfere um documento novo. O anterior não é mutado."""
        _conferir(doc)
        if doc == self.doc:
            return
        self.antes.append(self.doc)
        self.antes = self.antes[-30:]
        while len(self.antes) > 1 and sum(len(s["nodes"]) for d in self.antes for s in d["items"]) > 80000:
            self.antes.pop(0)
        self.doc = doc
        self.depois.clear()

    def voltar(self, refazer=False):
        origem, destino = (self.depois, self.antes) if refazer else (self.antes, self.depois)
        if origem:
            destino.append(self.doc)
            self.doc = origem.pop()


class EditorVetorial(ttk.Frame):
    MODOS = ("Selecionar", "Nós", "Linha", "Retângulo", "Elipse", "Bézier", "Cota")

    def __init__(self, master):
        super().__init__(master, padding=6)
        self.hist = Historico(documento())
        self._copiados = []
        self._colagens = 0
        self.path = None
        self.layer = self.hist.doc["layers"][0]["id"]
        self.sel, self.node = set(), None
        self.drag, self.rascunho, self.cota = None, [], None
        self.preview = None
        self._agenda = AgendaTk(self)
        self.z, self.ox, self.oy = 3., 55., 44.
        self.modo = tk.StringVar(self, self.MODOS[0])
        self.unidade = tk.StringVar(self, "mm")
        self.passo = tk.StringVar(self, "1")
        self.snap = tk.BooleanVar(self, True)
        self.grid_on = tk.BooleanVar(self, True)
        self.arestas = tk.BooleanVar(self, False)
        self.mensagem = tk.StringVar(self)
        self.pos = tk.StringVar(self)
        self._ultimo_encaixe = None
        self.caminho = tk.StringVar(self)
        self.medida = tk.StringVar(self)
        self.unidade_ant = "mm"
        self.alvos = {}
        self._encaixar = True
        self._anterior = None
        self._layout()
        self._sync()
        self._modo(False)
        self.cv.bind("<Configure>", self._resize)
        self.cv.bind("<Map>", self._resize)
        self.cv.bind("<Destroy>", lambda _: self._agenda.fechar(), add="+")

    @property
    def doc(self):
        return self.hist.doc

    @property
    def fator(self):
        return UNIDADES[self.unidade.get()]

    @staticmethod
    def _btn(frame, titulo, acao):
        w = ttk.Button(frame, text=titulo, command=acao, width=max(3, len(titulo)+1))
        w.pack(side="left", padx=2)
        return w

    def _quebrar(self, faixa):
        widgets = faixa.winfo_children()
        for w in widgets:
            w.pack_forget()
        ultimo = None

        def organizar_faixa(evento=None):
            nonlocal ultimo
            if self._agenda.fechada or not faixa.winfo_exists():
                return
            largura = evento.width if evento else max(1, faixa.winfo_width()) if faixa.winfo_width() > 1 else 1000
            x = linha = 0
            lugares = []
            for w in widgets:
                tamanho = w.winfo_reqwidth() + 8
                if x and x + tamanho > largura:
                    linha += 1
                    x = 0
                lugares.append((linha, x))
                x += tamanho
            if ultimo == lugares:
                return
            ultimo = lugares
            altura = max(w.winfo_reqheight() for w in widgets) + 4
            faixa.configure(height=(linha + 1) * altura)
            for w, (y,x) in zip(widgets, lugares):
                w.place(x=x+2, y=y*altura+1)
        faixa.bind("<Configure>", organizar_faixa)
        self._agenda.agendar(("barra", faixa), organizar_faixa)

    def _layout(self):
        self.comandos = {}
        acoes = ttk.Frame(self)
        acoes.pack(fill="x")
        for label, fn in (("Novo", self.novo), ("Abrir…", self.abrir),
                          ("Salvar", self.salvar), ("Salvar como…", lambda: self.salvar(True)),
                          ("Exportar SVG…", self.exportar), ("Desfazer", self.undo),
                          ("Refazer", lambda: self.undo(True)), ("Antena…", self.antena),
                          ("Editar modelo…", self.editar_modelo), ("Medidas…", self.relatorio_cotas)):
            botao = self.comandos[label] = self._btn(acoes, label, fn)
            if label == "Antena…":
                botao.configure(style="BotaoAcento.TButton")
        barra = ttk.Frame(self)
        barra.pack(fill="x", pady=5)
        for modo in self.MODOS:
            ttk.Radiobutton(barra, text=modo, value=modo, variable=self.modo, width=len(modo)+2,
                            style="Ferramenta.TRadiobutton", command=self._modo).pack(side="left", padx=3)
        self.comandos["Concluir"] = self._btn(barra, "Concluir", self.concluir)
        self.comandos["Fechar"] = self._btn(barra, "Fechar curva", lambda: self.concluir(True))
        for nome,fn in (("Vetorizar…",self.vetorizar),("Fractais…",self.fractais),
                        ("Malha e operações…",self.malha),("Inkscape…",self.inkscape)):
            b=self.comandos[nome]=self._btn(barra,nome,fn)
            if nome in ("Vetorizar…","Fractais…"):
                b.configure(style="BotaoAcento.TButton")
        self._quebrar(acoes)
        self._quebrar(barra)
        ttk.Label(self, textvariable=self.mensagem, foreground=OURO,
                  wraplength=900, anchor="w").pack(fill="x")
        base = ttk.Frame(self)
        base.pack(side="bottom", fill="x", pady=3)
        ttk.Label(base, textvariable=self.pos, width=27).pack(side="left")
        self.escala_tela = tk.StringVar(self)
        ttk.Label(base, textvariable=self.escala_tela, foreground="#91ACBD").pack(side="left", padx=6)
        ttk.Label(base, textvariable=self.caminho, foreground=VERDE).pack(side="right")
        rodape = ttk.Frame(self)
        rodape.pack(fill="x", side="bottom")
        self._btn(rodape, "Página", self.enquadrar)
        self.comandos["Seleção"] = self._btn(rodape, "Seleção", self.ver_selecao)
        self.comandos["Anterior"] = self._btn(rodape, "Anterior", self.vista_anterior)
        self._btn(rodape, "−", lambda: self._zoom(.8))
        self._btn(rodape, "+", lambda: self._zoom(1.25))
        ttk.Checkbutton(rodape, text="Grade", variable=self.grid_on, command=self._draw).pack(side="left", padx=4)
        ttk.Checkbutton(rodape, text="Arestas", variable=self.arestas, command=self._draw).pack(side="left", padx=3)
        ttk.Checkbutton(rodape, text="Encaixar", variable=self.snap).pack(side="left")
        ttk.Label(rodape, text="Passo").pack(side="left", padx=(6, 2))
        e = ttk.Entry(rodape, textvariable=self.passo, width=7)
        e.pack(side="left")
        e.bind("<Return>", lambda _: self._draw())
        e.bind("<FocusOut>", lambda _: self._draw())
        cb = ttk.Combobox(rodape, values=list(UNIDADES), state="readonly",
                          width=5, textvariable=self.unidade)
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", self._unidades)
        ttk.Label(rodape, text="Roda amplia · botão central arrasta").pack(side="left")
        self._quebrar(rodape)
        self.lateral = ttk.Notebook(self, width=295)
        self.lateral.pack(fill="y", side="right", padx=(6, 0))
        self._medidas()
        self._camadas()
        self._organizar()
        self.cv = tk.Canvas(self, width=400, height=320, bg=FUNDO, highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        for evento, fn in [("<Button-1>", self._down), ("<B1-Motion>", self._motion),
                           ("<Motion>", self._motion), ("<ButtonRelease-1>", self._up),
                           ("<Button-2>", self._pan), ("<B2-Motion>", self._pan),
                           ("<Button-3>", lambda _: self.concluir()),
                           ("<MouseWheel>", lambda e: self._zoom(1.2 if e.delta>0 else 1/1.2, e)),
                           ("<Button-4>", lambda e: self._zoom(1.2, e)),
                           ("<Button-5>", lambda e: self._zoom(1/1.2, e))]:
            self.cv.bind(evento, fn)
        for tecla, fn in (("<Escape>", self.cancelar), ("<Return>", self.concluir),
                          ("<Delete>", self.excluir), ("<Control-d>", self.duplicar),
                          ("<Control-c>", self.copiar), ("<Control-x>", lambda: self.copiar(True)),
                          ("<Control-v>", self.colar),
                          ("<Control-z>", self.undo), ("<Control-y>", lambda: self.undo(True)),
                          ("<Control-s>", self.salvar), ("<Control-a>", self.selecionar_tudo),
                          ("<Key-3>", self.ver_selecao), ("<Key-5>", self.enquadrar),
                          ("<BackSpace>", self.vista_anterior)):
            # Ctrl+3 / Ctrl+5 pertencem à navegação da bancada.
            self.cv.bind(tecla, lambda ev, f=fn, k=tecla: None
                         if k.startswith("<Key-") and ev.state & 4 else (f(), "break")[-1])

        for tecla, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            self.cv.bind("<" + tecla + ">",
                         lambda e, u=dx, v=dy: self._deslocar(u, v, bool(e.state & 1)))

    def selecionar_tudo(self):
        if self._ocioso():
            self.modo.set("Selecionar")
            self._modo()
            self.sel = selecionaveis(self.doc)
            self._legenda()
            self._draw()

    def _deslocar(self, dx, dy, rapido=False):
        if not self.sel or self.modo.get() != "Selecionar" or not self._ocioso():
            return "break"
        passo = self._passo()
        if passo is None:
            self.mensagem.set("Defina um passo de grade válido para mover a seleção.")
            return "break"
        escala = passo * (10 if rapido else 1)
        doc = deepcopy(self.doc)
        transformar(self._selecionados(doc), dx*escala, dy*escala)
        self._aplicar(doc)
        return "break"

    def _painel(self, nome):
        pagina = ttk.Frame(self.lateral)
        self.lateral.add(pagina, text=nome)
        area = tk.Canvas(pagina, width=230, height=270, bg=FUNDO, highlightthickness=0)
        barra = ttk.Scrollbar(pagina, orient="vertical", command=area.yview)
        barra.pack(fill="y", side="right")
        area.configure(yscrollcommand=barra.set)
        area.pack(fill="both", expand=True)
        interior = ttk.Frame(area, padding=6)
        item = area.create_window(0, 0, window=interior, anchor="nw")
        interior.bind("<Configure>", lambda _: area.config(scrollregion=area.bbox("all")))
        area.bind("<Configure>", lambda e: area.itemconfigure(item, width=e.width))
        def rolar(e):
            area.yview_scroll(-3 if e.delta > 0 else 3, "units")
            return "break"
        def bind_local(w):
            if not w.winfo_exists():
                return
            if not isinstance(w, tk.Listbox):
                w.bind("<MouseWheel>", rolar, add="+")
            for child in w.winfo_children():
                bind_local(child)
        self._agenda.agendar(("rolagem", area), lambda: bind_local(area))
        return interior

    def _medidas(self):
        f = self._painel("Geometria")
        for i in (0, 1):
            f.columnconfigure(i, weight=1, uniform="g")
        ttk.Label(f, textvariable=self.medida, wraplength=242, foreground=VERDE).grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(0, 5))
        self.campos = {}
        def par(i, nomes, defaults):
            for j, (k, v) in enumerate(zip(nomes, defaults)):
                ttk.Label(f, text=k).grid(row=i, column=j, sticky="w")
                var = self.campos[k] = tk.StringVar(self, v)
                ttk.Entry(f, width=8, textvariable=var).grid(row=i+1, column=j, sticky="ew", padx=2)
        def linha(i, texto, fn):
            ttk.Button(f, text=texto, command=fn).grid(row=i, column=0, columnspan=2, sticky="ew", pady=3)
        par(1, ("ΔX", "ΔY"), ("0", "0"))
        par(3, ("Escala X (%)", "Escala Y (%)"), ("100", "100"))
        par(5, ("Rotação (°)", "Traço"), ("0", "0.2"))
        linha(7, "Transformar seleção", self.transformar)
        linha(8, "Aplicar largura do traço", self.largura)
        row = ttk.Frame(f)
        row.grid(row=9, column=0, columnspan=2, sticky="w")
        self._btn(row, "Duplicar", self.duplicar)
        self._btn(row, "Excluir", self.excluir)
        recortes = ttk.Frame(f)
        recortes.grid(row=19, column=0, columnspan=2, sticky="w", pady=(7,0))
        self._btn(recortes, "Copiar", self.copiar)
        self._btn(recortes, "Recortar", lambda: self.copiar(True))
        self._btn(recortes, "Colar", self.colar)
        linha(20, "Colar no lugar · camada ativa", lambda: self.colar(True))
        linha(10, "Coordenadas do nó…", self.por_numero)
        linha(11, "Dividir após o nó selecionado", self.dividir)
        linha(12, "Abrir ou fechar caminho", self.alternar)
        row = ttk.Frame(f)
        row.grid(row=13, column=0, columnspan=2, sticky="w")
        self._btn(row, "Contorno", lambda: self.colorir("stroke"))
        self._btn(row, "Preencher", lambda: self.colorir("fill"))
        linha(14, "Remover preenchimento", lambda: self.colorir("fill", "none"))
        par(15, ("Largura página", "Altura página"), ("210", "148"))
        linha(17, "Redimensionar página", self.pagina)
        ttk.Label(f, text="Cotas pela geometria, sem espessura. Traço é visual. Para cobre, use contornos fechados.",
                  wraplength=240, foreground=TEXTO).grid(row=18, column=0, columnspan=2, sticky="w")

    def _organizar(self):
        f = self._painel("Layout")
        for i in (0, 1):
            f.columnconfigure(i, weight=1, uniform="cel")
        def titulo(i, texto):
            ttk.Label(f, text=texto, foreground=VERDE,
                      font=("Segoe UI", 10, "bold")).grid(row=i, column=0, columnspan=2,
                                                        sticky="w", pady=(9,5))

        titulo(0, "Alinhar pela seleção")
        for i, (a, b, modo) in enumerate((("Esquerda", "Topo", "min"), ("Centro X", "Centro Y", "meio"),
                                           ("Direita", "Base", "max"), ("Distribuir X", "Distribuir Y", "intervalo")), 1):
            for eixo, nome in enumerate((a,b)):
                ttk.Button(f, text=nome, command=lambda e=eixo,m=modo: self._arrumar(e,m)).grid(
                    row=i, column=eixo, sticky="ew", padx=1, pady=2)
        for i, label in enumerate(("Espelhar X", "Espelhar Y")):
            ttk.Button(f, text=label, command=lambda e=i: self._arrumar(e, "espelho")).grid(
                row=5, column=i, sticky="ew", padx=1, pady=2)

        titulo(6, "Tamanho da seleção")
        titulo(10, "Matriz de elementos")
        self.layout_vars = {}
        for row, nomes in ((7, ("Largura", "Altura")), (11, ("Colunas", "Linhas")), (13, ("Passo X", "Passo Y")), (18, ("Centro X", "Centro Y"))):
            for j, chave in enumerate(nomes):
                var = self.layout_vars[chave] = tk.StringVar(self)
                ttk.Label(f, text=chave).grid(row=row,column=j,sticky="w")
                ttk.Entry(f, textvariable=var, width=8).grid(row=row+1,column=j,sticky="ew",padx=2)
        ttk.Button(f, text="Aplicar dimensões", command=self._redimensionar).grid(
            row=9,column=0,columnspan=2,sticky="ew",pady=4)
        ttk.Button(f, text="Criar matriz", command=self._matriz, style="BotaoAcento.TButton").grid(
            row=15,column=0,columnspan=2,sticky="ew",pady=5)
        ttk.Label(f, wraplength=229, text="Use a unidade das réguas. Uma dimensão vazia mantém a proporção. "
                  "Passos entre centros, incluindo o original. Cada cópia é independente. "
                  "Confira a separação entre metais.").grid(row=16,column=0,columnspan=2,sticky="w")

        titulo(17, "Matriz circular")
        self.total_polar = tk.StringVar(self)
        self.girar_polar = tk.BooleanVar(self,True)
        ttk.Label(f,text="Elementos").grid(row=20,column=0,sticky="w")
        self.entrada_polar = ttk.Entry(f,textvariable=self.total_polar,width=8)
        self.entrada_polar.grid(row=20,column=1,sticky="ew")
        ttk.Checkbutton(f,text="Girar cada elemento",variable=self.girar_polar).grid(
            row=21,column=0,columnspan=2,sticky="w")
        ttk.Button(f,text="Prévia e criação…",command=self.criar_polar,style="BotaoAcento.TButton").grid(
            row=22,column=0,columnspan=2,sticky="ew",pady=5)
        ttk.Label(f,wraplength=225,justify="left",text="Centro vazio usa o meio da página. "
                  "A seleção é o primeiro elemento. A prévia mostra os centros e o espaçamento.").grid(
                  row=23,column=0,columnspan=2,sticky="w",pady=(0,16))
        def abrir_polar():
            self.lateral.select(f.master.master)
            f.update_idletasks()
            f.master.yview_moveto(1)
            self.entrada_polar.focus_set()
        self.ver_polar = abrir_polar

    def criar_polar(self):
        if not self._ocioso():
            return
        try:
            t=self.total_polar.get().strip()
            if not t.isdecimal() or len(t)>5:
                raise ValueError("Informe o total de elementos, incluindo o original.")
            n=int(t)
            def centro(k,d):
                s=self.layout_vars[k].get().strip()
                return numero(s)*self.fator if s else self.doc[d]/2
            cx,cy=centro("Centro X","w"),centro("Centro Y","h")
            grupo,a,b,r,espaco=parametros_polares(self.doc,self.sel,n,cx,cy)
            doc,ids=matriz_polar(self.doc,self.sel,n,cx,cy,self.girar_polar.get())
        except (ValueError,OverflowError) as exc:
            self._erro(exc)
            return
        j=tk.Toplevel(self)
        j.title("Matriz circular   ·   Prévia")
        j.transient(self.winfo_toplevel())
        p=ttk.Frame(j,padding=14)
        p.pack(fill="both",expand=True)
        tela=tk.Canvas(p,width=360,height=244,background=FUNDO,highlightthickness=0)
        tela.pack()
        tela.create_oval(82,24,278,220,outline="#375563",dash=(3,4))
        tela.create_line(174,122,186,122,fill="#A6BDCC")
        tela.create_line(180,116,180,128,fill="#A6BDCC")
        for i in range(n-1,-1,-1):
            ang=math.atan2(b,a)+math.tau*i/n
            x,y=180+98*math.cos(ang),122+98*math.sin(ang)
            raio=6 if i==0 else min(4,max(1,170/n))
            tela.create_oval(x-raio,y-raio,x+raio,y+raio,outline="",fill="#FFBE68" if i==0 else VERDE)
            if n<=20:
                tela.create_text(180+114*math.cos(ang),122+114*math.sin(ang),text=str(i+1),fill="#DBE6EB")
        un=self.unidade.get()
        x,y,X,Y=limites([o for o in doc["items"] if o["id"] in ids])
        extrapola = x<0 or y<0 or X>doc["w"] or Y>doc["h"]
        resumo=(f"{n} elementos   ·   {360/n:.6g}°   ·   raio {self._unit(r)} {un}\n"
                f"Entre centros adjacentes   {self._unit(espaco)} {un}\n"
                "Laranja indica o original. Confira sobreposições e espessuras antes de fabricar.")
        ttk.Label(p,text=resumo,wraplength=348,justify="left").pack(anchor="w",pady=8)
        if extrapola:
            ttk.Label(p,text="Há geometria fora da página.",foreground="#FFBE68").pack(anchor="w")
        def confirmar():
            j.destroy()
            if self._aplicar(doc,ids):
                self.mensagem.set(f"Matriz de {n} elementos · Ctrl+Z desfaz a operação inteira.")
        ttk.Button(p,text="Criar matriz",command=confirmar,style="BotaoAcento.TButton").pack(side="right",pady=6)
        ttk.Button(p,text="Cancelar",command=j.destroy).pack(side="left")
        j.bind("<Escape>",lambda _:j.destroy())
        j.grab_set()

    def _arrumar(self, eixo, modo):
        if not self._ocioso():
            return
        doc = deepcopy(self.doc)
        itens = self._selecionados(doc)
        try:
            if modo == "espelho":
                transformar(itens, sx=-1 if eixo == 0 else 1, sy=-1 if eixo else 1)
            else:
                organizar(itens, eixo, modo)
        except (ValueError, OverflowError) as exc:
            self._erro(exc)
            return
        self._aplicar(doc)

    def _redimensionar(self):
        if not self._ocioso():
            return
        doc = deepcopy(self.doc)
        itens = self._selecionados(doc)
        try:
            x,y,X,Y = limites(itens)
            escalas = []
            for k, atual in (("Largura", X-x), ("Altura", Y-y)):
                texto = self.layout_vars[k].get().strip()
                if not texto:
                    escalas.append(None)
                    continue
                alvo = numero(texto)*self.fator
                if alvo <= 0 or atual <= 1e-12:
                    raise ValueError(f"{k} atual e desejada devem ser positivas.")
                escalas.append(alvo/atual)
            sx, sy = escalas
            if sx is sy is None:
                raise ValueError("Informe largura ou altura.")
            transformar(itens, sx=sx if sx is not None else sy, sy=sy if sy is not None else sx)
        except (ValueError, OverflowError) as exc:
            self._erro(exc)
            return
        self._aplicar(doc)

    def _matriz(self):
        if not self._ocioso():
            return
        try:
            def passo(k):
                return numero(self.layout_vars[k].get().strip() or "0") * self.fator
            col, lin = (int(self.layout_vars[k].get().strip()) for k in ("Colunas", "Linhas"))
            doc, ids = matriz(self.doc, self.sel, col, lin, passo("Passo X"), passo("Passo Y"))
        except (ValueError, OverflowError) as exc:
            self._erro(exc)
            return
        if self._aplicar(doc, ids):
            self.mensagem.set(f"Matriz {col} × {lin} criada. Ctrl+Z desfaz a operação inteira.")

    def _camadas(self):
        f = self._painel("Camadas")
        ttk.Label(f, text="Topo da lista = frente").pack(anchor="w")
        self.lista = tk.Listbox(f, bg=FOLHA, fg=TEXTO, height=7, exportselection=False,
                                selectbackground="#235647", selectforeground="white")
        self.lista.pack(fill="both", expand=True, pady=6)
        self.lista.bind("<<ListboxSelect>>", self._trocar_layer)
        for rotulo, acao in (("Nova…", "nova"), ("Renomear…", "nome"),
                        ("Alternar visibilidade", "visible"), ("Bloquear ou liberar", "locked"),
                        ("Trazer um nível à frente", "subir"), ("Levar um nível atrás", "descer"),
                        ("Mover seleção para esta", "juntar"), ("Selecionar toda a camada", "todas"),
                        ("Excluir camada vazia", "excluir")):
            ttk.Button(f, text=rotulo, command=lambda act=acao: self._layer(act)).pack(fill="x", pady=1)

    def _unit(self, x):
        return f"{x/self.fator:.7g}"

    def _unidades(self, _):
        vars_ = [self.passo] + [self.campos[k] for k in (
            "ΔX", "ΔY", "Traço", "Largura página", "Altura página")]
        try:
            vars_.extend(v for k,v in self.layout_vars.items()
                         if k not in ("Colunas", "Linhas") and v.get().strip())
            nums = [numero(v.get())*UNIDADES[self.unidade_ant] for v in vars_]
        except ValueError as exc:
            self.unidade.set(self.unidade_ant)
            self._erro(exc)
            return
        for v, n in zip(vars_, nums):
            v.set(f"{n/self.fator:.12g}")
        self.unidade_ant = self.unidade.get()
        self._sync()

    def _camada(self, layer=None):
        return next(x for x in self.doc["layers"] if x["id"] == (layer or self.layer))

    def _editavel(self):
        layer = self._camada()
        if not layer["visible"] or layer["locked"]:
            self.mensagem.set("Ative uma camada visível e desbloqueada.")
            return False
        return True

    def _selecionados(self, doc=None):
        return [s for s in (self.doc if doc is None else doc)["items"] if s["id"] in self.sel]

    def _sync(self):
        ids = [l["id"] for l in self.doc["layers"]]
        if self.layer not in ids:
            self.layer = ids[-1]
        ativas = {l["id"] for l in self.doc["layers"] if l["visible"] and not l["locked"]}
        self.sel.intersection_update(s["id"] for s in self.doc["items"] if s["layer"] in ativas)
        self.lista.delete(0, "end")
        for layer in reversed(self.doc["layers"]):
            nome = layer["name"]
            if layer["locked"]:
                nome = "■ " + nome
            if not layer["visible"]:
                nome = "Oculta · " + nome
            self.lista.insert("end", nome)
        i = len(ids)-1-ids.index(self.layer)
        self.lista.selection_set(i)
        self.lista.see(i)
        self.campos["Largura página"].set(f"{self.doc['w']/self.fator:.12g}")
        self.campos["Altura página"].set(f"{self.doc['h']/self.fator:.12g}")
        self._legenda()
        self._draw()

    def _legenda(self):
        selecionados = self._selecionados()
        modelos = [s.get("antena") for s in selecionados]
        ids = [m.get("grupo") for m in modelos if isinstance(m,dict)]
        unico = (len(ids) == len(modelos) and bool(ids) and isinstance(ids[0],str)
                 and all(k == ids[0] for k in ids))
        ativa = self._camada()
        for rotulo, ok in (("Desfazer", self.hist.antes or self.rascunho),
                           ("Refazer", self.hist.depois and not self.rascunho),
                           ("Antena…", ativa["visible"] and not ativa["locked"] and not self.rascunho),
                           ("Editar modelo…", unico and not self.rascunho),
                           ("Seleção", self.sel),
                           ("Medidas…", self.doc["items"] and not self.rascunho),
                           ("Concluir", len(self.rascunho) >= 2),
                           ("Fechar", len(self.rascunho) >= 3)):
            self.comandos[rotulo].state(["!disabled" if ok else "disabled"])
        nome = self.path.name if self.path else "Novo desenho"
        sujo = self.hist.salvo != self.doc or self.rascunho
        self.caminho.set(("* " if sujo else "") + nome[:35] + "  ·  " + self._camada()["name"][:20])
        if self.sel:
            x, y, X, Y = limites(selecionados)
            self.medida.set(f"{len(self.sel)} selecionado(s)   ·   {self.unidade.get()}\n"
                            f"X {self._unit(x)}  Y {self._unit(y)}\n"
                            f"L {self._unit(X-x)}   A {self._unit(Y-y)}")
        else:
            self.medida.set("Página em " + self.unidade.get() + "\nSelecione para ver as dimensões.")

    def _erro(self, exc):
        messagebox.showerror("Editor vetorial", str(exc) or "Operação inválida.", parent=self)

    def _ocioso(self):
        if self.rascunho or self.drag:
            self.mensagem.set("Conclua o caminho com Enter ou cancele a edição com Esc.")
            self.cv.focus_set()
            return False
        return True

    def _aplicar(self, doc, selecionados=None):
        try:
            self.hist.aplicar(doc)
        except (TypeError, ValueError, OverflowError, KeyError) as exc:
            self._erro(exc)
            self._sync()
            return False
        self.node = None
        self.cota = None
        if selecionados is not None:
            self.sel = set(selecionados)
        self._sync()
        return True

    def _trocar_layer(self, _):
        idx = self.lista.curselection()
        if idx:
            if self._ocioso():
                self.layer = self.doc["layers"][-1-int(idx[0])]["id"]
                self._legenda()
            else:
                self._sync()

    def _layer(self, act):
        if not self._ocioso():
            return
        doc = deepcopy(self.doc)
        layers = doc["layers"]
        i = layers.index(self._camada())
        atual = layers[i]
        if act in ("nova", "nome"):
            nome = simpledialog.askstring("Camada", "Nome da camada", parent=self,
                                          initialvalue="" if act == "nova" else atual["name"])
            if not nome or not nome.strip():
                return
            if act == "nova":
                layer = _camada(nome.strip())
                layers.append(layer)
                if self._aplicar(doc):
                    self.layer = layer["id"]
                    self._sync()
                return
            atual["name"] = nome.strip()
        elif act in ("visible", "locked"):
            atual[act] = not atual[act]
        elif act in ("subir", "descer"):
            j = i + (1 if act == "subir" else -1)
            if 0 <= j < len(layers):
                layers[i], layers[j] = layers[j], layers[i]
        elif act == "todas":
            if self._editavel():
                self.sel = {s["id"] for s in doc["items"] if s["layer"] == self.layer}
                self.node = None
                self._sync()
            return
        elif act == "juntar":
            if not self._editavel():
                return
            for s in self._selecionados(doc):
                s["layer"] = self.layer
        elif act == "excluir":
            if len(layers) == 1 or any(s["layer"] == self.layer for s in doc["items"]):
                self.mensagem.set("Só é possível excluir uma camada vazia se houver outra camada.")
                return
            del layers[i]
        self._aplicar(doc)

    def _valor(self, key):
        return numero(self.campos[key].get())

    def transformar(self):
        if not self._ocioso():
            return
        doc = deepcopy(self.doc)
        try:
            transformar(self._selecionados(doc), self._valor("ΔX")*self.fator, self._valor("ΔY")*self.fator,
                        self._valor("Escala X (%)")/100, self._valor("Escala Y (%)")/100,
                        self._valor("Rotação (°)"))
        except (ValueError, OverflowError) as exc:
            self._erro(exc)
            return
        self._aplicar(doc)

    def largura(self):
        if self._ocioso() and self.sel:
            doc = deepcopy(self.doc)
            try:
                w = self._valor("Traço") * self.fator
                if not 0 < w <= 1e6:
                    raise ValueError("Informe uma largura positiva para o traço.")
            except ValueError as exc:
                self._erro(exc)
                return
            for s in self._selecionados(doc):
                s["width"] = w
                if s["stroke"] == "none":
                    s["stroke"] = OURO
            self._aplicar(doc)

    def colorir(self, key, cor=None):
        if not self._ocioso() or not self.sel:
            return
        doc = deepcopy(self.doc)
        itens = self._selecionados(doc)
        if key == "fill" and cor != "none" and any(not item["closed"] for item in itens):
            self.mensagem.set("Escolha apenas caminhos fechados para o preenchimento.")
            return
        if cor is None:
            from tkinter.colorchooser import askcolor
            _, cor = askcolor(color=OURO, parent=self, title="Cor do desenho")
            if cor is None:
                return
        for s in itens:
            s[key] = cor
            if key == "stroke" and s["width"] == 0:
                s["width"] = .2
            if key == "fill" and cor == "none" and (s["stroke"] == "none" or s["width"] == 0):
                s.update(stroke=OURO, width=.2)
        self._aplicar(doc)

    def por_numero(self):
        if not self._ocioso() or self.node is None or len(self.sel) != 1:
            self.mensagem.set("Em Nós, selecione o ponto que deseja posicionar.")
            return
        doc = deepcopy(self.doc)
        i = self.node
        n = self._selecionados(doc)[0]["nodes"][i]
        texto = simpledialog.askstring("Posição do nó",
            "X e Y em " + self.unidade.get() + ", separados por espaço",
            initialvalue=f"{n[0]/self.fator:.12g} {n[1]/self.fator:.12g}", parent=self)
        if texto is None:
            return
        try:
            if len(texto.split()) != 2:
                raise ValueError("Informe duas coordenadas.")
            x, y = [numero(v)*self.fator for v in texto.split()]
        except ValueError as exc:
            self._erro(exc)
            return
        n[:] = [q+r for q, r in zip(n, [x-n[0],y-n[1]]*3)]
        if self._aplicar(doc):
            self.node = i
            self._draw()

    def pagina(self):
        if not self._ocioso():
            return
        doc = deepcopy(self.doc)
        try:
            doc["w"] = self._valor("Largura página")*self.fator
            doc["h"] = self._valor("Altura página")*self.fator
        except ValueError as exc:
            self._erro(exc)
            return
        if self._aplicar(doc):
            self.enquadrar()

    def copiar(self, recortar=False):
        if not self._ocioso():
            return
        if not self.sel or not self.sel.issubset(selecionaveis(self.doc)):
            self.mensagem.set("Selecione objetos visíveis e desbloqueados.")
            return
        if recortar and self.modo.get() == "Nós":
            self.mensagem.set("Use Selecionar para recortar um caminho inteiro.")
            return
        itens = deepcopy(self._selecionados())
        if recortar:
            doc = deepcopy(self.doc)
            doc["items"] = [s for s in doc["items"] if s["id"] not in self.sel]
            if not self._aplicar(doc, set()):
                return
        self._copiados = itens
        self._colagens = 0
        self.mensagem.set(f"{len(itens)} objeto(s) na cópia interna. Ctrl+V cola na camada ativa.")

    def colar(self, no_lugar=False):
        if not self._ocioso() or not self._editavel():
            return
        if not self._copiados:
            self.mensagem.set("Selecione objetos e copie com Ctrl+C.")
            return
        passo = self._passo()
        if not no_lugar and passo is None:
            self.mensagem.set("Confira o passo da grade ou escolha Colar no lugar.")
            return
        itens = deepcopy(self._copiados)
        _renovar_ids(itens)
        for item in itens:
            item["layer"] = self.layer
        if not no_lugar:
            delta = (self._colagens+1)*passo
            transformar(itens, dx=delta, dy=delta)
        if self._inserir(itens):
            if not no_lugar:
                self._colagens += 1
            self.modo.set("Selecionar")
            self._modo()
            self.mensagem.set(f"{len(itens)} objeto(s) colados na camada {self._camada()['name']}.")

    def duplicar(self):
        if not self._ocioso() or not self.sel:
            return
        copias = deepcopy(self._selecionados())
        _renovar_ids(copias)
        transformar(copias, 4., 4.)
        doc = deepcopy(self.doc)
        doc["items"].extend(copias)
        self._aplicar(doc, [s["id"] for s in copias])

    def excluir(self):
        if not self._ocioso() or not self.sel:
            return
        doc = deepcopy(self.doc)
        if self.node is not None and self.modo.get() == "Nós":
            s = self._selecionados(doc)[0]
            minimo = 3 if s["closed"] else 2
            if len(s["nodes"]) <= minimo:
                self.mensagem.set("Poucos nós. Use Selecionar para excluir o caminho inteiro.")
                return
            del s["nodes"][self.node]
            self._aplicar(doc)
        else:
            doc["items"] = [s for s in doc["items"] if s["id"] not in self.sel]
            self._aplicar(doc, set())

    def dividir(self):
        if not self._ocioso() or self.node is None or len(self.sel) != 1:
            self.mensagem.set("Em Nós, selecione a âncora inicial do trecho.")
            return
        doc = deepcopy(self.doc)
        s = self._selecionados(doc)[0]
        if not s["closed"] and self.node == len(s["nodes"])-1:
            self.mensagem.set("Último nó de um caminho aberto. Escolha o anterior.")
            return
        novo = self.node+1
        inserir(s, self.node)
        if self._aplicar(doc):
            self.node = novo
            self._draw()

    def alternar(self):
        if self._ocioso() and len(self.sel) == 1:
            doc = deepcopy(self.doc)
            s = self._selecionados(doc)[0]
            if not s["closed"] and len(s["nodes"]) < 3:
                self.mensagem.set("Crie pelo menos três nós para fechar este caminho.")
                return
            s["closed"] = not s["closed"]
            if not s["closed"]:
                s["fill"] = "none"
                if s["stroke"] == "none" or s["width"] == 0:
                    s.update(stroke=OURO, width=.2)
            self._aplicar(doc)

    def _inserir(self, itens):
        doc = deepcopy(self.doc)
        doc["items"].extend(itens)
        if self._aplicar(doc, [s["id"] for s in itens]):
            self.rascunho.clear()
            self._legenda()
            return True
        return False

    def _oficina(self,indice,path=None):
        if not self._ocioso():
            return
        try:
            from saga_oficina import Oficina
            if getattr(self,"oficina",None) and self.oficina.winfo_exists():
                self.oficina.lift()
                self.oficina.abas.select(indice)
                if path:
                    self.oficina.carregar(path)
            else:
                self.oficina=Oficina(self,indice,path)
            return self.oficina
        except (ImportError,OSError) as exc:
            self._erro(f"Confira Shapely 2.1.2 e VTracer 1.1.0. {exc}")

    def vetorizar(self):
        return self._oficina(0)

    def fractais(self):
        return self._oficina(1)

    def malha(self):
        return self._oficina(2)

    def inkscape(self):
        try:
            from saga_oficina import inkscape
            inkscape(self)
        except (ImportError,OSError) as exc:
            self._erro(exc)

    def antena(self):
        if not self._ocioso() or not self._editavel():
            return
        try:
            from saga_geometrias import dialogo_antena
            itens = dialogo_antena(self, self.layer, (self.doc["w"]/2, self.doc["h"]/2))
            if itens and self._inserir(itens):
                self.modo.set("Selecionar")
                self._modo()
        except (ValueError, KeyError, TypeError, OverflowError, ImportError) as exc:
            self._erro(exc)

    def editar_modelo(self):
        if not self._ocioso():
            return
        from saga_geometrias import dialogo_antena, regenerar, vinculo
        try:
            grupo, _ = vinculo(self.doc, self.sel)
            modelo = grupo[0]["antena"]
            itens = dialogo_antena(self, grupo[0]["layer"], (0,0), anterior=modelo)
            if not itens:
                return
            doc, ids = regenerar(self.doc, self.sel, itens[0]["antena"]["valores"])
            if self._aplicar(doc, ids):
                self.mensagem.set("Modelo atualizado. Confira alimentação, escala e separação.")
        except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
            self._erro(exc)

    def undo(self, refazer=False):
        if self.drag or self.rascunho:
            if self.rascunho and not self.drag and not refazer:
                self.rascunho.pop()
                self._legenda()
                self._draw()
            else:
                self.cancelar()
            return
        self.hist.voltar(refazer)
        self.node = self.cota = None
        self._sync()

    def cancelar(self):
        self.drag = self.preview = self.cota = self.node = None
        self.rascunho.clear()
        self._legenda()
        self._draw()

    def _modo(self, foco=True):
        if self.rascunho:
            self.modo.set("Bézier")
            self._ocioso()
            return
        self.cancelar()
        modo = self.modo.get()
        self.cv.configure(cursor="arrow" if modo == "Selecionar" else "crosshair")
        self.mensagem.set({
            "Selecionar": "Arraste no fundo para cercar. Shift soma ou alterna. Setas movem · Shift ×10 · Ctrl+A seleciona · 3 amplia · 5 página.",
            "Nós": "Selecione um traço e arraste um nó ou uma alça. Shift + arraste o nó cria alças. Delete remove o nó.",
            "Bézier": "Clique cria vértice. Arraste cria alças. Enter termina. Clique no início para fechar. Esc cancela.",
            "Cota": "Arraste para medir distância e projeções. Ângulo a partir de +X, positivo no sentido horário. Cota temporária.",
        }.get(modo, "Arraste do primeiro ao segundo ponto. Esc cancela."))
        if foco:
            self.cv.focus_set()

    def concluir(self, fechar=False):
        if self.drag or not self.rascunho:
            return
        if len(self.rascunho) < (3 if fechar else 2):
            self.mensagem.set("Adicione outro nó ou pressione Esc.")
            return
        self._inserir([_item(self.layer, deepcopy(self.rascunho), fechar)])

    def confirmar_saida(self):
        if self.drag or self.rascunho:
            if not messagebox.askyesno("Desenho em curso", "Descartar o traçado ainda não concluído?",
                                       parent=self):
                return False
        if self.hist.salvo == self.doc:
            return True
        op = messagebox.askyesnocancel("Desenho alterado", "Salvar o desenho antes de continuar?",
                                        parent=self)
        return op is False or (op is True and self._salvar(self.path))

    def _substituir(self, doc, path=None):
        novo = Historico(doc)
        if not self.confirmar_saida():
            return
        if path is not None and path == self.path:
            novo = Historico(abrir_documento(path))
        self.hist = novo
        self._anterior = None
        self._encaixar = True
        self.path = path
        if path is None and doc["items"]:
            self.hist.salvo = None
        self.layer = self.doc["layers"][-1]["id"]
        self.sel.clear()
        self.cancelar()
        self._sync()
        self.enquadrar()

    def novo(self):
        self._substituir(documento())

    def abrir(self):
        path = filedialog.askopenfilename(parent=self, title="Abrir desenho",
            filetypes=[("Desenhos e imagens", "*.sagavec *.svg *.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp"),
                       ("SAGA", "*.sagavec"), ("SVG", "*.svg"),
                       ("Vetorizar imagem", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp")])
        if not path:
            return
        try:
            if Path(path).suffix.lower() in {".png",".jpg",".jpeg",".tif",".tiff",".bmp",".webp"}:
                return self._oficina(0,path)
            doc = abrir_documento(path)
            self._substituir(doc, Path(path) if path.lower().endswith(".sagavec") else None)
        except (OSError, UnicodeError, KeyError, AttributeError, TypeError, ValueError, OverflowError, RecursionError) as exc:
            self._erro(exc)

    def salvar(self, escolher=False):
        return self._ocioso() and self._salvar(None if escolher else self.path)

    def relatorio_cotas(self):
        from saga_cotas import abrir_cotas
        return abrir_cotas(self)

    def exportar(self):
        if self._ocioso():
            self._salvar(None, svg=True)

    def _salvar(self, path, svg=False):
        ext = ".svg" if svg else ".sagavec"
        if not path:
            path = filedialog.asksaveasfilename(parent=self, defaultextension=ext,
                filetypes=[("SVG" if svg else "Desenho SAGA", "*"+ext)])
        if not path:
            return False
        try:
            if Path(path).suffix.lower() != ext:
                raise ValueError("Use a extensão " + ext)
            gravar_documento(path, self.doc)
            if not svg:
                self.path = Path(path)
                self.hist.salvo = deepcopy(self.doc)
                self._legenda()
            self.mensagem.set("Exportação SVG concluída." if svg else "Desenho salvo.")
            return True
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            self._erro(exc)
            return False

    def _resize(self, _):
        if self._encaixar:
            self.enquadrar()
        else:
            self._draw()

    def _ver(self, caixa, lembrar=True):
        if self.drag:
            return
        v = vista(self.cv.winfo_width(), self.cv.winfo_height(), caixa)
        if v is None:
            self._encaixar = True
            return
        if lembrar and not self._encaixar and v != (self.z, self.ox, self.oy):
            self._anterior = self.z, self.ox, self.oy
        self._encaixar = False
        self.z, self.ox, self.oy = v
        self._draw()

    def enquadrar(self):
        self._ver((0, 0, self.doc["w"], self.doc["h"]))

    def ver_selecao(self):
        if not self.sel:
            self.mensagem.set("Selecione um ou mais objetos para ampliar.")
            return
        self._ver(limites(self._selecionados()))

    def vista_anterior(self):
        if self._anterior is not None and not self.drag:
            atual = self.z, self.ox, self.oy
            self.z, self.ox, self.oy = self._anterior
            self._anterior = atual
            self._encaixar = False
            self._draw()

    def _xy(self, p):
        return p[0]*self.z+self.ox, p[1]*self.z+self.oy

    def _world(self, e):
        return (e.x-self.ox)/self.z, (e.y-self.oy)/self.z

    def _zoom(self, mult, e=None):
        if not self.drag:
            self._anterior = self.z, self.ox, self.oy
            self._encaixar = False
            x = self.cv.winfo_width()/2 if e is None else e.x
            y = self.cv.winfo_height()/2 if e is None else e.y
            v = min(200., max(1e-6, self.z*mult))
            self.ox, self.oy = x-(x-self.ox)*v/self.z, y-(y-self.oy)*v/self.z
            self.z = v
            self._draw()
        return "break"

    def _pan(self, e):
        if self.drag:
            return
        if e.type == tk.EventType.ButtonPress or not hasattr(self, "_pan_inicio"):
            self._anterior = self.z, self.ox, self.oy
            self._encaixar = False
            self._pan_inicio = e.x, e.y, self.ox, self.oy
        x, y, dx, dy = self._pan_inicio
        self.ox, self.oy = dx+e.x-x, dy+e.y-y
        self._draw()

    def _passo(self):
        try:
            p = numero(self.passo.get())*self.fator
            if 1e-6 <= p <= 1e6:
                return p
        except ValueError:
            pass
        return None

    def _ajustar(self, ponto, ignorar=None, menos=None):
        self._ultimo_encaixe = None
        if not self.snap.get():
            return ponto
        x, y = ponto
        perto, melhor = 7/self.z, None
        ignorar = ignorar or set()
        visiveis = {l["id"] for l in self.doc["layers"] if l["visible"]}
        for s in self.doc["items"]:
            if s["id"] in ignorar or s["layer"] not in visiveis:
                continue
            for i, n in enumerate(s["nodes"]):
                if menos == (s["id"], i):
                    continue
                d = math.hypot(n[0]-x, n[1]-y)
                if d < perto:
                    perto, melhor = d, (n[0], n[1])
        if melhor:
            self._ultimo_encaixe = melhor
            return melhor
        p = self._passo()
        return (round(x/p)*p, round(y/p)*p) if p else ponto

    def _hit(self, e):
        if self._agenda.pendente("render"):
            self._render()
        for item in reversed(self.cv.find_overlapping(e.x-4, e.y-4, e.x+4, e.y+4)):
            if item in self.alvos:
                return self.alvos[item]
        return None

    def _down(self, e):
        self.cv.focus_set()
        if self.drag or e.x < 40 or e.y < 22:
            return
        modo = self.modo.get()
        raw = self._world(e)
        self.inicio_tela = (e.x, e.y)
        atual = self._ajustar(raw)
        self.cota = None
        shift = bool(e.state & 1)
        if modo in ("Selecionar", "Nós"):
            alvo = self._hit(e)
            if not alvo:
                if modo == "Selecionar":
                    self.drag = ("caixa", raw, set(self.sel) if shift else set())
                    self._fim_caixa = raw
                    self._ultimo_encaixe = None
                elif not shift:
                    self.sel.clear()
                self.node = None
            else:
                item, idx, alca = alvo
                if modo == "Nós":
                    self.sel = {item}
                    self.node = idx
                    if idx is not None:
                        self.drag = ("no", item, idx, alca, shift)
                elif shift:
                    self.sel.symmetric_difference_update([item])
                else:
                    if item not in self.sel:
                        self.sel = {item}
                    origem = min((n[:2] for s in self._selecionados() for n in s["nodes"]),
                                 key=lambda p: math.dist(p, raw))
                    self.drag = ("mover", raw, origem)
            self._legenda()
        elif modo == "Cota":
            self.cota = atual, atual
            self.drag = ("cota", atual)
        elif self._editavel():
            if modo == "Bézier":
                if len(self.rascunho) >= 3 and math.dist(raw, self.rascunho[0][:2])*self.z < 8:
                    self.concluir(True)
                    return
                if len(self.rascunho) >= 12000:
                    self.mensagem.set("Limite de 12 000 nós. Volte um nó com Ctrl+Z.")
                    return
                self.rascunho.append(_no(*atual))
                self.drag = ("bezier", atual)
                self._legenda()
            else:
                self.drag = ("forma", atual, modo)
        self._draw()

    def _motion(self, e):
        raw = self._world(e)
        self.pos.set(f"{self._unit(raw[0])}  ×  {self._unit(raw[1])} {self.unidade.get()}")
        if not self.drag:
            return
        acao, *dados = self.drag
        if acao == "caixa":
            self._fim_caixa = raw
        elif acao == "mover":
            inicio, p = dados
            dx, dy = raw[0]-inicio[0], raw[1]-inicio[1]
            if math.hypot(dx, dy)*self.z < 2:
                self.preview = None
            else:
                X, Y = self._ajustar((p[0]+dx, p[1]+dy), ignorar=self.sel)
                self.preview = deepcopy(self.doc)
                transformar(self._selecionados(self.preview), X-p[0], Y-p[1])
        elif acao == "no":
            if math.dist(self.inicio_tela, (e.x, e.y)) < 2:
                self.preview = None
                self._draw()
                return
            nome, i, alca, shift = dados
            self.preview = deepcopy(self.doc)
            n = self._selecionados(self.preview)[0]["nodes"][i]
            x, y = self._ajustar(raw, menos=(nome, i))
            if alca:
                n[alca:alca+2] = [x, y]
            elif shift:
                n[2:] = [2*n[0]-x, 2*n[1]-y, x, y]
            else:
                dx, dy = x-n[0], y-n[1]
                n[:] = [t+dv for t, dv in zip(n, [dx, dy]*3)]
        elif acao == "bezier":
            x, y = dados[0]
            X, Y = self._ajustar(raw)
            self.rascunho[-1][2:] = [2*x-X, 2*y-Y, X, Y]
        elif acao == "forma":
            self.preview = forma(self.layer, dados[1], dados[0], self._ajustar(raw))
        elif acao == "cota":
            self.cota = dados[0], self._ajustar(raw)
        self._draw()

    def _up(self, e):
        if not self.drag:
            return
        self._motion(e)
        acao = self.drag[0]
        if acao == "caixa":
            _, inicio, base = self.drag
            if math.dist(self.inicio_tela, (e.x, e.y)) >= 3:
                base |= selecionaveis(self.doc, inicio, self._fim_caixa)
            self.sel = base
            self._legenda()
        temp = self.preview
        self.drag = self.preview = None
        if acao in ("mover", "no") and temp is not None:
            i = self.node
            if self._aplicar(temp):
                self.node = i
        elif acao == "forma" and temp:
            x, y, X, Y = limites([temp])
            if (X > x and Y > y) or (len(temp["nodes"]) == 2 and (X > x or Y > y)):
                self._inserir([temp])
        self._draw()

    def _draw(self):
        self._agenda.agendar("render", self._render)

    def _tracar(self, s, camada_editavel, destaque=False):
        if (s["closed"] and len(s["nodes"])==3 and s["fill"]!="none" and s["stroke"]=="none"
            and all(n[0]==n[2]==n[4] and n[1]==n[3]==n[5] for n in s["nodes"])):
            pts=[self._xy(n) for n in s["nodes"]]
            if (max(p[0] for p in pts)<0 or min(p[0] for p in pts)>self.w
                or max(p[1] for p in pts)<0 or min(p[1] for p in pts)>self.h):
                return
            cor="#6e4832" if self.arestas.get() else ""
            if destaque and len(self.sel)<400:
                cor=VERDE
            item=self.cv.create_polygon(pts,fill=s["fill"],outline=cor)
            if camada_editavel:
                self.alvos[item]=(s["id"],None,None)
            return
        pts = [*self._xy(s["nodes"][0])]
        for seg in segmentos(s):
            for p in _pontos(seg, .4/self.z, self.depth):
                pts.extend(self._xy(p))
        if len(pts) < 4:
            return
        fill = s["fill"]
        itens = []
        if fill != "none" and len(pts) >= 6:
            itens.append(self.cv.create_polygon(*pts, fill=fill, outline=""))
        if destaque or (s["stroke"] != "none" and s["width"] > 0):
            itens.append(self.cv.create_line(*pts, fill=VERDE if destaque else s["stroke"],
                width=min(1000, max(1.5 if destaque else 1., s["width"]*self.z)),
                joinstyle="round"))
        if camada_editavel:
            for item in itens:
                self.alvos[item] = (s["id"], None, None)

    def _nos(self, s):
        cv = self.cv
        if self.node is not None and self.node < len(s["nodes"]):
            n = s["nodes"][self.node]
            x, y = self._xy(n)
            for j in (2, 4):
                X, Y = self._xy(n[j:j+2])
                if math.hypot(x-X, y-Y) < 2:
                    continue
                cv.create_line(x,y,X,Y,fill=TEXTO,dash=(3, 3))
                a = cv.create_oval(X-4,Y-4,X+4,Y+4,fill=OURO,outline=FUNDO)
                self.alvos[a] = (s["id"], self.node, j)
        for i, n in enumerate(s["nodes"]):
            x, y = self._xy(n)
            if -5 < x < self.w+5 and -5 < y < self.h+5:
                a = cv.create_rectangle(x-4,y-4,x+4,y+4,
                    outline=TEXTO, fill=OURO if i == self.node else FOLHA)
                self.alvos[a] = (s["id"], i, 0)

    def _grade(self, reguas=False):
        cv = self.cv
        if reguas:
            cv.create_rectangle(0, 0, self.w, 21, fill="#1c2d38", outline="")
            cv.create_rectangle(0, 0, 39, self.h, fill="#1c2d38", outline="")
            cv.create_text(20, 10, text=self.unidade.get(), fill=VERDE)
        p = self._passo()
        if p is None:
            self.mensagem.set("O passo de encaixe deve valer entre 0,000001 e 1 000 000 mm. Corrija o valor.")
        step = p or self.fator
        while step*self.z < (66 if reguas else 10):
            step *= 2
        if reguas:
            while step*self.z > 155:
                step /= 2
        for horiz, origem, minimo, fim in ((True,self.ox,40,self.w), (False,self.oy,22,self.h)):
            delta = step*self.z
            for i in range(math.ceil((minimo-origem)/delta), math.floor((fim-origem)/delta)+1):
                px = origem+i*delta
                if not reguas:
                    pontos = (px,22,px,self.h) if horiz else (40,px,self.w,px)
                    cv.create_line(*pontos, fill="#2a3c46" if i % 5 == 0 else "#1f2d35")
                else:
                    pontos = (px,15,px,21) if horiz else (33,px,39,px)
                    cv.create_line(*pontos, fill=TEXTO)
                    cv.create_text(px if horiz else 15, 8 if horiz else px,
                        text=f"{i*step/self.fator:.5g}", fill=TEXTO, font=("Segoe UI",8),
                        angle=0 if horiz else 90)

    def _render(self):
        if self._agenda.fechada:
            return
        # _hit também pode pedir uma pintura síncrona entre dois eventos de mouse.
        self._agenda.cancelar("render")
        cv = self.cv
        self.w, self.h = cv.winfo_width(), cv.winfo_height()
        self.comandos["Anterior"].state(["disabled" if self._anterior is None else "!disabled"])
        self.escala_tela.set(f"{self.z:.4g} px/mm   ·   {len(self.doc['items'])} objetos")
        cv.delete("all")
        self.alvos = {}
        doc = self.preview if self.preview is not None and "items" in self.preview else self.doc
        cv.create_rectangle(self.ox, self.oy, *self._xy((doc["w"], doc["h"])),
                            fill=FOLHA, outline="#476879")
        if self.grid_on.get():
            self._grade()
        grupos = {l["id"]: [] for l in doc["layers"]}
        for s in doc["items"]:
            grupos[s["layer"]].append(s)
        total = sum(len(s["nodes"]) for s in doc["items"]) + len(self.rascunho)
        self.depth = max(0, min(9, math.ceil(math.log2(max(1, total/210)))))
        for l in doc["layers"]:
            if l["visible"]:
                for s in grupos[l["id"]]:
                    self._tracar(s, not l["locked"], s["id"] in self.sel)
        if self.sel:
            items = self._selecionados(doc)
            x, y, X, Y = limites(items)
            cv.create_rectangle(*self._xy((x,y)), *self._xy((X,Y)), outline=VERDE, dash=(3,4))
            if self.modo.get() == "Nós" and len(items) == 1:
                self._nos(items[0])
        if self.preview and "nodes" in self.preview:
            self._tracar(self.preview, False, True)
        if self.rascunho:
            self._tracar(_item(self.layer, self.rascunho), False, True)
            for n in self.rascunho:
                x, y = self._xy(n)
                cv.create_rectangle(x-3, y-3, x+3, y+3, fill=VERDE)
            n = self.rascunho[-1]
            cv.create_line(*self._xy(n[2:4]), *self._xy(n[4:]), fill=OURO)
        if self.drag and self.drag[0] == "caixa":
            p, q = self._xy(self.drag[1]), self._xy(self._fim_caixa)
            cv.create_rectangle(*p, *q, outline=VERDE, width=2, dash=(6,3))
        if self.drag and self._ultimo_encaixe:
            x, y = self._xy(self._ultimo_encaixe)
            cv.create_oval(x-6,y-6,x+6,y+6, outline=OURO, width=2)
            cv.create_text(x+11,y-11, text="Nó", anchor="sw", fill=OURO)
        if self.cota:
            a,b = self.cota
            x,y = self._xy(a)
            X,Y = self._xy(b)
            cv.create_line(x,y,X,Y,fill=VERDE,width=2,arrow="both")
            dx, dy = b[0]-a[0], b[1]-a[1]
            dist = math.hypot(dx, dy)
            angulo = f"  ·  {math.degrees(math.atan2(dy, dx)):.2f}°" if dist else ""
            texto = self._unit(dist)+" "+self.unidade.get()+angulo
            if dx and dy:
                cv.create_line(x,y,X,y,X,Y,fill="#69938d",dash=(4,4))
            texto += f"\nΔx {self._unit(dx)}   Δy {self._unit(dy)}"
            rot = cv.create_text((x+X)/2,(y+Y)/2-24,text=texto,fill="#e3fff7",
                                 font=("Segoe UI",10,"bold"),justify="center")
            l,t,r,bx = cv.bbox(rot)
            cv.move(rot, max(49-l, min(0, self.w-9-r)), max(29-t, min(0, self.h-6-bx)))
            l,t,r,bx = cv.bbox(rot)
            papel = cv.create_rectangle(l-7,t-4,r+7,bx+4,fill="#132b30",outline="#38615f")
            cv.tag_lower(papel, rot)
        self._grade(True)
