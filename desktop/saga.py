
# =========================================================
# Software de Antena
# =========================================================

# ---------------------- IMPORTS --------------------------

import sys
import os
import re
import ctypes
from decimal import Decimal

import tkinter as tk
import saga_saidas as saidas

from tkinter import ttk
from tkinter import filedialog
from tkinter import messagebox
from tkinter import colorchooser

import numpy as np
import pandas as pd

import matplotlib
matplotlib.use("TkAgg")

import matplotlib.pyplot as plt
from saga_canvas import CanvasSaga as FigureCanvasTkAgg
from matplotlib.backends.backend_tkagg import NavigationToolbar2Tk

from saga_ajuda import criar_painel_equacoes
from saga_calculos import correcao_friis_db, limites_hpbw
from saga_fluxo import dispersao, para_plotter, salvar_cortes, salvar_ganho_csv
from saga_sobre import aba_sobre as criar_aba_sobre
from saga_alinhamento import alinhar_por_frequencia
from saga_aquisicao import AbaLiteVNA
from saga_ciclo_tk import AgendaTk, observar_escrita
from saga_painel import Bancada, aplicar_estilos, quantidade
from saga_ensaio import AbaEnsaio
from saga_cursor import CursorCurvas
from saga_dados_polares import (combinar_dados_polares, ler_series_polares,
                                 eixo_de_varredura, preparar_corte)
from saga_polar3d import abrir_diagrama_3d
from saga_touchstone import ler_touchstone


# =========================================================
# SEÇÃO 1 — Paleta/Tema (cores e estilos)
# =========================================================

from saga_visual import TEMA, barra_grafico
PALETA_LINHAS = TEMA["linhas"]  # compatibilidade

# =========================================================
# SEÇÃO 2 — Constantes e Utilidades genéricas
# =========================================================
LUZ_C = 299_792_458  # velocidade da luz em m/s

def ler_excel_versatil(caminho: str) -> pd.DataFrame:
    """Leitura robusta de planilha Excel .xlsx."""
    try:
        return pd.read_excel(caminho, engine="openpyxl")
    except Exception:
        return pd.read_excel(caminho)

EXTENSOES_TOUCHSTONE = (".s1p", ".s2p")
TIPOS_TOUCHSTONE = [("Touchstone", "*.s1p *.s2p")]
TIPOS_MEDICAO = [
    ("Medições", "*.xlsx *.csv *.s1p *.s2p *.npz registro.json"),
    ("Captura USB ou lote AVG", "*.npz registro.json"),
    *TIPOS_TOUCHSTONE,
    ("CSV", "*.csv"),
    ("Excel", "*.xlsx"),
]


def ler_arquivo_medicao(caminho: str) -> pd.DataFrame:
    extensao = os.path.splitext(caminho)[1].lower()
    if extensao in (".npz", ".json"):
        from saga_lote_vna import abrir_serie
        return abrir_serie(caminho)
    if extensao in EXTENSOES_TOUCHSTONE:
        return ler_touchstone(caminho)
    if extensao == ".csv":
        return pd.read_csv(caminho)
    return ler_excel_versatil(caminho)


def salvar_xlsx(df: pd.DataFrame, caminho: str) -> None:
    """Salvar DataFrame em .xlsx."""
    try:
        df.to_excel(caminho, index=False, engine="openpyxl")
    except Exception:
        df.to_excel(caminho, index=False)

def para_numerico(serie: pd.Series) -> pd.Series:
    """Converte série para numérico (coerce em inválidos)."""
    return pd.to_numeric(serie, errors="coerce")

def resolver_rotulo_coluna(df: pd.DataFrame, rotulo):
    """Resolve o rótulo da coluna, aceitando nome ou índice (int)."""
    if rotulo is None:
        raise KeyError("Rótulo de coluna None.")
    if rotulo in df.columns:
        return rotulo
    try:
        i = int(str(rotulo).strip())
    except Exception:
        i = None
    if i is not None:
        if i in df.columns:
            return i
        if 0 <= i < df.shape[1]:
            return df.columns[i]
    raise KeyError(f"Coluna '{rotulo}' não encontrada no arquivo.")

def higienizar_angulo_para_nome(angulo) -> str:
    """Converte ângulo/valor para string segura para nome de arquivo."""
    try:
        a = float(angulo)
        return str(a).replace(".", "_").replace(",", "_")
    except Exception:
        return str(angulo).replace(".", "_").replace(",", "_")

# =========================================================
# SEÇÃO 3 — Tema visual (Ttk + Matplotlib)
# =========================================================
def aplicar_tema_ttk(janela_raiz: tk.Tk) -> None:
    estilo = ttk.Style()
    try:
        estilo.theme_use("clam")
    except Exception:
        pass

    janela_raiz.configure(bg=TEMA["fundo"])
    janela_raiz.option_add("*TCombobox*Listbox.background","#1A252B")
    janela_raiz.option_add("*TCombobox*Listbox.foreground",TEMA["texto"])
    janela_raiz.option_add("*TCombobox*Listbox.selectBackground","#20594A")
    aplicar_estilos(estilo, TEMA)


def aplicar_parametros_mpl() -> None:
    plt.rcParams.update({
        # Fundo
        "figure.facecolor": TEMA["fig_fundo"],
        "savefig.facecolor": TEMA["fig_fundo"],

        # Eixos / Ticks / Grid
        "axes.facecolor": TEMA["eixos_fundo"],
        "axes.edgecolor": TEMA["borda"],
        "axes.labelcolor": TEMA["primaria_escura"],
        "xtick.color": TEMA["primaria_escura"],
        "ytick.color": TEMA["primaria_escura"],
        "grid.color": TEMA["borda"],
        "grid.alpha": 0.65,

        # Legenda
        "legend.facecolor": "#151515",
        "legend.edgecolor": TEMA["borda"],

        # Texto padrão
        "text.color": TEMA["texto"],
    })


def aplicar_tema_eixo(ax: plt.Axes, tipo: str = "cartesiano") -> None:
    """Aplica o tema nos eixos do Matplotlib."""
    fig = ax.figure
    fig.patch.set_facecolor(TEMA["fig_fundo"])
    ax.set_facecolor(TEMA["eixos_fundo"])

    if tipo == "cartesiano":
        # Bordas do gráfico
        for sp in ax.spines.values():
            sp.set_color("#3a3a3a")
            sp.set_linewidth(1.0)

        # Cores dos ticks/labels
        ax.tick_params(colors=TEMA["primaria_escura"])
        ax.xaxis.label.set_color(TEMA["primaria_escura"])
        ax.yaxis.label.set_color(TEMA["primaria_escura"])

        # Grade
        ax.grid(True, which="both", linestyle="-", linewidth=0.65, color=TEMA["borda"], alpha=0.7)

    else:  # polar, 3D etc.
        ax.grid(True, linestyle="--", linewidth=0.9, color="#2a2a2a", alpha=0.65)
        ax.tick_params(colors=TEMA["primaria_escura"])
        ax.xaxis.label.set_color(TEMA["primaria_escura"])
        ax.yaxis.label.set_color(TEMA["primaria_escura"])
        
# =========================================================
# SEÇÃO 4 — Tooltip / Interrogação
# =========================================================
def _equacoes(pai, chave, *, titulo="Equações e símbolos"):
    return criar_painel_equacoes(pai, chave, TEMA, titulo=titulo)


def _canvas_pagina(raiz):
    canvas = tk.Canvas(raiz, highlightthickness=0, bg=TEMA["fundo"])
    vertical = ttk.Scrollbar(raiz, orient="vertical", command=canvas.yview)
    horizontal = ttk.Scrollbar(raiz, orient="horizontal", command=canvas.xview)
    canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    raiz.rowconfigure(0, weight=1)
    raiz.columnconfigure(0, weight=1)
    canvas.grid(row=0, column=0, sticky="nsew")
    vertical.grid(row=0, column=1, sticky="ns")
    horizontal.grid(row=1, column=0, sticky="ew")
    return canvas


def _ajustar_pagina(canvas, pagina, item, minimo=None):
    largura = max(canvas.winfo_width(), pagina.winfo_reqwidth() if minimo is None else minimo)
    if int(float(canvas.itemcget(item, "width"))) != largura:
        canvas.itemconfigure(item, width=largura)
    canvas.configure(scrollregion=canvas.bbox(item))


