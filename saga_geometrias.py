"""Contornos físicos iniciais. O eixo Y cresce para baixo, comprimentos em mm."""
from math import isfinite, sqrt, hypot
from copy import deepcopy
from uuid import uuid4
import tkinter as tk
from tkinter import ttk

C = 299_792_458.0


def _valor(x, campo):
    try:
        n = float(str(x).strip().replace(",", "."))
        if 0 < n < 1e7 and isfinite(n):
            return n
    except (TypeError, ValueError, OverflowError):
        pass
    raise ValueError(f"{campo} precisa de um valor positivo e finito.")


def dimensoes_patch(mhz, er, h):
    """Patch retangular TM10, aproximação de linha de transmissão, sem alimentação."""
    lam = C / (_valor(mhz, "Frequência") * 1000)
    er, h = _valor(er, "Permissividade"), _valor(h, "Altura")
    if er < 1 or not isfinite(lam):
        raise ValueError("Use εr ≥ 1 e verifique a frequência.")
    w = .5 * lam * sqrt(2 / (er + 1))
    if w <= h:
        raise ValueError("A aproximação requer largura maior que a espessura.")
    eff = (er + 1)/2 + (er - 1)/2 / sqrt(1 + 12*h/w)
    dl = .412*h * (eff+.3)*(w/h+.264) / ((eff-.258)*(w/h+.8))
    comprimento = lam/(2*sqrt(eff)) - 2*dl
    if not (0 < comprimento < 1e6 and 0 < w < 1e6):
        raise ValueError("Dimensões fora da faixa de desenho.")
    return w, comprimento


def gerar(tipo, camada, centro, **params):
    cx, cy = centro
    def ret(x, y, w, h):
        pontos = [(x,y), (x+w,y), (x+w,y+h), (x,y+h)]
        if not (0 < w < 1e6 and 0 < h < 1e6 and
                all(isfinite(v) and abs(v) < 1e6 for par in pontos for v in par)):
            raise ValueError("Confira os limites e as dimensões.")
        return dict(id="a"+uuid4().hex, layer=camada, closed=True,
                    nodes=[[u,v,u,v,u,v] for u,v in pontos],
                    stroke="#FFB963", fill="#D48B3E", width=0.0)
    if tipo == "Patch por medidas":
        w = _valor(params["w"], "Largura")
        h = _valor(params["l"], "Comprimento")
        return [ret(cx-w/2, cy-h/2, w, h)]
    if tipo == "Gravata-borboleta":
        total = _valor(params["total"], "Distância entre pontas")
        altura = _valor(params["altura"], "Altura externa")
        ponta = _valor(params["ponta"], "Altura na alimentação")
        gap = _valor(params["gap"], "Vão")
        if not (gap < total and ponta < altura):
            raise ValueError("Use um vão menor que o total e pontas mais estreitas que as bordas.")
        w = (total-gap)/2
        esq = ret(cx-total/2, cy-altura/2, w, altura)
        dir_ = ret(cx+gap/2, cy-altura/2, w, altura)
        for objeto, indices in ((esq,(1,2)), (dir_,(0,3))):
            for i, desvio in zip(indices, (-ponta/2,ponta/2)):
                no = objeto["nodes"][i]
                no[1::2] = [cy+desvio]*3
        return [esq, dir_]
    if tipo == "Patch retangular":
        w, h = dimensoes_patch(params["mhz"], params["er"], params["h"])
        return [ret(cx-w/2, cy-h/2, w, h)]
    if tipo not in ("Dipolo impresso", "Dipolo por medidas"):
        raise ValueError("Modelo desconhecido.")
    largura = _valor(params["largura"], "Largura")
    gap = _valor(params["gap"], "Vão")
    if tipo == "Dipolo impresso":
        k = _valor(params["k"], "Fator")
        if k > 1:
            raise ValueError("O fator de encurtamento deve ser ≤ 1.")
        total = k*C/(2000*_valor(params["mhz"], "Frequência"))
    else:
        total = _valor(params["total"], "Distância entre pontas")
    if total <= gap:
        raise ValueError("O vão precisa ser menor que a distância entre pontas.")
    braco = (total-gap)/2
    return [ret(cx-total/2, cy-largura/2, braco, largura),
            ret(cx+gap/2, cy-largura/2, braco, largura)]


def parametrizar(tipo, camada, centro, **params):
    formas = gerar(tipo, camada, centro, **params)
    grupo = uuid4().hex
    for i, s in enumerate(formas):
        s["antena"] = {"modelo": tipo, "grupo": grupo, "parte": i,
                       "valores": {k: _valor(v, k) for k, v in params.items()}}
    return formas


