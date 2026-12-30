"""Medição geométrica de caminhos 2D. Coordenadas internas em milímetros."""
import csv
from io import StringIO
from math import dist, fsum
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from saga_editor import limites, segmentos, subdividir

TOL_MM = 0.001
MAX_PASSOS = 160000


def _area(seg, origem):
    """Integral (x dy - y dx)/2 pelos coeficientes da cúbica, com sinal."""
    def pol(a, b, c, d, o):
        return a-o, 3*(b-a), 3*((c-b)-(b-a)), (d-c)-2*(c-b)+(b-a)
    x, y = [pol(*v, o) for v, o in zip(zip(*seg), origem)]
    return .5*fsum((x[i]*y[j]-y[i]*x[j])*j/(i+j)
                   for i in range(4) for j in range(1, 4))


def _comprimento(seg, tol, orcamento):
    """A corda limita por baixo e o polígono de controle, por cima."""
    pilha = [(seg, tol, 0)]
    baixos, altos = [], []
    while pilha:
        curva, alvo, nivel = pilha.pop()
        orcamento[0] -= 1
        if orcamento[0] < 0:
            raise ValueError("Muitas curvas. Selecione um conjunto menor de caminhos.")
        a, b, c, d = curva
        inf = dist(a, d)
        sup = max(inf, fsum((dist(a, b), dist(b, c), dist(c, d))))
        if sup-inf <= 2*alvo:
            baixos.append(inf)
            altos.append(sup)
        elif nivel < 24:
            for metade in subdividir(curva, .5):
                pilha.append((metade, alvo/2, nivel+1))
        else:
            raise ValueError("Precisão insuficiente para esta curva. Confira a escala do desenho.")
    return fsum(baixos), fsum(altos)


def medir(doc, selecao=()):
    """Calcula uma linha por caminho visível. Uma seleção restringe o conjunto."""
    camadas = {c["id"]: c for c in doc["layers"] if c["visible"]}
    ids = set(selecao)
    linhas = []
    orcamento = [MAX_PASSOS]
    for indice, item in enumerate(doc["items"], 1):
        if item["layer"] not in camadas or (ids and item["id"] not in ids):
            continue
        camada = camadas[item["layer"]]
        curvas = list(segmentos(item))
        if not curvas:
            raise ValueError("Caminho sem segmentos.")
        tol = TOL_MM/len(curvas)
        pares = [_comprimento(c, tol, orcamento) for c in curvas]
        lo, hi = (fsum(coluna) for coluna in zip(*pares))
        area = None
        if item["closed"]:
            origem = curvas[0][0]
            area = abs(fsum(_area(c, origem) for c in curvas))
        x, y, X, Y = limites([item])
        linhas.append(dict(indice=indice, id=item["id"], camada=camada["name"],
                           bloqueada=camada["locked"], nos=len(item["nodes"]),
                           fechado=item["closed"], comprimento_mm=(lo+hi)/2,
                           erro_mm=max(0., (hi-lo)/2), area_mm2=area,
                           x_mm=x, y_mm=y, largura_mm=X-x, altura_mm=Y-y,
                           fora=x < -1e-9 or y < -1e-9 or X > doc["w"]+1e-9 or Y > doc["h"]+1e-9))
    if not linhas:
        raise ValueError("Desenhe um caminho ou torne uma camada visível.")
    return linhas


def _celula(valor):
    if isinstance(valor, str) and valor.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + valor
    return valor