def _vincular_rolagem_aba(container, aba, canvas):
    def rolar(evento, sentido=0):
        if evento.widget.winfo_toplevel() != aba.winfo_toplevel() or container.select() != str(aba):
            return
        if sentido:
            canvas.yview_scroll(sentido, "units")
        elif evento.delta:
            passos = max(1, abs(evento.delta) // 120)
            canvas.yview_scroll(-passos if evento.delta > 0 else passos, "units")

    aba.bind_all("<MouseWheel>", rolar, add="+")
    aba.bind_all("<Button-4>", lambda evento: rolar(evento, -1), add="+")
    aba.bind_all("<Button-5>", lambda evento: rolar(evento, 1), add="+")


# =========================================================
# SEÇÃO 5 — ABA: Início
# =========================================================
def aba_inicio(container: ttk.Notebook):
    import os  # <- para remover extensão na legenda

    # ------- Container com rolagem (scroll global) -------
    raiz = ttk.Frame(container, style="TFrame")
    raiz.pack(fill="both", expand=True)

    agenda_inicio = AgendaTk(raiz)
    # Estilos compartilhados entre as páginas.
    # Canvas global da página (sem exibir a barra)
    canvas = _canvas_pagina(raiz)

    # Página principal (SEM limite lateral fixo)
    pagina = ttk.Frame(canvas, padding=0, style="TFrame")
    pagina_id = canvas.create_window((0, 0), window=pagina, anchor="nw")

    # Conteúdo com margens
    conteudo = ttk.Frame(pagina, padding=(20, 10, 20, 10), style="TFrame")
    conteudo.grid(row=0, column=0, sticky="nsew")
    pagina.columnconfigure(0, weight=1)

    CONTENT_SIDE_PAD = 40
    DPI = 100

    # ---- auxiliares de largura ----
    def _pagina_w():
        try:
            w = canvas.itemcget(pagina_id, "width")
            return int(float(w)) if w else canvas.winfo_width()
        except Exception:
            return canvas.winfo_width()

    def _conteudo_w():
        return max(200, _pagina_w() - CONTENT_SIDE_PAD)

    def _sync(_evt=None):
        minimo = max(toolbar.winfo_reqwidth(), topo.winfo_reqwidth()) + CONTENT_SIDE_PAD
        _ajustar_pagina(canvas, pagina, pagina_id, minimo)
        _sync_retangulo()

    pagina.bind("<Configure>", _sync)
    canvas.bind("<Configure>", _sync)

    # Scroll pela roda do mouse (global)
    _vincular_rolagem_aba(container, raiz, canvas)

    # -------- helpers visuais --------
    def _criar_swatch(pai, cor_var: tk.StringVar):
        w = tk.Canvas(pai, width=22, height=18, highlightthickness=1, bg=TEMA["quadro_fundo"])
        rect = w.create_rectangle(2, 2, 20, 16, fill=cor_var.get(), outline=TEMA["borda"])
        def _update(*_):
            w.itemconfigure(rect, fill=cor_var.get())
        observar_escrita(w, cor_var, _update)
        return w

    def _elide(texto: str, max_chars: int = 34) -> str:
        return texto if len(texto) <= max_chars else (texto[:max_chars-3] + "...")

    # ============================ Toolbar topo (conversões) ============================
    toolbar = ttk.Frame(conteudo, padding=(0, 0, 0, 8), style="TFrame")
    toolbar.grid(row=0, column=0, sticky="ew")
    toolbar.columnconfigure(4, weight=1)
    ttk.Button(toolbar, text="Abrir arquivos…", command=lambda: abrir_medicoes(),style="BotaoAcento.TButton").grid(row=0,column=0,padx=(0,6))
    ttk.Button(toolbar, text="LiteVNA", command=lambda:container.select(1)).grid(row=0,column=1,padx=(0,6))
    ttk.Button(toolbar, text="Relatório CSV…", command=lambda:container.relatorio_lote()).grid(
        row=0,column=2,padx=(0,6))
    ttk.Button(toolbar,text="Salvar sessão…",command=lambda: salvar_curvas_portateis()).grid(
        row=0,column=3,padx=(0,6))
    ttk.Label(toolbar,text="Converter",foreground=TEMA["suave"]).grid(row=0,column=5,padx=9)
    # ---- Conversores (mantidos) ----
    def converter_csv_multiplos():
        caminhos = filedialog.askopenfilenames(title="Selecione CSV (múltiplos)", filetypes=[("CSV", "*.csv")])
        if not caminhos: return
        total_ok, erros = 0, []
        for caminho_csv in caminhos:
            try:
                conteudo = None
                for enc in ("utf-8", "latin-1"):
                    try:
                        with open(caminho_csv, "r", encoding=enc, errors="replace") as fh:
                            linhas = fh.read().splitlines()
                            conteudo = linhas; break
                    except Exception:
                        conteudo = None
                if not conteudo: raise RuntimeError("Falha ao ler CSV.")
                import re as _re
                separador = _re.compile(r"[;,]")
                linhas_split = [separador.split(l) for l in conteudo]
                max_cols = max(len(r) for r in linhas_split) if linhas_split else 0
                if max_cols == 0: raise RuntimeError("CSV vazio.")
                cabecalho = linhas_split[0]
                if len(cabecalho) < max_cols:
                    cabecalho += [f"col_{i+1}" for i in range(len(cabecalho), max_cols)]
                elif len(cabecalho) > max_cols:
                    cabecalho = cabecalho[:max_cols]
                corpo = []
                for r in linhas_split[1:]:
                    if len(r) < max_cols: r = r + [""] * (max_cols - len(r))
                    elif len(r) > max_cols: r = r[:max_cols]
                    corpo.append(r)
                df = pd.DataFrame(corpo, columns=cabecalho)
                destino = os.path.splitext(caminho_csv)[0] + ".xlsx"
                salvar_xlsx(df, destino); total_ok += 1
            except Exception as e:
                erros.append(f"{os.path.basename(caminho_csv)}: {e}")
        msg = f"Convertidos: {total_ok}"
        if erros: msg += f"\nFalhas: {len(erros)}"
        messagebox.showinfo("CSV → XLSX", msg)
# ----
# ----
    def converter_touchstone_multiplos():
        caminhos = filedialog.askopenfilenames(title="Selecione arquivos Touchstone", filetypes=TIPOS_TOUCHSTONE)
        if not caminhos: return
        total_ok, erros = 0, []
        for p in caminhos:
            try:
                df = ler_touchstone(p)
                destino = os.path.splitext(p)[0] + ".xlsx"
                salvar_xlsx(df, destino)
                total_ok += 1
            except Exception as e:
                erros.append(f"{os.path.basename(p)}: {e}")
        msg = f"Convertidos: {total_ok}"
        if erros: msg += f"\nFalhas: {len(erros)}"
        messagebox.showinfo("Touchstone → XLSX", msg)

    ttk.Button(toolbar, text="CSV → XLSX", style="TButton",
               command=converter_csv_multiplos).grid(row=0, column=6, padx=(0, 8))
    ttk.Button(toolbar, text="Touchstone → XLSX", style="TButton",
               command=converter_touchstone_multiplos).grid(row=0, column=7, padx=(0, 8))

    # =========================================================
    # TOPO (duas colunas) + GRÁFICO (abaixo, com retângulo base)
    # =========================================================
    topo = ttk.Frame(conteudo, style="TFrame")
    topo.grid(row=1, column=0, sticky="ew")
    topo.columnconfigure(0, weight=5)   # Séries
    topo.columnconfigure(1, weight=0)

    # ---------- TOPO ESQUERDO: Séries (COM SCROLL INTERNO) ----------
    series_box = ttk.Frame(topo)
    series_box.grid(row=0, column=0, sticky="nsew")
    series_box.columnconfigure(0,weight=1)
    series_box.rowconfigure(1,weight=1)
    series_box.grid_remove()
    # Container com Canvas + Scrollbar (interno ao bloco de séries)
    s_container = ttk.Frame(series_box, style="TFrame")
    s_container.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
    s_container.columnconfigure(0, weight=1)
    s_container.rowconfigure(0, weight=1)

    s_canvas = tk.Canvas(s_container,height=155,highlightthickness=0, bg=TEMA["quadro_fundo"])
    s_vsb = ttk.Scrollbar(s_container, orient="vertical", command=s_canvas.yview)
    s_canvas.configure(yscrollcommand=s_vsb.set)
    s_canvas.grid(row=0, column=0, sticky="nsew")
    s_vsb.grid(row=0, column=1, sticky="ns")

    s_frame = ttk.Frame(s_canvas, style="TFrame")
    s_win_id = s_canvas.create_window((0, 0), window=s_frame, anchor="nw")

    def _sync_series(_evt=None):
        try:
            s_canvas.configure(scrollregion=s_canvas.bbox("all"))
            inner_w = max(100, s_container.winfo_width() - s_vsb.winfo_width())
            s_canvas.itemconfigure(s_win_id, width=inner_w)
        except Exception:
            pass

    s_frame.bind("<Configure>", _sync_series)
    s_canvas.bind("<Configure>", _sync_series)

    def _s_wheel(e):
        s_canvas.yview_scroll(-1 if e.delta > 0 else +1, "units")
        return "break"
    def _s_wheel_up(e):
        s_canvas.yview_scroll(-1, "units"); return "break"
    def _s_wheel_down(e):
        s_canvas.yview_scroll(+1, "units"); return "break"
    for _w in (s_canvas, s_frame):
        _w.bind("<MouseWheel>", _s_wheel)
        _w.bind("<Button-4>", _s_wheel_up)
        _w.bind("<Button-5>", _s_wheel_down)

    arquivos_series = []
    prox_cor_idx = {"i": 0}
    def _proxima_cor():
        cor = PALETA_LINHAS[prox_cor_idx["i"] % len(PALETA_LINHAS)]
        prox_cor_idx["i"] += 1; return cor

    def _listar_colunas(df: pd.DataFrame) -> list:
        return [str(c) for c in df.columns]

    def _reconstruir_ys(item):
        cont = item["frame_ys"]
        for w in cont.winfo_children(): w.destroy()
        df = item["df"]
        col_x = item["x_var"].get().strip()
        cols = _listar_colunas(df)
        y_cols = [c for c in cols if c != col_x]
        novo_estado = {}
        for c in y_cols:
            if c in item["ys"]:
                novo_estado[c] = item["ys"][c]
            else:
                novo_estado[c] = {
                    "on": tk.BooleanVar(value=True),
                    "cor": tk.StringVar(value=_proxima_cor()),
                    "lw": tk.DoubleVar(value=1.8),
                    "dash": tk.BooleanVar(value=False),
                }
        item["ys"] = novo_estado

        ttk.Label(cont, text="Y (colunas):", foreground=TEMA["primaria_escura"])\
            .grid(row=0, column=0, sticky="w", pady=(0, 4), columnspan=8)
        base = 1
        for idx, c in enumerate(y_cols):
            st = item["ys"][c]; r = base + idx
            ttk.Checkbutton(cont, text=str(c), variable=st["on"]).grid(row=r, column=0, sticky="w", padx=(0, 4))

            var_cor = st["cor"]
            def _mk_pickcolor(vc=var_cor, nome=item["nome"], yname=c):
                def _inner():
                    _, hexcolor = colorchooser.askcolor(color=vc.get(), title=f"Cor – {nome} :: {yname}")
                    if hexcolor: vc.set(hexcolor)
                return _inner

            ttk.Button(cont, text="Cor", width=4, style="TButton", command=_mk_pickcolor())\
                .grid(row=r, column=1, sticky="w", padx=(0, 2))
            _criar_swatch(cont, var_cor).grid(row=r, column=2, sticky="w", padx=(2, 6))
            ttk.Label(cont, text="Largura").grid(row=r, column=3, sticky="e")
            ttk.Spinbox(cont, from_=0.5, to=8.0, increment=0.1, width=4, textvariable=st["lw"], style="White.TSpinbox")\
                .grid(row=r, column=4, sticky="w", padx=(2, 6))
            ttk.Checkbutton(cont, text="Tracejado", variable=st["dash"]).grid(row=r, column=5, sticky="w", padx=(2, 0))

    def _adicionar_linha_arquivo(df: pd.DataFrame, nome_arquivo: str, medicao=None):
        series_box.grid()
        ajuda.grid_remove()
        act_bar.grid()
        bot_series.configure(text="Recolher séries")
        linha = ttk.Frame(s_frame, style="TFrame")
        linha.grid(sticky="ew", pady=3)
        linha.grid_columnconfigure(7, weight=1)

        # Check ativo + label elipsada
        ativo_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(linha, variable=ativo_var, text="")\
            .grid(row=0, column=0, sticky="w", padx=(2, 4))
        ttk.Label(linha, text=_elide(nome_arquivo, 34), width=34, anchor="w")\
            .grid(row=0, column=1, sticky="w", padx=(0, 6))

        # X selector — branco/preto, mais compacto
        ttk.Label(linha, text="X").grid(row=0, column=2, sticky="w")
        x_var = tk.StringVar()
        cbx = ttk.Combobox(linha, state="readonly", width=18, values=_listar_colunas(df),
                           textvariable=x_var, style="ComboCols.TCombobox")
        cbx.grid(row=0, column=3, sticky="w", padx=(4, 6))

        frame_ys = ttk.Frame(linha, style="TFrame")
        frame_ys.grid(row=1, column=0, columnspan=8, sticky="ew", padx=(2, 0), pady=(3, 2))

        item = {"df": df, "nome": nome_arquivo, "ativo": ativo_var, "x_var": x_var,
                "ys": {}, "frame_ys": frame_ys, "medicao": medicao}
        arquivos_series.append(item)

        def _on_cbx_change(_evt=None):
            if not x_var.get(): return
            _reconstruir_ys(item)

        cbx.bind("<<ComboboxSelected>>", _on_cbx_change)
        try:
            primeira = _listar_colunas(df)[0] if df.shape[1] > 0 else ""
            if primeira:
                x_var.set(primeira); _reconstruir_ys(item)
        except Exception:
            pass

        def remover():
            try:
                arquivos_series[:] = [it for it in arquivos_series if it is not item]
                linha.destroy()
                if not arquivos_series: limpar_series()
            except Exception:
                pass

        ttk.Button(linha, text="Excluir", width=8, style="TButton", command=remover).grid(row=0, column=6, sticky="e", padx=(4, 0))
        return item

    def salvar_curvas_portateis():
        from saga_sessao_portatil import salvar_sessao
        ativos = [it for it in arquivos_series if it["ativo"].get()]
        if not ativos or any(it["medicao"] is None for it in ativos):
            messagebox.showinfo("Sessão portátil",
                "Ative apenas medições de RF em Editar séries. A sessão leva as curvas completas para o navegador.",
                parent=raiz)
            return
        caminho = filedialog.asksaveasfilename(parent=raiz, title="Salvar curvas para a edição portátil",
            defaultextension=".sagaview", filetypes=[("Sessão de curvas", "*.sagaview")])
        if caminho:
            try:
                salvar_sessao(caminho, [(it["nome"], it["medicao"]) for it in ativos])
            except Exception as exc:
                messagebox.showerror("Sessão portátil", str(exc), parent=raiz)
    raiz.salvar_curvas_portateis = salvar_curvas_portateis

    def abrir_medicoes():
        tipos = [("Medições e sessões", "*.sagaview *.xlsx *.csv *.s1p *.s2p *.npz registro.json"),
                 ("Sessão de curvas", "*.sagaview"), *TIPOS_MEDICAO]
        caminhos=filedialog.askopenfilenames(title="Selecionar medições e planilhas", filetypes=tipos)
        if not caminhos: return
        from saga_lote_vna import abrir_serie
        falhas=[]
        primeiro=not arquivos_series
        rf=True
        entradas=[]
        for caminho in caminhos:
            if caminho.lower().endswith(".sagaview"):
                try:
                    from saga_sessao_portatil import ler_sessao
                    entradas.extend(ler_sessao(caminho))
                except Exception as exc:
                    falhas.append(os.path.basename(caminho)+"   "+str(exc))
            else:
                entradas.append((caminho, None))
        for caminho, df in entradas:
            try:
                if df is None:
                    try:
                        df=abrir_serie(caminho)
                    except (ValueError, UnicodeError):
                        df=ler_arquivo_medicao(caminho)
                if not len(df) or df.shape[1]<2: raise ValueError("São necessárias pelo menos duas colunas.")
                canais=[k+"_dB" for k in ("S11","S21","S12","S22") if k+"_dB" in df]
                radio=bool(canais and "freq_Hz" in df)
                nome=("SIM · " if df.attrs.get("simulacao_saga") else "")+os.path.basename(caminho)
                item=_adicionar_linha_arquivo(df,nome,df if radio else None)
                if radio:
                    item["x_var"].set("freq_Hz")
                    _reconstruir_ys(item)
                    for coluna,st in item["ys"].items():
                        st["on"].set(coluna in ("S11_dB","S21_dB") if set(canais)&{"S11_dB","S21_dB"} else coluna in canais)
                        if coluna in canais and len(entradas)==1 and primeiro:
                            st["cor"].set(PALETA_LINHAS[("S11_dB","S21_dB","S12_dB","S22_dB").index(coluna)])
                else:
                    rf=False
            except Exception as exc:
                falhas.append(os.path.basename(caminho)+"   "+str(exc))
        if falhas: messagebox.showwarning("Arquivos ignorados","\n".join(falhas[:10]),parent=raiz)
        if arquivos_series:
            if primeiro:
                titulo_var.set("Parâmetros de espalhamento" if rf else "")
                escala_x_var.set("M" if rf else "Hz")
                x_label_var.set("Frequência (MHz)" if rf else arquivos_series[0]["x_var"].get())
                y_label_var.set("Magnitude (dB)" if rf else "")
                legend_on.set(True)
            if rf:
                series_box.grid_remove()
                bot_series.configure(text="Editar séries")
                raiz.update_idletasks()
                plotar_retangular()
                canvas.yview_moveto(0)
            else:
                series_box.grid()
                bot_series.configure(text="Recolher séries")
                boas_vindas.mensagem("Escolha as colunas X e Y em Editar séries e clique em Plotar gráfico.")
                canvas.yview_moveto(0)
    raiz.abrir_medicoes=abrir_medicoes

    def limpar_series():
        arquivos_series[:] = []
        for w in s_frame.winfo_children(): w.destroy()
        limpar_plot()
        prox_cor_idx["i"]=0
        series_box.grid_remove()
        opts_box.grid_remove()
        bot_series.configure(text="Editar séries")
        ajuda.grid()
        act_bar.grid_remove()
        boas_vindas.mensagem()
        titulo_var.set("")
        x_label_var.set("")
        y_label_var.set("")
        boas_vindas.pack(fill="both",expand=True)
        canvas.yview_moveto(0)

    # ---------- TOPO DIREITO: Opções do gráfico ----------
    opts_box = ttk.LabelFrame(topo, text="Opções do gráfico", padding=10, style="Card.TLabelframe")
    opts_box.grid(row=1, column=0, sticky="ew", pady=(7,0))
    opts_box.grid_remove()
    opts_box.columnconfigure(4, weight=1)

    # Campos principais
    r = 0
    ttk.Label(opts_box, text="Título").grid(row=r, column=0, sticky="w")
    titulo_var = tk.StringVar()
    ttk.Entry(opts_box, width=32, textvariable=titulo_var, style="White.TEntry").grid(row=r, column=1, sticky="w", padx=(6, 12)); r += 1

    ttk.Label(opts_box, text="Nome eixo X").grid(row=r, column=0, sticky="w")
    x_label_var = tk.StringVar()
    ttk.Entry(opts_box, width=32, textvariable=x_label_var, style="White.TEntry").grid(row=r, column=1, sticky="w", padx=(6, 12)); r += 1

    ttk.Label(opts_box, text="Nome eixo Y").grid(row=r, column=0, sticky="w")
    y_label_var = tk.StringVar()
    ttk.Entry(opts_box, width=32, textvariable=y_label_var, style="White.TEntry").grid(row=r, column=1, sticky="w", padx=(6, 12)); r += 1

    # Tamanhos de texto (título/eixos/ticks)
    ttk.Label(opts_box, text="Tamanho do título").grid(row=r, column=0, sticky="w")
    font_title_var = tk.IntVar(value=12)
    ttk.Spinbox(opts_box, from_=6, to=48, width=6, textvariable=font_title_var, style="White.TSpinbox").grid(row=r, column=1, sticky="w", padx=(6, 12)); r += 1

    ttk.Label(opts_box, text="Tamanho dos eixos").grid(row=r, column=0, sticky="w")
    font_axes_var = tk.IntVar(value=11)
    ttk.Spinbox(opts_box, from_=6, to=48, width=6, textvariable=font_axes_var, style="White.TSpinbox").grid(row=r, column=1, sticky="w", padx=(6, 12)); r += 1

    ttk.Label(opts_box, text="Tamanho dos ticks").grid(row=r, column=0, sticky="w")
    font_ticks_var = tk.IntVar(value=10)
    ttk.Spinbox(opts_box, from_=6, to=48, width=6, textvariable=font_ticks_var, style="White.TSpinbox").grid(row=r, column=1, sticky="w", padx=(6, 12)); r += 1

    # Escala X e Passos
    ttk.Label(opts_box, text="Escala X (dividir por)").grid(row=r, column=0, sticky="w")
    escala_x_var = tk.StringVar(value="Hz")
    ttk.Combobox(opts_box, state="readonly", width=8, values=["Hz","k","M","G"], textvariable=escala_x_var, style="White.TCombobox")\
        .grid(row=r, column=1, sticky="w", padx=(6, 12)); r += 1

    ttk.Label(opts_box, text="Passo X (ticks; vazio=auto)").grid(row=r, column=0, sticky="w")
    entrada_dx = ttk.Entry(opts_box, width=12, style="White.TEntry"); entrada_dx.insert(0, "")
    entrada_dx.grid(row=r, column=1, sticky="w", padx=(6, 12)); r += 1

    ttk.Label(opts_box, text="Passo Y (ticks; vazio=auto)").grid(row=r, column=0, sticky="w")
    entrada_dy = ttk.Entry(opts_box, width=12, style="White.TEntry"); entrada_dy.insert(0, "")
    entrada_dy.grid(row=r, column=1, sticky="w", padx=(6, 12)); r += 1

    grade_on = tk.BooleanVar(value=True)
    ttk.Checkbutton(opts_box, text="Mostrar grade", variable=grade_on).grid(row=r, column=0, sticky="w"); r += 1

    # Linhas de referência com cor
    def _mk_lista_color(parent, rotulo: str, cor_padrao: str):
        frm = ttk.Frame(parent, style="TFrame")
        ttk.Label(frm, text=rotulo).grid(row=0, column=0, sticky="w")
        ent = ttk.Entry(frm, width=12, style="White.TEntry"); ent.grid(row=0, column=1, padx=(6, 6))
        lb  = tk.Listbox(frm, height=3, exportselection=False, bg=TEMA["quadro_fundo"], fg=TEMA["texto"],selectbackground="#215D52",relief="flat")
        lb.grid(row=0, column=2, columnspan=2, sticky="ew")

        cor_var = tk.StringVar(value=cor_padrao)
        def pick():
            _, c = colorchooser.askcolor(color=cor_var.get(), title=f"Cor – {rotulo}")
            if c: cor_var.set(c)

        ttk.Button(frm, text="Cor", style="TButton", width=5, command=pick).grid(row=0, column=4, padx=(6, 4))
        _criar_swatch(frm, cor_var).grid(row=0, column=5, padx=(0, 0))

        def add():
            txt = ent.get().strip()
            if not txt: return
            try: v = float(txt); lb.insert(tk.END, f"{v:g}"); ent.delete(0, tk.END)
            except Exception: pass

        def rm():
            for i in reversed(lb.curselection()): lb.delete(i)

        ttk.Button(frm, text="+", style="TButton", width=4, command=add).grid(row=0, column=6, padx=(6, 2))
        ttk.Button(frm, text="−", style="TButton", width=4, command=rm).grid(row=0, column=7, padx=(2, 0))
        return ent, lb, cor_var, frm

    _, lb_yref, yref_color_var, frm_y = _mk_lista_color(opts_box, "Linhas Y=", "#3a3a3a")
    frm_y.grid(row=r, column=0, columnspan=2, sticky="w", pady=(6, 0)); r += 1
    _, lb_xref, xref_color_var, frm_x = _mk_lista_color(opts_box, "Linhas X=", "#555555")
    frm_x.grid(row=r, column=0, columnspan=2, sticky="w", pady=(6, 0)); r += 1

    # Cores gerais
    ttk.Label(opts_box, text="Fundo da figura").grid(row=r, column=0, sticky="w", pady=(8, 0))
    fig_bg_var = tk.StringVar(value=TEMA["fig_fundo"])
    def _pick_fig_bg():
        _, c = colorchooser.askcolor(color=fig_bg_var.get(), title="Cor – Fundo da figura")
        if c: fig_bg_var.set(c)
    ttk.Button(opts_box, text="Cor", width=6, style="TButton", command=_pick_fig_bg)\
        .grid(row=r, column=1, sticky="w", pady=(8, 0))
    _criar_swatch(opts_box, fig_bg_var).grid(row=r, column=2, sticky="w", padx=(6, 0), pady=(8, 0))
    r += 1

    ttk.Label(opts_box, text="Fundo dos eixos").grid(row=r, column=0, sticky="w")
    ax_bg_var = tk.StringVar(value=TEMA["eixos_fundo"])
    def _pick_ax_bg():
        _, c = colorchooser.askcolor(color=ax_bg_var.get(), title="Cor – Fundo dos eixos")
        if c: ax_bg_var.set(c)
    ttk.Button(opts_box, text="Cor", width=6, style="TButton", command=_pick_ax_bg)\
        .grid(row=r, column=1, sticky="w")
    _criar_swatch(opts_box, ax_bg_var).grid(row=r, column=2, sticky="w", padx=(6, 0))
    r += 1

    ttk.Label(opts_box, text="Cor do texto (ticks/rótulos/título)").grid(row=r, column=0, sticky="w")
    text_color_var = tk.StringVar(value=TEMA["primaria_escura"])
    def _pick_text():
        _, c = colorchooser.askcolor(color=text_color_var.get(), title="Cor – Texto do gráfico")
        if c: text_color_var.set(c)
    ttk.Button(opts_box, text="Cor", width=6, style="TButton", command=_pick_text)\
        .grid(row=r, column=1, sticky="w")
    _criar_swatch(opts_box, text_color_var).grid(row=r, column=2, sticky="w", padx=(6, 0))
    r += 1

    ttk.Label(opts_box, text="Cor padrão das linhas").grid(row=r, column=0, sticky="w")
    line_color_var = tk.StringVar(value=PALETA_LINHAS[0])
    def _pick_line_color():
        _, c = colorchooser.askcolor(color=line_color_var.get(), title="Cor – Traços (padrão)")
        if c: line_color_var.set(c)
    ttk.Button(opts_box, text="Cor", width=6, style="TButton", command=_pick_line_color)\
        .grid(row=r, column=1, sticky="w")
    _criar_swatch(opts_box, line_color_var).grid(row=r, column=2, sticky="w", padx=(6, 0))

    aplicar_cor_global = tk.BooleanVar(value=False)
    ttk.Checkbutton(opts_box, text="Aplicar a todas as séries", variable=aplicar_cor_global)\
        .grid(row=r, column=3, sticky="w", padx=(8, 0))
    r += 1

    # --------- Legenda automática (arrastável, sem texto manual) ----------
    legend_on = tk.BooleanVar(value=False)
    ttk.Checkbutton(opts_box, text="Habilitar legenda automática (arrastável)", variable=legend_on)\
        .grid(row=r, column=0, columnspan=2, sticky="w", pady=(8, 2)); r += 1

    ttk.Label(opts_box, text="Tamanho (legenda)").grid(row=r, column=0, sticky="w")
    legend_font_var = tk.IntVar(value=11)
    ttk.Spinbox(opts_box, from_=6, to=48, width=6, textvariable=legend_font_var, style="White.TSpinbox")\
        .grid(row=r, column=1, sticky="w", padx=(6, 12)); r += 1

    ttk.Label(opts_box, text="Cores da legenda").grid(row=r, column=0, sticky="w")
    legend_bg_var = tk.StringVar(value=TEMA["quadro_fundo"])
    legend_edge_var = tk.StringVar(value="#000000")
    legend_txt_var = tk.StringVar(value=TEMA["texto"])

    def _pick_leg_bg():
        _, c = colorchooser.askcolor(color=legend_bg_var.get(), title="Cor – Fundo da legenda")
        if c: legend_bg_var.set(c)
    def _pick_leg_edge():
        _, c = colorchooser.askcolor(color=legend_edge_var.get(), title="Cor – Borda da legenda")
        if c: legend_edge_var.set(c)
    def _pick_leg_txt():
        _, c = colorchooser.askcolor(color=legend_txt_var.get(), title="Cor – Texto da legenda")
        if c: legend_txt_var.set(c)

    leg_colors = ttk.Frame(opts_box, style="TFrame")
    leg_colors.grid(row=r, column=1, sticky="w", padx=(6, 12))
    ttk.Button(leg_colors, text="Fundo", width=6, style="TButton", command=_pick_leg_bg).grid(row=0, column=0, padx=(0, 4))
    _criar_swatch(leg_colors, legend_bg_var).grid(row=0, column=1, padx=(0, 8))
    ttk.Button(leg_colors, text="Borda", width=6, style="TButton", command=_pick_leg_edge).grid(row=0, column=2, padx=(0, 4))
    _criar_swatch(leg_colors, legend_edge_var).grid(row=0, column=3, padx=(0, 8))
    ttk.Button(leg_colors, text="Texto", width=6, style="TButton", command=_pick_leg_txt).grid(row=0, column=4, padx=(0, 4))
    _criar_swatch(leg_colors, legend_txt_var).grid(row=0, column=5, padx=(0, 0))
    r += 1

    # ---------- BLOCO INFERIOR: Retângulo base + gráfico ----------
    graf_block = ttk.Frame(conteudo)
    graf_block.grid(row=2, column=0, sticky="nsew", pady=(8, 0))
    conteudo.rowconfigure(2, weight=1)
    graf_block.columnconfigure(0, weight=1)
    graf_block.rowconfigure(2, weight=1)

    # Botões acima do gráfico + "Ocultar grade" ao lado do Plot
    act_bar = ttk.Frame(graf_block, style="TFrame")
    act_bar.grid(row=0, column=0, sticky="ew", pady=(0,7))
    act_bar.grid_remove()
    def alternar_series():
        if not arquivos_series:
            abrir_medicoes()
        elif series_box.winfo_manager():
            series_box.grid_remove()
            bot_series.configure(text="Editar séries")
        else:
            series_box.grid()
            bot_series.configure(text="Recolher séries")
        canvas.yview_moveto(0)
    def alternar_opcoes():
        if opts_box.winfo_manager():
            opts_box.grid_remove()
        else:
            opts_box.grid()
        canvas.yview_moveto(0)
    bot_series=ttk.Button(act_bar,text="Editar séries",command=alternar_series)
    bot_series.pack(side="left",padx=(0,6))
    ttk.Button(act_bar,text="Estilo e eixos",command=alternar_opcoes).pack(side="left",padx=(0,6))
    ttk.Button(act_bar,text="Limpar",command=limpar_series).pack(side="right")

    ttk.Button(act_bar, text="Plotar gráfico", style="BotaoAcento.TButton",
               command=lambda: plotar_retangular()).pack(side="left", padx=2)

    hide_grid_var = tk.BooleanVar(value=False)  # False -> mostra grade
    chk_hide = ttk.Checkbutton(act_bar, text="Ocultar grade", variable=hide_grid_var)
    chk_hide.pack(side="left", padx=(10, 0))

    # sincroniza "Ocultar grade" com "Mostrar grade"
    def _sync_hide_to_show(*_):
        grade_on.set(not hide_grid_var.get())
    def _sync_show_to_hide(*_):
        hide_grid_var.set(not grade_on.get())
    hide_grid_var.trace_add("write", _sync_hide_to_show)
    grade_on.trace_add("write", _sync_show_to_hide)

    ttk.Button(act_bar, text="Exportar imagem (PNG)", style="TButton",
               command=lambda: salvar_png()).pack(side="left", padx=10)

    # === Retângulo ===
    RET_MARGEM = 6
    RET_ALTURA_MIN = 365

    ret_canvas = tk.Canvas(graf_block, bg=TEMA["quadro_fundo"], highlightthickness=1,
                           highlightbackground=TEMA["borda"])
    ret_canvas.grid(row=1, column=0, sticky="ew")

    ret_frame = ttk.Frame(ret_canvas, style="TFrame")
    ret_win_id = ret_canvas.create_window((RET_MARGEM, RET_MARGEM), anchor="nw", window=ret_frame)
    rect_id = ret_canvas.create_rectangle(1, 1, 10, 10, outline=TEMA["borda"])

    from saga_abertura import PlotterVazio
    boas_vindas = PlotterVazio(ret_frame, TEMA, abrir_medicoes, lambda: container.select(1))
    boas_vindas.pack(fill="both",expand=True)
    ajuda=ttk.Label(conteudo,text="Selecione vários arquivos para sobrepor as curvas.",foreground=TEMA["suave"])
    ajuda.grid(row=4,column=0,sticky="w",pady=7)

    def _sync_retangulo(_evt=None):
        try:
            w = _conteudo_w()
            ret_canvas.configure(width=w)
            inner_w = max(100, w - 2*RET_MARGEM)
            ret_canvas.itemconfigure(ret_win_id, width=inner_w)
            h = max(RET_ALTURA_MIN,canvas.winfo_height()-178)
            ret_canvas.itemconfigure(ret_win_id,height=h-2*RET_MARGEM)
            ret_canvas.configure(height=h)
            ret_canvas.coords(rect_id, 0.5, 0.5, w-0.5, h-0.5)
        except Exception:
            pass

    graf_block.bind("<Configure>", _sync_retangulo)
    quadro_fig = ret_frame   # FigureCanvasTkAgg será inserido aqui

    # -------- Utilidades comuns --------
    def _escala_divisor_x(txt: str) -> float:
        m = (txt or "Hz").strip().lower()
        return {"hz":1.0, "k":1e3, "m":1e6, "g":1e9}.get(m, 1.0)

    def _parse_listbox(lb: tk.Listbox):
        vals = []
        for i in range(lb.size()):
            try: vals.append(float(lb.get(i)))
            except Exception: pass
        return vals

    # -------------------- PLOT --------------------
    ESTADO = {"curvas": 0, "canvas": None, "toolbar": None, "fig": None, "ax": None, "largura_px": _conteudo_w()}

    def limpar_plot():
        if ESTADO["canvas"] is not None:
            ESTADO["canvas"].cursor_curvas.fechar()
            try: ESTADO["canvas"].get_tk_widget().destroy()
            except Exception: pass
        ESTADO["canvas"] = None
        ESTADO["curvas"] = 0
        if ESTADO["toolbar"] is not None:
            try: ESTADO["toolbar"].destroy()
            except Exception: pass
        ESTADO["toolbar"] = None
        ESTADO["fig"] = None; ESTADO["ax"] = None
        _sync_retangulo()

    def plotar_retangular():
        from collections import OrderedDict

        # Coleta séries ativas com Y selecionados
        ativos = []
        for item in arquivos_series:
            if not item["ativo"].get(): continue
            x_col = item["x_var"].get().strip()
            if not x_col: continue
            y_escolhidas = [c for c, st in item["ys"].items() if st["on"].get()]
            if not y_escolhidas: continue
            ativos.append((item, x_col, y_escolhidas))
        if not ativos:
            messagebox.showerror("Erro", "Nenhuma série ativa com X definido e Y selecionadas.")
            return

        limpar_plot()
        boas_vindas.pack_forget()
        opts_box.grid_remove()

        # largura -> px e pol
        largura_px = _conteudo_w()
        ESTADO["largura_px"] = largura_px
        largura_in = largura_px / DPI
        altura_in = max(3.7, (canvas.winfo_height()-214)/DPI)

        fig = plt.Figure(figsize=(largura_in, altura_in), dpi=DPI)
        ax = fig.add_subplot(111)
        fig.set_layout_engine("constrained")

        # Cores + fundos
        fig.patch.set_facecolor(fig_bg_var.get())
        ax.set_facecolor(ax_bg_var.get())
        txtc = text_color_var.get()

        # Tamanhos e cores do texto
        ax.set_title(titulo_var.get().strip(), color=txtc, pad=10, fontsize=font_title_var.get())
        ax.set_xlabel(x_label_var.get().strip(), fontsize=font_axes_var.get(), color=txtc)
        ax.set_ylabel(y_label_var.get().strip(), fontsize=font_axes_var.get(), color=txtc)
        ax.tick_params(colors=txtc, labelsize=font_ticks_var.get())

        # Grade (liga/desliga)
        if grade_on.get():
            ax.grid(True,which="both",linestyle="-",linewidth=0.65,color=TEMA["borda"],alpha=0.70)
        else:
            ax.grid(False)

        # Escala X
        div_x = _escala_divisor_x(escala_x_var.get())

        # Passos
        try: dx = float(entrada_dx.get()) if entrada_dx.get().strip() else None
        except Exception: dx = None
        try: dy = float(entrada_dy.get()) if entrada_dy.get().strip() else None
        except Exception: dy = None

        # Traços + legenda por arquivo (sem extensão)
        legend_map = OrderedDict()  # rótulo (sem extensão) -> handle
        curvas_plotadas = []
        for (item, x_col, ys) in ativos:
            df = item["df"]
            try:
                x_raw = para_numerico(df[resolver_rotulo_coluna(df, x_col)]).values
            except Exception as e:
                messagebox.showwarning("Aviso", f"Arquivo '{item['nome']}' ignorado (X inválido):\n{e}")
                continue

            m_x = ~np.isnan(x_raw)
            x_base = x_raw[m_x] / div_x
            ordem = np.argsort(x_base)

            for y_col in ys:
                try:
                    st = item["ys"][y_col]
                    y_raw = para_numerico(df[resolver_rotulo_coluna(df, y_col)]).values
                    y = y_raw[m_x]
                    x = x_base
                    if len(x) != len(y):
                        n = min(len(x), len(y)); x = x[:n]; y = y[:n]
                    x = x[ordem]; y = y[ordem]
                    cor = line_color_var.get() if aplicar_cor_global.get() else st["cor"].get()
                    lw_local = float(st["lw"].get() or 1.8)
                    dash = st["dash"].get()
                    (ln,) = ax.plot(
                        x, y,
                        linewidth=lw_local,
                        color=cor,
                        linestyle="--" if dash else "-"
                    )
                    if item["medicao"] is not None:
                        canal = y_col.removesuffix("_dB").replace("_ang_deg", " fase")
                        rotulo = f"{item['nome']} · {canal}"
                    else:
                        rotulo = os.path.splitext(item["nome"])[0]+(" · "+y_col if len(ys)>1 else "")
                    ln.set_label(rotulo)
                    curvas_plotadas.append(ln)
                    if rotulo not in legend_map:
                        legend_map[rotulo] = ln
                except Exception as e:
                    messagebox.showwarning("Aviso", f"Série '{item['nome']}::{y_col}' ignorada:\n{e}")

        # Linhas de referência (sólidas + cor escolhida)
        for yr in _parse_listbox(lb_yref):
            ax.axhline(yr, color=yref_color_var.get(), linestyle="-", linewidth=1.2, zorder=4)
        for xr in _parse_listbox(lb_xref):
            ax.axvline(xr, color=xref_color_var.get(), linestyle="-", linewidth=1.2, zorder=4)

        # Ticks fixos
        if dx and dx > 0:
            try:
                xmin, xmax = ax.get_xlim()
                if (xmax - xmin) / dx <= 1000:
                    ax.set_xticks(np.arange(xmin, xmax + dx, dx))
            except Exception:
                pass
        if dy and dy > 0:
            try:
                ymin, ymax = ax.get_ylim()
                if (ymax - ymin) / dy <= 1000:
                    ax.set_yticks(np.arange(ymin, ymax + dy, dy))
            except Exception:
                pass

        # Legenda automática arrastável (sem cantos arredondados, uma entrada por arquivo)
        if legend_on.get() and legend_map:
            handles = list(legend_map.values())
            labels  = list(legend_map.keys())
            leg = ax.legend(handles, labels, loc="best", fancybox=False, framealpha=0.9)
            leg.set_draggable(True)
            frame = leg.get_frame()
            frame.set_facecolor(legend_bg_var.get())
            frame.set_edgecolor(legend_edge_var.get())
            for t in leg.get_texts():
                t.set_color(legend_txt_var.get())
                t.set_fontsize(legend_font_var.get())

        # Canvas + toolbar
        canvas_plot = FigureCanvasTkAgg(fig, master=quadro_fig)
        canvas_plot.cursor_curvas = CursorCurvas(
            canvas_plot, ax, curvas=curvas_plotadas,
            formatar_x=lambda x: f"{x_label_var.get() or 'X'}: {x:.8g}",
            formatar_y=lambda y: f"{y_label_var.get() or 'Y'}: {y:.8g}",
        )
        canvas_plot.draw()
        canvas_plot.get_tk_widget().pack(fill="both", expand=True)
        ESTADO["curvas"] = len(curvas_plotadas)
        ESTADO["canvas"] = canvas_plot; ESTADO["fig"] = fig; ESTADO["ax"] = ax
        try:
            tb = barra_grafico(NavigationToolbar2Tk(canvas_plot, quadro_fig)); tb.update(); ESTADO["toolbar"] = tb
        except Exception:
            ESTADO["toolbar"] = None

        _sync_retangulo()

    def salvar_png():
        if not ESTADO["fig"]:
            messagebox.showerror("Erro", "Nada para salvar. Plote primeiro."); return
        destino = filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG", "*.png")],
                                               initialfile="home_plot.png")
        if not destino: return
        try:
            face = ESTADO["fig"].get_facecolor()
            ESTADO["fig"].savefig(destino, dpi=DPI, facecolor=face, edgecolor="none")
            messagebox.showinfo("Salvo", f"PNG salvo em:\n{destino}\nLargura: {ESTADO['largura_px']} px (dpi={DPI})")
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao salvar PNG:\n{e}")

    def mostrar_medicao(dados, nome):
        canais = [c for c in dados if str(c).startswith("G_") and str(c).endswith("_dBi")]
        ganho = bool(canais)
        if not ganho:
            canais = ["S11_dB", "S21_dB"]
        for atual in arquivos_series:
            if atual.get("ganho", False) != ganho:
                atual["ativo"].set(False)
        primeiro = not any(atual["ativo"].get() for atual in arquivos_series)
        item = next((atual for atual in arquivos_series if atual["medicao"] is dados), None)
        if item is None:
            item = _adicionar_linha_arquivo(dados, nome, dados)
            item["ganho"] = ganho
            if item["x_var"].get() != "freq_Hz" and "freq_Hz" in dados:
                item["x_var"].set("freq_Hz")
                _reconstruir_ys(item)
            for coluna, estado in item["ys"].items():
                estado["on"].set(coluna in canais)
                if primeiro and coluna in canais:
                    estado["cor"].set(PALETA_LINHAS[canais.index(coluna) % len(PALETA_LINHAS)])
        if primeiro:
            titulo_var.set(nome if ganho else "Simulação" if dados.attrs.get("simulacao_saga")
                           else "Varredura do LiteVNA")
            x_label_var.set("Frequência (MHz)")
            y_label_var.set("Ganho (dBi)" if ganho else "Magnitude relativa (dB)"
                            if dados.attrs.get("normalizacao_s11") else "Magnitude (dB)")
            escala_x_var.set("M")
        item["ativo"].set(True)
        legend_on.set(True)
        container.select(raiz)
        series_box.grid_remove()
        bot_series.configure(text="Editar séries")
        raiz.update_idletasks()
        plotar_retangular()
        agenda_inicio.agendar("topo", lambda: canvas.yview_moveto(0.0))

    _sync_retangulo()
    _equacoes(conteudo, "inicio").grid(row=3, column=0, sticky="ew", pady=(8, 4))
    def resumo_visual():
        curvas = ESTADO["curvas"]
        total = len(arquivos_series)
        arquivos = quantidade(total, "arquivo", "arquivos")
        linhas = quantidade(curvas, "curva", "curvas")
        return {"texto": (f"{arquivos}  ·  {linhas} no gráfico" if total or curvas
                          else "Nenhuma medição carregada"), "ativo": bool(total or curvas)}
    raiz.resumo_visual = resumo_visual
    raiz.tracar_series = plotar_retangular
    raiz.exportar_png = salvar_png
    return raiz, mostrar_medicao

