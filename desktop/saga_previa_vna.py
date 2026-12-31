"""Painel de análise do LiteVNA. A frequência é sempre armazenada em Hz."""

from collections import deque
from io import BytesIO
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

from saga_canvas import CanvasSaga as FigureCanvasTkAgg
from matplotlib.backends.backend_tkagg import NavigationToolbar2Tk
from saga_visual import barra_grafico
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator
import numpy as np
import pandas as pd

from saga_analise_rf import (
    Ajustes,
    ATRASO,
    CANAIS,
    COMPLEXOS,
    FASE,
    FORMATOS,
    IMP,
    MAG,
    POLAR,
    REFLEXAO,
    SMITH,
    SMITH_Y,
    VETOR,
    casamento,
    curvas,
    filtrar,
    largura,
)
from saga_cursor import CursorCurvas
from saga_medicao import _escrita_atomica
from saga_reabrir import abrir_medicao
from saga_analise_rf import diferencas
from saga_tempo_vna import abrir_tempo


def _grade_smith():
    fase = np.linspace(0, 2 * np.pi, 321)
    segmentos = [np.column_stack((np.cos(fase), np.sin(fase))), [(-1, 0), (1, 0)]]
    reatancias = np.tan(np.linspace(-np.pi / 2, np.pi / 2, 321))
    resistencias = np.tan(np.linspace(0, np.pi / 2, 161))
    for r in (0.2, 0.5, 1, 2, 5):
        z = r + 1j * reatancias
        gamma = (z - 1) / (z + 1)
        segmentos.append(np.column_stack((gamma.real, gamma.imag)))
    for x in (-5, -2, -1, -0.5, -0.2, 0.2, 0.5, 1, 2, 5):
        z = resistencias + 1j * x
        gamma = (z - 1) / (z + 1)
        segmentos.append(np.column_stack((gamma.real, gamma.imag)))
    return segmentos


def _circulos():
    fase = np.linspace(0, 2 * np.pi, 361)
    arcos = [np.column_stack((r * np.cos(fase), r * np.sin(fase))) for r in (0.25, 0.5, 0.75, 1)]
    for angulo in np.arange(0, np.pi, np.pi / 6):
        xy = np.array([np.cos(angulo), np.sin(angulo)])
        arcos.append(np.stack((-xy, xy)))
    return arcos


def _numero(valor, nome):
    try:
        valor = float(valor.strip().replace(",", "."))
    except ValueError:
        raise ValueError(f"Confira o valor de {nome}.") from None
    if not np.isfinite(valor):
        raise ValueError(f"{nome} precisa ser finito.")
    return valor


def _copiar_figura(figura):
    """CF_DIB preserva a imagem sem depender de aplicações externas."""
    import ctypes as ct
    from ctypes import wintypes as w
    from PIL import Image

    png, bmp = BytesIO(), BytesIO()
    figura.savefig(png, format="png", dpi=150)
    with Image.open(png) as imagem:
        imagem.convert("RGB").save(bmp, format="BMP")
    dib = bmp.getvalue()[14:]
    sistema, janela = ct.windll.kernel32, ct.windll.user32
    sistema.GlobalAlloc.argtypes = [w.UINT, ct.c_size_t]
    sistema.GlobalAlloc.restype = w.HGLOBAL
    sistema.GlobalLock.argtypes = [w.HGLOBAL]
    sistema.GlobalLock.restype = ct.c_void_p
    sistema.GlobalUnlock.argtypes = sistema.GlobalFree.argtypes = [w.HGLOBAL]
    janela.SetClipboardData.argtypes = [w.UINT, w.HANDLE]
    janela.SetClipboardData.restype = w.HANDLE
    janela.GetActiveWindow.restype = w.HWND
    janela.OpenClipboard.argtypes = [w.HWND]
    memoria = sistema.GlobalAlloc(2, len(dib))
    if not memoria:
        raise OSError("Memória insuficiente para copiar a figura.")
    try:
        endereco = sistema.GlobalLock(memoria)
        if not endereco:
            raise OSError("Falha ao preparar a imagem.")
        ct.memmove(endereco, dib, len(dib))
        sistema.GlobalUnlock(memoria)
        if not janela.OpenClipboard(janela.GetActiveWindow()):
            raise OSError("A área de transferência está ocupada.")
        try:
            if not janela.EmptyClipboard() or not janela.SetClipboardData(8, memoria):
                raise OSError("Falha ao copiar o gráfico.")
            memoria = None
        finally:
            janela.CloseClipboard()
    finally:
        if memoria:
            sistema.GlobalFree(memoria)


