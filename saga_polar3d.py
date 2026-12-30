"""Visualizador esférico de amostras de radiação do SAGA."""

from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from matplotlib import colormaps
from saga_canvas import CanvasSaga as FigureCanvasTkAgg
from matplotlib.backends.backend_tkagg import NavigationToolbar2Tk
from matplotlib.cm import ScalarMappable
from matplotlib.colors import Normalize
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
import numpy as np
import pandas as pd

from saga_radiacao3d import reconstruir_3d
from saga_visual import barra_grafico


_COLUNAS = ("freq", "fase", "angulo", "ganho")
_MODOS = {
    "Theta / Phi": "theta_phi",
    "Azimute / Elevação": "az_elev",
}


def abrir_diagrama_3d(parent, series, tema):
    """Abre a vista 3D com as séries polares (frequência em Hz)."""
    return _Diagrama3D(parent, series, tema)


def _numero(texto):
    try:
        valor = float(texto.strip().replace(",", "."))
    except ValueError:
        raise ValueError("Preencha os campos com valores numéricos.") from None
    if not np.isfinite(valor):
        raise ValueError("Use valores numéricos finitos.")
    return valor


def _pontos_cartesianos(dados, coordenadas):
    """Posiciona as amostras mesmo quando ainda não há superfície."""
    amostras = dados[["fase", "angulo", "ganho"]].apply(pd.to_numeric, errors="coerce")
    fase, angulo, ganho = amostras.to_numpy(dtype=float).T
    if coordenadas == "az_elev":
        theta = 90 - angulo
    else:
        theta = np.abs(angulo)
        fase = fase + np.where(angulo < 0, 180, 0)
    validos = np.isfinite(fase) & np.isfinite(theta) & np.isfinite(ganho) & (theta >= 0) & (theta <= 180)
    if not validos.any():
        vazio = np.array([])
        return vazio, vazio, vazio, vazio

    phi = np.deg2rad(fase[validos] % 360)
    theta = np.deg2rad(theta[validos])
    ganho = ganho[validos]
    raio = np.power(10.0, (ganho - ganho.max()) / 20.0)
    plano_xy = raio * np.sin(theta)
    return plano_xy * np.cos(phi), plano_xy * np.sin(phi), raio * np.cos(theta), ganho


def _faces(superficie):
    """Desenha somente células com quatro vértices sustentados pelas amostras."""
    xyz = np.stack((superficie.x, superficie.y, superficie.z), axis=-1)
    ganho = np.asarray(superficie.ganho_db)
    vertices = np.stack((xyz[:-1, :-1], xyz[:-1, 1:], xyz[1:, 1:], xyz[1:, :-1]), axis=-2)
    ganhos = np.stack((ganho[:-1, :-1], ganho[:-1, 1:], ganho[1:, 1:], ganho[1:, :-1]), axis=-1)
    validas = superficie.celulas_validas & np.isfinite(vertices).all(axis=(-2, -1)) & np.isfinite(ganhos).all(axis=-1)
    return vertices[validas], ganhos[validas].mean(axis=-1)