# =========================================================
# SEÇÃO 6 — ABA: Ganho por metodo das duas antenas
# =========================================================

def _campos_ganho(pagina):
    """Considere entradas do cálculo, preservando os controles de gráficos e navegação."""
    for filho in pagina.winfo_children():
        if isinstance(filho, (ttk.Entry, tk.Entry, ttk.Spinbox, tk.Spinbox)):
            yield filho
        elif isinstance(filho, (ttk.Checkbutton, ttk.Radiobutton)):
            yield filho
        elif not isinstance(filho, (tk.Toplevel, ttk.Treeview)):
            yield from _campos_ganho(filho)


def _assinatura_ganho(campos):
    return tuple(w.instate(["selected"]) if isinstance(w, (ttk.Checkbutton, ttk.Radiobutton))
                 else w.get() for w in campos)


def _guardar_ganho(estado, tabela, pagina):
    campos = list(_campos_ganho(pagina))
    estado.update(df=tabela, campos=campos, assinatura=_assinatura_ganho(campos))


def _resultado_atual(estado):
    if estado.get("df") is None:
        return None
    if estado["assinatura"] != _assinatura_ganho(estado["campos"]):
        estado["df"] = None
        estado["limpar"]()
        return None
    return estado["df"]


def _ligar_ganho(raiz, estado, tabela, legenda, abrir, calcular, fontes, metodo):
    def limpar():
        tabela.delete(*tabela.get_children())
        legenda.set("Entradas alteradas. Clique em Processar para atualizar o resultado.")

    def csv():
        dados = _resultado_atual(estado)
        if dados is None:
            messagebox.showinfo("Ganho", "Processe as entradas atuais antes de exportar.", parent=raiz)
            return
        path = filedialog.asksaveasfilename(parent=raiz, defaultextension=".csv",
            initialfile=saidas.nome(metodo,frequencias=dados["freq"].to_numpy())+".csv",
            filetypes=[("Ganho por frequência", "*.csv")])
        if path:
            try:
                salvar_ganho_csv(path, dados, [item["path"] for item in fontes()])
                messagebox.showinfo("Ganho", f"Salvos {len(dados)} pontos em {path}", parent=raiz)
            except (ValueError, OSError) as exc:
                messagebox.showerror("Ganho", str(exc), parent=raiz)

    estado.update(limpar=limpar, csv=csv)
    raiz.importar_ganho = abrir
    raiz.calcular_ganho = calcular
    raiz.exportar_ganho = csv


def _botao_plotter(pai, container, resultado, colunas, nome):
    def enviar():
        try:
            dados = para_plotter(_resultado_atual(resultado), colunas())
            container.mostrar_medicao(dados, nome)
        except (ValueError, KeyError) as erro:
            messagebox.showwarning("Ganho", str(erro), parent=pai)
    ttk.Button(pai, text="Plotter →", command=enviar).pack(side="left", padx=4)
    ttk.Button(pai, text="CSV…", command=lambda: resultado["csv"]()).pack(side="left", padx=3)