def vinculo(doc, selecao):
    """Recupera posição e orientação apenas se a geometria conservar o modelo."""
    itens = [s for s in doc["items"] if s["id"] in selecao]
    if not itens or any(not isinstance(s.get("antena"), dict) for s in itens):
        raise ValueError("Selecione uma antena gerada no editor e salva em SAGAVEC.")
    meta = itens[0]["antena"]
    grupo, tipo, valores = meta.get("grupo"), meta.get("modelo"), meta.get("valores")
    if (not isinstance(grupo, str) or not grupo or not isinstance(valores, dict)
            or any(s["antena"].get("grupo") != grupo for s in itens)):
        raise ValueError("Selecione apenas um modelo paramétrico.")
    partes = [s for s in doc["items"] if isinstance(s.get("antena"),dict)
              and s["antena"].get("grupo") == grupo]
    if any(type(s["antena"].get("parte")) is not int for s in partes):
        raise ValueError("O desenho não informa a ordem das partes da antena.")
    partes.sort(key=lambda s: s["antena"]["parte"])
    camada = partes[0]["layer"]
    if not any(l["id"] == camada and l["visible"] and not l["locked"] for l in doc["layers"]):
        raise ValueError("Libere e exiba a camada antes de editar o modelo.")
    base = gerar(tipo, camada, (0,0), **valores)
    if len(base) != len(partes):
        raise ValueError("Modelo incompleto. Mantenha as partes originais na mesma camada.")
    erro = ("O contorno foi alterado. Para preservar suas edições, o SAGA não o substituiu. "
            "Use Desfazer ou insira outra antena.")
    for i, s in enumerate(partes):
        m = s["antena"]
        if (s["layer"] != camada or m.get("valores") != valores or m.get("modelo") != tipo
                or m["parte"] != i or len(s["nodes"]) != 4 or not s["closed"]):
            raise ValueError(erro)
    a, b, c, d = partes[0]["nodes"]
    def versor(x,y):
        norma = hypot(x,y)
        if norma < 1e-9:
            raise ValueError(erro)
        return x/norma,y/norma
    # O eixo longitudinal une os centros das faces, inclusive para trapézios.
    u = versor((b[0]-a[0])+(c[0]-d[0]), (b[1]-a[1])+(c[1]-d[1]))
    v = versor(d[0]-a[0],d[1]-a[1])
    if abs(u[0]*v[0]+u[1]*v[1]) > 1e-8:
        raise ValueError(erro)
    x,y = base[0]["nodes"][0][:2]
    centro = (a[0]-x*u[0]-y*v[0], a[1]-x*u[1]-y*v[1])
    def projetar(p, q):
        return centro[0]+p*u[0]+q*v[0], centro[1]+p*u[1]+q*v[1]
    for modelo, atual in zip(base, partes):
        for ideal, real in zip(modelo["nodes"], atual["nodes"]):
            for j in (0,2,4):
                X,Y = projetar(*ideal[j:j+2])
                if hypot(X-real[j], Y-real[j+1]) > 1e-7:
                    raise ValueError(erro)
    return partes, projetar


def regenerar(doc, selecao, valores):
    partes, projetar = vinculo(doc, selecao)
    meta = partes[0]["antena"]
    formas = parametrizar(meta["modelo"], partes[0]["layer"], (0,0), **valores)
    substitutos = {}
    for anterior, nova in zip(partes, formas):
        nova["antena"]["grupo"] = meta["grupo"]
        for k in ("id", "stroke", "width", "fill"):
            nova[k] = anterior[k]
        for no in nova["nodes"]:
            for j in (0,2,4):
                no[j:j+2] = projetar(*no[j:j+2])
        substitutos[nova["id"]] = nova
    saida = deepcopy(doc)
    saida["items"] = [substitutos.get(s["id"], s) for s in saida["items"]]
    return saida, set(substitutos)


def _miniatura(cv, formas):
    """Prévia ortográfica dos modelos poligonais no sistema local, antes da rotação."""
    cv.delete("all")
    w, h = max(330, cv.winfo_width()), int(cv.cget("height"))
    if not formas:
        cv.create_text(w/2,h/2, text="Preencha as dimensões para visualizar o metal.",
                       fill="#9baeb6", width=w-30, justify="center")
        return
    pontos = [no[:2] for item in formas for no in item["nodes"]]
    x, y = (min(p[i] for p in pontos) for i in (0,1))
    X, Y = (max(p[i] for p in pontos) for i in (0,1))
    z = min((w-96)/max(1e-12,X-x), (h-54)/max(1e-12,Y-y))
    cx, cy = (w-42)/2, h/2+3
    def tela(px,py):
        return (cx+z*(px-(x+X)/2), cy+z*(py-(y+Y)/2))
    a,b = tela(x,y)
    A,B = tela(X,Y)
    cv.create_line(10,cy,w-10,cy,fill="#334c50",dash=(3,4))
    cv.create_line(cx,8,cx,h-8,fill="#334c50",dash=(3,4))
    for item in formas:
        coords = [v for no in item["nodes"] for v in tela(*no[:2])]
        cv.create_polygon(*coords, fill="#c48242",outline="#ffc16d",width=1)
    cor = "#7cdfc4"
    cv.create_line(a,19,A,19,arrow="both",fill=cor)
    cv.create_text(cx,10,text=f"{X-x:.5g} mm",fill=cor)
    cv.create_line(A+9,b,A+9,B,arrow="both",fill=cor)
    cv.create_text(A+14,cy,text=f"{Y-y:.5g}",anchor="w",fill=cor)
    if len(formas) == 2:
        gap = formas[0]["antena"]["valores"]["gap"]
        cv.create_text(cx,h-10,text=f"Vão  {gap:.5g} mm",fill="#fac579")
        cv.create_line(cx,h-20,cx,cy+3,fill="#fac579",dash=(2,2),arrow="last")


