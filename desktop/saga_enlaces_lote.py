"""Comparação na direção medida. Nenhuma correção de descasamento é inferida."""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import tkinter as tk
import saga_saidas as saidas

from saga_sons import avisar
from tkinter import filedialog, messagebox, ttk

import numpy as np
import pandas as pd

from saga_medicao import _escrita_atomica
from saga_lote_vna import abrir_serie


PARES = ("R1–R2", "R1–AUT", "R2–AUT")
CURVAS = ("G_AUT_3_dBi", "G_AUT_por_R1_dBi", "G_AUT_por_R2_dBi")


def numero(s):
    try:
        x = float(str(s).strip().replace(",", "."))
        if math.isfinite(x) and x > 0:
            return x
    except (ValueError, OverflowError):
        pass
    raise ValueError("Informe valores positivos e finitos em metros e MHz.")


def _janela(valor):
    if valor is None or valor is False or str(valor).strip() == "":
        return ""
    partes = [" ".join(x.lower().split()) for x in str(valor).split("/")]
    alvo = [x for x in partes if "s21" in x]
    if not alvo and all("s11" in x for x in partes):
        return ""
    if not alvo or any(len(re.findall(r"[+-]?\d+(?:[.,]\d+)?", x.split("s21", 1)[1].split("ns")[0])) < 2
                       or "ns" not in x for x in alvo):
        raise ValueError("Faltam os limites do gate de S21. Use as capturas originais.")
    for janela in alvo:
        valores = re.findall(r"[+-]?\d+(?:[.,]\d+)?(?:e[+-]?\d+)?",
                             janela.split("s21", 1)[1].split("ns")[0])
        t0, t1 = (float(v.replace(",", ".")) for v in valores[:2])
        if not (math.isfinite(t0) and math.isfinite(t1) and t0 < t1):
            raise ValueError("Os limites do gate devem ser finitos e crescentes.")
    return " / ".join(alvo)


@dataclass(frozen=True, eq=False)
class Entrada:
    nome: str
    f: np.ndarray
    s: np.ndarray
    origem: str
    janela: str
    calibracao: str
    simulacao: bool
    caminho: Path | None
    chave: str


def copiar(df, nome, caminho=None):
    """Congela só os dados usados. Não altera curva, calibração ou gate do VNA."""
    if not isinstance(df, pd.DataFrame) or df.empty:
        raise ValueError("Escolha uma medição disponível.")
    a = df.attrs
    if a.get("normalizacao_s11"):
        raise ValueError("Curva normalizada. Use a transmissão absoluta.")
    if not df.columns.is_unique or not {"freq_Hz", "S21_dB"} <= set(df.columns):
        raise ValueError("Escolha CSV ou S2P com freq_Hz e S21_dB medido.")
    for k in ("missing", "nao_medidos", "parametros_nao_medidos", "unmeasured"):
        if "S21" in str(a.get(k, "")).upper():
            raise ValueError("O arquivo informa que S21 não foi medido.")
    impedancias = a.get("impedancias_ohm", ())
    if not isinstance(impedancias, (tuple, list, np.ndarray)):
        impedancias = (impedancias,)
    if any(numero(z) != 50 for z in impedancias):
        raise ValueError("As duas portas devem ter referência de 50 Ω.")
    for k in ("z0", "z0_ohm", "referencia_ohm"):
        if k in a and a[k] is not None and numero(a[k]) != 50:
            raise ValueError("Use medições com referência de 50 Ω.")
    dados = []
    for k in ("freq_Hz", "S21_dB"):
        raw = df[k].to_numpy()
        if np.iscomplexobj(raw) or raw.dtype.kind == "b":
            raise ValueError("Esperava frequência e magnitude em dB reais.")
        try:
            x = np.array(raw, dtype="<f8", copy=True)
        except (ValueError, TypeError, OverflowError):
            raise ValueError("Dados de frequência ou S21 inválidos.") from None
        if not np.isfinite(x).all():
            raise ValueError("Há valores ausentes ou não finitos.")
        x.setflags(write=False)
        dados.append(x)
    f, s = dados
    if f[0] <= 0 or np.any(f[1:] <= f[:-1]):
        raise ValueError("As frequências devem ser positivas, sem repetição e crescentes.")
    if np.any(s <= -6000):
        raise ValueError("S21 contém magnitude nula ou um campo de preenchimento.")
    origem = str(a.get("descricao_origem", ""))
    info = (str(a.get("perfil_saga", "")) + " " + origem).casefold()
    sim = bool(a.get("simulacao_saga")) or "simulacao" in info or "simulação" in info
    if "usb 3" in info or "calibração do aparelho" in info:
        cal = "USB 3 solicitado"
    elif "thru" in info:
        cal = "THRU com isolação" if "isol" in info else "THRU"
    elif "sem calibra" in info or "sol" in info or "bruta" in info:
        cal = "sem correção de S21"
    elif a.get("perfil_saga"):
        cal = "perfil sem confirmação de THRU"
    else:
        cal = "correção de S21 desconhecida"
    janela = _janela(a.get("gate_saga"))
    if not janela and re.search(r"(?:time\s*)?gate[\s:·|_-]*s21\b", info):
        raise ValueError("Há gate de S21 sem limites registrados.")
    chave = sha256(f.tobytes() + s.tobytes()).hexdigest()
    return Entrada(str(nome), f, s, origem, janela, cal, sim,
                   Path(caminho).resolve() if caminho else None, chave)