def aba_ganho_duas(container: ttk.Notebook) -> ttk.Frame:
    # ===== Página rolável (scroll global como na aba Início) =====
    raiz = ttk.Frame(container, style="TFrame")
    raiz.pack(fill="both", expand=True)

    import saga_ganho_rf as rf
    from saga_calculos import descasamento_db

    canvas = _canvas_pagina(raiz)

    pagina = ttk.Frame(canvas, padding=10, style="TFrame")
    pagina_id = canvas.create_window((0, 0), window=pagina, anchor="nw")

    def _sync(_=None):
        _ajustar_pagina(canvas, pagina, pagina_id)

    pagina.bind("<Configure>", _sync)
    canvas.bind("<Configure>", _sync)

    _vincular_rolagem_aba(container, raiz, canvas)
    pagina.columnconfigure(0, weight=1)

    # =========================================================
    # Utils locais
    # =========================================================
    def _nanmax_safe(x: pd.Series, default=-np.inf):
        try:
            m = np.nanmax(np.asarray(x, dtype=float))
            if np.isfinite(m):
                return float(m)
            return default
        except Exception:
            return default

    # =========================================================
    # Estado
    # =========================================================
    ref_files, aut_files = [], []
    resultado_duas = {"df": None}
    max_duas_var = tk.StringVar(value="—")
    lista_freqs_duas = []

    # =========================================================
    # BLOCO SUPERIOR
    # =========================================================
    frm_top = ttk.LabelFrame(
        pagina,
        text="Ganho por método de duas antenas",
        padding=8,
        style="Card.TLabelframe"
    )
    frm_top.grid(row=0, column=0, sticky="ew", padx=6, pady=(0, 10))
    frm_top.columnconfigure(0, weight=1)

    # =========================================================
    # ARQUIVOS (REF / AUT) — XLSX / CSV / S2P
    # =========================================================
    def _add_files_duas(bucket, tag):
        caminhos = filedialog.askopenfilenames(
            title=f"Selecionar arquivos ({tag})",
            filetypes=TIPOS_MEDICAO
        )
        if not caminhos:
            return
        falhas = []
        for p in caminhos:
            try:
                df = rf.abrir(p, ler_arquivo_medicao)
                bucket.append({"path": p, "df": df, "name": os.path.basename(p)})
            except Exception as e:
                falhas.append(f"{os.path.basename(p)}: {e}")
        _recarregar_duas()
        if falhas:
            messagebox.showwarning("Falhas de importação", "\n".join(falhas[:10]))

    def _clear_files_duas(bucket):
        bucket[:] = []
        _recarregar_duas()

    linha_ref_files = ttk.Frame(frm_top)
    linha_ref_files.grid(row=1, column=0, sticky="w", pady=(6, 4))
    ttk.Button(
        linha_ref_files, text="Adicionar arquivos (REF)", width=26,
        command=lambda: _add_files_duas(ref_files, "REF")
    ).pack(side="left", padx=4)
    ttk.Button(
        linha_ref_files, text="Limpar REF", width=14,
        command=lambda: _clear_files_duas(ref_files)
    ).pack(side="left", padx=4)

    linha_aut_files = ttk.Frame(frm_top)
    linha_aut_files.grid(row=2, column=0, sticky="w", pady=(0, 6))
    ttk.Button(
        linha_aut_files, text="Adicionar arquivos (AUT)", width=26,
        command=lambda: _add_files_duas(aut_files, "AUT")
    ).pack(side="left", padx=4)
    ttk.Button(
        linha_aut_files, text="Limpar AUT", width=14,
        command=lambda: _clear_files_duas(aut_files)
    ).pack(side="left", padx=4)

    # =========================================================
    # SELEÇÕES REF
    # =========================================================

    ref_sel = ttk.LabelFrame(
        frm_top, text="Parâmetros da REF (dB)", padding=6, style="Card.TLabelframe"
    )
    ref_sel.grid(row=3, column=0, sticky="ew", pady=(2, 6))
    for c in range(8):
        ref_sel.columnconfigure(c, weight=0)

    ttk.Label(ref_sel, text="Ganho REF (dB):").grid(row=0, column=0, sticky="w")
    use_gref_fixo_on = tk.BooleanVar(value=False)
    ttk.Checkbutton(
        ref_sel, text="Valor fixo", variable=use_gref_fixo_on
    ).grid(row=0, column=1, sticky="w", padx=(4, 6))

    entrada_gref_fixo = ttk.Entry(ref_sel, width=10, style="White.TEntry")
    entrada_gref_fixo.grid(row=0, column=2, sticky="w", padx=(0, 6))

    ttk.Label(ref_sel, text="ou Coluna:").grid(row=0, column=3, sticky="e")
    combo_gref_col = ttk.Combobox(
        ref_sel, state="readonly", width=24, style="ComboCols.TCombobox"
    )
    combo_gref_col.grid(row=0, column=4, sticky="w")

    ttk.Label(ref_sel, text="S21_ref (coluna):").grid(row=1, column=0, sticky="w")
    combo_s21_ref = ttk.Combobox(
        ref_sel, state="readonly", width=24, style="ComboCols.TCombobox"
    )
    combo_s21_ref.grid(row=1, column=1, sticky="w", padx=(4, 12))

    ttk.Label(ref_sel, text="S11_ref (coluna):").grid(row=1, column=2, sticky="w")
    combo_s11_ref = ttk.Combobox(
        ref_sel, state="readonly", width=24, style="ComboCols.TCombobox"
    )
    combo_s11_ref.grid(row=1, column=3, sticky="w")

    # =========================================================
    # SELEÇÕES AUT
    # =========================================================
    aut_sel = ttk.LabelFrame(
        frm_top, text="Parâmetros da AUT (dB)", padding=6, style="Card.TLabelframe"
    )
    aut_sel.grid(row=4, column=0, sticky="ew", pady=(0, 6))
    for c in range(8):
        aut_sel.columnconfigure(c, weight=0)

    ttk.Label(aut_sel, text="S21_aut (coluna):").grid(row=0, column=0, sticky="w")
    combo_s21_aut = ttk.Combobox(
        aut_sel, state="readonly", width=24, style="ComboCols.TCombobox"
    )
    combo_s21_aut.grid(row=0, column=1, sticky="w", padx=(4, 12))

    ttk.Label(aut_sel, text="S11_aut (coluna):").grid(row=0, column=2, sticky="w")
    combo_s11_aut = ttk.Combobox(
        aut_sel, state="readonly", width=24, style="ComboCols.TCombobox"
    )
    combo_s11_aut.grid(row=0, column=3, sticky="w")

    # =========================================================
    # OPÇÕES (DUAS ANTENAS)
    # =========================================================
    opt_sel = ttk.LabelFrame(
        frm_top, text="Opções (duas antenas)", padding=6, style="Card.TLabelframe"
    )
    opt_sel.grid(row=5, column=0, sticky="ew", pady=(0, 6))

    ttk.Label(opt_sel, text="Frequência REF").grid(row=0, column=0, sticky="w")
    combo_freq_ref = ttk.Combobox(
        opt_sel, state="readonly", width=24, style="ComboCols.TCombobox"
    )
    combo_freq_ref.grid(row=0, column=1, sticky="w", padx=(4, 12))

    ttk.Label(opt_sel, text="Frequência AUT").grid(row=1, column=0, sticky="w")
    combo_freq_aut = ttk.Combobox(opt_sel, state="readonly", width=24, style="ComboCols.TCombobox")
    combo_freq_aut.grid(row=1, column=1, sticky="w", padx=(4, 12))
    ttk.Label(opt_sel, text=rf.AVISO, wraplength=565).grid(row=2, column=1, columnspan=6, sticky="w", padx=4)
    ttk.Label(opt_sel, text="Ângulo (°):").grid(row=0, column=2, sticky="e")
    entrada_angulo_duas = ttk.Entry(opt_sel, width=8, style="White.TEntry")
    entrada_angulo_duas.grid(row=0, column=3, sticky="w", padx=(6, 10))

    ttk.Label(opt_sel, text="Fase (°):").grid(row=1, column=2, sticky="e")
    entrada_fase_duas = ttk.Entry(opt_sel, width=8, style="White.TEntry")
    entrada_fase_duas.grid(row=1, column=3, sticky="w", padx=(6, 10))

    add_angulo_duas_on = tk.BooleanVar(value=False)
    angulo_duas = tk.StringVar(raiz)
    entrada_angulo_duas.configure(textvariable=angulo_duas)
    angulo_duas.trace_add("write", lambda *_: add_angulo_duas_on.set(bool(angulo_duas.get().strip())))
    ttk.Checkbutton(
        opt_sel, text="Adicionar ângulo", variable=add_angulo_duas_on
    ).grid(row=0, column=4, sticky="w")

    considerar_perdas_duas_on = tk.BooleanVar(value=True)
    ttk.Checkbutton(
        opt_sel, text="Considerar perdas (Γ)", variable=considerar_perdas_duas_on
    ).grid(row=2, column=0, sticky="w")

    # =========================================================
    # FILTROS (DUAS ANTENAS)
    # =========================================================
    ttk.Separator(opt_sel, orient="horizontal").grid(
        row=3, column=0, columnspan=8, sticky="ew", pady=(8, 6)
    )
    ttk.Label(opt_sel, text="Filtros:").grid(row=4, column=0, sticky="w")

    filtro_s11_on = tk.BooleanVar(value=False)
    ttk.Checkbutton(
        opt_sel,
        text="Aplicar filtro por S11 (dB) ≤",
        variable=filtro_s11_on,
    ).grid(row=4, column=1, sticky="w", padx=(6, 2))

    entrada_s11_db = ttk.Entry(opt_sel, width=8, style="White.TEntry")
    entrada_s11_db.grid(row=4, column=2, sticky="w", padx=(0, 10))

    filtro_freq_on = tk.BooleanVar(value=False)
    ttk.Checkbutton(
        opt_sel,
        text="Faixa de frequência (MHz):",
        variable=filtro_freq_on,
    ).grid(row=5, column=0, sticky="w")

    ttk.Label(opt_sel, text="Mín:").grid(row=5, column=1, sticky="e")
    entrada_fmin_mhz = ttk.Entry(opt_sel, width=10, style="White.TEntry")
    entrada_fmin_mhz.grid(row=5, column=2, sticky="w", padx=(2, 8))

    ttk.Label(opt_sel, text="Máx:").grid(row=5, column=3, sticky="e")
    entrada_fmax_mhz = ttk.Entry(opt_sel, width=10, style="White.TEntry")
    entrada_fmax_mhz.grid(row=5, column=4, sticky="w", padx=(2, 0))

    filtro_npontos_on = tk.BooleanVar(value=False)
    ttk.Checkbutton(
        opt_sel,
        text="Limitar número de pontos para:",
        variable=filtro_npontos_on,
    ).grid(row=6, column=0, sticky="w", pady=(2, 0))

    entrada_npontos = ttk.Entry(opt_sel, width=8, style="White.TEntry")
    entrada_npontos.grid(row=6, column=1, sticky="w", padx=(6, 0))

    # =========================================================
    # SUAVIZAÇÃO APENAS MÉDIA MÓVEL
    # =========================================================
    ttk.Separator(opt_sel, orient="horizontal").grid(
        row=7, column=0, columnspan=8, sticky="ew", pady=(8, 6)
    )
    ttk.Label(opt_sel, text="Suavização:").grid(row=8, column=0, sticky="w")

    suav_on_duas = tk.BooleanVar(value=False)
    ttk.Checkbutton(
        opt_sel,
        text="Média móvel em G_AUT",
        variable=suav_on_duas,
    ).grid(row=8, column=1, sticky="w", padx=(6, 2))

    ttk.Label(opt_sel, text="Janela:").grid(row=8, column=2, sticky="e")
    entrada_win_duas = ttk.Entry(opt_sel, width=8, style="White.TEntry")
    entrada_win_duas.grid(row=8, column=3, sticky="w", padx=(2, 10))

    # =========================================================
    # OFFSET PÓS-FILTRO
    # =========================================================
    offset_sel = ttk.LabelFrame(
        frm_top,
        text="Offset pós-filtro (somado ao resultado filtrado)",
        padding=6,
        style="Card.TLabelframe",
    )
    offset_sel.grid(row=6, column=0, sticky="ew", pady=(0, 6))

    offset_on_duas = tk.BooleanVar(value=False)
    ttk.Checkbutton(
        offset_sel,
        text="Ativar offset",
        variable=offset_on_duas,
    ).grid(row=0, column=0, sticky="w", padx=(2, 6))

    ttk.Label(offset_sel, text="Offset base (dB):").grid(
        row=0, column=1, sticky="e"
    )
    entrada_offset_db = ttk.Entry(offset_sel, width=8, style="White.TEntry")
    entrada_offset_db.grid(row=0, column=2, sticky="w", padx=(2, 10))

    ramp_on_duas = tk.BooleanVar(value=False)
    ttk.Checkbutton(
        offset_sel,
        text="Rampa a partir de frequência",
        variable=ramp_on_duas,
    ).grid(row=1, column=0, sticky="w", padx=(2, 6))

    ttk.Label(offset_sel, text="Freq início (busca):").grid(
        row=1, column=1, sticky="e"
    )
    filtro_offset_freq_var = tk.StringVar(value="")
    entrada_filtro_ofs = ttk.Entry(
        offset_sel,
        width=16,
        textvariable=filtro_offset_freq_var,
        style="White.TEntry",
    )
    entrada_filtro_ofs.grid(row=1, column=2, sticky="w", padx=(2, 6))

    combo_offset_freq = ttk.Combobox(
        offset_sel,
        state="readonly",
        width=18,
        style="White.TCombobox",
    )
    combo_offset_freq.grid(row=1, column=3, sticky="w", padx=(2, 10))

    ttk.Label(offset_sel, text="Passo (dB/ponto):").grid(
        row=1, column=4, sticky="e"
    )
    entrada_offset_step_db = ttk.Entry(offset_sel, width=8, style="White.TEntry")
    entrada_offset_step_db.grid(row=1, column=5, sticky="w", padx=(2, 0))

    # =========================================================
    # AÇÕES
    # =========================================================
    acoes_duas = ttk.Frame(frm_top, style="TFrame")
    acoes_duas.grid(row=7, column=0, sticky="w", pady=(2, 6))

    ttk.Button(
        acoes_duas,
        text="Processar (duas)",
        width=18,
        style="BotaoAcento.TButton",
        command=lambda: processar_duas_antenas(),
    ).pack(side="left", padx=4)

    ttk.Button(
        acoes_duas,
        text="Exportar – TODOS (duas)",
        width=22,
        style="TButton",
        command=lambda: exportar_duas_todos(),
    ).pack(side="left", padx=4)

    ttk.Button(
        acoes_duas,
        text="Exportar – resumo (duas)",
        width=22,
        style="TButton",
        command=lambda: exportar_duas_resumo(),
    ).pack(side="left", padx=4)

    ganho_tabela_var = tk.StringVar(value="G_AUT_dB")
    ttk.Label(acoes_duas, text="Ganho exibido:").pack(
        side="left", padx=(12, 4)
    )
    ttk.Combobox(
        acoes_duas,
        state="readonly",
        width=18,
        textvariable=ganho_tabela_var,
        values=[
            "G_AUT_dB",
            "G_AUT_filtrado_dB",
        ],
    ).pack(side="left", padx=(0, 8))

    ttk.Button(
        acoes_duas,
        text="Visualizar",
        width=14,
        style="TButton",
        command=lambda: visualizar_duas(),
    ).pack(side="left", padx=4)
    _botao_plotter(acoes_duas, container, resultado_duas, lambda: [ganho_tabela_var.get()], "Duas antenas")

    # =========================================================
    # PRÉVIA — FORMATO PLOT POLAR
    # =========================================================
    cols_prev_duas = ("freq", "fase", "angulo", "ganho")
    prev_duas_wrap = ttk.Frame(frm_top, style="TFrame")
    prev_duas_wrap.grid(row=8, column=0, sticky="nsew", pady=(2, 8))
    prev_duas_wrap.columnconfigure(0, weight=1)
    prev_duas_wrap.rowconfigure(0, weight=1)

    arv_prev_duas = ttk.Treeview(
        prev_duas_wrap,
        columns=cols_prev_duas,
        show="headings",
        height=8,
    )
    for c in cols_prev_duas:
        arv_prev_duas.heading(c, text=c)
        arv_prev_duas.column(c, anchor="center", width=150)

    arv_prev_duas.heading("freq", text="Frequência (Hz)")
    vsb_prev_duas = ttk.Scrollbar(
        prev_duas_wrap, orient="vertical", command=arv_prev_duas.yview
    )
    horizontal_prev = ttk.Scrollbar(prev_duas_wrap, orient="horizontal", command=arv_prev_duas.xview)
    horizontal_prev.grid(row=1, column=0, sticky="ew")
    arv_prev_duas.configure(yscrollcommand=vsb_prev_duas.set, xscrollcommand=horizontal_prev.set)

    arv_prev_duas.grid(row=0, column=0, sticky="nsew")
    vsb_prev_duas.grid(row=0, column=1, sticky="ns")

    ttk.Label(
        frm_top,
        textvariable=max_duas_var,
        foreground=TEMA["primaria_escura"],
    ).grid(row=9, column=0, sticky="w", pady=(0, 6))

    # =========================================================
    # PROCESSAMENTO — DUAS ANTENAS
    # =========================================================
    def _interpretar_num_usuario(txt: str):
        if not txt:
            return None
        txt = txt.replace(",", ".").strip()
        try:
            v = float(txt)
        except Exception:
            return None
        if 10 <= v <= 30000:
            return v * 1e6
        if 0 < v <= 30:
            return v * 1e9
        if v > 30000:
            return v
        return v

    def _aplicar_filtro_offset_freq(*_):
        chave = (filtro_offset_freq_var.get() or "").strip().lower()
        if not lista_freqs_duas:
            combo_offset_freq["values"] = []
            combo_offset_freq.set("")
            return
        if chave == "":
            combo_offset_freq["values"] = [f"{v:.6g}" for v in lista_freqs_duas]
            return
        alvo_hz = _interpretar_num_usuario(chave)
        filtrado = []
        for f in lista_freqs_duas:
            s6 = f"{f:.6g}"
            if chave in f"{f}".lower() or chave in s6.lower():
                filtrado.append(s6)
                continue
            if alvo_hz is not None and f > 0:
                if abs(f - alvo_hz) <= max(alvo_hz * 0.10, 1.0):
                    filtrado.append(s6)
        combo_offset_freq["values"] = filtrado
        if filtrado:
            if combo_offset_freq.get() not in filtrado:
                combo_offset_freq.set(filtrado[0])
        else:
            combo_offset_freq.set("")

    entrada_filtro_ofs.bind("<KeyRelease>", _aplicar_filtro_offset_freq)

    # ---------------------------------------------------------
    # FUNÇÃO PRINCIPAL
    # ---------------------------------------------------------
    def processar_duas_antenas():
        resultado_duas["df"] = None
        max_duas_var.set("Nenhum resultado calculado.")
        arv_prev_duas.delete(*arv_prev_duas.get_children())
        try:
            corrigir = considerar_perdas_duas_on.get()
            f_ref, f_aut = combo_freq_ref.get(), combo_freq_aut.get()
            series = {
                "S21_REF": rf.serie(ref_files, combo_s21_ref.get(), f_ref, "S21 da referência"),
                "S21_AUT": rf.serie(aut_files, combo_s21_aut.get(), f_aut, "S21 da antena em teste"),
            }
            if not use_gref_fixo_on.get():
                series["G_REF"] = rf.serie(ref_files, combo_gref_col.get(), f_ref, "ganho da referência")
            for nome, arquivos, campo, eixo in (
                ("S11_REF", ref_files, combo_s11_ref, f_ref), ("S11_AUT", aut_files, combo_s11_aut, f_aut)):
                if corrigir or (filtro_s11_on.get() and campo.get()):
                    series[nome] = rf.serie(arquivos, campo.get(), eixo, nome)
            dados, pontos_comuns = rf.filtrar(
                series, faixa=(entrada_fmin_mhz.get(), entrada_fmax_mhz.get()) if filtro_freq_on.get() else None,
                limiar=entrada_s11_db.get() if filtro_s11_on.get() else None,
                limite=entrada_npontos.get() if filtro_npontos_on.get() else None)
            freq = dados["freq_Hz"]
            s21_ref, s21_aut = dados["S21_REF"], dados["S21_AUT"]
            gref = (rf.numero(entrada_gref_fixo.get(), "o ganho da referência")
                    if use_gref_fixo_on.get() else dados["G_REF"])
            corr_gamma_db = np.zeros(len(freq))
            if corrigir:
                corr_gamma_db = descasamento_db(dados["S11_REF"]) - descasamento_db(dados["S11_AUT"])
            g_aut = gref + (s21_aut - s21_ref) + corr_gamma_db
            serie_filtrada = rf.suavizar(g_aut, entrada_win_duas.get()) if suav_on_duas.get() else g_aut.copy()

            offset_vec = np.zeros(len(freq), dtype=float)

            if offset_on_duas.get():
                ofs_ini = rf.numero(entrada_offset_db.get(), "o offset em dB")

                # offset base desde o início
                offset_vec[:] = ofs_ini

                if ramp_on_duas.get():
                    step_db = rf.numero(entrada_offset_step_db.get(), "o passo do offset em dB")

                    # frequência selecionada (combo ou texto digitado)
                    f_sel = None
                    if combo_offset_freq.get():
                        try:
                            f_sel = float(combo_offset_freq.get())
                        except Exception:
                            f_sel = None
                    if f_sel is None:
                        f_sel = _interpretar_num_usuario(filtro_offset_freq_var.get())

                    # índice inicial da rampa
                    if f_sel is None or len(freq) == 0:
                        i0 = 0
                    else:
                        arr = np.asarray(freq, dtype=float)
                        i0 = int(np.argmin(np.abs(arr - f_sel)))
                        i0 = max(0, min(i0, len(freq) - 1))

                    # aplica rampa com saturação em 0 dB
                    n_rem = len(freq) - i0
                    if n_rem > 0:
                        k = np.arange(n_rem, dtype=float)
                        ramp_raw = ofs_ini + step_db * k

                        if ofs_ini >= 0:
                            ramp = np.where(ramp_raw <= 0.0, 0.0, ramp_raw)
                        else:
                            ramp = np.where(ramp_raw >= 0.0, 0.0, ramp_raw)

                        offset_vec[i0:] = ramp


            g_aut_filtrado = serie_filtrada + offset_vec

            fase_txt = entrada_fase_duas.get().strip()
            fase_val = rf.numero(fase_txt, "a fase em graus") if fase_txt else None
            ang_val = (rf.numero(entrada_angulo_duas.get(), "o ângulo em graus")
                       if add_angulo_duas_on.get() else None)

            df_out = pd.DataFrame(
                {
                    "freq": freq.values,
                    "fase": fase_val,
                    "angulo": ang_val,
                    "G_AUT_dB": g_aut.values,
                    "G_AUT_filtrado_dB": g_aut_filtrado.values,
                    "S21_REF_dB": s21_ref.values,
                    "S21_AUT_dB": s21_aut.values,
                    "G_REF_dB": gref,
                    "correcao_Gamma_dB": corr_gamma_db,
                    "Offset_aplicado_dB": offset_vec,
                }
            )

            faixa_ganho = dispersao(df_out[ganho_tabela_var.get()])


            lista_freqs_duas.clear()
            lista_freqs_duas.extend(list(freq.values))
            combo_offset_freq["values"] = [f"{v:.6g}" for v in lista_freqs_duas]

            for i in arv_prev_duas.get_children():
                arv_prev_duas.delete(i)

            gcol = ganho_tabela_var.get()
            for i in range(len(df_out)):
                arv_prev_duas.insert(
                    "",
                    tk.END,
                    values=(
                        f"{df_out.at[i,'freq']:.6g}",
                        f"{fase_val:.6g}" if fase_val is not None else "—",
                        f"{ang_val:.6g}" if ang_val is not None else "—",
                        f"{df_out.at[i,gcol]:.6g}",
                    ),
                )

            max_duas_var.set(
                f"{len(freq)} de {pontos_comuns} pontos comuns   ·   Máx {gcol}   {_nanmax_safe(df_out[gcol]):.6g} dBi   ·   {faixa_ganho}"
            )

            _guardar_ganho(resultado_duas, df_out, pagina)
        except Exception as e:
            messagebox.showerror("Erro", str(e))

    # =========================================================
    # EXPORTAÇÕES — DUAS ANTENAS
    # =========================================================

    def nome_exportacao_duas(df, prefixo):
        for col, rotulo in (("angulo", "ang"), ("fase", "fase")):
            valor = df[col].iloc[0]
            if pd.notna(valor):
                prefixo += f"_{rotulo}_{valor:g}"
        return prefixo + ".xlsx"

    def exportar_duas_todos():
        df = _resultado_atual(resultado_duas)
        if df is None or df.empty:
            messagebox.showwarning("Aviso", "Nada para exportar (duas).")
            return

        nome_padrao = nome_exportacao_duas(df, "ganho_duas_antenas")

        destino = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            filetypes=[("Excel", "*.xlsx")],
            initialfile=nome_padrao
        )
        if not destino:
            return

        try:
            salvar_xlsx(df, destino)
            messagebox.showinfo("Exportado", f"Arquivo salvo em:\n{destino}")
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao exportar:\n{e}")

    def exportar_duas_resumo():
        df = _resultado_atual(resultado_duas)
        if df is None or df.empty:
            messagebox.showwarning("Aviso", "Nada para exportar (duas).")
            return

        ganho_col = ganho_tabela_var.get()
        cols = ["freq", "fase", "angulo", ganho_col]
        df_export = df[cols].copy()

        nome_padrao = nome_exportacao_duas(df, "ganho_duas_antenas_resumo")

        destino = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            filetypes=[("Excel", "*.xlsx")],
            initialfile=nome_padrao
        )
        if not destino:
            return

        try:
            salvar_xlsx(df_export, destino)
            messagebox.showinfo("Exportado", f"Arquivo salvo em:\n{destino}")
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao exportar:\n{e}")


    # =========================================================
    # VISUALIZAÇÃO CARTESIANA (freq × ganho)
    # =========================================================
    def visualizar_duas():
        df = _resultado_atual(resultado_duas)
        if df is None or df.empty:
            return

        ganho_col = ganho_tabela_var.get()
        if ganho_col not in df.columns:
            messagebox.showerror("Erro", "Coluna de ganho inválida.")
            return

        win = tk.Toplevel(pagina)
        win.title("Visualização — Ganho × Frequência")

        fig = plt.Figure(figsize=(7, 4))
        ax = fig.add_subplot(111)
        (linha,) = ax.plot(df["freq"], df[ganho_col], label=ganho_col)
        ax.set_xlabel("Frequência (Hz)")
        ax.set_ylabel(ganho_col)
        ax.grid(True)

        canvas_fig = FigureCanvasTkAgg(fig, master=win)
        canvas_fig.cursor_curvas = CursorCurvas(canvas_fig, ax, curvas=[linha],
                                              formatar_x=lambda x: f"{x:.8g} Hz",
                                              formatar_y=lambda y: f"{y:.4g} dB")
        canvas_fig.get_tk_widget().pack(fill="both", expand=True)
        canvas_fig.draw()

    # =========================================================
    # RECARREGAMENTO DOS COMBOS (REF / AUT)
    # =========================================================
    def _recarregar_duas():
        def _opts(files):
            vals = []
            for i, f in enumerate(files, start=1):
                df = f.get("df")
                if df is None:
                    continue
                for c in df.columns:
                    vals.append(f"[{i}] {str(c)}")
            return vals

        vals_ref = _opts(ref_files)
        vals_aut = _opts(aut_files)

        for combo, nome in ((combo_gref_col, None), (combo_s21_ref, "S21_dB"), (combo_s11_ref, None),
                            (combo_freq_ref, "freq_Hz")):
            rf.preencher(combo, vals_ref, nome)
        for combo, nome in ((combo_s21_aut, "S21_dB"), (combo_s11_aut, None), (combo_freq_aut, "freq_Hz")):
            rf.preencher(combo, vals_aut, nome)
        resultado_duas["df"] = None
        arv_prev_duas.delete(*arv_prev_duas.get_children())
        max_duas_var.set("Nenhum resultado calculado.")

    _ligar_ganho(raiz, resultado_duas, arv_prev_duas, max_duas_var, lambda: _add_files_duas(ref_files, "REF"),
                  processar_duas_antenas, lambda: ref_files + aut_files,"Ganho-2-antenas")
    raiz.importar_aut = lambda: _add_files_duas(aut_files, "AUT")
    _equacoes(frm_top, "duas").grid(row=10, column=0, sticky="ew", pady=(8, 4))
    def resumo_visual():
        n, m = len(ref_files), len(aut_files)
        return {"texto": f"Referência  {n}    ·    Antena em teste  {m}",
                "pares": (bool(n), bool(m)), "ativo": bool(n or m), "df": _resultado_atual(resultado_duas)}
    raiz.resumo_visual = resumo_visual
    return raiz
# =========================================================
# SEÇÃO 7 — ABA: Ganho por metodo das três antenas
# =========================================================