class PreviaVNA(ttk.Frame):
    def __init__(self, parent, tema, aba):
        super().__init__(parent)
        self.tema = tema
        self.aba = aba
        self.dados = None
        self.nome = ""
        self.ajustes = Ajustes()
        self.memorias = {}
        self.historico = deque(maxlen=32)
        self.marcas = []
        self.cursores = []
        self.tracos = {}
        self.escalas = {}
        self.cores = list(tema["linhas"])
        self.reter = tk.BooleanVar(value=False)
        self._picos = {}
        self._modo_anterior = None
        self.legenda = tk.BooleanVar(value=True)
        self.grade = tk.BooleanVar(value=True)
        self.pontos = tk.BooleanVar()
        self.extremos = tk.BooleanVar()
        self.mostrar_marcas = tk.BooleanVar(value=True)
        self.titulo = tk.StringVar()
        self.espessura = 1.5
        self.niveis = {}
        self._montar_comandos()
        self.figura = Figure(figsize=(8.1, 4.3), dpi=100, facecolor=tema["fig_fundo"], layout="constrained")
        self._canvas = FigureCanvasTkAgg(self.figura, master=self)
        self._canvas.get_tk_widget().pack(fill="both", expand=True, pady=(5, 0))
        self._barra = barra_grafico(NavigationToolbar2Tk(self._canvas, self, pack_toolbar=False))
        self._barra.pack(fill="x")
        self._canvas.mpl_connect("button_press_event", self._clicar)
        self._canvas.mpl_connect("scroll_event", self._zoom)
        self._atualizar()

    @staticmethod
    def _botao(pai, texto, acao):
        btn = ttk.Button(pai, text=texto, command=acao, style="VNA.TButton")
        btn.pack(side="left", padx=(0, 5))
        return btn

    @staticmethod
    def _campo(pai, texto, valor="", tamanho=9):
        ttk.Label(pai, text=texto).pack(side="left", padx=(0, 4))
        var = tk.StringVar(value=valor)
        ttk.Entry(pai, textvariable=var, width=tamanho, style="White.TEntry").pack(side="left", padx=(0, 8))
        return var

    @staticmethod
    def _opcao(pai, itens, tamanho, acao=None):
        combo = ttk.Combobox(pai, state="readonly", values=itens, width=tamanho)
        if itens:
            combo.current(0)
        combo.pack(side="left", padx=(0, 7))
        if acao:
            combo.bind("<<ComboboxSelected>>", acao)
        return combo

    def _montar_comandos(self):
        barra = ttk.Frame(self)
        barra.pack(fill="x", pady=(0, 4))
        self.layout = self._opcao(
            barra,
            ("1 gráfico", "2 lado a lado", "2 empilhados", "3 gráficos", "4 gráficos"),
            13,
            self._atualizar,
        )
        self.formatos = []
        for inicial in (MAG, FASE, SMITH, ATRASO):
            combo = self._opcao(barra, FORMATOS, 23, self._atualizar)
            combo.set(inicial)
            combo.pack_forget()
            self.formatos.append(combo)
        self._formato = self.formatos[0]
        self._tracos = {}
        canais = ttk.Frame(self)
        canais.pack(fill="x", pady=(0, 6))
        for nome in CANAIS:
            var = tk.BooleanVar(value=nome in ("S11", "S21"))
            botao = ttk.Checkbutton(canais, text=nome, variable=var, command=self._atualizar)
            botao.pack(side="left", padx=(0, 8))
            self._tracos[nome] = var, botao
        self._botao(canais, "TDR / distância…", self._tempo)
        self._botao(canais, "Escala e estilo…", self._estilo)
        self._botao(canais, "Copiar gráfico", self._copiar)
        self._botao(canais, "Ampliar…", self._ampliar)
        self._botao(canais, "Salvar PNG…", self._png)
        self.ferramentas = ttk.Notebook(self)
        self.ferramentas.pack(fill="x")

        def pagina(nome):
            frame = ttk.Frame(self.ferramentas, padding=(6, 5))
            self.ferramentas.add(frame, text=nome)
            a, b = ttk.Frame(frame), ttk.Frame(frame)
            a.pack(fill="x")
            b.pack(fill="x", pady=(4, 0))
            return a, b

        a, b = pagina("Marcadores")
        self.freq = self._campo(a, "MHz", tamanho=12)
        self._botao(a, "Marcar", self._adicionar)
        self.alvo = self._opcao(a, CANAIS, 5)
        self._botao(a, "Mín. dB", lambda: self._extremo(False))
        self._botao(a, "Máx. dB", lambda: self._extremo(True))
        self.marcador = self._opcao(a, (), 19, self._ler_marca)
        self._botao(a, "Remover", self._remover)
        self._botao(a, "Limpar", self._limpar)
        ttk.Checkbutton(b, text="Exibir", variable=self.mostrar_marcas, command=self._atualizar).pack(
            side="left"
        )
        self._botao(b, "Ver tabela e Δ…", self._tabela)
        for tipo in ("Início", "Centro", "Fim"):
            self._botao(b, f"→ {tipo}", lambda tipo=tipo: self._usar_marca(tipo))
        ttk.Label(b, text="Duplo clique fixa · botão direito remove · roda amplia").pack(side="left", padx=5)
        a, b = pagina("Memórias e histórico")
        self.slot = self._opcao(a, ("M1", "M2", "M3", "M4"), 4, self._ler_slot)
        self.rotulo_memoria = self._campo(a, "Nome", tamanho=16)
        self._botao(a, "Guardar traço", self._guardar)
        self._botao(a, "Abrir arquivo…", self._memoria_arquivo)
        self._botao(a, "Renomear", self._renomear)
        self._botao(a, "Usar faixa", self._usar_faixa)
        self._botao(a, "Limpar", self._apagar)
        self._botao(a, "Comparar Δ…", self._comparar)
        self.ativas = {}
        for chave in self.slot.cget("values"):
            var = tk.BooleanVar()
            self.ativas[chave] = var
            ttk.Checkbutton(b, text=chave, variable=var, command=self._atualizar).pack(side="left", padx=(0, 6))
        ttk.Label(b, text="Histórico").pack(side="left", padx=(4, 6))
        self.history = self._opcao(b, (), 25)
        self._botao(b, "Rever", self._rever)
        self._botao(b, "Limpar histórico", self._limpar_historico)
        a, b = pagina("Processamento")
        self.mediana = self._campo(a, "Mediana", "1", 4)
        self.media = self._campo(a, "Média móvel", "1", 4)
        self.atraso = self._campo(a, "Atraso total (ps)", "0", 9)
        self.offset = self._campo(a, "Offset S21 (dB)", "0", 7)
        self._botao(a, "Aplicar", self._aplicar)
        self._botao(a, "Restaurar", self._restaurar)
        self._botao(b, "Exportar traços CSV…", self._csv)
        ttk.Checkbutton(b, text="Reter pico em dB", variable=self.reter, command=self._reiniciar_picos).pack(
            side="left", padx=(0, 6)
        )
        ttk.Label(b, text="Filtros vetoriais · janela ímpar de 1 a 101 · 1 desativa").pack(side="left", padx=6)
        a, b = pagina("Banda e casamento")
        self.limite = self._campo(a, "Nível S11 (dB)", "-10", 7)
        self._botao(a, "Banda S11", lambda: self._banda("S11"))
        self._botao(a, "Banda S21 a −3 dB", lambda: self._banda("S21"))
        self._botao(a, "Casamento LC…", self._casamento)
        self._botao(a, "Vales do cabo…", self._vales)
        ttk.Label(b, text="O casamento usa a frequência do marcador selecionado ou o menor S11 da curva.").pack(
            side="left"
        )
        self.leitura = tk.StringVar()
        self.leitura_label = ttk.Label(self,textvariable=self.leitura,foreground=self.tema["primaria_escura"],wraplength=820)
        self.leitura_label.pack(fill="x",pady=(5,0))

    def _aviso(self, texto):
        self.leitura.set(str(texto))

    def mostrar(self, dados, nome="Traço atual", *, registrar=False, manter_picos=False):
        mesma_grade = self.dados is not None and np.array_equal(self.dados["freq_Hz"], dados["freq_Hz"])
        modo = (dados.attrs.get("perfil_saga"), dados.attrs.get("gate_saga"))
        if not (registrar or manter_picos) or not mesma_grade or modo != self._modo_anterior:
            self._picos.clear()
        self._modo_anterior = modo
        if not mesma_grade:
            self.escalas.clear()
            self.marcas.clear()
        if not any(v.get() and canal + "_dB" in dados for canal, (v, _) in self._tracos.items()):
            for canal, (var, _) in self._tracos.items():
                var.set(canal + "_dB" in dados and canal in ("S11", "S21"))
        if dados.attrs.get("normalizacao_s11") and self._formato.get() in REFLEXAO | {SMITH, SMITH_Y}:
            self._formato.set(MAG)
        self.dados, self.nome = dados, nome
        if registrar:
            self.registrar(nome, dados)
        self._atualizar(manter_zoom=mesma_grade)

    def registrar(self, nome, dados):
        self.historico.appendleft((nome, dados))
        self.history.configure(values=[s for s, _ in self.historico])
        self.history.current(0)

    def limpar(self):
        self.dados = None
        self._picos.clear()
        self.marcas.clear()
        self._atualizar()

    def _atualizar(self, _evento=None, *, manter_zoom=False):
        qtd = (1, 2, 2, 3, 4)[self.layout.current()]
        titulo = self.titulo.get().strip()
        limites = {}
        for i, ax in enumerate(self.figura.axes):
            if manter_zoom and self.niveis.get(i) != (ax.get_xlim(), ax.get_ylim()):
                limites[i] = (ax.get_xlim(), ax.get_ylim())
        for cursor in self.cursores:
            cursor.fechar()
        self.cursores.clear()
        self.tracos.clear()
        self.figura.clear()
        if titulo:
            self.figura.suptitle(titulo, color=self.tema["texto"], fontsize=12)
        for i, combo in enumerate(self.formatos):
            if i < qtd:
                combo.configure(width=19 if qtd > 2 else 25)
                combo.pack(side="left", padx=(0, 5))
            else:
                combo.pack_forget()
        fontes = []
        if self.dados is not None:
            fontes.append(("", self.dados))
        for chave, (nome, tabela) in self.memorias.items():
            if self.ativas[chave].get():
                fontes.append((f"{chave} {nome[:18]}", tabela))
        self.aplicados = [(s, filtrar(t, self.ajustes)) for s, t in fontes]
        if self.reter.get() and self.dados is not None:
            atual = self.aplicados[0][1]
            for canal in CANAIS:
                if canal + "_dB" in atual:
                    db = atual[canal + "_dB"].to_numpy(float)
                    self._picos[canal] = np.fmax(db, self._picos.get(canal, db))
        disponiveis = [c for c in CANAIS if any(c + "_dB" in t for _, t in fontes)]
        for canal, (_, botao) in self._tracos.items():
            botao.state(["!disabled"] if canal in disponiveis else ["disabled"])
        if self.dados is not None:
            atuais = [c for c in CANAIS if c + "_dB" in self.dados]
            self.alvo.configure(values=atuais)
            if self.alvo.get() not in atuais and atuais:
                self.alvo.current(0)
        linhas, colunas = ((1, 1), (1, 2), (2, 1), (2, 2), (2, 2))[self.layout.current()]
        altura = max(265,self.aba.pagina.winfo_height()-166) if self.aba._foco.get() else (570 if linhas==2 else 405)
        if int(self._canvas.get_tk_widget().cget("height")) != altura:
            self._canvas.get_tk_widget().configure(height=altura)
        malha = self.figura.add_gridspec(linhas, colunas)
        for i in range(qtd):
            posicao = malha[1, :] if qtd == 3 and i == 2 else malha[i // colunas, i % colunas]
            ax = self.figura.add_subplot(posicao, facecolor=self.tema["eixos_fundo"])
            self._desenhar(ax, i, self.formatos[i].get())
            self.niveis[i] = ax.get_xlim(), ax.get_ylim()
            escala = self.escalas.get((i, self.formatos[i].get())) or limites.get(i)
            if escala:
                if escala[0]:
                    ax.set_xlim(*escala[0])
                if escala[1]:
                    ax.set_ylim(*escala[1])
        self._eixo = self.figura.axes[0]
        self._barra.update()
        self._barra.push_current()
        self._canvas.draw_idle()
        self._atualizar_marcas()

    def _desenhar(self, ax, i, formato):
        cor = self.tema["texto"]
        complexo = formato in COMPLEXOS
        canais = [c for c, (v, _) in self._tracos.items() if v.get()]
        ax.tick_params(colors=self.tema["suave"], labelsize=8)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=6))
        for borda in ax.spines.values():
            borda.set_color(self.tema["acento_2"])
        if complexo:
            if self.grade.get():
                grade = _circulos() if formato in (POLAR, VETOR) else _grade_smith()
                if formato == SMITH_Y:
                    grade = [-np.asarray(arco) for arco in grade]
                ax.add_collection(LineCollection(grade, colors="#405265", linewidths=0.75), autolim=False)
            ax.set_aspect("equal", adjustable="box")
        elif self.grade.get():
            ax.grid(True, color=self.tema["acento_2"], linewidth=0.65)
        ax.set_xlabel("Real" if complexo else "Frequência (MHz)", color=cor, fontsize=9)
        ax.set_ylabel("Imaginário" if complexo else formato, color=cor, fontsize=9)
        if complexo:
            ax.set_title(formato, color=cor, fontsize=10)
        freq_cursor = {}
        linhas = []
        raio = 1.05
        for n, (prefixo, dados) in enumerate(self.aplicados):
            relativo = dados.attrs.get("normalizacao_s11")
            f = dados["freq_Hz"].to_numpy(float)
            if relativo and formato in (SMITH, SMITH_Y):
                continue
            if relativo and formato == MAG:
                ax.axhline(0, linestyle="--", color=self.tema["suave"], linewidth=0.8)
            for k, (nome, valores) in enumerate(curvas(dados, formato, canais).items()):
                if not np.any(np.isfinite(valores)):
                    continue
                if not np.isfinite(valores).all():
                    valores = np.where(np.isfinite(valores), valores, np.nan)
                rotulo = f"{prefixo} {nome}".strip()
                if relativo:
                    rotulo += " relativo"
                elif formato in (SMITH, SMITH_Y, IMP, "|Z| (Ω)"):
                    referencias = dados.attrs.get("impedancias_ohm", (50,))
                    z0 = referencias[-1] if nome == "S22" else referencias[0]
                    rotulo += f" · {z0:g} Ω"
                if complexo:
                    x, y = valores.real, valores.imag
                    raio = max(raio, 1.05 * np.max(np.abs(valores[np.isfinite(valores)])))
                else:
                    x, y = f / 1e6, valores
                indice_cor = CANAIS.index(nome) if nome in CANAIS else k
                cor_traco = self.cores[(indice_cor + n * 2) % len(self.cores)]
                (linha,) = ax.plot(
                    x,
                    y,
                    color=cor_traco,
                    lw=self.espessura,
                    label=rotulo,
                    linestyle=("-", "--", "-.", ":")[n % 4],
                    marker="." if self.pontos.get() or len(f) == 1 else None,
                    markersize=4,
                )
                linhas.append(linha)
                self.tracos[linha] = (f, x, y)
                if complexo:
                    freq_cursor[linha] = f
                if self.extremos.get() and not complexo:
                    for idx in {np.nanargmin(y), np.nanargmax(y)}:
                        ax.plot(x[idx], y[idx], "o", color=cor_traco, ms=5)
                        ax.annotate(
                            f"{y[idx]:.4g}",
                            (x[idx], y[idx]),
                            xytext=(4, 3),
                            textcoords="offset points",
                            color=cor_traco,
                            fontsize=8,
                        )
                if self.mostrar_marcas.get():
                    for j, alvo in enumerate(self.marcas, 1):
                        if not f[0] <= alvo <= f[-1]:
                            continue
                        idx = int(np.argmin(abs(f - alvo)))
                        if not np.isfinite(valores[idx]):
                            continue
                        ax.plot(x[idx], y[idx], "D", ms=5, mec="white", color=cor_traco)
                        ax.annotate(
                            f"M{j}",
                            (x[idx], y[idx]),
                            xytext=(5, 5),
                            textcoords="offset points",
                            fontsize=8,
                            color=cor,
                            annotation_clip=True,
                        )
        if self.reter.get() and formato == MAG and self.dados is not None:
            for canal in canais:
                if canal in self._picos:
                    f = self.dados["freq_Hz"].to_numpy(float)
                    pico = self._picos[canal]
                    (linha,) = ax.plot(
                        f / 1e6,
                        pico,
                        linestyle=":",
                        linewidth=1.3,
                        color=self.cores[CANAIS.index(canal)],
                        label=f"Pico {canal}",
                    )
                    linhas.append(linha)
                    self.tracos[linha] = (f, f / 1e6, pico)
        if complexo:
            ax.set(xlim=(-raio, raio), ylim=(-raio, raio))
        if linhas and self.legenda.get():
            ax.legend(
                handles=linhas,
                loc="upper right",
                fontsize=8,
                labelcolor=cor,
                facecolor=self.tema["fig_fundo"],
                edgecolor=self.tema["borda"],
            )
        if not linhas:
            aviso = (
                "Abra uma medição ou conecte o LiteVNA."
                if not self.aplicados
                else "Sem amostras válidas para este formato e seleção."
            )
            ax.text(
                0.5,
                0.5,
                aviso,
                transform=ax.transAxes,
                ha="center",
                va="center",
                color=self.tema["suave"],
                wrap=True,
            )
        self.cursores.append(
            CursorCurvas(
                self._canvas,
                ax,
                curvas=linhas,
                frequencias=freq_cursor,
                formatar_x=lambda x: f"Re {x:.6g}" if complexo else f"{x:.10g} MHz",
                formatar_y=lambda y: f"Im {y:.6g}" if complexo else f"{y:.7g} {self._unidade(formato)}",
            )
        )

    @staticmethod
    def _unidade(formato):
        return next((u for u in ("dB", "°", "Ω", "ns", "mS", "pF", "nH") if u in formato), "")

    def _clicar(self, ev):
        if ev.inaxes is None or self._barra.mode:
            return
        if ev.button == 1 and ev.dblclick:
            cursor = self.cursores[self.figura.axes.index(ev.inaxes)]
            freq = cursor.frequencia_proxima(ev)
            if freq is not None:
                self._marcar(freq)
        elif ev.button == 3 and self.marcas:
            distancia, indice = 15**2, None
            for linha, (f, x, y) in self.tracos.items():
                if linha.axes != ev.inaxes:
                    continue
                for i, alvo in enumerate(self.marcas):
                    k = np.argmin(abs(f - alvo))
                    px, py = ev.inaxes.transData.transform((x[k], y[k]))
                    d = (px - ev.x) ** 2 + (py - ev.y) ** 2
                    if d < distancia:
                        distancia, indice = d, i
            if indice is not None:
                self.marcador.current(indice)
                self._remover()

    def _zoom(self, ev):
        ax = ev.inaxes
        if ax is None or ev.xdata is None or ev.ydata is None:
            return
        self._barra.push_current()
        fator = 0.8 if ev.button == "up" else 1.25
        for centro, limites, alterar in (
            (ev.xdata, ax.get_xlim(), ax.set_xlim),
            (ev.ydata, ax.get_ylim(), ax.set_ylim),
        ):
            alterar(*(centro + (p - centro) * fator for p in limites))
        self._barra.push_current()
        self._canvas.draw_idle()

    def _marcar(self, hz):
        if not self.aplicados:
            return
        grades = [d["freq_Hz"].to_numpy(float) for _, d in self.aplicados]
        candidatas = [f[np.argmin(abs(f - hz))] for f in grades if f[0] <= hz <= f[-1]]
        if not candidatas:
            self._aviso("Escolha uma frequência dentro da faixa visível.")
            return
        freq = min(candidatas, key=lambda f: abs(f - hz))
        if freq not in self.marcas:
            self.marcas.append(freq)
        self._atualizar(manter_zoom=True)
        self.marcador.current(self.marcas.index(freq))
        self._ler_marca()

    def _adicionar(self):
        try:
            self._marcar(_numero(self.freq.get(), "frequência") * 1e6)
        except ValueError as erro:
            self._aviso(erro)

    def _extremo(self, maximo):
        if self.dados is None:
            return
        dados = self.aplicados[0][1]
        db = dados[self.alvo.get() + "_dB"].to_numpy()
        idx = np.nanargmax(db) if maximo else np.nanargmin(db)
        self._marcar(dados["freq_Hz"].iloc[idx])

    def _atualizar_marcas(self):
        i = self.marcador.current()
        self.marcador.configure(values=[f"M{k} · {f / 1e6:.10g} MHz" for k, f in enumerate(self.marcas, 1)])
        if self.marcas:
            self.marcador.current(i if 0 <= i < len(self.marcas) else len(self.marcas) - 1)
            self._ler_marca()
        else:
            self.marcador.set("")
            if not self.aplicados:
                self._aviso("Escolha uma captura ou abra um arquivo CSV, S1P ou S2P.")
            elif self.dados is not None and "S11_dB" in self.dados and "S11_ang_deg" not in self.dados:
                self._aviso("Curva de magnitude sem fase. Filtros vetoriais indisponíveis para S11.")
            elif self.ajustes != Ajustes():
                self._aviso("Processamento ativo. Marque Incluir filtros e ajustes se desejar exportar a curva processada.")
            elif self._formato.get().startswith("Perda do cabo"):
                self._aviso(
                    "Estimativa de ida −S11/2. Use uma terminação OPEN ou SHORT e calibre antes do cabo."
                )
            else:
                self._aviso(" · ".join(prefixo or self.nome for prefixo, _ in self.aplicados))

    def _ler_marca(self, _evento=None):
        i = self.marcador.current()
        if i < 0:
            return
        hz = self.marcas[i]
        self.freq.set(f"{hz / 1e6:.12g}")
        textos = [f"M{i + 1}  {hz / 1e6:.10g} MHz"]
        if i:
            textos.append(f"ΔM1 {(hz - self.marcas[0]) / 1e6:+.8g} MHz")
        for linha, (f, x, y) in self.tracos.items():
            if linha.axes is not self._eixo or not f[0] <= hz <= f[-1]:
                continue
            k = np.argmin(abs(f - hz))
            valor = (
                f"{x[k]:.5g}{y[k]:+.5g}j"
                if self._formato.get() in COMPLEXOS
                else f"{y[k]:.6g} {self._unidade(self._formato.get())}"
            )
            freq_amostra = "" if f[k] == hz else f" em {f[k] / 1e6:.9g} MHz"
            textos.append(f"{linha.get_label()}  {valor}{freq_amostra}")
            if len(textos) >= 6:
                break
        if self.ajustes != Ajustes():
            textos.append("processado")
        self._aviso("   ·   ".join(textos))

    def _remover(self):
        if self.marcador.current() >= 0:
            self.marcas.pop(self.marcador.current())
            self._atualizar(manter_zoom=True)

    def _limpar(self):
        self.marcas.clear()
        self._atualizar(manter_zoom=True)

    def _usar_marca(self, tipo):
        if self.marcador.current() >= 0:
            self.aba.usar_frequencia(tipo, self.marcas[self.marcador.current()])
        else:
            self._aviso("Selecione um marcador para ajustar a varredura.")

    def _tabela(self):
        if not self.marcas:
            self._aviso("Fixe um marcador com duplo clique ou informe a frequência em MHz.")
            return
        linhas = []
        for rotulo, tabela in self.aplicados:
            f = tabela["freq_Hz"].to_numpy()
            for canal in CANAIS:
                if canal + "_dB" not in tabela:
                    continue
                db = tabela[canal + "_dB"].to_numpy()
                fase = (
                    tabela[canal + "_ang_deg"].to_numpy()
                    if canal + "_ang_deg" in tabela
                    else np.full(len(f), np.nan)
                )
                ref = np.argmin(abs(f - self.marcas[0])) if f[0] <= self.marcas[0] <= f[-1] else None
                for j, hz in enumerate(self.marcas, 1):
                    if not f[0] <= hz <= f[-1]:
                        continue
                    k = np.argmin(abs(f - hz))
                    delta = (
                        (None, None, None)
                        if ref is None
                        else ((f[k] - f[ref]) / 1e6, db[k] - db[ref], (fase[k] - fase[ref] + 180) % 360 - 180)
                    )
                    linhas.append((rotulo or self.nome, canal, f"M{j}", f[k] / 1e6, db[k], fase[k], *delta))
        cols = ("Origem", "Canal", "Marca", "MHz", "dB", "Fase (°)", "Δ MHz", "Δ dB", "Δ fase (°)")
        if not linhas:
            self._aviso("Nenhuma medição disponível para estes marcadores.")
            return
        janela = tk.Toplevel(self)
        janela.title("Marcadores · diferenças em relação a M1")
        tabela = ttk.Treeview(janela, columns=cols, show="headings", height=12)
        for nome in cols:
            tabela.heading(nome, text=nome)
            tabela.column(nome, width=170 if nome == "Origem" else 94, anchor="w")
        for linha in linhas:
            tabela.insert(
                "",
                "end",
                values=[f"{v:.9g}" if isinstance(v, (float, np.floating)) else v or "—" for v in linha],
            )
        rolagem = ttk.Scrollbar(janela, orient="vertical", command=tabela.yview)
        tabela.configure(yscrollcommand=rolagem.set)
        rolagem.pack(side="right", fill="y")
        tabela.pack(fill="both", expand=True)
        ttk.Button(
            janela,
            text="Salvar tabela CSV…",
            command=lambda: self._salvar_tabela(pd.DataFrame(linhas, columns=cols)),
        ).pack(anchor="w", pady=5)

    def _ler_slot(self, _evento=None):
        self.rotulo_memoria.set(self.memorias.get(self.slot.get(), ("", None))[0])

    def _guardar(self, dados=None, nome=None):
        slot = self.slot.get()
        if dados is None:
            dados, nome = self.dados, self.rotulo_memoria.get().strip() or self.nome
        if dados is None:
            self._aviso("Abra ou capture uma curva para guardar.")
            return
        if slot in self.memorias and not messagebox.askyesno(
            "Memória", f"Substituir o traço de {slot}?", parent=self
        ):
            return
        self.memorias[slot] = nome, dados.copy()
        self.ativas[slot].set(True)
        self._ler_slot()
        self._atualizar()

    def _memoria_arquivo(self):
        caminho = filedialog.askopenfilename(parent=self, filetypes=[("Medições", "*.s1p *.s2p *.csv")])
        if caminho:
            try:
                dados = abrir_medicao(caminho)
                self._guardar(dados, Path(caminho).name)
            except (ValueError, OSError) as erro:
                self._aviso(erro)

    def _renomear(self):
        slot = self.slot.get()
        nome = self.rotulo_memoria.get().strip()
        if slot in self.memorias and nome:
            self.memorias[slot] = nome, self.memorias[slot][1]
            self._atualizar(manter_zoom=True)

    def _usar_faixa(self):
        slot = self.slot.get()
        if slot in self.memorias:
            self.aba.usar_faixa(self.memorias[slot][1])
        else:
            self._aviso("Selecione uma memória com dados.")

    def _apagar(self):
        self.memorias.pop(self.slot.get(), None)
        self.ativas[self.slot.get()].set(False)
        self._ler_slot()
        self._atualizar()

    def _rever(self):
        if self.history.current() >= 0 and self.aba.livre():
            nome, dados = self.historico[self.history.current()]
            self.aba._mostrar_dados(dados, nome, "Histórico")
            self.aba._atualizar_botoes()

    def _limpar_historico(self):
        self.historico.clear()
        self.history.configure(values=())
        self.history.set("")

    def _reiniciar_picos(self):
        self._picos.clear()
        self._atualizar()

    def _comparar(self):
        chave = self.slot.get()
        if self.dados is None or chave not in self.memorias:
            self._aviso("Guarde a referência na memória escolhida e abra a curva a comparar.")
            return
        nome, referencia = self.memorias[chave]
        try:
            tabela = diferencas(self.dados, referencia)
        except ValueError as erro:
            self._aviso(erro)
            return
        janela = tk.Toplevel(self)
        janela.title(f"Diferença · {self.nome} em relação a {chave} {nome}")
        janela.geometry("940x680")
        comandos = ttk.Frame(janela, padding=8)
        comandos.pack(fill="x")
        self._botao(comandos, "Exportar diferenças CSV…", lambda: self._salvar_tabela(tabela))
        ttk.Label(
            comandos, text=f"{len(tabela)} frequências coincidentes · curvas originais · atual / {chave}"
        ).pack(side="left", padx=8)
        self._grafico_comparacao(janela, tabela)

    def _grafico_comparacao(self, janela, tabela):
        fig = Figure(figsize=(8, 6), dpi=100, facecolor=self.tema["fig_fundo"], layout="constrained")
        canvas = FigureCanvasTkAgg(fig, master=janela)
        barra = barra_grafico(NavigationToolbar2Tk(canvas, janela, pack_toolbar=False))
        barra.pack(side="bottom", fill="x")
        canvas.get_tk_widget().pack(fill="both", expand=True)
        janela.cursores = []
        for i, (sufixo, ylabel) in enumerate((("_dB", "Δ magnitude (dB)"), ("_graus", "Δ fase (°)"))):
            eixo = fig.add_subplot(2, 1, i + 1, facecolor=self.tema["eixos_fundo"])
            eixo.tick_params(colors=self.tema["suave"])
            eixo.set_xlabel("Frequência (MHz)", color=self.tema["texto"])
            eixo.set_ylabel(ylabel, color=self.tema["texto"])
            eixo.grid(True, color=self.tema["acento_2"])
            for j, c in enumerate(CANAIS):
                campo = "delta_" + c + sufixo
                if campo in tabela:
                    eixo.plot(
                        tabela["freq_Hz"] / 1e6,
                        tabela[campo],
                        color=self.cores[j],
                        label=c,
                        marker="." if len(tabela) == 1 else None,
                    )
            if eixo.lines:
                eixo.legend(facecolor=self.tema["fig_fundo"], labelcolor=self.tema["texto"])
            janela.cursores.append(CursorCurvas(canvas, eixo, formatar_x=lambda x: f"{x:.9g} MHz", fixar=True))
        canvas.draw_idle()

    def _aplicar(self):
        try:
            self.ajustes = Ajustes(
                int(self.mediana.get()),
                int(self.media.get()),
                _numero(self.atraso.get(), "atraso"),
                _numero(self.offset.get(), "offset"),
            )
        except ValueError as erro:
            self._aviso(f"Ajuste inválido. {erro}")
            return
        self._reiniciar_picos()

    def _restaurar(self):
        for var, valor in ((self.mediana, "1"), (self.media, "1"), (self.atraso, "0"), (self.offset, "0")):
            var.set(valor)
        self._aplicar()

    def _salvar_tabela(self, tabela):
        destino = filedialog.asksaveasfilename(
            parent=self, defaultextension=".csv", filetypes=[("CSV", "*.csv")]
        )
        if destino:
            try:
                with _escrita_atomica(Path(destino), "utf-8-sig") as arquivo:
                    tabela.to_csv(arquivo, index=False, float_format="%.16g")
                self._aviso(f"Tabela salva em {destino}")
            except (OSError, ValueError) as erro:
                self._aviso(erro)

    def _csv(self):
        if not self.tracos:
            self._aviso("Selecione um gráfico com dados.")
            return
        partes = []
        for linha, (f, x, y) in self.tracos.items():
            formato = self.formatos[self.figura.axes.index(linha.axes)].get()
            bloco = pd.DataFrame(
                {"frequencia_Hz": f, "formato": formato, "traco": linha.get_label(), "valor": y}
            )
            if formato in COMPLEXOS:
                bloco["real"] = x
                bloco.rename(columns={"valor": "imaginario"}, inplace=True)
            partes.append(bloco)
        self._salvar_tabela(pd.concat(partes, ignore_index=True))

    def _tempo(self):
        if self.aplicados:
            abrir_tempo(self, self.aplicados[0][1], self.tema)
        else:
            self._aviso("Abra uma captura com magnitude e fase.")

    def _banda(self, canal):
        if not self.aplicados or canal + "_dB" not in self.aplicados[0][1]:
            self._aviso(f"Selecione uma medição de {canal}.")
            return
        dados = self.aplicados[0][1]
        if dados.attrs.get("normalizacao_s11"):
            self._aviso("Para calcular a banda de casamento, exiba o S11 absoluto.")
            return
        f = dados["freq_Hz"].to_numpy()
        db = dados[canal + "_dB"].to_numpy()
        try:
            nivel = _numero(self.limite.get(), "nível") if canal == "S11" else np.max(db) - 3
            pico, a, b = largura(f, db, nivel, canal == "S11")
        except ValueError as erro:
            self._aviso(erro)
            return
        self._marcar(f[pico])
        banda = (
            "faixa incompleta, faltam cruzamentos"
            if a is None or b is None
            else (f"{a / 1e6:.7g} a {b / 1e6:.7g} MHz · largura {(b - a) / 1e6:.7g} MHz")
        )
        self._aviso(f"{canal}  {db[pico]:.4g} dB em {f[pico] / 1e6:.8g} MHz   ·   a {nivel:.4g} dB, {banda}.")

    def _casamento(self):
        if not self.aplicados:
            return
        tabela = self.aplicados[0][1]
        if tabela.attrs.get("normalizacao_s11") or "S11_ang_deg" not in tabela:
            self._aviso("O casamento LC exige S11 absoluto com fase.")
            return
        f = tabela["freq_Hz"].to_numpy()
        hz = self.marcas[self.marcador.current()] if self.marcas else f[np.argmin(tabela["S11_dB"].to_numpy())]
        if not f[0] <= hz <= f[-1]:
            self._aviso("Selecione um marcador na faixa da medição atual.")
            return
        idx = np.argmin(abs(f - hz))
        try:
            texto = casamento(tabela, idx)
        except ValueError as erro:
            self._aviso(erro)
            return
        messagebox.showinfo(
            "Casamento LC ideal", f"{f[idx] / 1e6:.10g} MHz · da fonte para a carga\n\n{texto}", parent=self
        )

    def _vales(self):
        if not self.aplicados:
            return
        dados = self.aplicados[0][1]
        if "S11_dB" not in dados or dados.attrs.get("normalizacao_s11"):
            self._aviso("Use uma medição absoluta de S11 do cabo.")
            return
        vf = simpledialog.askfloat(
            "Diagnóstico do cabo",
            "Fator de velocidade v/c do cabo",
            initialvalue=0.66,
            minvalue=0.01,
            maxvalue=1,
            parent=self,
        )
        if vf is None:
            return
        db = dados["S11_dB"].to_numpy()
        f = dados["freq_Hz"].to_numpy()
        vales = np.flatnonzero((db[1:-1] < db[:-2]) & (db[1:-1] <= db[2:])) + 1
        idx = int(np.argmin(db))
        texto = f"Mínimo de {db[idx]:.3f} dB em {f[idx] / 1e6:.6g} MHz.\n"
        validos = []
        for a, k, b in zip([0, *vales[:-1]], vales, [*vales[1:], len(db) - 1]):
            if min(np.max(db[a : k + 1]), np.max(db[k : b + 1])) - db[k] >= 2:
                validos.append(k)
        if len(validos) >= 4:
            dif = np.diff(f[validos])
            df = np.median(dif)
            if df > 0 and np.all(abs(dif - df) < 0.2 * df):
                texto += (
                    f"{len(validos)} vales de pelo menos 2 dB. Espaçamento mediano {df / 1e6:.5g} MHz.\n"
                    f"Se houver um eco dominante, atraso ≈ {1e9 / df:.4g} ns e separação ≈ "
                    f"{299792458 * vf / (2 * df):.4g} m (v/c = {vf:g}).\n"
                )
            else:
                texto += "Espaçamento irregular. Use a vista TDR para separar os ecos.\n"
        else:
            texto += "Poucos vales proeminentes para estimar periodicidade.\n"
        texto += "\nCompare OPEN, SHORT e carga na mesma faixa. Um vale da referência pode produzir um pico no S11 relativo."
        messagebox.showinfo("Cabo · análise indicativa", texto, parent=self)

    def _estilo(self):
        from tkinter.colorchooser import askcolor

        janela = tk.Toplevel(self)
        janela.title("Escalas e aparência")
        corpo = ttk.Frame(janela, padding=12)
        corpo.pack(fill="both", expand=True)
        controles = ttk.Frame(corpo)
        controles.pack(fill="x")
        titulo = self._campo(controles, "Título", self.titulo.get(), 26)
        largura_linha = self._campo(controles, "Linha (pt)", str(self.espessura), 5)
        opcoes = ttk.Frame(corpo)
        opcoes.pack(fill="x", pady=8)
        for nome, var in (
            ("Grade", self.grade),
            ("Legenda", self.legenda),
            ("Pontos", self.pontos),
            ("Extremos", self.extremos),
        ):
            ttk.Checkbutton(opcoes, text=nome, variable=var, command=self._atualizar).pack(side="left", padx=3)
        cores = ttk.Frame(corpo)
        cores.pack(fill="x")

        def escolher(i):
            cor = askcolor(self.cores[i], parent=janela)[1]
            if cor:
                self.cores[i] = cor
                self._atualizar(manter_zoom=True)

        for i, nome in enumerate(CANAIS):
            self._botao(cores, "Cor " + nome, lambda i=i: escolher(i))
        ttk.Label(corpo, text="Deixe o par de limites em branco para usar a escala automática.").pack(
            anchor="w", pady=(12, 4)
        )
        entradas = {}
        for i in range(len(self.figura.axes)):
            linha = ttk.Frame(corpo)
            linha.pack(fill="x", pady=3)
            chave = i, self.formatos[i].get()
            ttk.Label(linha, text=f"G{i + 1}").pack(side="left", padx=(0, 5))
            pares = self.escalas.get(chave, (None, None))
            campos = []
            for eixo, par in zip(("X", "Y"), pares):
                for nome, valor in zip(("mín.", "máx."), par or ("", "")):
                    campos.append(self._campo(linha, eixo + " " + nome, str(valor), 9))
            entradas[chave] = campos
        aviso = ttk.Label(corpo, text="")
        aviso.pack(anchor="w")

        def aplicar():
            try:
                esp = _numero(largura_linha.get(), "espessura")
                if not 0.25 <= esp <= 8:
                    raise ValueError("Use uma largura de 0,25 a 8 pontos.")
                novas = {}
                for chave, campos in entradas.items():
                    pares = []
                    for a, b in (campos[:2], campos[2:]):
                        par = None
                        if a.get().strip() or b.get().strip():
                            par = (_numero(a.get(), "mínimo"), _numero(b.get(), "máximo"))
                            if par[0] >= par[1]:
                                raise ValueError("O mínimo precisa ser menor que o máximo.")
                        pares.append(par)
                    novas[chave] = pares
            except ValueError as erro:
                aviso.configure(text=str(erro))
                return
            self.titulo.set(titulo.get())
            self.espessura = esp
            self.escalas.update(novas)
            self._atualizar()
            janela.destroy()

        self._botao(corpo, "Aplicar", aplicar)
        self._botao(corpo, "Automático", lambda: (self.escalas.clear(), self._atualizar(), janela.destroy()))
        janela.transient(self.winfo_toplevel())
        janela.grab_set()

    def _png(self):
        destino = filedialog.asksaveasfilename(
            parent=self, defaultextension=".png", filetypes=[("PNG", "*.png")]
        )
        if destino:
            try:
                with _escrita_atomica(Path(destino), "utf-8") as arquivo:
                    self.figura.savefig(arquivo.buffer, format="png", dpi=180)
                self._aviso(f"Imagem salva em {Path(destino).name}.")
            except (OSError, ValueError) as erro:
                self._aviso(erro)

    def _copiar(self):
        try:
            _copiar_figura(self.figura)
            self._aviso("Gráfico copiado para a área de transferência.")
        except (OSError, AttributeError, ValueError) as erro:
            self._aviso(erro)

    def _ampliar(self):
        if not self.aplicados:
            self._aviso("Selecione uma medição.")
            return
        janela = tk.Toplevel(self)
        janela.title("Análise · " + self.nome)
        janela.geometry("1100x760")
        painel = PreviaVNA(janela, self.tema, self.aba)
        painel.pack(fill="both", expand=True, padx=10, pady=10)
        painel.layout.current(self.layout.current())
        for origem, destino in zip(self.formatos, painel.formatos):
            destino.set(origem.get())
        for nome, (var, _) in self._tracos.items():
            painel._tracos[nome][0].set(var.get())
        painel.memorias = self.memorias.copy()
        for chave, var in self.ativas.items():
            painel.ativas[chave].set(var.get())
        painel.dados, painel.nome = self.dados, self.nome
        painel.marcas = list(self.marcas)
        painel.ajustes = self.ajustes
        for nome in (
            "mediana",
            "media",
            "atraso",
            "offset",
            "grade",
            "legenda",
            "pontos",
            "titulo",
            "extremos",
        ):
            getattr(painel, nome).set(getattr(self, nome).get())
        painel.cores = self.cores.copy()
        painel.espessura = self.espessura
        painel.escalas = self.escalas.copy()
        painel._atualizar()