def calcular(entradas, distancia, inicio="", fim=""):
    """Início e fim opcionais em MHz. A tabela retém toda a grade."""
    if len(entradas) != 3 or any(not isinstance(e, Entrada) for e in entradas):
        raise ValueError("Preencha os três pares.")
    d = numero(distancia)
    ref = entradas[0]
    for e in entradas[1:]:
        if not np.array_equal(e.f, ref.f):
            raise ValueError("Grades diferentes. Use a mesma varredura sem interpolação.")
        if e.simulacao != ref.simulacao:
            raise ValueError("Separe a simulação das medições.")
        if e.janela != ref.janela:
            raise ValueError("Mistura de gates em S21. Use três originais ou uma janela igual.")
        if e.calibracao != ref.calibracao:
            raise ValueError("Os modos de correção de S21 diferem. Confira os três perfis.")
    f = ref.f
    lo = numero(inicio) * 1e6 if str(inicio).strip() else f[0]
    hi = numero(fim) * 1e6 if str(fim).strip() else f[-1]
    mask = (f >= lo) & (f <= hi)
    if not math.isfinite(lo + hi) or lo > hi or not mask.any():
        raise ValueError("Não há frequências nesse intervalo de resumo.")
    a, b, c = (e.s for e in entradas)
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        try:
            perda = 20 * np.log10(4 * np.pi * d * f / 299792458.)
            g1 = (perda + a + b - c) / 2
            g2 = (perda + a + c - b) / 2
            g3 = (perda + b + c - a) / 2
            comum = (perda + a) / 2
            via1, via2 = perda + b - comum, perda + c - comum
            delta = np.abs(via1 - via2)
        except FloatingPointError:
            raise ValueError("Valores fora da faixa numérica.") from None
    tabela = pd.DataFrame(dict(freq_Hz=f, S21_R1_R2_dB=a, S21_R1_AUT_dB=b,
        S21_R2_AUT_dB=c, perda_livre_dB=perda, G_R1_dBi=g1, G_R2_dBi=g2,
        G_AUT_3_dBi=g3, G_comum_dBi=comum, G_AUT_por_R1_dBi=via1,
        G_AUT_por_R2_dBi=via2, diferenca_absoluta_dB=delta, no_resumo=mask))
    if not np.isfinite(tabela.iloc[:, :-1].to_numpy()).all():
        raise ValueError("Resultado não finito.")
    meta = dict(distancia_m=d, resumo_hz=[float(lo), float(hi)], pares={
        p: dict(nome=e.nome, origem=e.origem, sha256_hz_s21_db=e.chave)
        for p, e in zip(PARES, entradas)}, simulacao=ref.simulacao,
        gate_s21=ref.janela, correcao_s21=ref.calibracao)
    tabela.attrs["enlaces_saga"] = meta
    if ref.simulacao:
        tabela.attrs["simulacao_saga"] = True
    return tabela


def exportar(destino, tabela, entradas):
    destino = Path(destino)
    if destino.suffix.lower() != ".csv" or any(
        e.caminho and (e.caminho == destino.resolve() or
        (destino.exists() and destino.samefile(e.caminho))) for e in entradas):
        raise ValueError("Escolha um arquivo CSV diferente das entradas.")
    saida = tabela.copy()
    # Um registro de contexto por arquivo. A tabela não inclui caminhos absolutos de entrada.
    saida["contexto_json"] = ""
    saida.at[0, "contexto_json"] = json.dumps(tabela.attrs["enlaces_saga"],
                                           ensure_ascii=False, allow_nan=False)
    with _escrita_atomica(destino, encoding="utf-8-sig") as arq:
        saida.to_csv(arq, index=False, float_format="%.17g", lineterminator="\n")