class _Diagrama3D(tk.Toplevel):
    def __init__(self, parent, series, tema):
        super().__init__(parent)
        self.title("SAGA — Diagrama de radiação 3D")
        self.transient(parent.winfo_toplevel())
        self.configure(background=tema["fundo"])
        largura = min(1150, int(self.winfo_screenwidth() * 0.9))
        altura = min(760, int(self.winfo_screenheight() * 0.85))
        self.geometry(f"{largura}x{altura}")
        self.minsize(min(720, largura), min(500, altura))

        self._tema = tema
        self._series = list(series)
        if not any(dados.empty for _, dados in self._series):
            self._series.append(("Série manual", pd.DataFrame(columns=_COLUNAS)))
        self._manuais = {}
        self._frequencias = {}
        self._eixos = None

        corpo = ttk.Panedwindow(self, orient="horizontal")
        corpo.pack(fill="both", expand=True, padx=12, pady=12)
        lateral = ttk.Frame(corpo, padding=(0, 0, 8, 0))
        grafico = ttk.Frame(corpo)
        corpo.add(lateral, weight=0)
        corpo.add(grafico, weight=1)
        self._painel_ajustes(lateral)

        self._fig = Figure(facecolor=tema["fig_fundo"], dpi=100)
        self._canvas = FigureCanvasTkAgg(self._fig, master=grafico)
        self._barra = barra_grafico(NavigationToolbar2Tk(self._canvas, grafico, pack_toolbar=False))
        self._barra.pack(side="bottom", fill="x")
        self._canvas.get_tk_widget().pack(fill="both", expand=True)
        self._canvas.mpl_connect("scroll_event", self._zoom)
        self._selecionar_serie()

    def _painel_ajustes(self, lateral):
        """Mantém a leitura visível e permite chegar aos controles em telas baixas."""
        self._status = ttk.Label(lateral, wraplength=304, justify="left", padding=(0, 8, 0, 0))
        self._status.pack(side="bottom", fill="x")
        area = ttk.Frame(lateral)
        area.pack(fill="both", expand=True)
        area.columnconfigure(0, weight=1)
        area.rowconfigure(0, weight=1)
        painel = self._rolagem = tk.Canvas(area, highlightthickness=0, bd=0, height=1,
                                         width=312, background=self._tema["fundo"])
        painel.grid(row=0, column=0, sticky="nsew")
        v = ttk.Scrollbar(area, command=painel.yview)
        h = ttk.Scrollbar(area, orient="horizontal", command=painel.xview)
        v.grid(row=0, column=1, sticky="ns")
        h.grid(row=1, column=0, sticky="ew")
        def mostrar(barra, inicio, fim):
            barra.set(inicio, fim)
            if float(inicio) <= 0 and float(fim) >= 1:
                barra.grid_remove()
            else:
                barra.grid()
        painel.configure(yscrollcommand=lambda a,b: mostrar(v,a,b),
                         xscrollcommand=lambda a,b: mostrar(h,a,b))
        ajustes = ttk.Frame(painel)
        item = painel.create_window(0, 0, anchor="nw", window=ajustes)
        self._montar_ajustes(ajustes)
        def ajustar(_evento=None):
            largura = max(painel.winfo_width(), ajustes.winfo_reqwidth())
            if int(float(painel.itemcget(item, "width"))) != largura:
                painel.itemconfigure(item, width=largura)
            painel.configure(scrollregion=painel.bbox(item))
            self._status.configure(wraplength=max(120, lateral.winfo_width()-12))
        painel.bind("<Configure>", ajustar)
        ajustes.bind("<Configure>", ajustar)
        def rolar(e):
            if not str(e.widget).startswith(str(painel)) or isinstance(e.widget, (ttk.Treeview, ttk.Combobox)):
                return
            passo = -1 if e.num == 4 or e.delta > 0 else 1
            painel.yview_scroll(passo*max(1, abs(e.delta)//120), "units")
            return "break"
        for evento in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind(evento, rolar, add="+")
        def exibir_foco(e):
            if not str(e.widget).startswith(str(ajustes)+"."):
                return
            y = e.widget.winfo_rooty()-painel.winfo_rooty()
            fim = y+e.widget.winfo_height()-painel.winfo_height()
            if y < 0 or fim > 0:
                topo = painel.canvasy(0)+(y if y < 0 else fim)
                painel.yview_moveto(topo/max(1, ajustes.winfo_height()))
        self.bind("<FocusIn>", exibir_foco, add="+")

    def _montar_ajustes(self, ajustes):
        entrada = ttk.LabelFrame(ajustes, text="Dados", padding=6, style="Card.TLabelframe")
        entrada.pack(fill="x", pady=(0, 8))
        entrada.columnconfigure(1, weight=1)
        ttk.Label(entrada, text="Série").grid(row=0, column=0, sticky="w", pady=2)
        self._serie = ttk.Combobox(entrada, state="readonly", values=[nome for nome, _ in self._series], width=22)
        self._serie.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        self._serie.current(0)
        self._serie.bind("<<ComboboxSelected>>", self._selecionar_serie)

        ttk.Label(entrada, text="Frequência (MHz)").grid(row=1, column=0, sticky="w", pady=2)
        self._frequencia = ttk.Combobox(entrada, width=18)
        self._frequencia.grid(row=1, column=1, sticky="ew", padx=(6, 0))
        self._frequencia.bind("<<ComboboxSelected>>", self._plotar)
        self._frequencia.bind("<Return>", self._plotar)

        ttk.Label(entrada, text="Coordenadas").grid(row=2, column=0, sticky="w", pady=2)
        self._modo = ttk.Combobox(entrada, state="readonly", values=tuple(_MODOS), width=20)
        self._modo.grid(row=2, column=1, sticky="ew", padx=(6, 0))
        self._modo.current(0)
        self._modo.bind("<<ComboboxSelected>>", self._selecionar_modo)

        malha = ttk.LabelFrame(ajustes, text="Interpolação", padding=6, style="Card.TLabelframe")
        malha.pack(fill="x", pady=(0, 8))
        ttk.Label(malha, text="Passo (°)").grid(row=0, column=0, sticky="w")
        self._passo = ttk.Combobox(malha, state="readonly", values=(1, 2, 3, 5, 10, 15), width=5)
        self._passo.set("5")
        self._passo.grid(row=0, column=1, padx=(4, 8))
        ttk.Label(malha, text="Vão máx. (°)").grid(row=0, column=2, sticky="w")
        self._lacuna = ttk.Combobox(malha, state="readonly", values=(30, 45, 60, 75, 90, 105, 120), width=5)
        self._lacuna.set("90")
        self._lacuna.grid(row=0, column=3, padx=(4, 0))
        ttk.Button(malha, text="Atualizar 3D", command=self._plotar).grid(row=1, column=0, columnspan=4, sticky="w", pady=(6, 0))

        pontos = ttk.LabelFrame(ajustes, text="Pontos manuais da frequência", padding=6, style="Card.TLabelframe")
        pontos.pack(fill="x", pady=(0, 8))
        for coluna in range(3):
            pontos.columnconfigure(coluna, weight=1)
        self._rotulo_fase = ttk.Label(pontos)
        self._rotulo_fase.grid(row=0, column=0, sticky="w")
        self._rotulo_angulo = ttk.Label(pontos)
        self._rotulo_angulo.grid(row=0, column=1, sticky="w")
        self._rotulo_nivel = ttk.Label(pontos)
        self._rotulo_nivel.grid(row=0, column=2, sticky="w")
        self._ponto = [ttk.Entry(pontos, width=8) for _ in range(3)]
        for coluna, entrada_ponto in enumerate(self._ponto):
            entrada_ponto.grid(row=1, column=coluna, sticky="ew", padx=(0, 4), pady=(2, 4))
            entrada_ponto.bind("<Return>", self._adicionar_ponto)
        ttk.Button(pontos, text="Adicionar ponto", command=self._adicionar_ponto).grid(row=2, column=0, columnspan=2, sticky="w")
        self._lista = ttk.Treeview(pontos, columns=("fase", "angulo", "ganho"), show="headings", height=3)
        self._lista.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(6, 4))
        rolagem = ttk.Scrollbar(pontos, orient="vertical", command=self._lista.yview)
        rolagem.grid(row=3, column=3, sticky="ns")
        self._lista.configure(yscrollcommand=rolagem.set)
        for nome in ("fase", "angulo", "ganho"):
            self._lista.column(nome, width=75, minwidth=42, anchor="e")
        ttk.Button(pontos, text="Remover selecionados", command=self._remover_pontos).grid(row=4, column=0, columnspan=3, sticky="w")

        ttk.Button(ajustes, text="Exportar amostras CSV…", command=self._exportar_amostras).pack(anchor="w")

    def _coordenadas(self):
        return _MODOS[self._modo.get()]

    def _nivel_s21(self):
        return self._series[self._serie.current()][1].attrs.get("grandeza") == "S21_dB_relativo"

    def _chave(self):
        return self._serie.current(), self._coordenadas()

    def _frequencia_hz(self):
        entrada = self._frequencia.get().strip()
        if entrada in self._frequencias:
            return self._frequencias[entrada]
        try:
            freq = float(Decimal(entrada.replace(",", ".")) * 1_000_000)
        except (InvalidOperation, ValueError, OverflowError):
            raise ValueError("Informe uma frequência positiva em MHz.") from None
        if freq <= 0 or not np.isfinite(freq):
            raise ValueError("Informe uma frequência positiva em MHz.")
        return freq

    def _dados(self):
        dados = self._series[self._serie.current()][1]
        manuais = self._manuais.get(self._chave(), ())
        if not manuais:
            return dados
        pontos = pd.DataFrame(manuais, columns=_COLUNAS)
        return pd.concat([dados, pontos], ignore_index=True) if not dados.empty else pontos

    def _atualizar_frequencias(self, antiga=None):
        freq = pd.to_numeric(self._dados()["freq"], errors="coerce").to_numpy(dtype=float, na_value=np.nan)
        freq = np.unique(freq[np.isfinite(freq) & (freq > 0)])
        self._frequencias = {f"{item / 1e6:.15g}": item for item in freq}
        self._frequencia.configure(values=tuple(self._frequencias))
        escolha = next((texto for texto, valor in self._frequencias.items() if valor == antiga), None)
        self._frequencia.set(escolha or (f"{antiga / 1e6:.15g}" if antiga is not None else next(iter(self._frequencias), "")))

    def _selecionar_serie(self, _evento=None):
        modalidade = self._series[self._serie.current()][1].attrs.get("coordenadas")
        self._modo.current(1 if modalidade in ("az_el", "az_elev") else 0)
        self._modo.configure(state="disabled" if modalidade in ("theta_phi", "az_el", "az_elev") else "readonly")
        self._atualizar_frequencias()
        self._selecionar_modo()

    def _selecionar_modo(self, _evento=None):
        try:
            freq = self._frequencia_hz()
        except ValueError:
            freq = None
        az_elev = self._coordenadas() == "az_elev"
        fase, angulo = ("Azimute (°)", "Elevação (°)") if az_elev else ("Phi (°)", "Theta (°)")
        self._rotulo_fase.configure(text=fase)
        self._rotulo_angulo.configure(text=angulo)
        nivel = "S21 (dB)" if self._nivel_s21() else "Ganho (dB)"
        self._rotulo_nivel.configure(text=nivel)
        self._lista.heading("fase", text=fase)
        self._lista.heading("angulo", text=angulo)
        self._lista.heading("ganho", text=nivel)
        self._atualizar_frequencias(freq)
        self._plotar()

    def _atualizar_pontos(self, freq):
        self._lista.delete(*self._lista.get_children())
        for indice, (f, fase, angulo, ganho) in enumerate(self._manuais.get(self._chave(), ())):
            if f == freq:
                self._lista.insert("", "end", iid=str(indice), values=tuple(f"{v:g}" for v in (fase, angulo, ganho)))

    def _adicionar_ponto(self, _evento=None):
        try:
            freq = self._frequencia_hz()
            fase, angulo, ganho = (_numero(campo.get()) for campo in self._ponto)
            minimo, maximo = (-90, 90) if self._coordenadas() == "az_elev" else (-180, 180)
            if not minimo <= angulo <= maximo:
                raise ValueError(f"O segundo ângulo deve estar entre {minimo}° e {maximo}°.")
        except ValueError as erro:
            messagebox.showerror("Ponto inválido", str(erro), parent=self)
            return

        self._manuais.setdefault(self._chave(), []).append((freq, fase % 360, angulo, ganho))
        for campo in self._ponto:
            campo.delete(0, "end")
        self._ponto[0].focus_set()
        self._atualizar_frequencias(freq)
        self._plotar()

    def _remover_pontos(self):
        selecionados = self._lista.selection()
        if not selecionados:
            return
        dados = self._manuais[self._chave()]
        freq = dados[int(selecionados[0])][0]
        for indice in sorted(map(int, selecionados), reverse=True):
            del dados[indice]
        self._atualizar_frequencias(freq)
        self._plotar()

    def _montar_eixos(self):
        vista = (self._eixos.elev, self._eixos.azim) if self._eixos is not None else (22, -57)
        self._fig.clear()
        self._barra.update()
        eixos = self._fig.add_subplot(projection="3d", facecolor=self._tema["eixos_fundo"])
        self._eixos = eixos
        eixos.view_init(elev=vista[0], azim=vista[1])
        eixos.set_box_aspect((1, 1, 1))
        eixos.set(xlim=(-1.07, 1.07), ylim=(-1.07, 1.07), zlim=(-1.07, 1.07), xlabel="X", ylabel="Y", zlabel="Z")
        eixos.tick_params(colors=self._tema["suave"], labelsize=8)
        for eixo in (eixos.xaxis, eixos.yaxis, eixos.zaxis):
            eixo.set_major_locator(MaxNLocator(nbins=5, steps=[1, 2, 2.5, 5, 10]))
            eixo.pane.set_facecolor(self._tema["quadro_fundo"])
            eixo.pane.set_edgecolor(self._tema["borda"])
            eixo.label.set_color(self._tema["texto"])
        self._fig.subplots_adjust(left=0.02, right=0.93, bottom=0.04, top=0.94)
        return eixos

    def _plotar(self, _evento=None):
        eixos = self._montar_eixos()
        try:
            freq = self._frequencia_hz()
        except ValueError:
            self._atualizar_pontos(None)
            self._status.configure(text="Informe ou selecione a frequência em MHz.")
            self._canvas.draw_idle()
            return

        self._atualizar_pontos(freq)
        dados = self._dados()
        recorte = dados.loc[pd.to_numeric(dados["freq"], errors="coerce").eq(freq)]
        eixos.set_title(f"{freq / 1e6:.10g} MHz · raio relativo", color=self._tema["texto"])
        try:
            superficie = reconstruir_3d(recorte, coordenadas=self._coordenadas(), passo=float(self._passo.get()),
                                         lacuna_maxima=float(self._lacuna.get()))
        except ValueError as erro:
            x, y, z, ganho = _pontos_cartesianos(recorte, self._coordenadas())
            if ganho.size:
                cores, escala = self._escala_ganho(eixos, ganho)
                eixos.scatter(x, y, z, c=ganho, cmap=cores, norm=escala, s=21, depthshade=False)
            self._status.configure(text=f"{ganho.size} amostra(s) exibida(s).\n{erro}")
            self._canvas.draw_idle()
            return

        faces, ganho_faces = _faces(superficie)
        cores, escala = self._escala_ganho(eixos, superficie.ganho_medido_db)
        if len(faces):
            malha = Poly3DCollection(faces, facecolors=cores(escala(ganho_faces)), edgecolors="none", alpha=0.78)
            eixos.add_collection3d(malha)
        eixos.scatter(superficie.x_medidos, superficie.y_medidos, superficie.z_medidos,
                      c=self._tema["texto"], edgecolors=self._tema["fundo"], s=16, depthshade=False)
        resumo = (f"{superficie.pontos_medidos} pontos amostrados · máximo {superficie.pico_db:.3g} dB\n"
                  f"Superfície interpolada em {superficie.cobertura_percentual:.1f}% da esfera"
                  if len(faces) else "O espaçamento selecionado não gerou células de superfície válidas.")
        self._status.configure(text=f"{resumo}\nPontos claros indicam amostras.\nArraste para girar. Use a roda para ampliar.")
        self._canvas.draw_idle()

    def _escala_ganho(self, eixos, ganho):
        minimo, maximo = float(np.min(ganho)), float(np.max(ganho))
        escala = Normalize(minimo - 0.5 if minimo == maximo else minimo, maximo + 0.5 if minimo == maximo else maximo)
        cores = colormaps["viridis"]
        legenda = self._fig.colorbar(ScalarMappable(norm=escala, cmap=cores), ax=eixos, shrink=0.7, pad=0.04)
        grandeza = "S21 do enlace (dB)" if self._nivel_s21() else "Ganho (dB)"
        legenda.set_label(grandeza, color=self._tema["texto"])
        legenda.ax.tick_params(colors=self._tema["suave"], labelsize=8)
        return cores, escala

    def _zoom(self, evento):
        if evento.inaxes is not self._eixos or not evento.step:
            return
        fatores = 0.85 if evento.step > 0 else 1.18
        for obter, definir in ((self._eixos.get_xlim, self._eixos.set_xlim),
                               (self._eixos.get_ylim, self._eixos.set_ylim),
                               (self._eixos.get_zlim, self._eixos.set_zlim)):
            minimo, maximo = obter()
            centro = (minimo + maximo) / 2
            abertura = (maximo - minimo) * fatores / 2
            definir(centro - abertura, centro + abertura)
        self._canvas.draw_idle()

    def _exportar_amostras(self):
        dados = self._dados()
        if dados.empty:
            messagebox.showinfo("Exportar amostras", "Adicione pontos antes de exportar.", parent=self)
            return
        caminho = filedialog.asksaveasfilename(parent=self, defaultextension=".csv", initialfile="amostras_3d.csv",
                                               filetypes=[("CSV", "*.csv")])
        if not caminho:
            return

        fase, angulo = ("azimuth_deg", "elevation_deg") if self._coordenadas() == "az_elev" else ("phi_deg", "theta_deg")
        saida = dados.loc[:, list(_COLUNAS)].rename(columns={"freq": "freq_Hz", "fase": fase, "angulo": angulo, "ganho": "ganho_dB"})
        if self._nivel_s21():
            saida["grandeza"] = "S21_dB_relativo"
        destino = Path(caminho)
        temporario = None
        try:
            with NamedTemporaryFile(dir=destino.parent, prefix=".saga-", suffix=".tmp", delete=False,
                                    mode="w", newline="", encoding="utf-8") as arquivo:
                temporario = Path(arquivo.name)
                saida.to_csv(arquivo, index=False)
            temporario.replace(destino)
        except OSError as erro:
            messagebox.showerror("Falha ao exportar amostras", str(erro), parent=self)
        finally:
            if temporario is not None:
                temporario.unlink(missing_ok=True)
