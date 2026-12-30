"""Edição conjunta das janelas temporais de S11 e S21."""

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from saga_canvas import CanvasSaga as FigureCanvasTkAgg
from matplotlib.figure import Figure
import numpy as np

from saga_gate import Gate, combinar, grade, ler_janela, perfil, salvar_janela, sinal, sugestao
from saga_litevna import FREQ_MAX_HZ, FREQ_MIN_HZ
from saga_ciclo_tk import AgendaTk


_C = 0.299792458  # m/ns
_DIRETO, _ECO, _FILTRO = "#56dfc1", "#ff997f", "#ffbb55"


def _numero(texto):
    try:
        valor = float(texto.strip().replace(",", "."))
    except ValueError:
        raise ValueError("Confira os campos numéricos. Use ponto ou vírgula decimal.") from None
    if not np.isfinite(valor):
        raise ValueError("Use apenas números finitos.")
    return valor


def abrir_gate(parent, dados, tema, anterior, geometria, aplicar):
    try:
        freq = dados["freq_Hz"].to_numpy(float)
        grade(freq)
        if dados.attrs.get("gate_saga"):
            raise ValueError("Abra os dados originais para alterar o Time Gate.")
        canais = {}
        for canal in ("S21", "S11"):
            if canal + "_dB" in dados:
                canais[canal] = sinal(dados, canal)
        if not canais:
            raise ValueError("Meça S21 ou S11 com magnitude e fase.")
    except (KeyError, ValueError) as erro:
        messagebox.showerror("Time Gate", str(erro), parent=parent)
        return
    return JanelaGate(parent, freq, canais, tema, anterior, geometria, aplicar)