# =========================================================
# SEÇÃO 7 — ABA: Ganho por metodo das três antenas
# =========================================================
def aba_ganho_tres(container: ttk.Notebook) -> ttk.Frame:
    # ----- Página com rolagem (scroll global como na aba Início) -----
    raiz = ttk.Frame(container, style="TFrame")
    raiz.pack(fill="both", expand=True)

    import saga_ganho_rf as rf
    from saga_calculos import descasamento_db

    canvas = _canvas_pagina(raiz)

    pagina = ttk.Frame(canvas, padding=10, style="TFrame")
    pagina_id = canvas.create_window((0, 0), window=pagina, anchor="nw")

    def _sync(_=None):
        _ajustar_pagina(canvas, pagina, pagina_id)

    pagina.bind("<Configure>", _sync)
    canvas.bind("<Configure>", _sync)

    # Scroll global (igual ao da aba Início): roda do mouse em qualquer lugar da página
    _vincular_rolagem_aba(container, raiz, canvas)

    pagina.columnconfigure(0, weight=1)

    # ----- Utils locais -----
    # ----- Estado -----
    tres_files = []
    resultado_tres = {"df": None}
    max_tres_var = tk.StringVar(value="Máx (G_A / G_B / G_C) [bruto/filtrado]: — / — / — dB")
    lista_freqs_tres = []  # para o buscador do offset

    # =========================================================
    # BLOCO — Seleções/Arquivos
    # =========================================================
    frm_top = ttk.LabelFrame(pagina, text="Ganho por método de três antenas", padding=8, style="Card.TLabelframe")
    frm_top.grid(row=0, column=0, sticky="ew", padx=6, pady=(0, 10))
    frm_top.columnconfigure(0, weight=1)

    linha_files = ttk.Frame(frm_top, style="TFrame")
    linha_files.grid(row=0, column=0, sticky="ew")
    ttk.Button(linha_files, text="Adicionar arquivos",
               command=lambda: _adicionar_arquivos_tres()).grid(row=0, column=0, sticky="w", padx=4)
    ttk.Button(linha_files, text="Limpar",
               command=lambda: _limpar_arquivos_tres()).grid(row=0, column=1, sticky="w", padx=4)
    ttk.Label(linha_files, text="S21 por par · S2P, NPZ ou registro.json").grid(row=1, column=0, columnspan=2, sticky="w", padx=4, pady=(6, 0))
    ttk.Button(linha_files, text="A–B", command=lambda: _abrir_par("A–B", combo_s21_ab)).grid(row=1, column=2, padx=4, pady=(6, 0))
    ttk.Button(linha_files, text="A–C", command=lambda: _abrir_par("A–C", combo_s21_ac)).grid(row=1, column=3, padx=4, pady=(6, 0))
    ttk.Button(linha_files, text="B–C", command=lambda: _abrir_par("B–C", combo_s21_bc)).grid(row=1, column=4, padx=4, pady=(6, 0))
    arquivos_tres_var = tk.StringVar(value="Nenhum arquivo carregado.")
    ttk.Label(linha_files, textvariable=arquivos_tres_var, wraplength=850).grid(
        row=2, column=0, columnspan=5, sticky="w", padx=4, pady=(6, 0))

    sel = ttk.LabelFrame(frm_top, text="Seleção de colunas", padding=6, style="Card.TLabelframe")
    sel.grid(row=1, column=0, sticky="ew", pady=(6, 6))
    for c in range(12): sel.columnconfigure(c, weight=0)

    ttk.Label(sel, text="Freq. manual:*").grid(row=0, column=0, sticky="e")
    combo_freq_tres = ttk.Combobox(sel, state="readonly", width=28, style="ComboCols.TCombobox")
    combo_freq_tres.grid(row=0, column=1, sticky="w", padx=(4, 12))

    ttk.Label(sel, text="S21_AB (coluna):").grid(row=0, column=2, sticky="e")
    combo_s21_ab = ttk.Combobox(sel, state="readonly", width=28, style="ComboCols.TCombobox")
    combo_s21_ab.grid(row=0, column=3, sticky="w", padx=(4, 12))

    ttk.Label(sel, text="S21_AC (coluna):").grid(row=1, column=0, sticky="e")
    combo_s21_ac = ttk.Combobox(sel, state="readonly", width=28, style="ComboCols.TCombobox")
    combo_s21_ac.grid(row=1, column=1, sticky="w", padx=(4, 12))

    ttk.Label(sel, text="S21_BC (coluna):").grid(row=1, column=2, sticky="e")
    combo_s21_bc = ttk.Combobox(sel, state="readonly", width=28, style="ComboCols.TCombobox")
    combo_s21_bc.grid(row=1, column=3, sticky="w", padx=(4, 12))

    ttk.Label(sel, text="S11_A (coluna):").grid(row=2, column=0, sticky="e")
    combo_s11_a = ttk.Combobox(sel, state="readonly", width=28, style="ComboCols.TCombobox")
    combo_s11_a.grid(row=2, column=1, sticky="w", padx=(4, 12))

    ttk.Label(sel, text="S11_B (coluna):").grid(row=2, column=2, sticky="e")
    combo_s11_b = ttk.Combobox(sel, state="readonly", width=28, style="ComboCols.TCombobox")
    combo_s11_b.grid(row=2, column=3, sticky="w", padx=(4, 12))

    ttk.Label(sel, text="S11_C (coluna):").grid(row=2, column=4, sticky="e")
    combo_s11_c = ttk.Combobox(sel, state="readonly", width=28, style="ComboCols.TCombobox")
    combo_s11_c.grid(row=2, column=5, sticky="w", padx=(4, 12))
    ttk.Label(sel, text="* Cada arquivo usa sua frequência. " + rf.AVISO).grid(
        row=3, column=0, columnspan=6, sticky="w", pady=(6, 0))

    # =========================================================
    # Opções (Três antenas)
    # =========================================================
    opt = ttk.LabelFrame(frm_top, text="Opções (Três antenas)", padding=6, style="Card.TLabelframe")
    opt.grid(row=2, column=0, sticky="ew", pady=(0, 6))
    for c in range(20): opt.columnconfigure(c, weight=0)

    ttk.Label(opt, text="R (m):").grid(row=0, column=0, sticky="e")
    entrada_R_tres = ttk.Entry(opt, width=10, style="White.TEntry")
    entrada_R_tres.grid(row=0, column=1, sticky="w", padx=(4, 12))

    conv_s21_tres_on = tk.BooleanVar(value=False)
    ttk.Checkbutton(opt, text="Converter S21 para dB", variable=conv_s21_tres_on).grid(row=0, column=2, sticky="w")

    ttk.Label(opt, text="Origem:").grid(row=0, column=3, sticky="e")
    conv_s21_mode_tres = tk.StringVar(value="auto")
    combo_conv_tres = ttk.Combobox(
        opt, state="readonly", width=18,
        values=["auto", "dB", "dBm (Rx)", "Linear (magnitude)", "Linear (potência)"],
        textvariable=conv_s21_mode_tres,
        style="White.TCombobox"
    )
    combo_conv_tres.grid(row=0, column=4, sticky="w", padx=(4, 10))

    ttk.Label(opt, text="Ptx (dBm):").grid(row=0, column=5, sticky="e")
    entrada_ptx_tres = ttk.Entry(opt, width=10, style="White.TEntry")
    entrada_ptx_tres.grid(row=0, column=6, sticky="w", padx=(6, 0))

    def _sync_conv_tres(*_):
        m = conv_s21_mode_tres.get().lower()
        entrada_ptx_tres.configure(state="normal" if "dbm" in m or m == "auto" else "disabled")

    conv_s21_mode_tres.trace_add("write", lambda *args: _sync_conv_tres()); _sync_conv_tres()

    considerar_perdas_tres_on = tk.BooleanVar(value=True)
    ttk.Checkbutton(opt, text="Considerar perdas (Γ)", variable=considerar_perdas_tres_on).grid(row=1, column=0, sticky="w")

    ttk.Label(opt, text="Ângulo (°):").grid(row=1, column=1, sticky="e")
    entrada_angulo_tres = ttk.Entry(opt, width=8, style="White.TEntry")
    entrada_angulo_tres.grid(row=1, column=2, sticky="w", padx=(6, 10))

    add_angulo_tres_on = tk.BooleanVar(value=False)
    angulo_tres = tk.StringVar(raiz)
    entrada_angulo_tres.configure(textvariable=angulo_tres)
    angulo_tres.trace_add("write", lambda *_: add_angulo_tres_on.set(bool(angulo_tres.get().strip())))
    ttk.Checkbutton(opt, text="Adicionar ângulo", variable=add_angulo_tres_on).grid(row=1, column=3, sticky="w")

    # ---- Filtros ----
    ttk.Separator(opt, orient="horizontal").grid(row=2, column=0, columnspan=20, sticky="ew", pady=(8, 6))
    ttk.Label(opt, text="Filtros:").grid(row=3, column=0, sticky="w")

    filtro_s11_on = tk.BooleanVar(value=False)
    ttk.Checkbutton(opt, text="Aplicar filtro por S11 (dB) ≤", variable=filtro_s11_on).grid(row=3, column=1, sticky="w", padx=(6, 2))
    entrada_s11_db = ttk.Entry(opt, width=8, style="White.TEntry")
    entrada_s11_db.grid(row=3, column=2, sticky="w", padx=(0, 10))
    ttk.Label(opt, text="(usa S11_A, S11_B, S11_C se disponíveis)").grid(row=3, column=3, columnspan=4, sticky="w")

    filtro_freq_on = tk.BooleanVar(value=False)
    ttk.Checkbutton(opt, text="Faixa de frequência (MHz):", variable=filtro_freq_on).grid(row=4, column=0, sticky="w")
    ttk.Label(opt, text="Mín:").grid(row=4, column=1, sticky="e")
    entrada_fmin_mhz = ttk.Entry(opt, width=10, style="White.TEntry")
    entrada_fmin_mhz.grid(row=4, column=2, sticky="w", padx=(2, 8))
    ttk.Label(opt, text="Máx:").grid(row=4, column=3, sticky="e")
    entrada_fmax_mhz = ttk.Entry(opt, width=10, style="White.TEntry")
    entrada_fmax_mhz.grid(row=4, column=4, sticky="w", padx=(2, 0))

    filtro_npontos_on = tk.BooleanVar(value=False)
    ttk.Checkbutton(opt, text="Limitar número de pontos para:", variable=filtro_npontos_on).grid(row=5, column=0, sticky="w", pady=(2, 0))
    entrada_npontos = ttk.Entry(opt, width=8, style="White.TEntry")
    entrada_npontos.grid(row=5, column=1, sticky="w", padx=(6, 0))
    ttk.Label(opt, text="Amostragem uniforme por índice até N pontos").grid(row=5, column=2, columnspan=3, sticky="w")

    # ---- Suavizações ----
    ttk.Separator(opt, orient="horizontal").grid(row=6, column=0, columnspan=20, sticky="ew", pady=(8, 6))
    ttk.Label(opt, text="Suavização:").grid(row=7, column=0, sticky="w")

    suav_on_tres = tk.BooleanVar(value=False)
    ttk.Checkbutton(opt, text="Média móvel em G_A/B/C", variable=suav_on_tres).grid(row=7, column=1, sticky="w", padx=(6, 2))
    ttk.Label(opt, text="Janela:").grid(row=7, column=2, sticky="e")
    entrada_win_tres = ttk.Entry(opt, width=8, style="White.TEntry")
    entrada_win_tres.grid(row=7, column=3, sticky="w", padx=(2, 10))

    suav_med_on_tres = tk.BooleanVar(value=False)
    ttk.Checkbutton(opt, text="Mediana em G_A/B/C", variable=suav_med_on_tres).grid(row=7, column=4, sticky="w", padx=(6, 2))
    ttk.Label(opt, text="Janela:").grid(row=7, column=5, sticky="e")
    entrada_winmed_tres = ttk.Entry(opt, width=8, style="White.TEntry")
    entrada_winmed_tres.grid(row=7, column=6, sticky="w", padx=(2, 10))

    # ===== OFFSET PÓS-FILTRO (aplicado a G_A, G_B, G_C) =====
    offset_sel = ttk.LabelFrame(frm_top, text="Offset pós-filtro (somado às séries filtradas)", padding=6, style="Card.TLabelframe")
    offset_sel.grid(row=3, column=0, sticky="ew", pady=(0, 6))
    for c in range(16): offset_sel.columnconfigure(c, weight=0)

    offset_on_tres = tk.BooleanVar(value=False)
    ttk.Checkbutton(offset_sel, text="Ativar offset", variable=offset_on_tres).grid(row=0, column=0, sticky="w", padx=(2, 6))

    ttk.Label(offset_sel, text="Offset base (dB):").grid(row=0, column=1, sticky="e")
    entrada_offset_db = ttk.Entry(offset_sel, width=8, style="White.TEntry")
    entrada_offset_db.grid(row=0, column=2, sticky="w", padx=(2, 10))

    ramp_on_tres = tk.BooleanVar(value=False)
    ttk.Checkbutton(offset_sel, text="Rampa a partir de frequência (degrau fixo)", variable=ramp_on_tres).grid(row=1, column=0, sticky="w", padx=(2, 6))

    ttk.Label(offset_sel, text="Freq início (busca):").grid(row=1, column=1, sticky="e")
    filtro_offset_freq_var = tk.StringVar(value="")
    entrada_filtro_ofs = ttk.Entry(offset_sel, width=16, textvariable=filtro_offset_freq_var, style="White.TEntry")
    entrada_filtro_ofs.grid(row=1, column=2, sticky="w", padx=(2, 6))

    combo_offset_freq = ttk.Combobox(offset_sel, state="readonly", width=18, style="White.TCombobox")
    combo_offset_freq.grid(row=1, column=3, sticky="w", padx=(2, 10))

    ttk.Label(offset_sel, text="Passo (dB/ponto):").grid(row=1, column=4, sticky="e")
    entrada_offset_step_db = ttk.Entry(offset_sel, width=8, style="White.TEntry")
    entrada_offset_step_db.grid(row=1, column=5, sticky="w", padx=(2, 0))

    # ----- Ações -----
    acoes = ttk.Frame(frm_top, style="TFrame")
    acoes.grid(row=4, column=0, sticky="w", pady=(2, 6))
    ttk.Button(acoes, text="Processar (três)", width=18, style="BotaoAcento.TButton",
               command=lambda: processar_tres_antenas()).pack(side="left", padx=4)
    ttk.Button(acoes, text="Exportar – TODOS (três)", width=22, style="TButton",
               command=lambda: exportar_tres_todos()).pack(side="left", padx=4)
    ttk.Button(acoes, text="Exportar – resumo (três)", width=22, style="TButton",
               command=lambda: exportar_tres_resumo()).pack(side="left", padx=4)
    _botao_plotter(acoes, container, resultado_tres, lambda: ["G_A_dB", "G_B_dB", "G_C_dB"], "Três antenas")

    # ----- Prévia -----
    cols_prev = ("freq", "G_A_dB", "G_B_dB", "G_C_dB", "G_A_filtrado_dB", "G_B_filtrado_dB", "G_C_filtrado_dB", "Angulo_deg")
    prev_wrap = ttk.Frame(frm_top, style="TFrame")
    prev_wrap.grid(row=5, column=0, sticky="nsew", pady=(2, 8))
    prev_wrap.columnconfigure(0, weight=1); prev_wrap.rowconfigure(0, weight=1)
    arv_prev = ttk.Treeview(prev_wrap, columns=cols_prev, show="headings", height=8)
    for c in cols_prev:
        arv_prev.heading(c, text=c)
        arv_prev.column(c, anchor="center", width=140 if c == "freq" else 150)
    vsb_prev = ttk.Scrollbar(prev_wrap, orient="vertical", command=arv_prev.yview)
    hsb_prev = ttk.Scrollbar(prev_wrap, orient="horizontal", command=arv_prev.xview)
    arv_prev.configure(yscrollcommand=vsb_prev.set, xscrollcommand=hsb_prev.set)
    arv_prev.heading("freq", text="Frequência (Hz)")
    arv_prev.grid(row=0, column=0, sticky="nsew")
    vsb_prev.grid(row=0, column=1, sticky="ns")
    hsb_prev.grid(row=1, column=0, sticky="ew")

    ttk.Label(frm_top, textvariable=max_tres_var, foreground=TEMA["primaria_escura"]).grid(row=6, column=0, sticky="w", pady=(0, 6))

    # ===== Helpers =====
    def _guardar_arquivo_tres(caminho):
        for indice, arquivo in enumerate(tres_files, start=1):
            if arquivo["path"] == caminho:
                return indice
        df = rf.abrir(caminho, ler_arquivo_medicao)
        _limpar_resultado_tres()
        tres_files.append({"path": caminho, "df": df, "name": os.path.basename(caminho)})
        _refresh_opts_tres()
        return len(tres_files)

    def _adicionar_arquivos_tres():
        caminhos = filedialog.askopenfilenames(title="Selecione medições (Três antenas)", filetypes=TIPOS_MEDICAO)
        falhas = []
        for caminho in caminhos:
            try:
                _guardar_arquivo_tres(caminho)
            except Exception as e:
                falhas.append(f"{os.path.basename(caminho)}: {e}")
        if falhas:
            messagebox.showwarning("Falhas de importação", "\n".join(falhas[:10]))

    def _abrir_par(par, combo):
        caminho = filedialog.askopenfilename(title=f"Selecione S21 do par {par}",
                                             filetypes=[("Transmissão", "*.s2p *.npz registro.json")])
        if caminho:
            try:
                if os.path.splitext(caminho)[1].lower() not in (".s2p", ".npz", ".json"):
                    raise ValueError("Selecione S2P, NPZ ou registro.json para o par.")
                indice = _guardar_arquivo_tres(caminho)
                if "S21_dB" not in tres_files[indice-1]["df"]:
                    raise ValueError("O arquivo não tem dados de S21.")
            except Exception as e:
                messagebox.showwarning(f"Falha ao abrir o par {par}", str(e))
            else:
                _limpar_resultado_tres()
                combo.set(f"[{indice}] S21_dB")

    def _limpar_resultado_tres():
        resultado_tres["df"] = None
        max_tres_var.set("Nenhum resultado calculado.")
        arv_prev.delete(*arv_prev.get_children())

    def _limpar_arquivos_tres():
        tres_files.clear()
        for combo in (combo_freq_tres, combo_s21_ab, combo_s21_ac, combo_s21_bc,
                      combo_s11_a, combo_s11_b, combo_s11_c):
            combo.set("")
        _refresh_opts_tres()
        _limpar_resultado_tres()
        lista_freqs_tres.clear()
        combo_offset_freq.set("")
        combo_offset_freq["values"] = ()

    def _refresh_opts_tres():
        opcoes = [f"[{i}] {col}" for i, arquivo in enumerate(tres_files, start=1)
                  for col in arquivo["df"].columns]
        for combo in (combo_freq_tres, combo_s21_ab, combo_s21_ac, combo_s21_bc,
                      combo_s11_a, combo_s11_b, combo_s11_c):
            combo["values"] = opcoes
        nomes = [f"[{i}] {arquivo['name']}" for i, arquivo in enumerate(tres_files[:6], start=1)]
        if len(tres_files) > 6:
            nomes.append(f"+{len(tres_files) - 6} arquivo(s)")
        arquivos_tres_var.set("  ·  ".join(nomes) if nomes else "Nenhum arquivo carregado.")

    # --- Buscador de frequência p/ OFFSET ---
    def _interpretar_num_usuario(txt: str):
        if not txt:
            return None
        txt = txt.replace(",", ".").strip()
        try:
            v = float(txt)
        except Exception:
            return None
        if 10 <= v <= 30000:
            return v * 1e6
        if 0 < v <= 30:
            return v * 1e9
        if v > 30000:
            return v
        return v

    def _aplicar_filtro_offset_freq(*_):
        chave = (filtro_offset_freq_var.get() or "").strip().lower()
        if not lista_freqs_tres:
            combo_offset_freq["values"] = []
            combo_offset_freq.set("")
            return
        if chave == "":
            combo_offset_freq["values"] = [f"{v:.6g}" for v in lista_freqs_tres]
            return
        alvo_hz = _interpretar_num_usuario(chave)
        filtrado = []
        for f in lista_freqs_tres:
            s6 = f"{f:.6g}"
            if (chave in f"{f}".lower()) or (chave in s6.lower()):
                filtrado.append(s6); continue
            if alvo_hz is not None and f > 0:
                if abs(f - alvo_hz) <= max(alvo_hz * 0.10, 1.0):
                    filtrado.append(s6)
        combo_offset_freq["values"] = filtrado
        if filtrado:
            if combo_offset_freq.get() not in filtrado:
                combo_offset_freq.set(filtrado[0])
        else:
            combo_offset_freq.set("")
    entrada_filtro_ofs.bind("<KeyRelease>", _aplicar_filtro_offset_freq)

    # =========================================================
    # PROCESSAMENTO — TRÊS ANTENAS
    # =========================================================
    def processar_tres_antenas():
        _limpar_resultado_tres()
        try:
            transmissoes = {"S21_AB": combo_s21_ab, "S21_AC": combo_s21_ac, "S21_BC": combo_s21_bc}
            reflexoes = {"S11_A": combo_s11_a, "S11_B": combo_s11_b, "S11_C": combo_s11_c}
            corrigir_perdas = considerar_perdas_tres_on.get()
            filtrar_s11 = filtro_s11_on.get()
            if corrigir_perdas and not all(combo.get() for combo in reflexoes.values()):
                raise ValueError("Para corrigir as perdas (Γ), selecione S11_A, S11_B e S11_C. "
                                 "Desmarque a correção para calcular o ganho realizado com os arquivos de transmissão.")

            selecoes = {nome: combo.get() for nome, combo in transmissoes.items()}
            for nome, selecao in selecoes.items():
                if not selecao:
                    raise ValueError(f"Selecione {nome} ou abra o arquivo do par correspondente.")
            if corrigir_perdas or filtrar_s11:
                selecoes.update({nome: combo.get() for nome, combo in reflexoes.items() if combo.get()})

            fontes = {nome: rf.serie(tres_files, selecao, combo_freq_tres.get(), nome)
                      for nome, selecao in selecoes.items()}
            dados, pontos_comuns = rf.filtrar(
                fontes, faixa=(entrada_fmin_mhz.get(), entrada_fmax_mhz.get()) if filtro_freq_on.get() else None,
                limiar=entrada_s11_db.get() if filtrar_s11 else None,
                limite=entrada_npontos.get() if filtro_npontos_on.get() else None)
            if conv_s21_tres_on.get():
                for nome in transmissoes:
                    dados[nome] = rf.transmissao_db(dados[nome], selecoes[nome], conv_s21_mode_tres.get(),
                                                     entrada_ptx_tres.get())

            freq = dados["freq_Hz"]
            s21_ab, s21_ac, s21_bc = (dados[nome] for nome in transmissoes)

            # FSPL
            try:
                R = float(entrada_R_tres.get().replace(",", "."))
            except ValueError:
                raise ValueError("Informe uma distância R válida em metros.") from None
            if not np.isfinite(R) or R <= 0:
                raise ValueError("A distância R deve ser finita e maior que zero.")
            c = float(LUZ_C) if isinstance(LUZ_C, (int, float)) else 299_792_458.0
            fspl = 20.0 * np.log10(np.maximum(4.0 * np.pi * R * np.asarray(freq, dtype=float) / c, 1e-300))

            if corrigir_perdas:
                mmA, mmB, mmC = (pd.Series(descasamento_db(dados[nome])) for nome in reflexoes)
            else:
                mmA = pd.Series(0.0, index=dados.index)
                mmB, mmC = mmA.copy(), mmA.copy()

            # Somas L_AB/L_AC/L_BC (em dB)
            L_AB = s21_ab.reset_index(drop=True) + fspl - (mmA + mmB)
            L_AC = s21_ac.reset_index(drop=True) + fspl - (mmA + mmC)
            L_BC = s21_bc.reset_index(drop=True) + fspl - (mmB + mmC)

            # Ganhos base (sem suavização/offset)
            G_A = 0.5 * (L_AB + L_AC - L_BC)
            G_B = 0.5 * (L_AB + L_BC - L_AC)
            G_C = 0.5 * (L_AC + L_BC - L_AB)

            # Suavização
            GA_f = G_A.copy(); GB_f = G_B.copy(); GC_f = G_C.copy()
            GA_suav = None; GB_suav = None; GC_suav = None
            GA_med  = None; GB_med  = None; GC_med  = None

            if suav_on_tres.get():
                GA_suav, GB_suav, GC_suav = (rf.suavizar(y, entrada_win_tres.get()) for y in (GA_f, GB_f, GC_f))
                GA_f = GA_suav; GB_f = GB_suav; GC_f = GC_suav

            if suav_med_on_tres.get():
                GA_med, GB_med, GC_med = (rf.suavizar(y, entrada_winmed_tres.get(), mediana=True)
                                         for y in (GA_f, GB_f, GC_f))
                GA_f = GA_med; GB_f = GB_med; GC_f = GC_med

            # OFFSET (aplicado após filtros)
            offset_vec = np.zeros(len(freq), dtype=float)
            if offset_on_tres.get():
                ofs_ini = rf.numero(entrada_offset_db.get(), "o offset em dB")
                offset_vec[:] = ofs_ini

                if ramp_on_tres.get():
                    step_db = rf.numero(entrada_offset_step_db.get(), "o passo do offset em dB")

                    def _parse_freq_sel(s):
                        if not s: return None
                        try: return float(s)
                        except Exception: return None

                    f_sel = _parse_freq_sel(combo_offset_freq.get())
                    if f_sel is None:
                        f_sel = _interpretar_num_usuario(filtro_offset_freq_var.get())

                    if f_sel is None or len(freq) == 0:
                        i0 = 0
                    else:
                        arr = np.asarray(freq, dtype=float)
                        i0 = int(np.argmin(np.abs(arr - f_sel)))
                        i0 = max(0, min(i0, len(freq) - 1))

                    n_rem = len(freq) - i0
                    if n_rem > 0:
                        k = np.arange(n_rem, dtype=float)
                        ramp_raw = ofs_ini + step_db * k
                        if ofs_ini >= 0:
                            ramp = np.where(ramp_raw <= 0.0, 0.0, ramp_raw)
                        else:
                            ramp = np.where(ramp_raw >= 0.0, 0.0, ramp_raw)
                        offset_vec[i0:] = ramp

            GA_filtrado = pd.to_numeric(GA_f).reset_index(drop=True) + offset_vec
            GB_filtrado = pd.to_numeric(GB_f).reset_index(drop=True) + offset_vec
            GC_filtrado = pd.to_numeric(GC_f).reset_index(drop=True) + offset_vec

            # Saída
            df_out = pd.DataFrame({
                "freq": freq.values,
                "S21_AB_dB": s21_ab.values,
                "S21_AC_dB": s21_ac.values,
                "S21_BC_dB": s21_bc.values,
                "FSPL_dB": fspl,
                "Mismatch_A_dB": mmA.values,
                "Mismatch_B_dB": mmB.values,
                "Mismatch_C_dB": mmC.values,
                "L_AB_dB": L_AB.values,
                "L_AC_dB": L_AC.values,
                "L_BC_dB": L_BC.values,
                "G_A_dB": G_A.values,
                "G_B_dB": G_B.values,
                "G_C_dB": G_C.values,
                "G_A_filtrado_dB": GA_filtrado.values,
                "G_B_filtrado_dB": GB_filtrado.values,
                "G_C_filtrado_dB": GC_filtrado.values,
                "Offset_aplicado_dB": offset_vec,
            })
            if GA_suav is not None: df_out["G_A_suav_dB"] = GA_suav.values
            if GB_suav is not None: df_out["G_B_suav_dB"] = GB_suav.values
            if GC_suav is not None: df_out["G_C_suav_dB"] = GC_suav.values
            if GA_med  is not None: df_out["G_A_med_dB"]  = GA_med.values
            if GB_med  is not None: df_out["G_B_med_dB"]  = GB_med.values
            if GC_med  is not None: df_out["G_C_med_dB"]  = GC_med.values

            if add_angulo_tres_on.get():
                ang_val = rf.numero(entrada_angulo_tres.get(), "o ângulo em graus")
                df_out["Angulo_deg"] = ang_val

            faixas = [f"{c}   {dispersao(df_out['G_' + c + '_dB'])}" for c in "ABC"]


            # Atualiza lista de frequências para offset
            lista_freqs_tres.clear()
            try:
                lista_freqs_tres.extend(list(pd.to_numeric(df_out["freq"], errors="coerce").dropna().values))
            except Exception:
                pass
            combo_offset_freq["values"] = [f"{v:.6g}" for v in lista_freqs_tres]
            _aplicar_filtro_offset_freq()

            # Atualiza prévia
            for i in arv_prev.get_children(): arv_prev.delete(i)
            for i in range(len(df_out)):
                freq_i = df_out.at[i, "freq"]
                GA_i   = df_out.at[i, "G_A_dB"]
                GB_i   = df_out.at[i, "G_B_dB"]
                GC_i   = df_out.at[i, "G_C_dB"]
                GA_fi  = df_out.at[i, "G_A_filtrado_dB"]
                GB_fi  = df_out.at[i, "G_B_filtrado_dB"]
                GC_fi  = df_out.at[i, "G_C_filtrado_dB"]
                ang_i  = df_out.at[i, "Angulo_deg"] if "Angulo_deg" in df_out.columns else "—"
                arv_prev.insert("", tk.END,
                    values=(f"{freq_i:.6g}", f"{GA_i:.6g}", f"{GB_i:.6g}", f"{GC_i:.6g}",
                            f"{GA_fi:.6g}", f"{GB_fi:.6g}", f"{GC_fi:.6g}",
                            f"{ang_i}" if isinstance(ang_i, str) else (f"{ang_i:.6g}" if ang_i != "—" else "—"))
                )

            # Texto Máximo
            def _nanmax_safe(x: pd.Series, default=-np.inf):
                try:
                    m = np.nanmax(np.asarray(x, dtype=float))
                    if np.isfinite(m): return float(m)
                    return default
                except Exception: return default

            gA_max_b = _nanmax_safe(df_out["G_A_dB"], default=float("nan"))
            gB_max_b = _nanmax_safe(df_out["G_B_dB"], default=float("nan"))
            gC_max_b = _nanmax_safe(df_out["G_C_dB"], default=float("nan"))
            gA_max_f = _nanmax_safe(df_out["G_A_filtrado_dB"], default=float("nan"))
            gB_max_f = _nanmax_safe(df_out["G_B_filtrado_dB"], default=float("nan"))
            gC_max_f = _nanmax_safe(df_out["G_C_filtrado_dB"], default=float("nan"))

            def _fmt(v): return f"{v:.6g}" if np.isfinite(v) else "—"

            max_tres_var.set(
                f"{len(df_out)} de {pontos_comuns} pontos comuns  |  Máx (G_A / G_B / G_C) [bruto/filtrado]: "
                f"{_fmt(gA_max_b)} / {_fmt(gA_max_f)}  "
                f"{_fmt(gB_max_b)} / {_fmt(gB_max_f)}  "
                f"{_fmt(gC_max_b)} / {_fmt(gC_max_f)} dB"
            )

            _guardar_ganho(resultado_tres, df_out, pagina)
            messagebox.showinfo("Ganho por frequência", "\n".join(faixas), parent=raiz)
        except Exception as e:
            messagebox.showerror("Erro", str(e))

    # =========================================================
    # EXPORTAÇÕES — TRÊS ANTENAS
    # =========================================================
    def exportar_tres_todos():
        df = _resultado_atual(resultado_tres)
        if df is None or df.empty:
            messagebox.showwarning("Aviso", "Nada para exportar (três antenas).")
            return
        destino = filedialog.asksaveasfilename(defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
                                               initialfile="ganho_tres_antenas_completo.xlsx")
        if not destino:
            return
        try:
            salvar_xlsx(df.copy(), destino)
            messagebox.showinfo("Exportado", f"Arquivo salvo em\n{destino}")
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao exportar\n{e}")

    def exportar_tres_resumo():
        df = _resultado_atual(resultado_tres)
        if df is None or df.empty:
            messagebox.showwarning("Aviso", "Nada para exportar (três antenas).")
            return
        cols = [
            "freq",
            "G_A_dB", "G_B_dB", "G_C_dB",
            "G_A_filtrado_dB", "G_B_filtrado_dB", "G_C_filtrado_dB",
        ]
        for c in ["G_A_suav_dB", "G_B_suav_dB", "G_C_suav_dB", "G_A_med_dB", "G_B_med_dB", "G_C_med_dB", "Angulo_deg"]:
            if c in df.columns: cols.append(c)
        destino = filedialog.asksaveasfilename(defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
                                               initialfile="ganho_tres_antenas_resumo.xlsx")
        if not destino:
            return
        try:
            salvar_xlsx(df[cols].copy(), destino)
            messagebox.showinfo("Exportado", f"Arquivo salvo em\n{destino}")
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao exportar\n{e}")

    _ligar_ganho(raiz, resultado_tres, arv_prev, max_tres_var, _adicionar_arquivos_tres,
                  processar_tres_antenas, lambda: tres_files,"Ganho-3-antenas")
    _equacoes(frm_top, "tres").grid(row=7, column=0, sticky="ew", pady=(8, 4))
    def resumo_visual():
        pares = tuple(bool(c.get()) for c in (combo_s21_ab, combo_s21_ac, combo_s21_bc))
        return {"texto": f"{sum(pares)} de 3 pares selecionados" + (f"    ·    R = {entrada_R_tres.get()} m" if entrada_R_tres.get().strip() else ""),
                "pares": pares, "ativo": bool(tres_files), "df": _resultado_atual(resultado_tres)}
    raiz.resumo_visual = resumo_visual
    return raiz


