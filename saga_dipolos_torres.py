"""Parâmetros da simulação angular, sem carregar as páginas de Projeto."""
import tkinter as tk
from tkinter import filedialog, ttk

from saga_torre_mom import ModeloTorre


class JanelaDipolos(tk.Toplevel):
    def __init__(self, painel):
        super().__init__(painel)
        self.withdraw()
        self.painel = painel
        self.transient(painel.winfo_toplevel())
        self.title("SAGA  ·  Dipolos das torres")
        self.bind("<Escape>", lambda _: self.destroy())
        self.campos = {}
        f = ttk.Frame(self, padding=(18, 14))
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Dipolos  ·  Método dos Momentos", font=("Segoe UI",14,"bold")).pack(anchor="w")
        ttk.Label(f, text="Dois fios finos perfeitamente condutores em espaço livre   ·   50 Ω",
                  foreground="#A7B4B8").pack(anchor="w", pady=(0, 9))

        def linha():
            caixa = ttk.Frame(f)
            caixa.pack(fill="x", pady=(0, 9))
            return caixa

        def campo(pai, col, nome, k):
            pai.columnconfigure(col, weight=1, uniform="campos")
            ttk.Label(pai, text=nome).grid(row=0, column=col, sticky="w", padx=4)
            var = self.campos[k] = tk.StringVar(self)
            w = ttk.Entry(pai, textvariable=var, style="White.TEntry", width=13)
            w.grid(row=1, column=col, sticky="ew", padx=4, pady=(3, 0))
            var.trace_add("write", self._validar)
            return w

        fios = linha()
        for i, (k, titulo, cor) in enumerate((("a","Torre A   ·   TX","#58D5AF"),
                                              ("b","Torre B   ·   RX","#FFB963"))):
            fios.columnconfigure(i, weight=1, uniform="fios")
            grupo = ttk.Frame(fios)
            grupo.grid(row=0, column=i, padx=(0,8) if not i else (8,0), sticky="ew")
            tk.Frame(grupo, height=2, bg=cor).pack(fill="x")
            ttk.Label(grupo, text=titulo, foreground=cor,
                      font=("Segoe UI",11,"bold")).pack(anchor="w", pady=(4,2))
            dados = ttk.Frame(grupo)
            dados.pack(fill="x")
            w = campo(dados, 0, "Comp. total (mm)", "l"+k)
            if not i:
                primeiro = w
            campo(dados, 1, "Raio (mm)", "r"+k)
        geometria = linha()
        campo(geometria, 0, "Distância entre centros (m)", "d")
        campo(geometria, 1, "Segmentos por fio (par de 6 a 64)", "n")
        faixa = linha()
        campo(faixa, 0, "Início (MHz)", "fi")
        campo(faixa, 1, "Fim (MHz)", "ff")
        campo(faixa, 2, "Pontos (2 a 2001)", "nf")
        copiar = ttk.Button(f, text="Copiar faixa do LiteVNA", command=self._copiar)
        copiar.pack(anchor="w")
        ttk.Label(f, text="Usa os ângulos da varredura. Em 0°, o fio A aponta para +X e o B para −X.",
                  foreground="#A7B4B8", wraplength=555).pack(anchor="w", pady=(9, 3))
        self.aviso = ttk.Label(f, wraplength=560, justify="left", anchor="w")
        self.aviso.pack(fill="x", pady=(0, 10))
        acoes = ttk.Frame(f)
        acoes.pack(fill="x", side="bottom")
        ttk.Button(acoes, text="Abrir JSON…", command=self._abrir).pack(side="left")
        self.gravar = ttk.Button(acoes, text="Salvar JSON…", command=self._salvar)
        self.gravar.pack(side="left", padx=5)
        self.usar = ttk.Button(acoes, text="Usar dipolos", command=self.aplicar, style="BotaoAcento.TButton")
        self.usar.pack(side="right")
        ttk.Button(acoes, text="Cancelar", command=self.destroy).pack(side="right", padx=5)
        if painel.modelo_mom is not None:
            self._preencher(painel.modelo_mom.campos())
        self._validar()
        self.update_idletasks()
        pai = painel.winfo_toplevel()
        x = pai.winfo_rootx() + (pai.winfo_width()-self.winfo_reqwidth())//2
        y = pai.winfo_rooty() + (pai.winfo_height()-self.winfo_reqheight())//2
        self.geometry(f"+{max(0,x)}+{max(0,y)}")
        self.deiconify()
        self.grab_set()
        primeiro.focus_set()

    def _preencher(self, dados):
        for k, valor in dados.items():
            self.campos[k].set(str(valor).removesuffix(".0"))

    def _validar(self, *_):
        dados = {k:v.get().strip() for k,v in self.campos.items()}
        modelo = None
        cor = "#FFB963"
        if not all(dados.values()):
            texto = "Preencha os campos ou abra um arquivo de dipolos do SAGA."
            cor = "#A7B4B8"
        else:
            try:
                modelo, avisos = ModeloTorre.configurar(dados)
                texto = "  ".join(avisos) or "Geometria e faixa válidas para o cálculo."
                if not avisos:
                    cor = "#58D5AF"
            except ValueError as exc:
                texto = str(exc)
        self.aviso.configure(text=texto, foreground=cor)
        for w in (self.usar, self.gravar):
            w.state(["!disabled" if modelo else "disabled"])
        return modelo

    def _copiar(self):
        # Somente os valores dos campos da página. Não há acesso à porta USB.
        try:
            g = self.painel.vna._configurar_varredura()
            if not 2 <= g.pontos <= 2001 or g.inicio_hz >= g.fim_real_hz:
                raise ValueError("Use uma varredura crescente de 2 a 2001 pontos no LiteVNA.")
            self._preencher(dict(fi=g.inicio_hz/1e6, ff=g.fim_real_hz/1e6, nf=g.pontos))
        except ValueError as exc:
            self.aviso.configure(text=str(exc), foreground="#FFB963")

    def _abrir(self):
        path = filedialog.askopenfilename(parent=self, title="Abrir dipolos do SAGA",
                                          filetypes=[("Modelo de dipolos", "*.json")])
        if path:
            try:
                modelo, _ = ModeloTorre.abrir(path)
                self._preencher(modelo.campos())
            except (ValueError, OSError) as exc:
                self.aviso.configure(text=str(exc), foreground="#FFB963")

    def _salvar(self):
        modelo = self._validar()
        if modelo:
            path = filedialog.asksaveasfilename(parent=self, title="Salvar dipolos das torres",
                    defaultextension=".json", initialfile="Dipolos das torres.json",
                    filetypes=[("Modelo de dipolos", "*.json")])
            if path:
                try:
                    modelo.salvar(path)
                except OSError as exc:
                    self.aviso.configure(text=str(exc), foreground="#FFB963")

    def aplicar(self):
        modelo = self._validar()
        if modelo:
            self.painel.modelo_mom = modelo
            self.painel._prever()
            self.destroy()
