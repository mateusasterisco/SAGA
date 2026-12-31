"""Análise temporal de parâmetros S com amostragem uniforme em frequência."""

from dataclasses import dataclass
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import numpy as np
import pandas as pd
from saga_canvas import CanvasSaga as FigureCanvasTkAgg
from matplotlib.backends.backend_tkagg import NavigationToolbar2Tk
from saga_visual import barra_grafico
from matplotlib.figure import Figure

from saga_cursor import CursorCurvas
from saga_medicao import _escrita_atomica


_VACUO = 299_792_458.0
_JANELAS = {"Retangular": 0.0, "Kaiser β 6": 6.0, "Kaiser β 10": 10.0}
_BP_DB = "Passa-faixa · dB"
_BP_LIN = "Passa-faixa · linear"
_LP_DB = "Passa-baixa · dB"
_LP_LIN = "Passa-baixa · impulso"
_DEGRAU = "Degrau"
_IMPEDANCIA = "Impedância TDR"
_FILTROS = ("Sem gate", "Manter trecho", "Rejeitar trecho")


def _db(valores):
    return 20 * np.log10(np.maximum(np.abs(valores), 1e-300))


def _numero(texto):
    try:
        valor = float(texto.strip().replace(",", "."))
    except ValueError:
        raise ValueError("Use números no fator de velocidade e nos limites de tempo.") from None
    if not np.isfinite(valor):
        raise ValueError("Informe valores finitos.")
    return valor


@dataclass(frozen=True)
class _Medicao:
    freq_hz: np.ndarray
    canais: dict[str, np.ndarray]
    passo_hz: float
    harmonica: bool
    z0: float
    filtrada: bool = False


def _preparar(dados):
    if dados is None or "freq_Hz" not in dados:
        raise ValueError("Meça ou abra uma varredura na aba LiteVNA.")
    if dados.attrs.get("normalizacao_s11"):
        raise ValueError("Volte à medição original. O S11 dividido pelo cabo aberto altera os ecos.")
    f = dados["freq_Hz"].to_numpy(dtype=float, na_value=np.nan)
    if f.size < 4 or not np.isfinite(f).all() or np.any(f < 0):
        raise ValueError("Use pelo menos quatro frequências válidas em ordem crescente.")
    ordem = np.argsort(f)
    f = f[ordem]
    passo = (f[-1] - f[0]) / (f.size - 1)
    tolerancia = max(16 * np.spacing(f[-1]), passo * 1e-7)
    if passo <= 0 or np.any(np.diff(f) <= 0) or np.max(np.abs(np.diff(f) - passo)) > tolerancia:
        raise ValueError(
            "A análise temporal exige frequências igualmente espaçadas, sem lacunas ou repetições."
        )
    canais = {}
    for canal in ("S11", "S21"):
        db, fase = canal + "_dB", canal + "_ang_deg"
        if db not in dados or fase not in dados:
            continue
        amplitude = dados[db].to_numpy(dtype=float, na_value=np.nan)[ordem]
        graus = dados[fase].to_numpy(dtype=float, na_value=np.nan)[ordem]
        with np.errstate(invalid="ignore", over="ignore"):
            fasores = np.power(10.0, amplitude / 20) * np.exp(1j * np.deg2rad(graus))
        fasores[amplitude <= -1000] = 0
        if np.isfinite(amplitude).all() and np.isfinite(fasores).all():
            canais[canal] = fasores
    if not canais:
        raise ValueError("É preciso ter magnitude em dB e fase em graus de S11 ou S21 em cada frequência.")
    z0 = float(dados.attrs.get("impedancias_ohm", (50.0,))[0])
    if not np.isfinite(z0) or z0 <= 0:
        raise ValueError("A impedância de referência deve ser positiva.")
    return _Medicao(f, canais, passo, f[0] == 0 or abs(f[0] - passo) <= tolerancia, z0,
                    bool(dados.attrs.get("gate_saga")))