def salvar_csv(path, linhas):
    """CSV em mm, com ponto decimal, cabeçalho fixo e gravação atômica."""
    path = Path(path)
    if path.suffix.lower() != ".csv" or not linhas:
        raise ValueError("Escolha um arquivo .csv e ao menos um caminho.")
    t = StringIO(newline="")
    out = csv.writer(t, delimiter=";")
    campos = list(linhas[0])
    out.writerow(campos)
    for linha in linhas:
        out.writerow([_celula(linha[k]) for k in campos])
    temporario = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as f:
            temporario = Path(f.name)
            f.write(t.getvalue().encode("utf-8-sig"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporario, path)
    finally:
        if temporario is not None:
            temporario.unlink(missing_ok=True)


def abrir_cotas(editor):
    from tkinter import Toplevel, ttk, filedialog, messagebox
    from saga_visual import TEMA
    if not editor._ocioso():
        return
    try:
        dados = medir(editor.doc, editor.sel)
    except ValueError as exc:
        editor.mensagem.set(str(exc))
        return
    unidade, fator = editor.unidade.get(), editor.fator
    j = Toplevel(editor)
    j.configure(bg=TEMA["fundo"])
    j.title("SAGA  ·  Medidas dos caminhos")
    j.transient(editor.winfo_toplevel())
    j.geometry(f"{min(1020, j.winfo_screenwidth()-60)}x{min(520, j.winfo_screenheight()-100)}")
    j.bind("<Escape>", lambda _: j.destroy())
    p = ttk.Frame(j, padding=14)
    p.pack(fill="both", expand=True)
    p.columnconfigure(0, weight=1)
    p.rowconfigure(2, weight=1)
    origem = "Seleção" if editor.sel else "Camadas visíveis"
    fora = sum(r["fora"] for r in dados)
    tt = f"{origem}  ·  {len(dados)} caminhos  ·  {fora} fora da página"
    ttk.Label(p, text=tt, font=("Segoe UI", 12, "bold"), foreground=TEMA["acento_1"]).grid(
        row=0, column=0, columnspan=2, sticky="w")
    total = fsum(r["comprimento_mm"] for r in dados)/fator
    erro = fsum(r["erro_mm"] for r in dados)/fator
    ttk.Label(p, text=f"Comprimento total  {total:.9g} {unidade}    ·    Limite de erro da subdivisão  {erro:.4g} {unidade}").grid(
        row=1, column=0, columnspan=2, sticky="w", pady=(4, 12))
    colunas = (("indice", "Nº", 46), ("camada", "Camada", 146), ("tipo", "Caminho", 85),
               ("comprimento_mm", f"Compr. ({unidade})", 132), ("area_mm2", f"Área ({unidade}²)", 114),
               ("largura_mm", f"L ({unidade})", 93), ("altura_mm", f"A ({unidade})", 93),
               ("nos", "Nós", 52), ("fora", "Página", 86))
    arvore = ttk.Treeview(p, columns=[c[0] for c in colunas], show="headings", selectmode="browse")
    arvore.grid(row=2, column=0, sticky="nsew")
    vert = ttk.Scrollbar(p, command=arvore.yview)
    hor = ttk.Scrollbar(p, orient="horizontal", command=arvore.xview)
    vert.grid(row=2, column=1, sticky="ns")
    hor.grid(row=3, column=0, sticky="ew")
    arvore.configure(yscrollcommand=vert.set, xscrollcommand=hor.set)
    for key, label, largura in colunas:
        arvore.heading(key, text=label)
        arvore.column(key, width=largura, minwidth=largura, anchor="w" if key == "camada" else "center")
    arvore.tag_configure("fora", foreground="#ffbe69")
    for r in dados:
        def fmt(campo, grau=1):
            return "—" if r[campo] is None else f"{r[campo]/fator**grau:.8g}"
        arvore.insert("", "end", tags=("fora",) if r["fora"] else (),
                      values=(r["indice"], r["camada"], "Fechado" if r["fechado"] else "Aberto",
                              fmt("comprimento_mm"), fmt("area_mm2", 2), fmt("largura_mm"),
                              fmt("altura_mm"), r["nos"], "Fora" if r["fora"] else "Dentro"))
    dica = ("Valores na abertura desta janela. O comprimento segue a geometria central do desenho. "
            "A área algébrica em módulo considera cada contorno fechado isoladamente. "
            "Sobreposições, espessura do traço e comprimento elétrico exigem análise separada.")
    info = ttk.Label(p, text=dica, wraplength=890)
    info.grid(row=4, column=0, columnspan=2, sticky="ew", pady=10)
    p.bind("<Configure>", lambda e: info.configure(wraplength=max(220, e.width-36)), add="+")
    botoes = ttk.Frame(p)
    botoes.grid(row=5, column=0, columnspan=2, sticky="ew")

    def exportar():
        path = filedialog.asksaveasfilename(parent=j, defaultextension=".csv",
                filetypes=[("Medidas em milímetros", "*.csv")])
        if path:
            try:
                salvar_csv(path, dados)
                editor.mensagem.set("Tabela em mm salva em " + str(path))
            except (OSError, ValueError, csv.Error) as exc:
                messagebox.showerror("Falha ao salvar medidas", str(exc), parent=j)
    ttk.Button(botoes, text="Exportar CSV em mm…", style="BotaoAcento.TButton",
               command=exportar).pack(side="left")
    ttk.Button(botoes, text="Fechar", command=j.destroy).pack(side="right")
    return j