class Enlaces(ttk.Frame):
    def __init__(self, master, vna, enviar_plotter):
        super().__init__(master, padding=(14, 10))
        self.vna, self.enviar_plotter = vna, enviar_plotter
        self.entradas = [None] * 3
        self.tabela = None
        self.pendente = False
        self.nomes, self.botoes = [], []
        self._medidores = []
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        pagina = tk.Canvas(self, bg="#10181e", highlightthickness=0, width=50, height=50)
        pagina.grid(row=0, column=0, sticky="nsew")
        sy = ttk.Scrollbar(self, orient="vertical", command=pagina.yview)
        sx = ttk.Scrollbar(self, orient="horizontal", command=pagina.xview)
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        pagina.configure(xscrollcommand=sx.set, yscrollcommand=sy.set)
        corpo = ttk.Frame(pagina)
        janela = pagina.create_window(0, 0, window=corpo, anchor="nw")

        def ajustar(_):
            largura = max(corpo.winfo_reqwidth(), pagina.winfo_width())
            altura = max(corpo.winfo_reqheight(), pagina.winfo_height())
            pagina.itemconfigure(janela, width=largura, height=altura)
            pagina.configure(scrollregion=(0, 0, largura, altura))

        def rolar(evento):
            pagina.yview_scroll(-1 if evento.delta > 0 else 1, "units")
            return "break"

        pagina.bind("<Configure>", ajustar)
        corpo.bind("<Configure>", ajustar)
        pagina.bind("<MouseWheel>", rolar)
        corpo.bind("<MouseWheel>", rolar)
        corpo.columnconfigure(0, weight=1)
        corpo.rowconfigure(5, weight=1)
        ttk.Label(corpo, text="Ganho na direção do enlace",
                  font=("Segoe UI", 14, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(corpo, text="R1 e R2 são as referências. AUT é a antena em teste. "
            "Use a mesma distância, orientação, polarização e grade em todas as posições.",
            wraplength=840).grid(row=1, column=0, sticky="w", pady=(2, 7))
        painel = ttk.Frame(corpo)
        painel.grid(row=2, column=0, sticky="ew")
        painel.columnconfigure(1, weight=1)
        for i, nome in enumerate(PARES):
            ttk.Label(painel, text=nome, foreground="#58D5AF").grid(row=i, column=0, sticky="w")
            v = tk.StringVar(self, "")
            self.nomes.append(v)
            ttk.Entry(painel, state="readonly", textvariable=v, width=17).grid(
                row=i, column=1, sticky="ew", padx=6, pady=3)
            for j, (nome_b, cmd) in enumerate((("Arquivo…", self._abrir), ("Captura", self._captura),
                                              ("Curva", self._curva), ("Medir…", self._medir))):
                b = ttk.Button(painel, text=nome_b, width=9, command=lambda k=i, fn=cmd: fn(k))
                b.grid(row=i, column=j+2, padx=2)
                self.botoes.append(b)
                if nome_b == "Medir…":
                    self._medidores.append(b)
                    if vna.aviso_serial:
                        b.state(["disabled"])
        ttk.Label(painel, text="Captura copia o último resultado antes do gate. Curva copia a exibição atual. "
                  "Medir faz uma varredura pelo LiteVNA e usa o resultado antes do gate.",
                  wraplength=850).grid(row=3, column=0, columnspan=6, sticky="w", pady=(3, 6))
        campos = ttk.Frame(corpo)
        campos.grid(row=3, column=0, sticky="ew")
        self.valores = [tk.StringVar(self, "") for _ in range(3)]
        for i, (rotulo, var) in enumerate(zip(("Distância (m)", "De (MHz)", "Até (MHz)"), self.valores)):
            ttk.Label(campos, text=rotulo).grid(row=0, column=i*2, sticky="w")
            ttk.Entry(campos, textvariable=var, width=10).grid(row=0, column=i*2+1, padx=(5, 12))
            var.trace_add("write", self._atualizar)
        acoes = ttk.Frame(corpo)
        acoes.grid(row=4, column=0, sticky="ew", pady=7)
        self.plot = ttk.Button(acoes, text="Enviar ganhos ao Plotter", command=self._plotar)
        self.csv = ttk.Button(acoes, text="Exportar CSV…", command=self._salvar)
        limpar = ttk.Button(acoes, text="Limpar seleção", command=self._limpar)
        self.proximo = ttk.Button(acoes, text="Abrir próximo par…", command=self.abrir_proximo)
        self.proximo.pack(side="left", padx=(0,6))
        self.botoes.extend((limpar, self.proximo))
        for b in (self.plot, self.csv, limpar):
            b.pack(side="left", padx=(0, 6))
        caixa = ttk.Frame(corpo)
        caixa.grid(row=5, column=0, sticky="nsew")
        self.resumo = ttk.Treeview(caixa, columns=("item","valor"), show="headings", height=7)
        for k, nome, largura in (("item","Grandeza no intervalo escolhido",320), ("valor","Mediana",130)):
            self.resumo.heading(k, text=nome)
            self.resumo.column(k, width=largura, minwidth=65)
        bar = ttk.Scrollbar(caixa, command=self.resumo.yview)
        self.resumo.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.resumo.pack(fill="both", expand=True)
        self.status = tk.StringVar(self)
        ttk.Label(corpo, textvariable=self.status, wraplength=860, foreground="#FFB963").grid(
            row=6, column=0, sticky="ew", pady=(7, 3))
        ttk.Label(corpo, text="Ganhos realizados aparentes. Verifique campo distante, calibração THRU e reflexões. "
            "As duas estimativas supõem R1 e R2 idênticas. A média delas em dB reproduz o método de três "
            "antenas ponto a ponto. Não constitui validação independente.", wraplength=860).grid(
            row=7, column=0, sticky="ew")
        for w in corpo.winfo_children():
            w.bind("<MouseWheel>", rolar, add="+")
        self._atualizar()
        # O evento de roda não sobe automaticamente de rótulos ao Canvas no Tk.
        def propagar_roda(pai):
            for filho in pai.winfo_children():
                if isinstance(filho, (ttk.Treeview, ttk.Scrollbar)):
                    continue
                filho.bind("<MouseWheel>", rolar, add="+")
                propagar_roda(filho)
        propagar_roda(corpo)

    def _liberar_botoes(self):
        for w in self.botoes:
            bloqueado = ((self.vna.aviso_serial and w in self._medidores) or
                         (w is self.proximo and all(e is not None for e in self.entradas)))
            w.state(["disabled" if bloqueado else "!disabled"])

    def abrir_proximo(self):
        if self.pendente or not self.vna.livre():
            self.status.set("Aguarde o fim da leitura atual.")
            return
        i = next((j for j, valor in enumerate(self.entradas) if valor is None), None)
        if i is None:
            self.status.set("Os três pares foram carregados. Use Arquivo na linha que deseja substituir.")
            return
        self._abrir(i)

    def _atualizar(self, *_):
        faltante = next((i for i, valor in enumerate(self.entradas) if valor is None), None)
        self.proximo.configure(text=f"Abrir {PARES[faltante]}…" if faltante is not None else "3 pares carregados")
        self.proximo.state(["disabled"] if self.pendente or faltante is None else ["!disabled"])
        self.tabela = None
        for b in (self.plot, self.csv):
            b.state(["disabled"])
        for item in self.resumo.get_children():
            self.resumo.delete(item)
        if self.pendente:
            self.status.set("Captura do LiteVNA em andamento…")
            return
        try:
            t = calcular(self.entradas, *(v.get() for v in self.valores))
        except ValueError as exc:
            self.status.set(str(exc))
            return
        r = t[t["no_resumo"]]
        for coluna, texto in (("G_R1_dBi","R1"), ("G_R2_dBi","R2"), ("G_AUT_3_dBi","AUT · três antenas"),
                  ("G_comum_dBi","Referência comum"), ("G_AUT_por_R1_dBi","AUT via R1"),
                  ("G_AUT_por_R2_dBi","AUT via R2"), ("diferenca_absoluta_dB","Diferença absoluta")):
            un = "dBi" if coluna.endswith("dBi") else "dB"
            self.resumo.insert("", "end", values=(texto, f"{r[coluna].median():.3f} {un}"))
        self.tabela = t
        e = self.entradas[0]
        estado = "SIMULAÇÃO · " if e.simulacao else ""
        if len({x.chave for x in self.entradas}) < 3:
            estado += "Há S21 idênticos. Confira se repetiu um arquivo. "
        faixa = f"{r.freq_Hz.iloc[0] / 1e6:.9g}–{r.freq_Hz.iloc[-1] / 1e6:.9g} MHz"
        self.status.set(f"{estado}{len(r)} de {len(t)} pontos · {faixa} · {e.calibracao} · "
            f"{e.janela or 'sem gate de S21 declarado'}. Confira os metadados. CSV e Plotter usam a grade inteira.")
        for b in (self.plot, self.csv):
            b.state(["!disabled"])

    def _usar(self, i, df, nome, caminho=None):
        entrada = copiar(df, nome, caminho)
        self.entradas[i] = entrada
        self.nomes[i].set(entrada.nome)
        self._atualizar()

    def _abrir(self, i):
        s = filedialog.askopenfilename(parent=self, title=PARES[i],
                                       filetypes=[("Enlaces", "*.s2p *.csv *.npz registro.json")])
        if not s:
            return
        if self.pendente or not self.vna.livre():
            self.status.set("Aguarde a operação em curso para abrir o enlace.")
            return
        self.pendente = True
        for w in self.botoes:
            w.state(["disabled"])
        self._atualizar()
        self.status.set("Conferindo a medição…")

        def liberar():
            self.pendente = False
            self._liberar_botoes()

        def erro(exc):
            liberar()
            self._atualizar()
            self.status.set(f"Par anterior preservado. {exc}")

        def concluir(tabela):
            liberar()
            try:
                self._usar(i, tabela, Path(s).name, s)
            except (ValueError, OSError, TypeError, KeyError) as exc:
                erro(exc)

        self.vna._enviar(lambda: abrir_serie(s), concluir, erro)

    def _captura(self, i):
        self._copiar(i, False)

    def _curva(self, i):
        self._copiar(i, True)

    def _copiar(self, i, exibida):
        try:
            v = self.vna
            if not v.livre():
                raise ValueError("Aguarde o fim da atividade da bancada.")
            if exibida:
                self._usar(i, v._dados_exibidos, getattr(v, "_nome_exibido", "") or "Exibição")
            else:
                self._usar(i, v._dados_capturados, getattr(v, "_nome_captura", "") or "Captura")
        except ValueError as exc:
            messagebox.showerror("Enlaces", str(exc), parent=self)

    def _medir(self, i):
        v = self.vna
        if v.aviso_serial:
            self.status.set(v.aviso_serial)
            return
        if self.pendente or not v.livre() or not v._esta_conectado():
            self.status.set("Conecte o LiteVNA e aguarde a bancada ficar livre.")
            return
        if not messagebox.askyesno("Medir enlace",
                f"Confirmou o par {PARES[i]} e a configuração do LiteVNA? "
                "Uma aquisição substituirá a entrada desse par. O resultado usa S21 antes do gate.",
                parent=self, default="no"):
            return
        if not v.livre() or not v._esta_conectado():
            self.status.set("O estado do LiteVNA mudou. Confirme a conexão e tente novamente.")
            return

        def terminar(erro=None, *_):
            self.pendente = False
            self._liberar_botoes()
            self._atualizar()
            if erro is not None:
                self.status.set(f"Par anterior preservado. {erro}")

        anterior = getattr(v, "_dados_capturados", None)

        def pronto(*_):
            try:
                dados = getattr(v, "_dados_capturados", None)
                if dados is None or dados is anterior:
                    raise ValueError("Não foi possível confirmar uma nova captura.")
                self._usar(i, dados, getattr(v, "_nome_captura", "") or "Captura")
            except (ValueError, TypeError) as exc:
                terminar(exc)
                avisar(self,"erro")
            else:
                terminar()
                if getattr(v,"_captura_completa",False):
                    avisar(self,"medicao")

        self.pendente = True
        for w in self.botoes:
            w.state(["disabled"])
        self._atualizar()
        try:
            iniciou = v._medir_vna(ao_medir=pronto, ao_falhar=terminar)
            if iniciou is False and self.pendente:
                terminar("A medição não iniciou.")
        except Exception as exc:
            terminar(exc)

    def _limpar(self):
        self.entradas[:] = [None] * 3
        for v in self.nomes:
            v.set("")
        self._atualizar()

    def _plotar(self):
        if self.tabela is not None:
            df = self.tabela.loc[:, ["freq_Hz", *CURVAS]].copy()
            marca = "SIMULAÇÃO · " if self.entradas[0].simulacao else ""
            self.enviar_plotter(df, marca + "Ganho da AUT · dBi")

    def _salvar(self):
        if self.tabela is None:
            return
        prefixo="SIMULACAO-Enlaces" if self.entradas[0].simulacao else "Enlaces-3-pares"
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".csv",
                                           initialfile=saidas.nome(prefixo,frequencias=self.tabela["freq_Hz"].to_numpy())+".csv",
                                           filetypes=[("CSV", "*.csv")])
        if path:
            try:
                exportar(path, self.tabela, self.entradas)
            except (ValueError, OSError) as exc:
                messagebox.showerror("Enlaces", str(exc), parent=self)
