"""Leitura de amostras sob o mouse nos gráficos do SAGA."""

from dataclasses import dataclass

from matplotlib.lines import Line2D
import numpy as np


@dataclass
class _Amostras:
    linha: Line2D
    nome: str
    x: np.ndarray
    y: np.ndarray
    frequencias: np.ndarray | None
    pixels: np.ndarray | None = None


def _numero(valor):
    return f"{valor:.8g}"


def _frequencia_mhz(valor):
    return f"{valor / 1e6:.10g} MHz"


class CursorCurvas:
    """Mostra a amostra mais próxima, sem interpolar a curva.

    Em um gráfico de frequência, passe callbacks para formatar os valores
    dos eixos. Um mapeamento de linhas para frequências em Hz também permite
    identificar amostras em traços complexos, como a carta de Smith.
    """

    def __init__(self, canvas, eixo, *, curvas=None, formatar_x=None, formatar_y=None,
                 frequencias=None, formatar_frequencia=None, fixar=False):
        self._canvas = canvas
        self._eixo = eixo
        self._curvas = None if curvas is None else tuple(curvas)
        self._frequencias = frequencias if frequencias is not None else {}
        self._polar = eixo.name == "polar"
        self._fixar = fixar
        self._marcadores = []
        self._numero_marcador = 0
        self.formatar_x = formatar_x or _numero
        self.formatar_y = formatar_y or _numero
        self.formatar_frequencia = formatar_frequencia or _frequencia_mhz
        self._blit = canvas.supports_blit
        self._fundo = None
        self._selecao = None
        self._amostras = []

        estilo = {"color": "#9aa0a6", "linewidth": 0.8, "linestyle": "--",
                  "visible": False, "animated": self._blit, "zorder": 20}
        self._vertical = Line2D([], [], transform=eixo.get_xaxis_transform(), **estilo)
        self._horizontal = Line2D([], [], transform=eixo.get_yaxis_transform(), **estilo)
        self._ponto = Line2D([], [], marker="o", markersize=5, markeredgecolor="white",
                             color="white", linestyle="none", visible=False,
                             animated=self._blit, zorder=21)
        for linha in (self._vertical, self._horizontal, self._ponto):
            eixo.add_artist(linha)
            linha.set_in_layout(False)

        self._nota = eixo.annotate(
            "", (0, 0), xytext=(10, 10), textcoords="offset points",
            color="#f4f5f7", fontsize=9, visible=False, animated=self._blit, zorder=22,
            bbox={"boxstyle": "round,pad=0.4", "facecolor": "#15191f",
                  "edgecolor": "#525b69", "alpha": 0.96},
        )
        self._nota.set_in_layout(False)
        self._artistas = (self._vertical, self._horizontal, self._ponto, self._nota)
        self._eventos = (
            canvas.mpl_connect("motion_notify_event", self._mover),
            canvas.mpl_connect("axes_leave_event", self._ocultar),
            canvas.mpl_connect("figure_leave_event", self._ocultar),
            canvas.mpl_connect("button_press_event", self._pressionar),
            canvas.mpl_connect("draw_event", self._desenho),
        )
        self.atualizar()

    def atualizar(self):
        """Atualiza o índice de amostras depois que uma curva muda de dados."""
        curvas = self._curvas
        if curvas is None:
            curvas = [linha for linha in self._eixo.lines
                      if linha.get_label() and not linha.get_label().startswith("_")]
        self._amostras.clear()
        for numero, linha in enumerate(curvas, start=1):
            frequencias = self._frequencias.get(linha)
            try:
                x = np.ma.asarray(linha.get_xdata(orig=False), dtype=float).filled(np.nan)
                y = np.ma.asarray(linha.get_ydata(orig=False), dtype=float).filled(np.nan)
                if frequencias is not None:
                    frequencias = np.ma.asarray(frequencias, dtype=float).filled(np.nan)
            except (TypeError, ValueError):
                continue
            if x.ndim != 1 or x.shape != y.shape or x.size == 0:
                continue
            validas = np.isfinite(x) & np.isfinite(y)
            if frequencias is not None:
                if frequencias.shape != x.shape:
                    continue
                validas &= np.isfinite(frequencias)
                frequencias = frequencias[validas]
            x, y = x[validas], y[validas]
            if not x.size:
                continue
            if frequencias is None and not self._polar and np.any(x[1:] < x[:-1]):
                ordem = np.argsort(x, kind="stable")
                x, y = x[ordem], y[ordem]
            rotulo = linha.get_label()
            nome = rotulo if rotulo and not rotulo.startswith("_") else f"Curva {numero}"
            self._amostras.append(_Amostras(linha, nome, x, y, frequencias))

        self._ocultar()
        self.limpar_marcadores()

    def _desenho(self, _evento):
        for amostras in self._amostras:
            amostras.pixels = None
        if self._blit:
            self._fundo = self._canvas.copy_from_bbox(self._eixo.figure.bbox)
            for artista in self._artistas:
                if artista.get_visible():
                    self._eixo.draw_artist(artista)

    def _mais_proximo(self, amostras, evento):
        transformacao = self._eixo.transData
        if amostras.frequencias is not None or self._polar:
            if amostras.pixels is None:
                amostras.pixels = transformacao.transform(np.column_stack((amostras.x, amostras.y)))
            pixels = amostras.pixels
            inicio = 0
        else:
            x = amostras.x
            posicao = np.searchsorted(x, evento.xdata)
            vizinho_esquerdo = x[max(0, posicao - 1)]
            vizinho_direito = x[min(len(x) - 1, posicao)]
            inicio = np.searchsorted(x, vizinho_esquerdo, side="left")
            fim = np.searchsorted(x, vizinho_direito, side="right")
            pixels = transformacao.transform(np.column_stack((x[inicio:fim], amostras.y[inicio:fim])))

        distancias = np.square(pixels[:, 0] - evento.x) + np.square(pixels[:, 1] - evento.y)
        distancias = np.where(np.isfinite(distancias), distancias, np.inf)
        posicao = int(np.argmin(distancias))
        return float(distancias[posicao]), int(inicio + posicao)

    def _mover(self, evento):
        barra = getattr(self._canvas, "toolbar", None)
        if evento.inaxes is not self._eixo or evento.xdata is None or getattr(barra, "mode", None):
            self._ocultar()
            return

        menor = float("inf")
        escolhida = None
        for amostras in self._amostras:
            if not amostras.linha.get_visible():
                continue
            distancia, indice = self._mais_proximo(amostras, evento)
            if distancia < menor:
                menor = distancia
                escolhida = amostras, indice
        if escolhida is None:
            self._ocultar()
            return

        amostras, indice = escolhida
        selecao = (amostras.linha, indice)
        if selecao == self._selecao:
            return
        self._selecao = selecao
        x, y = float(amostras.x[indice]), float(amostras.y[indice])
        self._vertical.set_data((x, x), (0, 1))
        if self._polar:
            self._horizontal.set_data(np.linspace(0, 1, 91), np.full(91, y))
        else:
            self._horizontal.set_data((0, 1), (y, y))
        self._ponto.set_data((x,), (y,))
        self._ponto.set_markerfacecolor(amostras.linha.get_color())

        valores = f"{self.formatar_x(x)} · {self.formatar_y(y)}"
        if amostras.frequencias is not None:
            frequencia = self.formatar_frequencia(float(amostras.frequencias[indice]))
            valores = f"{frequencia}\n{valores}"
        self._nota.set_text(f"{amostras.nome}\n{valores}")
        self._nota.xy = (x, y)
        px, py = self._eixo.transData.transform((x, y))
        caixa = self._eixo.bbox
        direita = px >= (caixa.x0 + caixa.x1) / 2
        acima = py >= (caixa.y0 + caixa.y1) / 2
        self._nota.set_position((-9 if direita else 9, -9 if acima else 9))
        self._nota.set_horizontalalignment("right" if direita else "left")
        self._nota.set_verticalalignment("top" if acima else "bottom")
        for artista in self._artistas:
            artista.set_visible(True)
        self._renderizar()

    def _ocultar(self, _evento=None):
        if self._selecao is None:
            return
        self._selecao = None
        for artista in self._artistas:
            artista.set_visible(False)
        self._renderizar()

    def frequencia_proxima(self, evento):
        """Retorna a frequência da amostra sob o cursor da análise."""
        self._mover(evento)
        if self._selecao is None:
            return None
        linha, indice = self._selecao
        serie = next(a for a in self._amostras if a.linha is linha)
        if serie.frequencias is not None:
            return float(serie.frequencias[indice])
        return float(serie.x[indice]) * 1e6

    def _pressionar(self, evento):
        barra = getattr(self._canvas, "toolbar", None)
        if not self._fixar or evento.inaxes is not self._eixo or getattr(barra, "mode", None):
            self._ocultar()
            return
        if evento.button == 1 and evento.dblclick:
            self._mover(evento)
            if self._selecao is not None:
                x, y = self._nota.xy
                cor = self._ponto.get_markerfacecolor()
                marca = Line2D((x,), (y,), marker="D", markersize=6, markeredgecolor="white",
                               color=cor, linestyle="none", zorder=18, label="_nolegend_")
                self._eixo.add_artist(marca)
                marca.set_in_layout(False)
                self._numero_marcador += 1
                nota = self._eixo.annotate(
                    f"M{self._numero_marcador}\n{self._nota.get_text()}", (x, y),
                    xytext=self._nota.get_position(), textcoords="offset points",
                    ha=self._nota.get_horizontalalignment(), va=self._nota.get_verticalalignment(),
                    color="#f4f5f7", fontsize=8, zorder=19,
                    bbox={"boxstyle": "round,pad=0.3", "facecolor": "#15191f",
                          "edgecolor": cor, "alpha": 0.92},
                )
                nota.set_in_layout(False)
                self._marcadores.append(((x, y), marca, nota))
                self._canvas.draw_idle()
        elif evento.button == 3 and self._marcadores:
            pontos = [posicao for posicao, _, _ in self._marcadores]
            pixels = self._eixo.transData.transform(pontos)
            distancias = np.square(pixels[:, 0] - evento.x) + np.square(pixels[:, 1] - evento.y)
            indice = int(np.argmin(distancias))
            if distancias[indice] <= 12 ** 2:
                _, marca, nota = self._marcadores.pop(indice)
                marca.remove()
                nota.remove()
                self._canvas.draw_idle()
        self._ocultar()

    def limpar_marcadores(self):
        """Remove os marcadores fixados no gráfico."""
        if self._marcadores:
            for _, marca, nota in self._marcadores:
                marca.remove()
                nota.remove()
            self._marcadores.clear()
            self._numero_marcador = 0
            self._canvas.draw_idle()

    def _renderizar(self):
        if not self._blit or self._fundo is None:
            self._canvas.draw_idle()
            return
        self._canvas.restore_region(self._fundo)
        for artista in self._artistas:
            if artista.get_visible():
                self._eixo.draw_artist(artista)
        self._canvas.blit(self._eixo.figure.bbox)

    def fechar(self):
        """Solta eventos e remove os elementos do cursor."""
        self._ocultar()
        self.limpar_marcadores()
        for evento in self._eventos:
            self._canvas.mpl_disconnect(evento)
        for artista in self._artistas:
            artista.remove()