def dialogo_antena(pai, layer_id, centro_mm, anterior=None):
    """Gera uma única operação de inserção; não altera o documento ao cancelar."""
    campos = {
        "Dipolo impresso": (("mhz","Frequência (MHz)"), ("k","Fator de encurtamento (0 < k ≤ 1)"),
                            ("largura","Largura de cada braço (mm)"), ("gap","Vão de alimentação (mm)")),
        "Dipolo por medidas": (("total","Distância entre pontas (mm)"),
                              ("largura","Largura de cada braço (mm)"), ("gap","Vão de alimentação (mm)")),
        "Gravata-borboleta": (("total","Extensão total (mm)"), ("altura","Altura externa (mm)"),
                               ("ponta","Altura junto ao vão (mm)"), ("gap","Vão de alimentação (mm)")),
        "Patch por medidas": (("w","Largura (mm)"), ("l","Comprimento (mm)")),
        "Patch retangular": (("mhz","Frequência (MHz)"), ("er","Permissividade relativa εr"),
                             ("h","Espessura do substrato (mm)")),
    }
    win = tk.Toplevel(pai)
    win.transient(pai.winfo_toplevel())
    win.title("Geometria paramétrica")
    body = ttk.Frame(win, padding=16)
    body.pack(fill="both", expand=True)
    titulo = "Editar o modelo completo" if anterior else "Inserir na camada ativa"
    ttk.Label(body, text=titulo, font=("Segoe UI", 12, "bold")).pack(anchor="w")
    tipo = ttk.Combobox(body, values=list(campos), state="readonly")
    tipo.pack(fill="x", pady=9)
    if anterior:
        tipo.set(anterior["modelo"])
        tipo.configure(state="disabled")
    else:
        tipo.current(0)
    painel = ttk.Frame(body)
    painel.pack(fill="x")
    painel.columnconfigure(1, weight=1)
    amostra = tk.Canvas(body, width=416, height=126 if win.winfo_screenheight()>=790 else 92,
                        background="#0d171c", highlightthickness=1, highlightbackground="#31474f")
    amostra.pack(fill="x", pady=(8,0))
    estado = ttk.Label(body, foreground="#FFB963", wraplength=410)
    estado.pack(fill="x", pady=8)
    nota = ttk.Label(body, wraplength=410)
    nota.pack(fill="x")
    resposta = []
    variaveis = {}
    def calcular():
        return parametrizar(tipo.get(), layer_id, centro_mm, **{k:v.get() for k,v in variaveis.items()})
    def prever(*_):
        try:
            formas = calcular()
            _miniatura(amostra, formas)
            nos = [n for item in formas for n in item["nodes"]]
            larg, alt = [max(n[i] for n in nos)-min(n[i] for n in nos) for i in (0,1)]
            estado.config(text=f"Extensão total   {larg:.4f} × {alt:.4f} mm", foreground="#58D5AF")
            inserir.state(["!disabled"])
        except (ValueError, ArithmeticError) as e:
            _miniatura(amostra, [])
            estado.config(text=str(e), foreground="#FFB963")
            inserir.state(["disabled"])
    def aplicar():
        resposta.extend(calcular())
        win.destroy()
    def montar(*_):
        for child in painel.winfo_children():
            child.destroy()
        variaveis.clear()
        dica = {
            "Dipolo impresso": "A distância entre pontas é k·λ/2 no espaço livre.",
            "Dipolo por medidas": "O comprimento informado inclui o vão central.",
            "Gravata-borboleta": "Os dois trapézios têm faces paralelas no vão. O balun e a alimentação ficam fora do desenho.",
        }.get(tipo.get(), "Apenas o metal superior. Faltam substrato, alimentação e plano de terra.")
        nota.configure(text=dica + " Confira o casamento na bancada. A prévia usa eixos locais.")
        for i,(k,nome) in enumerate(campos[tipo.get()]):
            v = variaveis[k] = tk.StringVar(painel, str(anterior["valores"][k]) if anterior else "")
            ttk.Label(painel, text=nome).grid(row=i,column=0,sticky="w",pady=4,padx=(0,14))
            ttk.Entry(painel, textvariable=v, width=16).grid(row=i,column=1,sticky="ew")
            v.trace_add("write", prever)
        prever()
    botoes = ttk.Frame(body)
    botoes.pack(fill="x", pady=(14,0))
    inserir = ttk.Button(botoes, text="Atualizar" if anterior else "Inserir", command=aplicar, style="BotaoAcento.TButton")
    inserir.pack(side="right")
    ttk.Button(botoes,text="Cancelar",command=win.destroy).pack(side="right",padx=5)
    amostra.bind("<Configure>", prever)
    tipo.bind("<<ComboboxSelected>>", montar)
    win.bind("<Escape>", lambda e:win.destroy())
    montar()
    win.grab_set()
    pai.wait_window(win)
    return resposta or None