# =========================================================
# SEÇÃO 8 — ABA: Ganho por metodo FRIIS
# =========================================================


def aba_ganho_friis(container: ttk.Notebook) -> ttk.Frame:
    # ===== Página rolável (scroll global como na aba Início / Duas) =====
    raiz = ttk.Frame(container, style="TFrame")
    raiz.pack(fill="both", expand=True)

    import saga_ganho_rf as rf

    canvas = _canvas_pagina(raiz)

    pagina = ttk.Frame(canvas, padding=10, style="TFrame")
    pagina_id = canvas.create_window((0, 0), window=pagina, anchor="nw")

    def _sync(_=None):
        _ajustar_pagina(canvas, pagina, pagina_id)

    pagina.bind("<Configure>", _sync)
    canvas.bind("<Configure>", _sync)

    # Scroll global pela roda do mouse (igual ao da Início/Duas)
    _vincular_rolagem_aba(container, raiz, canvas)
    pagina.columnconfigure(0, weight=1)

    # -------- Utils locais --------
    def _nanmax_safe(x: pd.Series, default=-np.inf):
        try:
            m = np.nanmax(np.asarray(x, dtype=float))
            if np.isfinite(m):
                return float(m)
            return default
        except Exception:
            return default

    # =========================================================
    # BLOCO — FRIIS (S21 único + FSPL)
    # =========================================================
    frm_friis = ttk.LabelFrame(pagina, text="Friis (S21 único + FSPL)", padding=8, style="Card.TLabelframe")
    frm_friis.grid(row=0, column=0, sticky="ew", padx=6, pady=(0, 8))
    frm_friis.columnconfigure(0, weight=1)

    # Estado Friis
    friis_files = []
    resultado_friis = {"df": None}
    max_friis_var = tk.StringVar(value="Máx G_AUT (dB) [Friis]: —")

    # -------- utilitários Friis / seleção --------
    def _add_files_friis(bucket):
        caminhos = filedialog.askopenfilenames(title="Selecione medições (Friis)", filetypes=TIPOS_MEDICAO)
        if not caminhos:
            return
        ok = 0
        for p in caminhos:
            try:
                df = rf.abrir(p, ler_arquivo_medicao)
                bucket.append({"path": p, "df": df, "name": os.path.basename(p)})
                ok += 1
            except Exception as e:
                messagebox.showwarning("Aviso", f"Falha ao ler '{os.path.basename(p)}':\n{e}")
        _refresh_friis_opts()
        messagebox.showinfo("Arquivos", f"{ok} arquivo(s) adicionados.")

    def _clear_files_friis(bucket):
        bucket[:] = []
        _refresh_friis_opts()

    def _opts(files):
        vals = []
        for i, f in enumerate(files, start=1):
            for c in f["df"].columns:
                vals.append(f"[{i}] {str(c)}")
        return vals

    # -------- arquivos Friis --------
    wrap_files_friis = ttk.Frame(frm_friis, style="TFrame")
    wrap_files_friis.grid(row=0, column=0, sticky="w", pady=(0, 6))
    ttk.Button(wrap_files_friis, text="Adicionar arquivos (Friis)", width=26, style="TButton",
               command=lambda: _add_files_friis(friis_files)).pack(side="left", padx=4)
    ttk.Button(wrap_files_friis, text="Limpar Friis", width=14, style="TButton",
               command=lambda: _clear_files_friis(friis_files)).pack(side="left", padx=4)

    # -------- seleção de colunas Friis --------
    sel_friis = ttk.LabelFrame(frm_friis, text="Seleção (Friis)", padding=6, style="Card.TLabelframe")
    sel_friis.grid(row=1, column=0, sticky="ew", pady=(0, 6))
    for c in range(12):
        sel_friis.columnconfigure(c, weight=0)

    ttk.Label(sel_friis, text="Freq (coluna):").grid(row=0, column=0, sticky="e")
    combo_freq_friis = ttk.Combobox(sel_friis, state="readonly", width=28, style="ComboCols.TCombobox")
    combo_freq_friis.grid(row=0, column=1, sticky="w", padx=(4, 8))

    ttk.Label(sel_friis, text="S21 (coluna):").grid(row=0, column=2, sticky="e")
    combo_s21_friis = ttk.Combobox(sel_friis, state="readonly", width=28, style="ComboCols.TCombobox")
    combo_s21_friis.grid(row=0, column=3, sticky="w", padx=(4, 8))

    ttk.Label(sel_friis, text="G_REF (dB):").grid(row=1, column=0, sticky="e")
    use_gref_fixo_friis_on = tk.BooleanVar(value=False)
    ttk.Checkbutton(sel_friis, text="Valor fixo", variable=use_gref_fixo_friis_on).grid(row=1, column=1, sticky="w", padx=(4, 6))
    entrada_gref_fixo_friis = ttk.Entry(sel_friis, width=10, style="White.TEntry")
    entrada_gref_fixo_friis.grid(row=1, column=2, sticky="w")

    ttk.Label(sel_friis, text="ou Coluna:").grid(row=1, column=3, sticky="e")
    combo_gref_col_friis = ttk.Combobox(sel_friis, state="readonly", width=28, style="ComboCols.TCombobox")
    combo_gref_col_friis.grid(row=1, column=4, sticky="w", padx=(4, 8))

    ttk.Label(sel_friis, text="S11_REF (coluna):").grid(row=2, column=0, sticky="e")
    combo_s11_ref_friis = ttk.Combobox(sel_friis, state="readonly", width=28, style="ComboCols.TCombobox")
    combo_s11_ref_friis.grid(row=2, column=1, sticky="w", padx=(4, 8))

    ttk.Label(sel_friis, text="S11_AUT (coluna):").grid(row=2, column=2, sticky="e")
    combo_s11_aut_friis = ttk.Combobox(sel_friis, state="readonly", width=28, style="ComboCols.TCombobox")
    combo_s11_aut_friis.grid(row=2, column=3, sticky="w", padx=(4, 8))

    def _refresh_friis_opts():
        vals = _opts(friis_files)
        for combo, nome in ((combo_freq_friis, "freq_Hz"), (combo_s21_friis, "S21_dB"),
                            (combo_gref_col_friis, None), (combo_s11_ref_friis, None),
                            (combo_s11_aut_friis, None)):
            rf.preencher(combo, vals, nome)
        resultado_friis["df"] = None
        arv_prev_friis.delete(*arv_prev_friis.get_children())
        max_friis_var.set("Nenhum resultado calculado.")

    ttk.Label(sel_friis, text=rf.AVISO).grid(row=3, column=0, columnspan=5, sticky="w", pady=(5, 0))

    # -------- opções Friis --------
    opt_friis = ttk.LabelFrame(frm_friis, text="Opções (Friis)", padding=6, style="Card.TLabelframe")
    opt_friis.grid(row=2, column=0, sticky="ew", pady=(0, 6))
    for c in range(16):
        opt_friis.columnconfigure(c, weight=0)

    ttk.Label(opt_friis, text="R (m):").grid(row=0, column=0, sticky="e")
    entrada_R_friis = ttk.Entry(opt_friis, width=10, style="White.TEntry")
    entrada_R_friis.grid(row=0, column=1, sticky="w", padx=(4, 12))

    # Conversão S21 → dB
    conv_s21_friis_on = tk.BooleanVar(value=False)
    ttk.Checkbutton(opt_friis, text="Converter S21 para dB", variable=conv_s21_friis_on).grid(row=0, column=2, sticky="w")
    ttk.Label(opt_friis, text="Origem:").grid(row=0, column=3, sticky="e")
    conv_s21_mode_friis = tk.StringVar(value="auto")
    combo_conv_friis = ttk.Combobox(
        opt_friis, state="readonly", width=18,
        values=["auto", "dB", "dBm (Rx)", "Linear (magnitude)", "Linear (potência)"],
        textvariable=conv_s21_mode_friis, style="White.TCombobox"
    )
    combo_conv_friis.grid(row=0, column=4, sticky="w", padx=(4, 10))

    ttk.Label(opt_friis, text="Ptx (dBm):").grid(row=0, column=5, sticky="e")
    entrada_ptx_friis = ttk.Entry(opt_friis, width=10, style="White.TEntry")
    entrada_ptx_friis.grid(row=0, column=6, sticky="w", padx=(6, 0))

    def _sync_conv_friis(*_):
        m = conv_s21_mode_friis.get().lower()
        entrada_ptx_friis.configure(state="normal" if "dbm" in m or m == "auto" else "disabled")

    conv_s21_mode_friis.trace_add("write", lambda *args: _sync_conv_friis()); _sync_conv_friis()

    considerar_perdas_friis_on = tk.BooleanVar(value=False)
    ttk.Checkbutton(opt_friis, text="Corrigir descasamento (Gref intrínseco)", variable=considerar_perdas_friis_on).grid(row=1, column=0, sticky="w")

    ttk.Label(opt_friis, text="Ângulo (°):").grid(row=1, column=1, sticky="e")
    entrada_angulo_friis = ttk.Entry(opt_friis, width=8, style="White.TEntry")
    entrada_angulo_friis.grid(row=1, column=2, sticky="w", padx=(6, 10))

    add_angulo_friis_on = tk.BooleanVar(value=False)
    angulo_friis = tk.StringVar(raiz)
    entrada_angulo_friis.configure(textvariable=angulo_friis)
    angulo_friis.trace_add("write", lambda *_: add_angulo_friis_on.set(bool(angulo_friis.get().strip())))
    ttk.Checkbutton(opt_friis, text="Adicionar ângulo", variable=add_angulo_friis_on).grid(row=1, column=3, sticky="w")

    # Filtros
    ttk.Separator(opt_friis, orient="horizontal").grid(row=2, column=0, columnspan=12, sticky="ew", pady=(8, 6))
    ttk.Label(opt_friis, text="Filtros:").grid(row=3, column=0, sticky="w")

    filtro_s11_friis_on = tk.BooleanVar(value=False)
    ttk.Checkbutton(opt_friis, text="Aplicar filtro por S11 (dB) ≤", variable=filtro_s11_friis_on).grid(row=3, column=1, sticky="w", padx=(6, 2))
    entrada_s11_friis_db = ttk.Entry(opt_friis, width=8, style="White.TEntry")
    entrada_s11_friis_db.grid(row=3, column=2, sticky="w", padx=(0, 10))
    ttk.Label(opt_friis, text="(usa S11_REF e S11_AUT se disponíveis)").grid(row=3, column=3, columnspan=3, sticky="w")

    filtro_freq_friis_on = tk.BooleanVar(value=False)
    ttk.Checkbutton(opt_friis, text="Faixa de frequência (MHz):", variable=filtro_freq_friis_on).grid(row=4, column=0, sticky="w")
    ttk.Label(opt_friis, text="Mín:").grid(row=4, column=1, sticky="e")
    entrada_fmin_friis_mhz = ttk.Entry(opt_friis, width=10, style="White.TEntry")
    entrada_fmin_friis_mhz.grid(row=4, column=2, sticky="w", padx=(2, 8))
    ttk.Label(opt_friis, text="Máx:").grid(row=4, column=3, sticky="e")
    entrada_fmax_friis_mhz = ttk.Entry(opt_friis, width=10, style="White.TEntry")
    entrada_fmax_friis_mhz.grid(row=4, column=4, sticky="w", padx=(2, 0))

    filtro_npontos_friis_on = tk.BooleanVar(value=False)
    ttk.Checkbutton(opt_friis, text="Limitar número de pontos para:", variable=filtro_npontos_friis_on).grid(row=5, column=0, sticky="w", pady=(2, 0))
    entrada_npontos_friis = ttk.Entry(opt_friis, width=8, style="White.TEntry")
    entrada_npontos_friis.grid(row=5, column=1, sticky="w", padx=(6, 0))
    ttk.Label(opt_friis, text="Amostragem uniforme por índice até N pontos").grid(row=5, column=2, columnspan=3, sticky="w")

    # Suavizações
    ttk.Separator(opt_friis, orient="horizontal").grid(row=6, column=0, columnspan=12, sticky="ew", pady=(8, 6))
    ttk.Label(opt_friis, text="Suavização:").grid(row=7, column=0, sticky="w")

    suav_on_friis = tk.BooleanVar(value=False)
    ttk.Checkbutton(opt_friis, text="Média móvel em G_AUT", variable=suav_on_friis).grid(row=7, column=1, sticky="w", padx=(6, 2))
    ttk.Label(opt_friis, text="Janela:").grid(row=7, column=2, sticky="e")
    entrada_win_friis = ttk.Entry(opt_friis, width=8, style="White.TEntry")
    entrada_win_friis.grid(row=7, column=3, sticky="w", padx=(2, 10))

    suav_med_on_friis = tk.BooleanVar(value=False)
    ttk.Checkbutton(opt_friis, text="Mediana em G_AUT", variable=suav_med_on_friis).grid(row=7, column=4, sticky="w", padx=(6, 2))
    ttk.Label(opt_friis, text="Janela:").grid(row=7, column=5, sticky="e")
    entrada_winmed_friis = ttk.Entry(opt_friis, width=8, style="White.TEntry")
    entrada_winmed_friis.grid(row=7, column=6, sticky="w", padx=(2, 10))

    # -------- ações Friis --------
    acoes_friis = ttk.Frame(frm_friis, style="TFrame")
    acoes_friis.grid(row=3, column=0, sticky="w", pady=(2, 6))
    ttk.Button(acoes_friis, text="Processar (Friis)", width=18, style="BotaoAcento.TButton",
               command=lambda: processar_friis()).pack(side="left", padx=4)
    ttk.Button(acoes_friis, text="Exportar – TODOS (Friis)", width=22, style="TButton",
               command=lambda: exportar_friis_todos()).pack(side="left", padx=4)
    ttk.Button(acoes_friis, text="Exportar – resumo (Friis)", width=22, style="TButton",
               command=lambda: exportar_friis_resumo()).pack(side="left", padx=4)
    _botao_plotter(acoes_friis, container, resultado_friis, lambda: ["G_AUT_dB"], "Friis")

    # -------- prévia Friis (mantida) --------
    cols_prev_friis = ("freq", "G_AUT_dB", "Angulo_deg")
    prev_friis_wrap = ttk.Frame(frm_friis, style="TFrame")
    prev_friis_wrap.grid(row=4, column=0, sticky="nsew", pady=(2, 8))
    prev_friis_wrap.columnconfigure(0, weight=1)
    prev_friis_wrap.rowconfigure(0, weight=1)
    arv_prev_friis = ttk.Treeview(prev_friis_wrap, columns=cols_prev_friis, show="headings", height=7)
    for c in cols_prev_friis:
        arv_prev_friis.heading(c, text=c)
        arv_prev_friis.column(c, anchor="center", width=140 if c == "freq" else 120)
    arv_prev_friis.heading("freq", text="Frequência (Hz)")
    vsb_prev_friis = ttk.Scrollbar(prev_friis_wrap, orient="vertical", command=arv_prev_friis.yview)
    horizontal_prev = ttk.Scrollbar(prev_friis_wrap, orient="horizontal", command=arv_prev_friis.xview)
    horizontal_prev.grid(row=1, column=0, sticky="ew")
    arv_prev_friis.configure(yscrollcommand=vsb_prev_friis.set, xscrollcommand=horizontal_prev.set)
    arv_prev_friis.grid(row=0, column=0, sticky="nsew")
    vsb_prev_friis.grid(row=0, column=1, sticky="ns")

    ttk.Label(frm_friis, textvariable=max_friis_var, foreground=TEMA["primaria_escura"]).grid(row=5, column=0, sticky="w", pady=(0, 6))

    # -------- processamento Friis (inalterado na lógica; só ajustado p/ estilos) --------
    def processar_friis():
        resultado_friis["df"] = None
        max_friis_var.set("Nenhum resultado calculado.")
        arv_prev_friis.delete(*arv_prev_friis.get_children())
        try:
            eixo = combo_freq_friis.get()
            corrigir = considerar_perdas_friis_on.get()
            series = {"S21": rf.serie(friis_files, combo_s21_friis.get(), eixo, "S21")}
            if not use_gref_fixo_friis_on.get():
                series["G_REF"] = rf.serie(friis_files, combo_gref_col_friis.get(), eixo, "ganho REF")
            for nome, campo in (("S11_REF", combo_s11_ref_friis), ("S11_AUT", combo_s11_aut_friis)):
                if corrigir or (filtro_s11_friis_on.get() and campo.get()):
                    series[nome] = rf.serie(friis_files, campo.get(), eixo, nome)
            dados, pontos_comuns = rf.filtrar(
                series,
                faixa=(entrada_fmin_friis_mhz.get(), entrada_fmax_friis_mhz.get()) if filtro_freq_friis_on.get() else None,
                limiar=entrada_s11_friis_db.get() if filtro_s11_friis_on.get() else None,
                limite=entrada_npontos_friis.get() if filtro_npontos_friis_on.get() else None)
            freq, s21 = dados["freq_Hz"], dados["S21"]
            if conv_s21_friis_on.get():
                s21 = rf.transmissao_db(s21, combo_s21_friis.get(), conv_s21_mode_friis.get(), entrada_ptx_friis.get())
            if use_gref_fixo_friis_on.get():
                gref = pd.Series(rf.numero(entrada_gref_fixo_friis.get(), "o ganho REF"), index=dados.index)
            else:
                gref = dados["G_REF"]
            R = rf.numero(entrada_R_friis.get(), "a distância R em metros")
            if R <= 0:
                raise ValueError("A distância R deve ser maior que zero.")
            fspl = 20*np.log10(4*np.pi*R*freq/LUZ_C)
            corr_db = correcao_friis_db(dados["S11_REF"], dados["S11_AUT"]) if corrigir else np.zeros(len(freq))
            g_aut = s21 + fspl - gref + corr_db
            suav_mav_col = rf.suavizar(g_aut, entrada_win_friis.get()) if suav_on_friis.get() else None
            suav_med_col = (rf.suavizar(g_aut, entrada_winmed_friis.get(), mediana=True)
                            if suav_med_on_friis.get() else None)

            # Saída
            df_out = pd.DataFrame({
                "freq": freq.values,
                "Gref_dB": gref.values,
                "S21_dB": s21.values,
                "FSPL_dB": fspl,
                "correcao_Gamma_dB": np.asarray(corr_db, dtype=float),
                "G_AUT_dB": g_aut.values
            })
            if suav_mav_col is not None:
                df_out["G_AUT_suav_dB"] = suav_mav_col.values
            if suav_med_col is not None:
                df_out["G_AUT_med_dB"] = suav_med_col.values
            if add_angulo_friis_on.get():
                ang_val = rf.numero(entrada_angulo_friis.get(), "o ângulo em graus")
                df_out["Angulo_deg"] = ang_val

            faixa_ganho = dispersao(df_out["G_AUT_dB"])


            # Prévia
            for i in arv_prev_friis.get_children():
                arv_prev_friis.delete(i)
            for i in range(len(df_out)):
                freq_i = df_out.at[i, "freq"]
                g_i = df_out.at[i, "G_AUT_dB"]
                ang_i = df_out.at[i, "Angulo_deg"] if "Angulo_deg" in df_out.columns else "—"
                arv_prev_friis.insert(
                    "", tk.END,
                    values=(f"{freq_i:.6g}", f"{g_i:.6g}",
                            f"{ang_i}" if isinstance(ang_i, str) else (f"{ang_i:.6g}" if ang_i != "—" else "—"))
                )

            gmax = _nanmax_safe(df_out["G_AUT_dB"], default=float("nan"))
            max_friis_var.set(f"{len(freq)} de {pontos_comuns} pontos comuns   ·   Máx G_AUT   {gmax:.6g} dBi   ·   {faixa_ganho}")
            _guardar_ganho(resultado_friis, df_out, pagina)
            messagebox.showinfo("Processado", "Ganho AUT (Friis) calculado.")
        except Exception as e:
            messagebox.showerror("Erro", str(e))

    # -------- exportações Friis --------
    def exportar_friis_todos():
        df = _resultado_atual(resultado_friis)
        if df is None or df.empty:
            messagebox.showwarning("Aviso", "Nada para exportar (Friis).")
            return
        destino = filedialog.asksaveasfilename(defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
                                               initialfile="ganho_friis_completo.xlsx")
        if not destino:
            return
        try:
            salvar_xlsx(df, destino)
            messagebox.showinfo("Exportado", f"Arquivo salvo em:\n{destino}")
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao exportar:\n{e}")

    def exportar_friis_resumo():
        df = _resultado_atual(resultado_friis)
        if df is None or df.empty:
            messagebox.showwarning("Aviso", "Nada para exportar (Friis).")
            return
        cols = ["freq", "G_AUT_dB"]
        if "G_AUT_suav_dB" in df.columns:
            cols.append("G_AUT_suav_dB")
        if "G_AUT_med_dB" in df.columns:
            cols.append("G_AUT_med_dB")
        if "Angulo_deg" in df.columns:
            cols.append("Angulo_deg")
        destino = filedialog.asksaveasfilename(defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
                                               initialfile="ganho_friis_resumo.xlsx")
        if not destino:
            return
        try:
            salvar_xlsx(df[cols], destino)
            messagebox.showinfo("Exportado", f"Arquivo salvo em:\n{destino}")
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao exportar:\n{e}")

    _ligar_ganho(raiz, resultado_friis, arv_prev_friis, max_friis_var, lambda: _add_files_friis(friis_files),
                  processar_friis, lambda: friis_files,"Ganho-Friis")
    _equacoes(frm_friis, "friis").grid(row=6, column=0, sticky="ew", pady=(8, 4))
    def resumo_visual():
        arquivos = quantidade(len(friis_files), "arquivo", "arquivos")
        return {"texto": f"{arquivos}" + (f"    ·    R = {entrada_R_friis.get()} m" if entrada_R_friis.get().strip() else ""),
                "distancia": entrada_R_friis.get(), "ativo": bool(friis_files), "df": _resultado_atual(resultado_friis)}
    raiz.resumo_visual = resumo_visual
    return raiz