def _modos(medicao, canal):
    modos = [_BP_DB, _BP_LIN]
    if medicao.harmonica:
        modos.extend((_LP_DB, _LP_LIN, _DEGRAU))
        if canal == "S11":
            modos.append(_IMPEDANCIA)
    return modos


@dataclass(frozen=True)
class _Resposta:
    tempo_ns: np.ndarray
    distancia_m: np.ndarray
    valores: np.ndarray
    grandeza: str
    unidade: str


def _transformar(medicao, canal, modo, janela, fator):
    """Mostra um período centrado em t=0. A distância de S11 desconta a volta."""
    if not 0 < fator <= 1:
        raise ValueError("Use um fator de velocidade maior que 0 e até 1. Exemplo: 0,66.")
    if modo not in _modos(medicao, canal):
        raise ValueError("Para passa-baixa, use frequência inicial igual ao passo em Hz.")
    s = medicao.canais[canal]
    beta = _JANELAS[janela]
    if modo in (_BP_DB, _BP_LIN):
        pesos = np.kaiser(s.size, beta)
        envoltoria = np.fft.fftshift(np.fft.ifft(s * pesos))
        valores = np.abs(envoltoria) / pesos.mean()
        grandeza, unidade = "Envoltória", ""
    else:
        # A resposta física tem simetria hermitiana. Extrapolamos a parte
        # real par perto de DC com o polinômio a + b f² nos dois primeiros bins.
        if medicao.freq_hz[0] == 0:
            dc, positivos = s[0].real, s[1:]
        else:
            dc, positivos = (4 * s[0].real - s[1].real) / 3, s
        n = 2 * positivos.size + 1
        pesos = np.kaiser(n, beta)
        espectro = np.r_[dc, positivos] * pesos[n // 2 :]
        impulso = np.fft.fftshift(np.fft.irfft(espectro, n=n))
        if modo in (_DEGRAU, _IMPEDANCIA):
            # A integral mantém o ganho em DC. O ganho coerente da janela
            # só se aplica ao pico de um impulso, não à área do degrau.
            valores = np.cumsum(impulso) - 0.5 * impulso
            grandeza, unidade = "Resposta ao degrau", ""
            if modo == _IMPEDANCIA:
                denominador = 1 - valores
                valido = (np.abs(denominador) > 1e-10) & (valores >= -1 - 1e-10) & (valores < 1)
                valores = np.divide(
                    medicao.z0 * (1 + valores), denominador, out=np.full_like(valores, np.nan), where=valido
                )
                grandeza, unidade = "Impedância estimada", "Ω"
        else:
            valores = impulso / pesos.mean()
            grandeza, unidade = "Impulso", ""
    if modo in (_BP_DB, _LP_DB):
        valores = _db(valores)
        unidade = "dB"
    if not np.isfinite(valores).any():
        raise ValueError("Sem amostras finitas para esse modo. Confira a fase ou escolha outro formato.")
    tempo = (np.arange(valores.size) - valores.size // 2) / (valores.size * medicao.passo_hz)
    distancia = tempo * _VACUO * fator / (2 if canal == "S11" else 1)
    return _Resposta(tempo * 1e9, distancia, valores, grandeza, unidade)


def _aplicar_gate(fasores, tempo_ns, inicio, fim, rejeitar):
    """Filtra a envoltória complexa original sem introduzir a janela de visualização."""
    if not np.isfinite([inicio, fim]).all() or inicio >= fim:
        raise ValueError("O início do gate deve vir antes do fim.")
    tolerancia = (tempo_ns[1] - tempo_ns[0]) * 1e-8
    if inicio < tempo_ns[0] - tolerancia or fim > tempo_ns[-1] + tolerancia:
        raise ValueError(f"Use limites de {tempo_ns[0]:.9g} a {tempo_ns[-1]:.9g} ns.")
    trecho = (tempo_ns >= inicio - tolerancia) & (tempo_ns <= fim + tolerancia)
    if not trecho.any() or (rejeitar and trecho.all()):
        raise ValueError("O gate deve preservar pelo menos uma amostra temporal.")
    envoltoria = np.fft.fftshift(np.fft.ifft(fasores))
    envoltoria[trecho if rejeitar else ~trecho] = 0
    return np.fft.fft(np.fft.ifftshift(envoltoria))


def abrir_tempo(parent, dados, tema):
    """Abre uma cópia da medição para TDR/DTF, sem alterar a aquisição."""
    try:
        medicao = _preparar(dados)
    except (TypeError, ValueError, IndexError) as erro:
        messagebox.showerror("Análise temporal", str(erro), parent=parent)
        return None
    return _JanelaTempo(parent, medicao, tema)


class _JanelaTempo(tk.Toplevel):
    def __init__(self, parent, medicao, tema):
        super().__init__(parent)
        self.title("SAGA · Análise temporal e distância a falhas")
        self.transient(parent.winfo_toplevel())
        self.configure(background=tema["fundo"])
        self.geometry(f"{min(1110, self.winfo_screenwidth() - 60)}x{min(790, self.winfo_screenheight() - 90)}")
        self._medicao = medicao
        self._tema = tema
        self._cursores = []
        self._resposta = None
        self._filtrado = None
        corpo = ttk.Frame(self, padding=12)
        corpo.pack(fill="both", expand=True)
        controles = ttk.Frame(corpo)
        controles.pack(fill="x")

        def combo(linha, coluna, texto, itens, largura):
            ttk.Label(controles, text=texto).grid(row=linha, column=coluna, sticky="w", padx=(0, 5))
            seletor = ttk.Combobox(controles, values=itens, state="readonly", width=largura)
            seletor.grid(row=linha, column=coluna + 1, sticky="w", padx=(0, 12), pady=3)
            seletor.current(0)
            seletor.bind("<<ComboboxSelected>>", self._atualizar)
            return seletor

        def entrada(linha, coluna, texto, inicial):
            ttk.Label(controles, text=texto).grid(row=linha, column=coluna, sticky="w", padx=(0, 5))
            valor = tk.StringVar(master=controles, value=inicial)
            campo = ttk.Entry(controles, width=10, style="White.TEntry", textvariable=valor)
            campo.valor = valor
            campo.grid(row=linha, column=coluna + 1, sticky="w", padx=(0, 12))
            campo.bind("<Return>", self._atualizar)
            valor.trace_add("write", self._invalidar)
            return campo

        self._canal = combo(0, 0, "Canal", tuple(medicao.canais), 6)
        self._modo = combo(0, 2, "Resposta", _modos(medicao, self._canal.get()), 21)
        self._janela = combo(0, 4, "Janela", tuple(_JANELAS), 14)
        self._janela.current(1)
        self._eixo_x = combo(1, 0, "Eixo", ("m", "ns"), 6)
        self._gate = combo(1, 2, "Gate", _FILTROS, 21)
        self._fator = entrada(1, 4, "Fator v/c", "0,66")
        self._inicio = entrada(2, 2, "Início (ns)", "0")
        self._fim = entrada(2, 4, "Fim (ns)", f"{1e9 / (8 * medicao.passo_hz):.8g}")
        ttk.Button(controles, text="Atualizar", command=self._atualizar, style="BotaoAcento.TButton").grid(
            row=0, column=6, padx=4, sticky="ew"
        )
        self._salvar_tempo = ttk.Button(controles, text="CSV temporal…", command=self._exportar_tempo)
        self._salvar_tempo.grid(row=1, column=6, padx=4, sticky="ew")
        self._salvar_gate = ttk.Button(controles, text="CSV filtrado…", command=self._exportar_gate)
        self._salvar_gate.grid(row=2, column=6, padx=4, sticky="ew")

        self._estado = ttk.Label(corpo, justify="left", wraplength=990)
        self._estado.pack(anchor="w", pady=(8, 2), fill="x")
        self._dica = ttk.Label(corpo, justify="left", wraplength=990)
        self._dica.pack(anchor="w", pady=(0, 4), fill="x")
        corpo.bind("<Configure>", self._ajustar)
        self._figura = Figure(facecolor=tema["fig_fundo"], layout="constrained", dpi=100)
        self._canvas = FigureCanvasTkAgg(self._figura, master=corpo)
        self._barra = barra_grafico(NavigationToolbar2Tk(self._canvas, corpo, pack_toolbar=False))
        self._barra.pack(side="bottom", fill="x")
        self._canvas.get_tk_widget().pack(fill="both", expand=True)
        self._atualizar()

    def _ajustar(self, evento):
        largura = max(260, evento.width - 30)
        for rotulo in (self._estado, self._dica):
            rotulo.configure(wraplength=largura)

    def _invalidar(self, *_):
        self._salvar_tempo.state(["disabled"])
        self._salvar_gate.state(["disabled"])
        self._estado.configure(text="Clique em Atualizar para aplicar os valores editados.")

    def _atualizar(self, _evento=None):
        self._invalidar()
        canal = self._canal.get()
        modos = _modos(self._medicao, canal)
        self._modo.configure(values=modos)
        if self._modo.get() not in modos:
            self._modo.current(0)
        modo = self._modo.get()
        banda = modo in (_BP_LIN, _BP_DB)
        if not banda or self._medicao.filtrada:
            self._gate.current(0)
        self._gate.configure(state="readonly" if banda and not self._medicao.filtrada else "disabled")
        gate = self._gate.current()
        for campo in (self._inicio, self._fim):
            campo.configure(state="normal" if gate else "disabled")
        try:
            fator = _numero(self._fator.get())
            resposta = _transformar(self._medicao, canal, modo, self._janela.get(), fator)
            filtrado = None
            limites = None
            if gate:
                limites = _numero(self._inicio.get()), _numero(self._fim.get())
                filtrado = _aplicar_gate(self._medicao.canais[canal], resposta.tempo_ns, *limites, gate == 2)
        except ValueError as erro:
            self._estado.configure(text=str(erro))
            self._dica.configure(
                text="O gráfico anterior continua exibido. Ajuste os valores e clique em Atualizar."
            )
            return
        self._resposta = resposta
        self._filtrado = filtrado
        self._salvar_tempo.state(["!disabled"])
        if filtrado is not None:
            self._salvar_gate.state(["!disabled"])
        self._desenhar(canal, limites)
        pico = np.nanargmax(np.abs(resposta.valores) if modo == _LP_LIN else resposta.valores)
        info = (
            f"Pico em {resposta.tempo_ns[pico]:.5g} ns · {resposta.distancia_m[pico]:.5g} m"
            f"    |    Período {1e9 / self._medicao.passo_hz:.5g} ns"
            f"    |    {'Reflexão · d = vt/2' if canal == 'S11' else 'Transmissão · d = vt'}"
        )
        self._estado.configure(text=info)
        if self._medicao.filtrada:
            dica = "Curva já filtrada. Abra a original em Análise → Time Gate para trocar a janela."
        elif gate:
            dica = "Gate retangular simples. Para calcular e arrastar a janela, use Análise → Time Gate."
        elif not self._medicao.harmonica:
            dica = "Para degrau e passa-baixa, meça com frequência inicial igual ao passo em Hz."
        elif not banda and self._medicao.freq_hz[0] > 0:
            dica = "A componente em 0 Hz foi estimada a partir das duas primeiras frequências."
        else:
            dica = "Ajuste o fator v/c para o cabo em uso."
        self._dica.configure(text=f"{dica}   Duplo clique fixa um marcador, clique direito remove.")

    def _eixo(self, indice, total, x, y):
        eixo = self._figura.add_subplot(total, 1, indice, facecolor=self._tema["eixos_fundo"])
        eixo.set_xlabel(x, color=self._tema["texto"])
        eixo.set_ylabel(y, color=self._tema["texto"])
        eixo.tick_params(colors=self._tema["suave"])
        eixo.grid(True, linewidth=0.5, color=self._tema["acento_2"])
        for borda in eixo.spines.values():
            borda.set_color(self._tema["acento_2"])
        return eixo

    def _cursor(self, eixo, unidade_x, unidade_y):
        self._cursores.append(
            CursorCurvas(
                self._canvas,
                eixo,
                fixar=True,
                formatar_x=lambda x: f"{x:.7g} {unidade_x}",
                formatar_y=lambda y: f"{y:.6g} {unidade_y}",
            )
        )

    @staticmethod
    def _escala_db(eixo):
        # Um zero exato é gravado como −6000 dB. Use a faixa útil do sinal
        # no gráfico e preserve todos os valores originais para exportação.
        menor, maior = eixo.dataLim.intervaly
        if menor < maior - 160:
            eixo.set_ylim(maior - 160, maior + 6)

    def _desenhar(self, canal, limites):
        for cursor in self._cursores:
            cursor.fechar()
        self._cursores.clear()
        self._figura.clear()
        self._barra.update()
        resposta = self._resposta
        cores = self._tema["linhas"]
        tempo = self._eixo_x.get() == "ns"
        x = resposta.tempo_ns if tempo else resposta.distancia_m
        rotulo = resposta.grandeza + (f" ({resposta.unidade})" if resposta.unidade else "")
        eixo = self._eixo(1, 2 if limites else 1, "Tempo (ns)" if tempo else "Distância (m)", rotulo)
        eixo.plot(x, resposta.valores, label=canal, color=cores[0], linewidth=1.3)
        if resposta.unidade == "dB":
            self._escala_db(eixo)
        if limites:
            esquerdo, direito = np.interp(limites, resposta.tempo_ns, x)
            eixo.axvspan(esquerdo, direito, color=cores[1], alpha=0.18)
            freq = self._medicao.freq_hz / 1e6
            espectro = self._eixo(2, 2, "Frequência (MHz)", f"{canal} (dB)")
            espectro.plot(freq, _db(self._medicao.canais[canal]), label="Original", color=cores[0])
            espectro.plot(freq, _db(self._filtrado), label="Com gate", color=cores[1])
            self._escala_db(espectro)
            espectro.legend(facecolor=self._tema["quadro_fundo"], labelcolor=self._tema["texto"])
            self._cursor(espectro, "MHz", "dB")
        self._cursor(eixo, self._eixo_x.get(), resposta.unidade)
        self._canvas.draw_idle()

    def _exportar_tempo(self):
        resposta = self._resposta
        nome = resposta.grandeza.replace(" ", "_")
        sufixo = {"dB": "_dB", "Ω": "_ohm", "": ""}[resposta.unidade]
        dados = pd.DataFrame(
            {
                "tempo_ns": resposta.tempo_ns,
                "distancia_m": resposta.distancia_m,
                f"{self._canal.get()}_{nome}{sufixo}": resposta.valores,
            }
        )
        self._salvar(dados, "temporal")

    def _exportar_gate(self):
        canal = self._canal.get()
        dados = pd.DataFrame(
            {
                "freq_Hz": self._medicao.freq_hz,
                f"{canal}_dB": _db(self._filtrado),
                f"{canal}_ang_deg": np.angle(self._filtrado, deg=True),
            }
        )
        modo = "manter" if self._gate.current() == 1 else "rejeitar"
        dados["gate_saga"] = (f"Filtro: Time Gate {canal} | TDR {modo} "
                              f"{_numero(self._inicio.get()):.8g} a {_numero(self._fim.get()):.8g} ns | borda 0%")
        self._salvar(dados, "gate")

    def _salvar(self, dados, tipo):
        destino = filedialog.asksaveasfilename(
            parent=self,
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialfile=f"{self._canal.get()}_{tipo}.csv",
            title="Salvar análise",
        )
        if destino:
            try:
                with _escrita_atomica(Path(destino), encoding="utf-8-sig") as arquivo:
                    dados.to_csv(arquivo, index=False, float_format="%.17g")
            except (OSError, ValueError) as erro:
                messagebox.showerror("Falha ao salvar a análise", str(erro), parent=self)