class JanelaGate(tk.Toplevel):
    def __init__(self, parent, freq, canais, tema, anterior, geometria, aplicar):
        super().__init__(parent)
        self._agenda = AgendaTk(self)
        self.title("SAGA   ·   Time Gate   |   Filtragem temporal")
        self.transient(parent.winfo_toplevel())
        self.configure(background=tema["fundo"])
        self.geometry(f"{min(self.winfo_screenwidth()-54, 1240)}x{min(self.winfo_screenheight()-96, 810)}")
        self.minsize(790, 510)
        self.tema, self.freq, self.canais, self.aplicar = tema, freq, canais, aplicar
        self.escala, self.periodo = grade(freq)
        self._arraste = self._faixa = self._previsao = None
        self._edicao = False
        self._itens = []
        self._indice = 0
        self._rascunho = self._adicionando = False
        self._filtro = None
        self.janela = None
        self.canal = tk.StringVar(self, value=next(iter(canais)))
        self.rejeitar = tk.BooleanVar(self)
        self.campos = {}
        self.info = tk.StringVar(self)
        self.alerta = tk.StringVar(self)
        self.leitura = tk.StringVar(self)
        self.resumo = ""
        self.geometria = dict(geometria)
        self.geometria_enlace = getattr(parent, "geometria_enlace", None)
        self.percursos_gate = getattr(parent, "percursos_gate", None)
        self._ecos_sala = ()
        self.nome_eco = "Piso"
        self._interface()
        self._perfil()
        if anterior and all(c in canais for c in anterior.canais):
            try:
                anterior.validar(freq)
            except ValueError:
                self._propor()
                self._avisar("A faixa mudou. Confira a nova janela sugerida em torno do maior pico.")
            else:
                self._usar(anterior)
        else:
            self._propor()
            if anterior:
                self._avisar("O perfil anterior requer outro canal. Revise a nova sugestão antes de aplicar.")
        self.protocol("WM_DELETE_WINDOW", self._fechar)
        self.bind("<Escape>", self._fechar)
        self.grab_set()

    def _interface(self):
        self.columnconfigure(1, weight=1)
        self.rowconfigure(1, weight=1)
        topo = ttk.Frame(self, padding=(14, 9))
        topo.grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Label(topo, text="Time Gate", font=("Segoe UI", 13, "bold"),
                  foreground=self.tema["primaria_escura"]).pack(side="left")
        faixa = (self.freq[-1] - self.freq[0]) / 1e6
        ttk.Label(topo, text=f"{len(self.freq)} pontos    •    Banda {faixa:.6g} MHz    •    "
                  f"1/B ≈ {self.escala:.4g} ns    •    Período {self.periodo:.6g} ns").pack(side="left", padx=18)
        lateral = ttk.Frame(self)
        lateral.grid(row=1, column=0, sticky="nsew", padx=(10, 0))
        rolo = tk.Canvas(lateral, width=319, background=self.tema["fundo"], highlightthickness=0)
        barra = ttk.Scrollbar(lateral, orient="vertical", command=rolo.yview)
        rolo.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        rolo.pack(side="left", fill="both", expand=True)
        painel = ttk.Frame(rolo)
        recorte = rolo.create_window(0, 0, window=painel, anchor="nw")

        def ajustar(_=None):
            largura = max(302, painel.winfo_reqwidth())
            rolo.configure(width=largura)
            rolo.itemconfigure(recorte, width=largura)
            rolo.configure(scrollregion=rolo.bbox("all"))

        painel.bind("<Configure>", ajustar)
        self.bind("<MouseWheel>", lambda e: rolo.yview_scroll(-int(e.delta / 120), "units")
                  if e.widget != self.canvas.get_tk_widget() else None)

        def bloco(titulo):
            card = ttk.LabelFrame(painel, text=titulo, padding=(9, 6), style="Card.TLabelframe")
            card.pack(fill="x", pady=(0, 8), padx=(0, 6))
            return card

        def campo(card, chave, rotulo, valor, geom=False):
            linha = ttk.Frame(card)
            linha.pack(fill="x", pady=2)
            ttk.Label(linha, text=rotulo).pack(side="left")
            var = tk.StringVar(self, value=self.geometria.get(chave, valor) if geom else valor)
            self.campos[chave] = var
            entrada = ttk.Entry(linha, width=12, textvariable=var, style="White.TEntry")
            entrada.pack(side="right", padx=(6, 0))
            var.trace_add("write", lambda *_: self._mudou(geom, chave))
            entrada.bind("<Return>", lambda _: self._calcular() if geom else self._ver())

        def botao(pai, rotulo, fn):
            b = ttk.Button(pai, text=rotulo, style="VNA.TButton", command=fn)
            b.pack(fill="x", pady=(4, 0))
            return b

        origem = bloco("1   ·   Janelas do perfil")
        canais = ttk.Frame(origem)
        canais.pack(fill="x")
        for canal in self.canais:
            ttk.Radiobutton(canais, value=canal, variable=self.canal, command=self._trocar,
                            text=("S21 · Antenas" if canal == "S21" else
                                  "S11 · Cabo")).pack(side="left", padx=(0, 8))
        self.lista = ttk.Combobox(origem, state="readonly", width=28)
        self.lista.pack(fill="x", pady=(6, 4))
        self.lista.bind("<<ComboboxSelected>>", self._escolher)
        acoes = ttk.Frame(origem)
        acoes.pack(fill="x")
        self.nova = ttk.Button(acoes, text="+ Janela", style="VNA.TButton", command=self._nova)
        self.nova.pack(side="left", expand=True, fill="x", padx=(0, 5))
        self.remover = ttk.Button(acoes, text="Remover", style="VNA.TButton", command=self._remover)
        self.remover.pack(side="left", expand=True, fill="x")
        fisica = bloco("2   ·   Calcular pela montagem")
        self.antenas = ttk.Frame(fisica)
        campo(self.antenas, "d", "Distância direta (m)", "", True)
        campo(self.antenas, "tx", "Altura TX (m)", "", True)
        campo(self.antenas, "rx", "Altura RX (m)", "", True)
        if self.geometria_enlace:
            botao(self.antenas, "Usar geometria do Ambiente", self._usar_sala)
        self.cabo = ttk.Frame(fisica)
        campo(self.cabo, "comprimento", "Distância até o alvo (m)", "", True)
        campo(self.cabo, "vf", "Velocidade v/c", "", True)
        self.extra = ttk.Frame(fisica)
        self.extra.pack(fill="x")
        campo(self.extra, "atraso", "Atraso extra (ns)", "0", True)
        botao(fisica, "Calcular janela", self._calcular)
        ttk.Label(fisica, textvariable=self.info, wraplength=268, justify="left",
                  foreground=_DIRETO).pack(fill="x", pady=(5, 1))
        limites = bloco("3   ·   Ajustar a janela")
        modos = ttk.Frame(limites)
        modos.pack(fill="x", pady=(0, 4))
        for opcao, titulo in ((False, "Manter trecho"), (True, "Rejeitar trecho")):
            ttk.Radiobutton(modos, variable=self.rejeitar, value=opcao, text=titulo,
                            command=self._modo).pack(side="left", padx=(0, 9))
        campo(limites, "inicio", "Início (ns)", "")
        campo(limites, "fim", "Fim (ns)", "")
        campo(limites, "borda", "Cada borda (%)", "15")
        ttk.Label(limites, text="0% retangular  ·  1 a 50% cosseno", foreground=self.tema["suave"]).pack(anchor="w")
        botao(limites, "Centralizar no pico do trecho", self._centrar)
        botoes = ttk.Frame(painel)
        botoes.pack(fill="x")
        for texto, fn in (("Abrir perfil…", self._abrir), ("Somar perfil…", lambda: self._abrir(True))):
            ttk.Button(botoes, text=texto, command=fn, style="VNA.TButton").pack(
                side="left", fill="x", expand=True, padx=(0, 6))
        botao(painel, "Salvar perfil…", self._salvar)

        area = ttk.Frame(self, padding=(9, 0, 10, 0))
        area.grid(row=1, column=1, sticky="nsew")
        comandos = ttk.Frame(area)
        comandos.pack(fill="x", pady=(0, 3))
        for texto, fn in (("Focar janela", self._focar), ("Período inteiro", self._inteiro),
                          ("Maior pico", self._pico), ("Como usar", self._ajuda)):
            ttk.Button(comandos, text=texto, command=fn, style="VNA.TButton").pack(side="left", padx=(0, 5))
        self.dica = tk.StringVar(self)
        ttk.Label(area, textvariable=self.dica, wraplength=580).pack(anchor="w")
        ttk.Label(area, textvariable=self.leitura, foreground=self.tema["primaria_escura"]).pack(
            anchor="w", pady=(3, 2))
        self.fig = Figure(figsize=(6, 4), facecolor=self.tema["fig_fundo"], layout="constrained")
        self.canvas = FigureCanvasTkAgg(self.fig, master=area)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.canvas.mpl_connect("figure_leave_event", lambda _: self.leitura.set(self.resumo))
        for nome, fn in (("button_press_event", self._iniciar), ("motion_notify_event", self._mover),
                         ("button_release_event", self._soltar), ("scroll_event", self._zoom)):
            self.canvas.mpl_connect(nome, fn)

        rodape = ttk.Frame(self, padding=(12, 8))
        rodape.grid(row=2, column=0, columnspan=2, sticky="ew")
        rodape.columnconfigure(0, weight=1)
        self.aviso = ttk.Label(rodape, textvariable=self.alerta, wraplength=620, justify="left")
        self.aviso.grid(row=0, column=0, sticky="w")
        ttk.Button(rodape, text="Cancelar", command=self._fechar).grid(row=0, column=1, padx=8)
        self.btn = ttk.Button(rodape, text="Aplicar na Análise", command=self._aplicar, style="BotaoAcento.TButton")
        self.btn.grid(row=0, column=2)
        rodape.bind("<Configure>", lambda e: self.aviso.configure(wraplength=max(250, e.width - 340)))

    def _perfil(self):
        canal = self.canal.get()
        self.z = self.canais[canal]
        self.t, self.db = perfil(self.freq, self.z)
        self._previsao = None
        self._ecos_sala = ()
        self.antenas.pack_forget()
        self.cabo.pack_forget()
        bloco = self.antenas if canal == "S21" else self.cabo
        bloco.pack(fill="x", before=self.extra)
        self.info.set("Informe a distância e as duas alturas. Use atraso zero se os cabos já estão compensados."
                      if canal == "S21" else "O cálculo considera ida e volta. Para o ar, use v/c = 1.")

    def _propor(self):
        # Trocar de canal sem editar a sugestão não cria um filtro extra.
        self._indice = len(self._itens)
        self._pico()
        self._rascunho = True

    def _trocar(self):
        destino = self.canal.get()
        if self._itens:
            origem = self._itens[self._indice].canal
            if destino == origem:
                return
            self.canal.set(origem)
            if not self._ver():
                return
            if self._rascunho:
                self._itens.pop(self._indice)
        self._armar(False)
        for indice, g in enumerate(self._itens):
            if g.canal == destino:
                self._selecionar(indice)
                return
        self.canal.set(destino)
        self._perfil()
        self._propor()

    def _escolher(self, _evento=None):
        indice = self.lista.current()
        if indice >= 0 and indice != self._indice:
            if not self._ver():
                self.lista.current(self._indice)
                return
            if self._rascunho:
                self._itens.pop(self._indice)  # Uma sugestão nova ocupa o último lugar.
            self._selecionar(indice)

    def _selecionar(self, indice):
        self._armar(False)
        self._indice = indice
        g = self._itens[indice]
        self.canal.set(g.canal)
        self._perfil()
        self.info.set("Janela fixa. Recalcule pela montagem apenas se quiser reposicionar o trecho.")
        self.rejeitar.set(g.rejeitar)
        self._edicao = True
        self.campos["borda"].set(f"{g.borda*100:.15g}")
        self._edicao = False
        self._definir(g.inicio_ns, g.fim_ns, True)

    def _atualizar_lista(self):
        itens = []
        for i, g in enumerate(self._itens, start=1):
            acao = "Retirar" if g.rejeitar else "Manter"
            itens.append(f"{i} · {g.canal} · {acao} {g.inicio_ns:.5g} a {g.fim_ns:.5g} ns")
        self.lista.configure(values=itens)
        self.lista.current(self._indice)
        self.remover.state(["!disabled"] if len(itens) > 1 else ["disabled"])
        self._armar(self._adicionando)

    def _armar(self, ativo):
        self._adicionando = ativo
        self.nova.configure(text="Cancelar +" if ativo else "+ Janela")
        if ativo:
            self.dica.set("Arraste no impulso para adicionar outro trecho. Depois ajuste o modo e as bordas.")
        else:
            contagem = "   ·   ".join(
                f"{c} × {sum(g.canal == c for g in self._itens)}"
                for c in self.canais if any(g.canal == c for g in self._itens)
            )
            self.dica.set(f"{contagem}     |     Arraste para editar. Clique para centrar. Roda para ampliar.")

    def _nova(self):
        if self._adicionando:
            self._armar(False)
        elif self._ver():
            self._armar(True)

    def _remover(self):
        if len(self._itens) <= 1:
            return
        restantes = self._itens.copy()
        restantes.pop(self._indice)
        try:
            combinar(restantes).validar(self.freq)
        except ValueError as erro:
            self._avisar(f"Reveja as outras janelas antes de remover esta. {erro}")
            return
        self._itens = restantes
        self._selecionar(min(self._indice, len(restantes)-1))

    def _modo(self):
        self._rascunho = False
        self._ver()

    def _mudou(self, geometria, chave=None):
        if self._edicao:
            return
        if geometria:
            self._previsao = None
            if chave!="atraso": self._ecos_sala = ()
            self.info.set("Montagem alterada. Clique em Calcular janela para atualizar a previsão.")
        else:
            self._rascunho = False
        self._agenda.cancelar("calculo")
        self.btn.state(["disabled"])
        self._agenda.agendar("calculo", self._ver, 260)

    def _valor(self, chave):
        return _numero(self.campos[chave].get())

    def _avisar(self, texto, destaque=True):
        self.alerta.set(texto)
        self.aviso.configure(foreground=_FILTRO if destaque else self.tema["texto"])

    def _definir(self, inicio, fim, focar=False):
        self._rascunho = False
        self._edicao = True
        self.campos["inicio"].set(f"{inicio:.16g}")
        self.campos["fim"].set(f"{fim:.16g}")
        self._edicao = False
        if focar:
            self._faixa = None
        self._ver()

    def _pico(self):
        pico = self.t[np.argmax(self.db)]
        meia = min(4 * self.escala, self.periodo * .36)
        if pico + meia > self.periodo:
            pico -= self.periodo
        self.rejeitar.set(False)
        self._previsao = None
        self.info.set(f"Maior pico em {pico:.5g} ns. Confirme o percurso com a montagem ou no gráfico.")
        self._definir(pico - meia, pico + meia, True)

    def _usar_sala(self):
        try:
            d, tx, rx = self.geometria_enlace()
            ecos = self.percursos_gate() if self.percursos_gate else ()
            for chave, valor in zip(("d","tx","rx"),(d,tx,rx)):
                self.campos[chave].set(f"{valor:.12g}")
            self._ecos_sala = ecos
            self._calcular()
        except ValueError as erro:
            self.info.set("A sala não foi aplicada. A prévia anterior foi mantida.")
            self._avisar(str(erro))

    def _calcular(self):
        try:
            necessarios = ("d", "tx", "rx") if self.canal.get() == "S21" else ("comprimento", "vf")
            if any(not self.campos[k].get().strip() for k in necessarios):
                raise ValueError("Preencha a distância e as duas alturas." if self.canal.get() == "S21"
                                 else "Informe a distância até o alvo e o fator de velocidade.")
            extra = self._valor("atraso")
            if self.canal.get() == "S21":
                t0, t1, a, b = sugestao(self._valor("d"), self._valor("tx"), self._valor("rx"),
                                       extra, self.escala)
                self.nome_eco = "Piso"
                if self._ecos_sala:
                    self.nome_eco, delta = self._ecos_sala[0]
                    t1 = t0 + delta
                    meia = np.clip(delta/2, self.escala, 4*self.escala)
                    a,b = t0-meia,t0+meia
                texto = f"Direto {t0:.4f} ns  ·  Δt {t1-t0:.4g} ns\n{self.nome_eco} em {t1:.4f} ns"
            else:
                d, vf = self._valor("comprimento"), self._valor("vf")
                if d < 0 or not 0 < vf <= 1:
                    raise ValueError("Use distância não negativa e velocidade maior que zero até 1.")
                t0 = extra + 2*d / (_C * vf)
                t1 = None
                meia = min(4 * self.escala, self.periodo * .36)
                a, b = t0 - meia, t0 + meia
                texto = f"Reflexão prevista em {t0:.5g} ns, incluindo ida e volta."
            if not 0 <= t0 < self.periodo or b > self.periodo or b-a > self.periodo:
                raise ValueError("O alvo extrapola o período. Confira o atraso e aumente os pontos na mesma banda.")
            self.info.set(texto)
            self._previsao = t0, t1
            self.rejeitar.set(False)
            self._definir(a, b, True)
        except ValueError as erro:
            self.info.set(str(erro))
            self._avisar("Previsão inválida. A janela anterior continua no gráfico.")

    def _centrar(self):
        if not self._ver():
            return
        a, b = self.janela.inicio_ns, self.janela.fim_ns
        pico = self._pico_local(a, b)
        if pico is None:
            self._avisar("Amplie o trecho para incluir o pico do sinal.")
            return
        self._definir(pico - (b-a)/2, pico + (b-a)/2, True)

    def _pico_local(self, a, b):
        tempos = np.where(self.t > b, self.t - self.periodo, self.t)
        indices = np.flatnonzero((tempos >= a) & (tempos <= b))
        if indices.size:
            return tempos[indices[np.argmax(self.db[indices])]]

    def _ver(self):
        self._agenda.cancelar("calculo")
        try:
            g = Gate(self.canal.get(), self._valor("inicio"), self._valor("fim"),
                     self._valor("borda") / 100, self.rejeitar.get(),
                     float(self.freq[0]), float(self.freq[-1]), len(self.freq))
            itens = self._itens.copy()
            itens[self._indice:self._indice+1] = [g]
            filtro = combinar(itens)
            linear = filtro.para_canal(g.canal)
            filtrado = linear.filtrar(self.freq, self.z)
        except ValueError as erro:
            self.janela = None
            self._filtro = None
            self._armar(False)
            self.btn.state(["disabled"])
            self._avisar(f"{erro} O gráfico mantém a última prévia válida.")
            return False
        self._itens = itens
        self._filtro = filtro
        self.janela = g
        self._atualizar_lista()
        self.btn.state(["!disabled"])
        self._desenhar(filtrado, linear)
        a, b = g.inicio_ns, g.fim_ns
        pico = self._pico_local(a, b)
        centro = (a+b)/2
        texto = f"Centro {centro:.5g} ns   ·   Largura {b-a:.5g} ns"
        if pico is not None:
            texto += f"   ·   Pico no trecho {pico:.5g} ns"
        self.resumo = texto
        self.leitura.set(texto)
        avisos = []
        if self._previsao:
            direto, eco = self._previsao
            if eco is not None:
                delta = eco - direto
                if delta < 2*self.escala:
                    limite = (FREQ_MAX_HZ - FREQ_MIN_HZ) / 1e6
                    if delta > 2000/limite:
                        dica = f" Se a montagem permitir, tente banda acima de {2000/delta:.5g} MHz."
                    else:
                        dica = " A separação pede mais banda que a do LiteVNA. Tente elevar as antenas."
                    avisos.append(f"O eco de {self.nome_eco} pode se misturar ao direto." + dica)
                if eco >= self.periodo:
                    avisos.append("O eco pode reaparecer em outro tempo. Aumente os pontos.")
                elif linear.pesos([eco])[0] > .05:
                    avisos.append("A janela ainda deixa passar o eco previsto.")
                elif self._ecos_sala and any(direto+dt>=self.periodo for _,dt in self._ecos_sala):
                    avisos.append("Há ecos da sala fora do período. Aumente a quantidade de pontos.")
                elif self._ecos_sala and any(linear.pesos([direto+dt])[0]>.05 for _,dt in self._ecos_sala):
                    avisos.append("A janela deixa passar outros ecos previstos da sala.")
            if linear.pesos([direto])[0] < .95:
                avisos.append("A janela atenua o alvo previsto.")
            if not g.rejeitar and not np.any(self.db[linear.pesos(self.t) > .5] > np.max(self.db)-20):
                avisos.append("Sinal fraco na janela. Confira o atraso extra e o período inteiro.")
        if b-a < 2*self.escala:
            avisos.append("Trecho menor que 2/B. Pode alterar a amplitude e alisar o espectro.")
        if g.canal=="S11" and max(self.depois)>0:
            avisos.append("S11 após o gate excede 0 dB. Confira a janela, a calibração e as bordas da faixa antes de calcular perdas.")
        if not np.any(self.z):
            avisos.append("Canal sem sinal. O pico exibido não identifica um percurso.")
        elif not g.rejeitar and pico is not None and linear.pesos([pico])[0] < .9:
            avisos.append("O pico do trecho será atenuado. Confira bordas e rejeições.")
        if avisos:
            self._avisar(" ".join(avisos))
        else:
            canais = " e ".join(filtro.canais)
            self._avisar(f"Aplicação em {canais}. Os trechos mantidos se unem. As rejeições têm prioridade. "
                         "A linha tracejada mostra o efeito conjunto neste canal.", False)
        return True

    def _desenhar(self, filtrado, linear):
        g = self.janela
        a, b = g.inicio_ns, g.fim_ns
        if self._faixa is None or b < self._faixa[0] or a > self._faixa[1]:
            margem = max(1.3 * (b-a), 5*self.escala)
            esquerda, direita = a - margem, b + margem
            if self._previsao and self._previsao[1] is not None:
                direita = max(direita, min(self._previsao[1]+margem*.3, b+8*margem))
            self._faixa = max(-self.periodo, esquerda), min(self.periodo, direita)
        x0, x1 = self._faixa
        self.fig.clear()
        self.tempo, self.espectro = self.fig.subplots(2, 1)
        original = self.tema["linhas"][0]
        for ax in (self.tempo, self.espectro):
            ax.set_facecolor(self.tema["eixos_fundo"])
            ax.grid(color=self.tema["acento_2"], alpha=.67, linewidth=.65)
            ax.tick_params(colors=self.tema["texto"], labelsize=9)
            ax.xaxis.label.set_color(self.tema["texto"])
            ax.yaxis.label.set_color(self.tema["texto"])
            for spine in ax.spines.values():
                spine.set_color(self.tema["acento_2"])
        ax = self.tempo
        ax.set_xlabel("Atraso (ns)")
        ax.set_ylabel("Impulso (dB)")
        ax.set_xlim(x0, x1)
        nivel = float(np.max(self.db))
        ax.set_ylim(nivel-75, nivel+12)
        for deslocamento in ((-self.periodo, 0) if x0 < 0 else (0,)):
            tempos = self.t + deslocamento
            indices = slice(max(0, np.searchsorted(tempos, x0)-1), np.searchsorted(tempos, x1)+1)
            ax.plot(tempos[indices], self.db[indices], lw=1.45, color=original,
                    label=g.canal+" · Kaiser" if not deslocamento else None)
        # A curva pontilhada indica o peso linear, sem alterar a escala do impulso.
        amostras = [np.linspace(x0, x1, 1200)]
        for i, janela in enumerate(self._itens):
            if janela.canal != g.canal:
                continue
            cor = _ECO if janela.rejeitar else _DIRETO
            for delta in (-self.periodo, 0, self.periodo):
                t0, t1 = janela.inicio_ns + delta, janela.fim_ns + delta
                if t1 < x0 or t0 > x1:
                    continue
                amostras.append(np.linspace(t0, t1, 90))
                ativa = i == self._indice
                ax.axvspan(t0, t1, facecolor=cor, alpha=.16 if ativa else .07)
                for t in (t0, t1):
                    ax.axvline(t, lw=1.1, color=cor, alpha=.78 if ativa else .38)
        x = np.unique(np.concatenate(amostras))
        ax.plot(x, .04+.88*linear.pesos(x), transform=ax.get_xaxis_transform(), lw=1.25,
                color=_FILTRO, ls="--", label="Janela · peso linear")
        if self._previsao:
            if g.canal=="S21" and self._ecos_sala:
                for nome,dt in self._ecos_sala[1:]:
                    t=self._previsao[0]+dt
                    if x0<=t<=x1:
                        ax.axvline(t,lw=.9,color=_ECO,ls=":",alpha=.45)
            for t, nome, cor in zip(self._previsao, ("Direto" if g.canal == "S21" else "Alvo", self.nome_eco[:25]),
                                    (_DIRETO, _ECO)):
                if t is not None and x0 <= t <= x1:
                    ax.axvline(t, lw=1.45, color=cor, ls=":", label=nome)
        self._selecao = ax.axvspan(0, 0, color=_FILTRO, alpha=.28, visible=False)
        ax = self.espectro
        ax.set_xlabel("Frequência (MHz)")
        ax.set_ylabel(f"{g.canal} (dB)")
        self.antes, self.depois = [20*np.log10(np.maximum(np.abs(z), 1e-300)) for z in (self.z, filtrado)]
        mhz = self.freq / 1e6
        ax.plot(mhz, self.antes, color=original, label="Original", lw=1.25)
        ax.plot(mhz, self.depois, color=_FILTRO, label="Após o gate", lw=1.45)
        if g.canal=="S11" and max(self.antes.max(),self.depois.max())>0:
            ax.axhline(0,color="#ED8A81",lw=1,ls=":",label="0 dB")
        ax.set_xlim(mhz[0], mhz[-1])
        alto = max(np.max(self.antes), np.max(self.depois))
        baixo = max(alto-110, min(np.min(self.antes), np.min(self.depois)))
        ax.set_ylim(baixo-2, alto+max(2, (alto-baixo)*.23))
        for eixo in (self.tempo, self.espectro):
            eixo.legend(loc="upper right", ncol=4 if self.canvas.get_tk_widget().winfo_width() > 480 else 2,
                        fontsize=8, labelcolor=self.tema["texto"],
                        facecolor=self.tema["fig_fundo"], edgecolor="none", framealpha=.78)
        self.canvas.draw_idle()

    def _iniciar(self, evento):
        if evento.inaxes is self.tempo and evento.button == 1 and evento.xdata is not None:
            self._arraste = evento.xdata, evento.x

    def _mover(self, evento):
        if evento.xdata is None:
            return
        if evento.inaxes is self.tempo:
            t = evento.xdata
            i = round(t/self.periodo*len(self.t)) % len(self.t)
            if self._arraste:
                a, b = sorted((self._arraste[0], t))
                self._selecao.set_x(a)
                self._selecao.set_width(b-a)
                self._selecao.set_visible(True)
                self.leitura.set(f"Início {a:.5g} ns    ·    Fim {b:.5g} ns    ·    Largura {b-a:.5g} ns")
                self.canvas.draw_idle()
            else:
                self.leitura.set(f"{t:.5f} ns    ·    Impulso {self.db[i]:.2f} dB")
        if evento.inaxes is self.espectro:
            i = np.argmin(np.abs(self.freq - 1e6*evento.xdata))
            self.leitura.set(f"{self.freq[i]/1e6:.5g} MHz   ·   Original {self.antes[i]:.2f} dB   ·   "
                             f"Gate {self.depois[i]:.2f} dB   ·   Δ {self.depois[i]-self.antes[i]:+.2f} dB")

    def _soltar(self, evento):
        if not self._arraste:
            return
        t0, x = self._arraste
        self._arraste = None
        self._selecao.set_visible(False)
        self.canvas.draw_idle()
        if evento.inaxes is not self.tempo or evento.xdata is None:
            return
        if self._adicionando:
            if abs(x-evento.x) < 4:
                self._avisar("Para incluir outra janela, arraste de uma borda à outra no gráfico superior.")
                return
            a, b = sorted((t0, evento.xdata))
            self._armar(False)
            indice_anterior = self._indice
            self._indice = len(self._itens)
            self._definir(a, b)
            if self.janela is None:
                mensagem = self.alerta.get()
                self._selecionar(indice_anterior)
                self._avisar(mensagem)
            return
        if abs(x-evento.x) < 4:
            meia = ((self.janela.fim_ns-self.janela.inicio_ns)/2 if self.janela else 2*self.escala)
            self._definir(t0-meia, t0+meia)
        else:
            self._definir(*sorted((t0, evento.xdata)))

    def _zoom(self, evento):
        if evento.xdata is None:
            return
        eixo, x = evento.inaxes, evento.xdata
        fator = .73 if evento.step > 0 else 1/.73
        a, b = (x+(v-x)*fator for v in eixo.get_xlim())
        if eixo is self.tempo:
            a, b = max(-self.periodo, a), min(self.periodo, b)
            if b-a >= self.escala:
                self._faixa = a, b
                self._ver()
        elif eixo is self.espectro:
            a, b = max(self.freq[0]/1e6, a), min(self.freq[-1]/1e6, b)
            if b-a >= (self.freq[1]-self.freq[0])/1e6:
                eixo.set_xlim(a, b)
                self.canvas.draw_idle()

    def _inteiro(self):
        self._faixa = (0, self.periodo)
        self._ver()

    def _focar(self):
        self._faixa = None
        self._ver()

    def _usar(self, gate):
        self._itens = list(gate.janelas)
        self._selecionar(len(self._itens) - 1)

    def _salvar(self):
        if not self._ver():
            return
        canais = "_".join(self._filtro.canais)
        caminho = filedialog.asksaveasfilename(
            parent=self, title="Salvar perfil do Time Gate", defaultextension=".json",
            initialfile=f"TimeGate_{canais}.json", filetypes=[("Perfil SAGA", "*.json")])
        if caminho:
            try:
                salvar_janela(caminho, self._filtro)
                self._rascunho = False
                self._avisar("Perfil salvo. Use na mesma grade e com os mesmos planos de calibração.", False)
            except (OSError, ValueError) as erro:
                self._avisar(str(erro))

    def _abrir(self, somar=False):
        if somar and not self._ver():
            return
        caminho = filedialog.askopenfilename(
            parent=self, title="Somar janelas ao perfil" if somar else "Substituir perfil do Time Gate",
            filetypes=[("Perfil SAGA", "*.json")])
        if caminho:
            try:
                filtro = ler_janela(caminho, self.freq, self.canais)
                if somar:
                    filtro = combinar(dict.fromkeys(self._filtro.janelas + filtro.janelas))
                    filtro.validar(self.freq)
                self._usar(filtro)
            except (ValueError, TypeError, OverflowError, OSError) as erro:
                messagebox.showerror("Perfil incompatível", str(erro), parent=self)

    def _aplicar(self):
        if self._ver():
            try:
                self.aplicar(self._filtro, {k: v.get() for k, v in self.campos.items()
                                           if k not in ("inicio", "fim", "borda")})
            except ValueError as erro:
                self._avisar(str(erro))
                return
            self._fechar()

    def _fechar(self, _=None):
        self._agenda.fechar()
        self.destroy()

    def _ajuda(self):
        messagebox.showinfo(
            "Time Gate  ·  Guia rápido",
            "1. Calibre incluindo THRU para S21. Meça uma banda linear mais larga que a faixa de interesse. "
            "Use os dados de magnitude e fase, antes dos ajustes visuais.\n\n"
            "2. Em S21, informe a distância em linha reta e as alturas dos centros das antenas em relação "
            "ao piso. A previsão geométrica considera a primeira reflexão no piso. O atraso extra cobre só o que ficou fora da calibração. Clique em Calcular janela. "
            "Em S11, use a distância até a reflexão e o fator de velocidade do meio.\n\n"
            "3. Arraste sobre o gráfico superior. Para incluir outra região no mesmo canal, clique em "
            "+ Janela e arraste outra vez. Edite cada janela na lista. Os trechos mantidos se unem, "
            "e as rejeições prevalecem. A linha tracejada mostra a passagem combinada.\n\n"
            "4. No cabo aberto, selecione S11 e rejeite apenas reflexões separadas da ponta. Salve "
            "o perfil. Depois meça com as antenas sem mudar cabos, grade e calibração. Use Abrir perfil "
            "para substituir o conjunto atual ou Somar perfil para acrescentar o de S11 ao de S21.\n\n"
            "5. Confira o pico direto perto da linha verde e o primeiro eco previsto na linha coral. "
            "Se os ecos se sobrepõem ao sinal direto, o filtro pode distorcê-lo. Compare as duas curvas "
            "em frequência, varie os limites e valide o resultado antes de aplicar.\n\n"
            "6. Aplicar na Análise usa todas as janelas da lista. Em Repetir nas medições, elas ficam "
            "fixas. Na torre, ative o Time Gate de S21 separadamente.",
            parent=self)