# =========================================================
# SEÇÃO 9 — ABA: Plot Polar (Ganho vs Ângulo)
# =========================================================
def aba_plot_polar(container: ttk.Notebook) -> ttk.Frame:
    import tkinter as tk
    from tkinter import ttk, filedialog, colorchooser
    import pandas as pd
    import numpy as np
    import matplotlib.pyplot as plt
    from saga_canvas import CanvasSaga as FigureCanvasTkAgg

    # =========================================================
    # BLOCO 0 — CONTAINER + SCROLL GLOBAL
    # =========================================================

    raiz = ttk.Frame(container, style="TFrame")
    raiz.pack(fill="both", expand=True)

    canvas = _canvas_pagina(raiz)

    pagina = ttk.Frame(canvas, padding=(20, 10, 20, 10), style="TFrame")
    pagina_id = canvas.create_window((0, 0), window=pagina, anchor="nw")
    pagina.columnconfigure(0, weight=1)

    def _sync(_=None):
        _ajustar_pagina(canvas, pagina, pagina_id)

    pagina.bind("<Configure>", _sync)
    canvas.bind("<Configure>", _sync)

    _vincular_rolagem_aba(container, raiz, canvas)

    # =========================================================
    # BLOCO 1 — ESTADO
    # =========================================================

    SERIES = []
    TABELA_SERIE = {}
    COMBINACOES = []
    indices_series = []

    # =========================================================
    # BLOCO 3 — SÉRIES
    # =========================================================

    sup = ttk.LabelFrame(pagina, text="Séries", padding=10, style="Card.TLabelframe")
    sup.grid(row=0, column=0, sticky="ew")

    bar = ttk.Frame(sup)
    bar.pack(anchor="w", pady=4)

    def nova_serie():
        SERIES.append({"dfs": []})
        atualizar_series()

    def limpar_series():
        SERIES.clear()
        TABELA_SERIE.clear()
        COMBINACOES.clear()
        atualizar_series()
        atualizar_seletor_series()
        atualizar_combinacoes()
        on_select_serie()
        plotar()

    def adicionar_arquivos(i):
        tabelas = SERIES[i]["dfs"]
        modos = {t.attrs["coordenadas"] for t in tabelas if t.attrs.get("coordenadas")}
        grandezas = {t.attrs.get("grandeza", "ganho") for t in tabelas}
        erros = []
        adicionados = []
        for caminho in filedialog.askopenfilenames(parent=raiz, filetypes=[("Amostras angulares", "*.xlsx *.csv")]):
            try:
                partes = ler_series_polares(caminho)
                if partes[0][0] is not None:
                    for nome, parte in partes:
                        destino = i if not tabelas else len(SERIES)
                        if destino == i:
                            SERIES[i]["nome"] = nome
                            tabelas.append(parte)
                            modos.update([parte.attrs["coordenadas"]] if parte.attrs.get("coordenadas") else [])
                            grandezas.add(parte.attrs.get("grandeza", "ganho"))
                        else:
                            SERIES.append({"nome": nome, "dfs": [parte]})
                        adicionados.append(destino)
                    continue
                dados = partes[0][1]
                modo = dados.attrs.get("coordenadas")
                if modo and modos and modo not in modos:
                    raise ValueError("Use séries diferentes para φ/θ e azimute/elevação.")
                grandeza = dados.attrs.get("grandeza", "ganho")
                if grandezas and grandeza not in grandezas:
                    raise ValueError("Use séries diferentes para S21 e ganho de antena.")
                if modo:
                    modos.add(modo)
                grandezas.add(grandeza)
                tabelas.append(dados)
                adicionados.append(i)
            except (OSError, ValueError, ImportError) as erro:
                erros.append(f"{os.path.basename(caminho)} · {erro}")
        atualizar_series()
        if adicionados:
            processar_series(adicionados[0])
        if erros:
            messagebox.showwarning("Arquivos não adicionados", "\n".join(erros[:10]), parent=raiz)

    def agrupar_series():
        return {i: combinar_dados_polares(serie["dfs"]) for i, serie in enumerate(SERIES) if serie["dfs"]}

    def processar_series(preferida=None):
        if not any(s["dfs"] for s in SERIES):
            abrir_amostras()
            return
        TABELA_SERIE.clear()
        TABELA_SERIE.update(agrupar_series())
        atualizar_seletor_series()
        if indices_series:
            pos = indices_series.index(preferida) if preferida in indices_series else 0
            list_series.selection_set(pos)
            list_series.see(pos)
            on_select_serie()

    def abrir_amostras():
        i = next((k for k, serie in enumerate(SERIES) if not serie["dfs"]), len(SERIES))
        if i == len(SERIES):
            nova_serie()
        adicionar_arquivos(i)

    def nome_serie(i):
        return SERIES[i].get("nome") or f"Série {i+1}"

    def mostrar_3d():
        series = [(nome_serie(i), dados) for i, dados in agrupar_series().items()]
        abrir_diagrama_3d(raiz, series, TEMA)

    ttk.Button(bar, text="Abrir cortes…", style="BotaoAcento.TButton", command=abrir_amostras).pack(side="left", padx=4)
    ttk.Button(bar, text="Nova série", command=nova_serie).pack(side="left", padx=4)
    ttk.Button(bar, text="Limpar todas", command=limpar_series).pack(side="left", padx=4)
    ttk.Button(bar, text="Atualizar séries",
               command=processar_series).pack(side="left", padx=8)
    ttk.Button(bar, text="Diagrama 3D…", command=mostrar_3d).pack(side="left", padx=4)
    ttk.Label(sup, text="Para o 3D, reúna os cortes da mesma antena na mesma série ou adicione pontos na janela 3D.",
              wraplength=670).pack(anchor="w", pady=(2, 4))

    series_container = ttk.Frame(sup)
    series_container.pack(fill="x")

    series_canvas = tk.Canvas(
        series_container,
        height=150,
        highlightthickness=0,
        bg=TEMA["quadro_fundo"]
    )
    series_canvas.pack(side="left", fill="both", expand=True)

    barra_series = ttk.Scrollbar(
        series_container,
        orient="vertical",
        command=series_canvas.yview
    )
    barra_series.pack(side="right", fill="y")
    series_canvas.configure(yscrollcommand=barra_series.set)

    series_frame = ttk.Frame(series_canvas)
    series_id = series_canvas.create_window((0, 0), window=series_frame, anchor="nw")

    def _sync_series(_=None):
        series_canvas.configure(scrollregion=series_canvas.bbox("all"))
        series_canvas.itemconfigure(series_id, width=series_canvas.winfo_width())

    series_frame.bind("<Configure>", _sync_series)

    def atualizar_series():
        for w in series_frame.winfo_children():
            w.destroy()
        for i, s in enumerate(SERIES):
            ln = ttk.Frame(series_frame)
            ln.pack(fill="x", pady=2)
            ttk.Label(ln, text=nome_serie(i)[:28], width=28).pack(side="left")
            ttk.Button(
                ln, text="Adicionar arquivos",
                command=lambda idx=i: adicionar_arquivos(idx)
            ).pack(side="left", padx=4)
            ttk.Label(
                ln, text=f"Arquivos: {len(s['dfs'])}"
            ).pack(side="left", padx=(10, 0))



    # =========================================================
    # BLOCO 4 — FREQUÊNCIAS E FASES
    # =========================================================

    mid = ttk.LabelFrame(
        pagina,
        text="Frequências e cortes angulares",
        padding=10,
        style="Card.TLabelframe"
    )
    mid.grid(row=1, column=0, sticky="ew", pady=(8, 0))
    mid.columnconfigure((0, 1, 2), weight=1)

    # ---------- Seletores ----------
    ttk.Label(mid, text="Séries processadas").grid(row=0, column=0, sticky="w", padx=4)
    rotulo_fixo = ttk.Label(mid, text="Ângulo fixo (°)")
    rotulo_fixo.grid(row=0, column=2, sticky="w", padx=4)
    eixo_var = tk.StringVar(raiz, "Automático")
    eixo_menu = ttk.Combobox(mid, state="readonly", width=18, textvariable=eixo_var,
                             values=("Automático", "Azimute / φ", "Elevação / θ"))
    eixo_menu.grid(row=2, column=1, sticky="w", padx=4)
    ttk.Label(mid, text="Ângulo que varia").grid(row=2, column=0, sticky="e", padx=5)
    list_series = tk.Listbox(
        mid,
        selectmode="extended",
        exportselection=False
    )
    list_series.grid(row=1, column=0, sticky="nsew", padx=4)

    # Buscador de frequência
    busca_freq_var = tk.StringVar()
    ttk.Label(mid, text="Buscar freq. (Hz)") \
        .grid(row=0, column=1, sticky="w", padx=4)

    entry_busca_freq = ttk.Entry(
        mid,
        textvariable=busca_freq_var,
        width=18
    )
    entry_busca_freq.grid(row=0, column=1, sticky="e", padx=4)

    list_freq = tk.Listbox(
        mid,
        selectmode="extended",
        exportselection=False
    )
    list_freq.grid(row=1, column=1, sticky="nsew", padx=4)

    list_phase = tk.Listbox(
        mid,
        selectmode="extended",
        exportselection=False
    )
    list_phase.grid(row=1, column=2, sticky="nsew", padx=4)

    # ---------- Dados auxiliares ----------
    freqs_completas = []

    def atualizar_seletor_series():
        list_series.delete(0, tk.END)
        indices_series[:] = list(TABELA_SERIE)
        for i in indices_series:
            list_series.insert(tk.END, nome_serie(i))

    def on_select_serie(_=None):
        list_freq.delete(0, tk.END)
        list_phase.delete(0, tk.END)
        freqs_completas.clear()

        if not list_series.curselection():
            return

        tabelas = [TABELA_SERIE[indices_series[i]] for i in list_series.curselection()]
        eixos = {eixo_de_varredura(t, eixo_var.get()) for t in tabelas}
        if len(eixos) != 1:
            rotulo_fixo.configure(text="Escolha o eixo manualmente")
            return
        eixo = eixos.pop()
        fixo = "angulo" if eixo == "fase" else "fase"
        rotulo_fixo.configure(text="Elevação / θ fixo (°)" if fixo == "angulo" else "Azimute / φ fixo (°)")
        freqs_completas.extend(sorted({v for t in tabelas for v in t["freq"].unique()}))
        filtrar_frequencias()
        for p in sorted({v for t in tabelas for v in t[fixo].unique()}):
            list_phase.insert(tk.END, p)
        if list_phase.size() == 1:
            list_phase.selection_set(0)

    eixo_menu.bind("<<ComboboxSelected>>", on_select_serie)
    list_series.bind("<<ListboxSelect>>", on_select_serie)

    def filtrar_frequencias(*_):
        chave = busca_freq_var.get().strip()
        list_freq.delete(0, tk.END)

        for f in freqs_completas:
            if not chave or chave in str(f):
                list_freq.insert(tk.END, f)
        if list_freq.size() == 1:
            list_freq.selection_set(0)

    entry_busca_freq.bind("<KeyRelease>", filtrar_frequencias)

    def processar_filtro():
        if not all(w.curselection() for w in (list_series, list_freq, list_phase)):
            messagebox.showinfo("Corte polar", "Selecione série, frequência e ângulo fixo. Se os eixos diferirem, escolha o ângulo que varia.", parent=raiz)
            return
        novas = []

        for posicao in list_series.curselection():
            si = indices_series[posicao]
            df = TABELA_SERIE[si]
            eixo = eixo_de_varredura(df, eixo_var.get())
            fixo = "angulo" if eixo == "fase" else "fase"
            legenda = "El/θ" if eixo == "fase" else "Az/φ"

            freqs_sel = [float(list_freq.get(i)) for i in list_freq.curselection()]
            fases_sel = [float(list_phase.get(i)) for i in list_phase.curselection()]

            escolhidos = df[df["freq"].isin(freqs_sel) & df[fixo].isin(fases_sel)]
            for (f, p), sub in escolhidos.groupby(["freq", fixo], sort=True):
                if len(novas) >= 128:
                    messagebox.showinfo("Cortes", "Selecione até 128 cortes por gráfico. Os dados completos ficam na série.", parent=raiz)
                    return
                sub.attrs = dict(df.attrs)
                novas.append({
                    "eixo": eixo,
                    "df": sub.copy(),
                    "nome": tk.StringVar(raiz, value=f"{nome_serie(si)} · {f/1e6:.9g} MHz · {legenda} {p:g}°"),
                    "cor": tk.StringVar(raiz, value=TEMA["linhas"][len(novas) % len(TEMA["linhas"])]),
                    "on": tk.BooleanVar(raiz, True),
                    "hpbw_on": tk.BooleanVar(raiz, True),
                    "circ_on": tk.BooleanVar(raiz, True),
                })
        if not novas:
            messagebox.showinfo("Corte polar", "Nenhuma amostra nesta combinação. A comparação anterior foi mantida.", parent=raiz)
            return
        if len(novas) > 16 and not messagebox.askyesno("Cortes", f"Traçar {len(novas)} cortes juntos?", parent=raiz):
            return
        COMBINACOES[:] = novas
        atualizar_combinacoes()
        plotar()

    ttk.Button(
        mid,
        text="Traçar seleção",
        command=processar_filtro
    ).grid(row=2, column=2, sticky="e", pady=4)

    # =========================================================
    # BLOCO 4B — COMBINAÇÕES GERADAS
    # =========================================================

    comb = ttk.LabelFrame(pagina, text="Combinações geradas",
                          padding=10, style="Card.TLabelframe")
    comb.grid(row=2, column=0, sticky="ew", pady=(6, 0))

    comb_canvas = tk.Canvas(comb, height=150,
                            highlightthickness=0,
                            bg=TEMA["quadro_fundo"])
    comb_canvas.pack(side="left", fill="both", expand=True)
    ttk.Scrollbar(comb,
                  orient="vertical",
                  command=comb_canvas.yview).pack(side="right", fill="y")

    comb_frame = ttk.Frame(comb_canvas)
    comb_id = comb_canvas.create_window((0, 0), window=comb_frame, anchor="nw")

    def _sync_comb(_=None):
        comb_canvas.configure(scrollregion=comb_canvas.bbox("all"))
        comb_canvas.itemconfigure(comb_id, width=comb_canvas.winfo_width())

    comb_frame.bind("<Configure>", _sync_comb)

    def pick_color(var):
        _, c = colorchooser.askcolor(color=var.get())
        if c:
            var.set(c)

    def retirar_corte(alvo):
        COMBINACOES[:] = [c for c in COMBINACOES if c is not alvo]
        atualizar_combinacoes()
        plotar()

    def atualizar_combinacoes():
        for w in comb_frame.winfo_children():
            w.destroy()
        for c in COMBINACOES:
            ln = ttk.Frame(comb_frame)
            ln.pack(fill="x", pady=2)
            ttk.Checkbutton(ln, variable=c["on"]).pack(side="left")
            ttk.Entry(ln, textvariable=c["nome"], width=24).pack(side="left", padx=4)
            sw = tk.Canvas(ln, width=20, height=14,
                           bg=TEMA["quadro_fundo"], highlightthickness=1)
            rect = sw.create_rectangle(2, 2, 18, 12, fill=c["cor"].get())
            observar_escrita(sw, c["cor"],
                lambda *_,
                r=rect, v=c["cor"], cv=sw: cv.itemconfigure(r, fill=v.get())
            )
            sw.pack(side="left", padx=2)
            ttk.Button(ln, text="Cor",
                       command=lambda v=c["cor"]: pick_color(v)).pack(side="left", padx=2)
            ttk.Checkbutton(ln, text="-3 dB", variable=c["circ_on"]).pack(side="left", padx=4)
            ttk.Checkbutton(ln, text="Traço", variable=c["hpbw_on"]).pack(side="left", padx=2)
            ttk.Button(ln, text="Excluir",
                       command=lambda cx=c:
                       retirar_corte(cx))\
                .pack(side="left", padx=4)

    # =========================================================
    # BLOCO 5 — SUAVIZAÇÃO
    # =========================================================

    suav = ttk.LabelFrame(
        pagina, text="Suavização / Interpolação",
        padding=10, style="Card.TLabelframe"
    )
    suav.grid(row=3, column=0, sticky="ew", pady=(8, 0))

    resol_deg = tk.DoubleVar(value=1.0)
    suav_on = tk.BooleanVar(value=True)
    show_pts = tk.BooleanVar(value=True)
    fill_on = tk.BooleanVar(value=False)

    ttk.Label(suav, text="Resolução angular (°)")\
        .grid(row=0, column=0, sticky="e")

    spin_res = ttk.Spinbox(
        suav, from_=0.1, to=10, increment=0.1,
        textvariable=resol_deg, width=6
    )
    spin_res.grid(row=0, column=1, padx=4)

    def _sync_spin():
        spin_res.configure(state="normal" if suav_on.get() else "disabled")

    ttk.Checkbutton(suav, text="Habilitar suavização",
                    variable=suav_on, command=_sync_spin)\
        .grid(row=0, column=2, padx=6)
    ttk.Checkbutton(suav, text="Mostrar pontos",
                    variable=show_pts).grid(row=0, column=3, padx=6)
    ttk.Checkbutton(suav, text="Preencher",
                    variable=fill_on).grid(row=0, column=4, padx=6)

    _sync_spin()

    # =========================================================
    # BLOCO 6 — GRÁFICO POLAR + OPÇÕES VISUAIS + HPBW
    # =========================================================

    graf = ttk.LabelFrame(pagina, text="Gráfico",
                          padding=10, style="Card.TLabelframe")
    graf.grid(row=4, column=0, sticky="nsew", pady=(8, 0))
    pagina.rowconfigure(4, weight=1)

    top = ttk.Frame(graf)
    top.pack(anchor="w")

    fig_bg = tk.StringVar(value=TEMA["fundo"])
    plot_bg = tk.StringVar(value=TEMA["quadro_fundo"])
    grid_color = tk.StringVar(value="#666666")
    text_color = tk.StringVar(value="#FFFFFF")
    legend_text_color = tk.StringVar(value="#FFFFFF")
    default_line = tk.StringVar(value=TEMA["linhas"][0])

    titulo_txt = tk.StringVar(value="")
    mostrar_grade = tk.BooleanVar(value=True)
    legend_on = tk.BooleanVar(value=True)

    resumo_var = tk.StringVar(value="Resumo: —")

    def pick(var):
        _, c = colorchooser.askcolor(color=var.get())
        if c:
            var.set(c)

    ttk.Button(top, text="Plotar", style="BotaoAcento.TButton",
               command=lambda: plotar()).pack(side="left", padx=4)
    def salvar_polar():
        destino = filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG", "*.png")],
                                               parent=graf, title="Salvar diagrama polar")
        if not destino:
            return
        try:
            fig.savefig(destino, facecolor=fig_bg.get(), bbox_inches="tight")
        except OSError as erro:
            messagebox.showerror("Falha ao salvar PNG", str(erro), parent=graf)

    def salvar_amostras():
        destino = filedialog.asksaveasfilename(parent=graf, title="Cortes antes de interpolar",
                    initialfile=saidas.nome("Polar-amostras")+".csv",
                    defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if destino:
            try:
                salvar_cortes(destino, [(c["nome"].get(), c["df"]) for c in COMBINACOES if c["on"].get()])
            except (OSError, ValueError, KeyError) as erro:
                messagebox.showerror("Cortes", str(erro), parent=graf)

    ttk.Button(top, text="Salvar PNG", command=salvar_polar).pack(side="left", padx=4)
    ttk.Button(top, text="Cortes CSV", command=salvar_amostras).pack(side="left", padx=4)
    ttk.Label(top, text="Título").pack(side="left", padx=(8, 0))
    ttk.Entry(top, textvariable=titulo_txt, width=23).pack(side="left", padx=6)
    ttk.Checkbutton(top, text="Grade", variable=mostrar_grade).pack(side="left", padx=4)
    ttk.Checkbutton(top, text="Legenda", variable=legend_on).pack(side="left", padx=4)

    cores = ttk.Frame(graf)
    cores.pack(anchor="w", pady=(5, 0))
    for coluna, (rotulo, variavel) in enumerate((
        ("Fundo figura", fig_bg), ("Fundo gráfico", plot_bg), ("Grade", grid_color),
        ("Texto gráfico", text_color), ("Texto legenda", legend_text_color), ("Linha padrão", default_line),
    )):
        ttk.Button(cores, text=rotulo, command=lambda var=variavel: pick(var)).grid(row=0, column=coluna, padx=3)

    ttk.Label(graf, textvariable=resumo_var, wraplength=1000).pack(anchor="w")

    fig = plt.Figure(figsize=(6, 6))
    ax = fig.add_subplot(111, polar=True)
    canvas_plot = FigureCanvasTkAgg(fig, master=graf)
    canvas_plot.get_tk_widget().pack(fill="both", expand=True)

    def plotar():
        try:
            passo = resol_deg.get() if suav_on.get() else None
            if passo is not None and (not np.isfinite(passo) or not .1 <= passo <= 360):
                raise ValueError("Use uma resolução entre 0,1 e 360 graus.")
            prontos = [(c, preparar_corte(c["df"], c["eixo"], passo))
                       for c in COMBINACOES if c["on"].get()]
        except (tk.TclError, ValueError) as exc:
            messagebox.showwarning("Corte polar", str(exc), parent=raiz)
            return
        if hasattr(canvas_plot, "cursor_curvas"):
            canvas_plot.cursor_curvas.fechar()
        ax.clear()

        fig.patch.set_facecolor(fig_bg.get())
        aplicar_tema_eixo(ax, "polar")
        ax.set_facecolor(plot_bg.get())

        if mostrar_grade.get():
            ax.grid(True, color=grid_color.get())
        else:
            ax.grid(False)
        ax.tick_params(colors=text_color.get())

        ax.set_theta_zero_location("N")
        ax.set_theta_direction(-1)
        ax.set_thetamin(-180)
        ax.set_thetamax(180)

        if titulo_txt.get().strip():
            ax.set_title(titulo_txt.get(), color=text_color.get())

        resumo_linhas = []

        for c, (ang, r, ang_plot, r_plot, completa) in prontos:
            df = c["df"]
            cor = c["cor"].get() or default_line.get()

            ax.plot(np.deg2rad(ang_plot), r_plot, color=cor, label=c["nome"].get())
            if show_pts.get() or len(ang) == 1:
                ax.scatter(np.deg2rad(ang), r, color=cor, s=13, zorder=4)

            if fill_on.get() and completa:
                ax.fill(np.deg2rad(ang_plot), r_plot,
                        color=cor, alpha=0.25)

            imax = np.argmax(r)
            gmax = r[imax]
            ang_max = ang[imax]
            nivel = gmax - 3.0

            if c["circ_on"].get() and completa:
                th = np.deg2rad(np.linspace(-180, 180, 720))
                ax.plot(th, np.full_like(th, nivel),
                        linestyle="--", linewidth=1, color=cor)

            limites = limites_hpbw(ang, r) if completa else None
            hpbw_txt = "sem cruzamentos" if completa else "corte parcial"
            if limites is not None:
                a1, a2 = limites
                hpbw_txt = f"{a2 - a1:.1f}°"
                if c["hpbw_on"].get():
                    for corte in (a1, a2):
                        corte = (corte + 180) % 360 - 180
                        ax.plot([np.deg2rad(corte)] * 2, [float(np.min(r)), nivel],
                                color=cor, linewidth=1)
            pico = "S21 máx." if df.attrs.get("grandeza") == "S21_dB_relativo" else "Gmax"
            resumo_linhas.append(f'{c["nome"].get()}: {pico}={gmax:.2f} dB | '
                                 f'Lóbulo principal={ang_max:.1f}° | HPBW={hpbw_txt}')

        if legend_on.get() and resumo_linhas:
            leg = ax.legend(loc="center left", bbox_to_anchor=(1.05, 0.5))
            leg.get_frame().set_facecolor(fig_bg.get())
            for t in leg.get_texts():
                t.set_color(legend_text_color.get())

        resumo_var.set(" | ".join(resumo_linhas) if resumo_linhas else "Resumo: —")
        if resumo_linhas:
            ax.text(
                0.5, -0.12,
                resumo_var.get(),
                transform=ax.transAxes,
                ha="center", va="top",
                color=text_color.get(),
                fontsize=10
            )

        canvas_plot.cursor_curvas = CursorCurvas(canvas_plot, ax,
                                                formatar_x=lambda x: f"{np.degrees(x):.4g}°",
                                                formatar_y=lambda y: f"{y:.4g} dB")
        canvas_plot.draw_idle()

    raiz.abrir_cortes = abrir_amostras
    raiz.abrir_3d = mostrar_3d
    raiz.tracar_cortes = processar_filtro
    raiz.exportar_cortes = salvar_amostras
    raiz.eixo_polar = eixo_var
    raiz.seletores_cortes = (list_series, list_freq, list_phase)
    raiz.cortes_ativos = COMBINACOES
    _equacoes(pagina, "polar").grid(row=5, column=0, sticky="ew", pady=(8, 4))
    def resumo_visual():
        arquivos = sum(len(s["dfs"]) for s in SERIES)
        series = quantidade(len(SERIES), "série", "séries")
        total = quantidade(arquivos, "arquivo", "arquivos")
        return {"texto": f"{series}    ·    {total}    ·    Processadas  {len(TABELA_SERIE)}",
                "ativo": bool(arquivos)}
    raiz.resumo_visual = resumo_visual
    return raiz


# =========================================================
# ABA: SOBRE (SAGA) —
# =========================================================
def aba_sobre(container):
    return criar_aba_sobre(container, lambda pai, chave, **opcoes:
                          criar_painel_equacoes(pai, chave, TEMA, **opcoes), _vincular_rolagem_aba)

# =========================================================
# SEÇÃO 10 — Janela principal
# =========================================================
def main():
    raiz = tk.Tk()
    raiz.title("SAGA 15.2   ·   Lote 6.8   ·   Sistema de Análise de Ganho de Antenas")
    try:
        raiz.geometry(f"{min(1330, raiz.winfo_screenwidth()-34)}x{min(940, raiz.winfo_screenheight()-86)}")
    except Exception:
        pass
    aplicar_tema_ttk(raiz)
    aplicar_parametros_mpl()
    caderno = ttk.Notebook(raiz, style="Principal.TNotebook")
    caderno.pack(fill="both", expand=True)
    inicio, mostrar_medicao = aba_inicio(caderno)
    caderno.mostrar_medicao = mostrar_medicao
    caderno.add(inicio, text="Início")
    aquisicao = AbaLiteVNA(caderno, mostrar_medicao, TEMA, criar_painel_equacoes=_equacoes)
    caderno.add(aquisicao, text="LiteVNA")
    caderno.relatorio_lote = aquisicao.relatorio_lote
    if aquisicao.aviso_serial:
        aviso = tk.Label(raiz, text=aquisicao.aviso_serial, bg="#382A19", fg="#FFCF89",
                         anchor="w", justify="left", padx=14, pady=5, wraplength=880)
        aviso.pack(side="top", fill="x", before=caderno)
        aviso.bind("<Configure>", lambda ev: aviso.configure(wraplength=max(160, ev.width - 30)))
    torre = AbaEnsaio(caderno, TEMA, aquisicao, _vincular_rolagem_aba)
    caderno.add(torre, text="Torre")
    caderno.add(aba_ganho_duas(caderno), text="Ganho (Duas Antenas)")
    caderno.add(aba_ganho_tres(caderno), text="Ganho (Três Antenas)") 
    caderno.add(aba_ganho_friis(caderno), text="Ganho (Friis)")
    caderno.add(aba_plot_polar(caderno), text="Plot Polar")
    caderno.add(aba_sobre(caderno), text="Sobre")
    from saga_editor import EditorVetorial
    from saga_enlaces_lote import Enlaces
    editor = EditorVetorial(caderno)
    caderno.add(editor, text="Desenho vetorial")
    caderno.add(Enlaces(caderno, aquisicao, mostrar_medicao), text="Enlaces")
    from saga_sons import Sons
    raiz.sons_saga = Sons()
    raiz.bind("<Destroy>",lambda evt: raiz.sons_saga.fechar() if evt.widget is raiz else None,add="+")
    raiz.bancada = Bancada(raiz, caderno, aquisicao, torre, TEMA)
    caderno.enable_traversal()
    def abrir_arquivos(e):
        i = caderno.index("current")
        alvo = raiz.bancada.paginas[i]
        if i == 1 and aquisicao.livre():
            aquisicao._reabrir_arquivo()
        elif i == 0:
            inicio.abrir_medicoes()
        elif i in (3,4,5):
            alvo.importar_ganho()
        elif i == 6:
            alvo.abrir_cortes()
        elif i == 8:
            editor.abrir()
        elif i == 9:
            alvo.abrir_proximo()
        return "break"
    raiz.bind("<Control-o>",abrir_arquivos,add="+")
    agenda_janela = AgendaTk(raiz)
    def encerrar():
        if agenda_janela.fechada or agenda_janela.pendente("fechar"):
            return
        if torre.firmware.programando:
            from tkinter import messagebox
            messagebox.showinfo("ESP32", "Aguarde o Arduino CLI terminar antes de fechar o SAGA.", parent=raiz)
            return
        if torre.varredura.giro:
            torre.varredura._parar()
        if torre.varredura.ativa:
            if not torre.varredura.job.pare.is_set():
                from tkinter import messagebox
                if not messagebox.askyesno("Varredura em curso","Parar a varredura e fechar o SAGA após salvar os pontos completos?",parent=raiz,default="no"):
                    return
                torre.varredura._parar()
            agenda_janela.agendar("fechar", encerrar, 150)
            return
        if not editor.confirmar_saida():
            return
        agenda_janela.fechar()
        torre.fechar()
        raiz.bancada.fechar()
        aquisicao.fechar_com_app(raiz.destroy)
    raiz.protocol("WM_DELETE_WINDOW", encerrar)
    raiz.mainloop()

# Ponto de entrada
if __name__ == "__main__":
    main()
