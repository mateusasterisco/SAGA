"""Vista do enlace em perspectiva e indicação angular, independente da porta serial."""

from functools import lru_cache
from math import cos, isfinite, pi, radians, sin
from time import monotonic
import tkinter as tk

from PIL import Image, ImageDraw, ImageFont, ImageTk


_FUNDO = "#10171C"
_PAINEL = "#182127"
_REGUA = "#344149"
_GRADE = "#28363C"
_TEXTO = "#EFF2ED"
_APOIO = "#A7B4B8"
_TX = "#58D5AF"
_RX = "#FFB963"
_VERDE = "#67deba"
_AA = 2


@lru_cache(maxsize=32)
def _fonte(tamanho, negrito):
    for nome in (("segoeuib.ttf", "DejaVuSans-Bold.ttf") if negrito else ("segoeui.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(nome, tamanho * _AA)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size=tamanho * _AA)
    except TypeError:
        return ImageFont.load_default()


def _graus(angulo):
    if angulo is None:
        return "—"
    return f"{round(angulo, 3):g}°".replace(".", ",")


class _Painel:
    """Desenho com coordenadas em pixels lógicos e suavização por superamostragem."""

    def __init__(self, largura, altura):
        self.imagem = Image.new("RGB", (largura * _AA, altura * _AA), _FUNDO)
        self.lapis = ImageDraw.Draw(self.imagem)

    def linha(self, pontos, cor, traco=1):
        self.lapis.line([(round(x*_AA), round(y*_AA)) for x, y in pontos],
                        fill=cor, width=max(1, round(traco*_AA)), joint="curve")

    def circulo(self, centro, raio, cor, fundo=None, traco=1):
        x, y = centro
        self.lapis.ellipse(((x-raio)*_AA, (y-raio)*_AA, (x+raio)*_AA, (y+raio)*_AA),
                           outline=cor, fill=fundo, width=max(1, round(traco*_AA)))

    def texto(self, x, y, texto, cor, tamanho=12, forte=False, ancora="mm"):
        self.lapis.text((x*_AA, y*_AA), texto, fill=cor, font=_fonte(tamanho, forte), anchor=ancora)

    def tripe(self, x, y, escala, cor):
        def linha(pontos, tinta=_APOIO, esp=1.6):
            self.linha([(x+u*escala, y+v*escala) for u, v in pontos], tinta, esp*escala)
        self.lapis.ellipse(((x-43*escala)*_AA, (y+69*escala)*_AA,
                            (x+43*escala)*_AA, (y+79*escala)*_AA), fill="#0b131b")
        # Coluna, sapatas e pernas trianguladas.
        linha([(-4, 0), (-4, 27), (4, 27), (4, 0)], cor, 2)
        linha([(0, 28), (0, 66)], _APOIO, 3)
        linha([(-4, 66), (4, 66)], _APOIO, 2)
        for lado in (-1, 1):
            linha([(lado*6, 33), (lado*29, 75)], _TEXTO, 2.2)
            linha([(lado*10, 33), (lado*23, 56), (lado*19, 58)], _APOIO, 1.6)
            linha([(lado*17, 53), (0, 61)], _APOIO)
            linha([(lado*24, 75), (lado*34, 75)], cor, 2)
        linha([(-12, 27), (12, 27), (12, 33), (-12, 33), (-12, 27)], cor, 1.9)

    def parabola(self, x, y, escala, azimute, elevacao, cor):
        """Projeta o refletor, os raios da parábola e o alimentador sobre o tripé."""
        az, el = radians(azimute), radians(elevacao)
        ca, sa, ce, se = cos(az), sin(az), cos(el), sin(el)
        # Em zero, RX olha para TX à esquerda. O observador vê um pouco do topo.
        def projetar(profundidade, lateral=0, altura=0):
            eixo = profundidade*ce - altura*se
            u = -ca*eixo - sa*lateral
            v = -sa*eixo + ca*lateral
            z = profundidade*se + altura*ce
            return x + escala*u, y + escala*(.34*v - .94*z)

        def aro(angulo, raio=1):
            return projetar(15*raio**2-10, 32*raio*cos(angulo), 32*raio*sin(angulo))

        def alimentador():
            foco = projetar(32)
            for ang in (pi/2, -pi/2, 0):
                self.linha([aro(ang), foco], cor, 1.45*escala)
            self.linha([projetar(30), projetar(39)], cor, 5*escala)
            self.circulo(foco, 2.7*escala, _TEXTO, cor)
            self.linha([projetar(43), projetar(55)], cor, 1.45*escala)
            self.linha([projetar(50, 0, -4), projetar(55), projetar(50, 0, 4)], cor, 1.45*escala)

        de_frente = -sa*ce*.94 + .34*se >= 0
        if not de_frente:
            alimentador()
        fundo = "#1B4238" if cor == _TX else "#392e23" if cor == _RX else _PAINEL
        meios = "#449980" if cor == _TX else "#b88a50" if cor == _RX else _REGUA
        # Para rotação contínua, mantenha visíveis as nervuras da face que está à frente.
        borda = [aro(2*pi*i/64) for i in range(65)]
        self.lapis.polygon([(u*_AA, v*_AA) for u, v in borda], fill=fundo)
        for i in range(8):
            lado = i*pi/4
            trilho = [aro(lado, t/12) for t in range(13)]
            self.linha(trilho, meios, 1.1*escala)
        self.linha(borda, cor, 2.3*escala)
        self.linha([projetar(-11), projetar(-17)], cor, 5*escala)
        if de_frente:
            alimentador()
        self.circulo((x, y), 4.4*escala, cor, _FUNDO, 1.65*escala)
        self.circulo((x, y), 1.3*escala, cor, cor)

    def ajustar_texto(self, texto, largura, tamanho):
        fonte = _fonte(tamanho, True)
        if fonte.getlength(texto) <= largura*_AA:
            return texto
        while texto and fonte.getlength(texto + "…") > largura*_AA:
            texto = texto[:-1]
        return texto + "…" if texto else ""

    def relogio(self, x, y, raio, angulo, leitura, titulo, cor, tx, elevacao=False):
        """O azimute aumenta no mesmo sentido nas duas torres, cada qual com seu zero."""
        sentido = 1 if tx else -1

        def ponto(a, r):
            # No plano vertical a elevação positiva aponta para cima nas duas torres.
            return x + sentido*r*cos(radians(a)), y + (-1 if elevacao else sentido)*r*sin(radians(a))

        a, b = (-90, 90) if elevacao else (0, 360)
        self.linha([ponto(t, raio) for t in range(a, b+1, 3)], _REGUA, 1.25)
        for grau in range(a, b+1, 10):
            forte = grau % 30 == 0
            self.linha([ponto(grau, raio-1), ponto(grau, raio-(6 if forte else 3))],
                       _APOIO if forte else _REGUA, 1.25 if forte else .9)
        self.linha([ponto(0, raio-8), (x, y)], _REGUA)
        if elevacao:
            self.linha([(x, y-raio), (x, y+raio)], _REGUA)
            for sinal in (1, -1):
                self.texto(x-sentido*6, y-sinal*(raio-3), "+90°" if sinal == 1 else "−90°",
                           _APOIO, 10, ancora="rm" if tx else "lm")
        else:
            self.linha([ponto(90, raio-8), ponto(270, raio-8)], _GRADE)
            self.linha([(x, y), ponto(180, raio-8)], _GRADE)
        self.texto(x+sentido*(raio+5), y, "0°", _APOIO, 10, ancora="lm" if tx else "rm")
        if leitura is not None:
            arco = angulo if -360 <= angulo <= 360 else angulo % 360
            n = max(1, int(abs(arco)/3))
            self.linha([ponto(arco*i/n, raio+2) for i in range(n+1)], cor, 2.25)
            self.linha([(x, y), ponto(angulo, raio-6)], cor, 2.25)
            self.circulo(ponto(angulo, raio-6), 2.9, cor, cor)
        self.circulo((x, y), 3.6, cor if leitura is not None else _APOIO, _PAINEL, 1.7)
        self.texto(x, y-raio-15, titulo, _APOIO, 11, True)
        self.texto(x, y+raio+17, _graus(leitura), _TEXTO if leitura is not None else _APOIO, 15, True)


def _renderizar(largura, altura, angulos, leituras, rotulo, confirmado, compacto):
    """Os vetores têm a ordem (Az A, El A, Az B, El B), mesmo quando falta uma leitura."""
    cena = _Painel(largura, altura)
    mostradores = largura >= 725 and altura >= 132 and not compacto
    margem = min(296, max(198, largura*.26)) if mostradores else 0
    largura_cena = largura - 2*margem
    meio = largura/2
    largo = largura_cena >= 315
    titulo = 11 if largo else 10
    status = cena.ajustar_texto(rotulo, largura_cena - (136 if largo else 68), titulo)
    cena.texto(meio, 14, status, _VERDE if confirmado else _APOIO, titulo, True)
    limite = altura - (5 if mostradores else 26)
    for x in range(int(margem+12), int(largura-margem-8), 20):
        for y in range(29, limite, 20):
            cena.lapis.rectangle((x*_AA, y*_AA, x*_AA+1, y*_AA+1), fill=_GRADE)

    escala = min((limite-22)/137, largura_cena/295, 1.3)
    off = max(62*escala, largura_cena*.203)
    y = 22 + (limite-22-137*escala)/2 + 57*escala
    tx, rx = margem+off, largura-margem-off
    cena.linha([(tx-52*escala, y+75*escala), (rx+52*escala, y+75*escala)], _REGUA)
    for u in range(int(tx+57*escala), int(rx-58*escala), 12):
        if abs(u-meio+3) > 17:
            cena.linha([(u, y), (u+6, y)], "#539C88", 1.25)
    if largo:
        for i in range(-1, 2):
            u = meio + i*9
            cena.linha([(u-3, y-4), (u+1, y), (u-3, y+4)], _TX, 1.6)
        cena.texto(meio, y+16, "S21", _APOIO, 11, True)

    for i, centro, cor, nome in ((0, tx, _TX, "A  ·  TX"), (2, rx, _RX, "B  ·  RX")):
        eh_tx = i == 0
        az, el = angulos[i:i+2]
        valor_az, valor_el = leituras[i:i+2]
        cena.tripe(centro, y, escala, cor)
        cena.parabola(centro, y, escala, az+180 if eh_tx else az, el,
                      cor if valor_az is not None or valor_el is not None else _APOIO)
        cena.texto(margem+12 if eh_tx else largura-margem-12, 14,
                   nome if largo else nome[0], cor, 12, True, "lm" if eh_tx else "rm")
        if mostradores:
            x = 0 if eh_tx else largura-margem
            cena.lapis.rectangle((x*_AA, 0, (x+margem)*_AA, altura*_AA), fill=_PAINEL)
            borda = margem if eh_tx else largura-margem
            cena.linha([(borda, 0), (borda, altura)], _REGUA)
            raio = min(43, (altura-64)/2, (margem-78)/4)
            for elevacao, angulo, leitura, titulo in ((False, az, valor_az, "AZIMUTE"),
                                                      (True, el, valor_el, "ELEVAÇÃO")):
                centro_x = x + margem*(.75 if elevacao else .25) + (-4 if eh_tx else 4)
                cena.relogio(centro_x, altura/2, raio, angulo, leitura, titulo, cor, eh_tx, elevacao)
        else:
            legenda = f"Az  {_graus(valor_az)}    El  {_graus(valor_el)}"
            tamanho = 12 if largura >= 395 else 10
            if _fonte(tamanho, True).getlength(legenda) > _AA*(largura/2-7):
                legenda = f"{_graus(valor_az)} / {_graus(valor_el)}"
                tamanho = 10
            cena.texto(largura*(.25 if eh_tx else .75), altura-13, legenda, cor, tamanho, True)
    return cena.imagem.resize((largura, altura), getattr(Image, "Resampling", Image).LANCZOS)


def _leitura(valor):
    """Uma leitura ausente afeta apenas o eixo correspondente."""
    return valor if valor is not None and isfinite(valor) else None


class Enlace(tk.Canvas):
    """Desenho das torres A e B. Azimutes são informados e elevações ajustadas à mão.

    Em cada torre, 0° de azimute aponta para a outra. Uma leitura de inclinação
    pode vir do sensor. O desenho só exibe os dados passados pela chamada.
    """

    def __init__(self, parent, tema, compacto=True):
        super().__init__(parent, width=254 if compacto else 680, height=133 if compacto else 152,
                         background=_FUNDO, highlightthickness=0, borderwidth=0)
        self._compacto = compacto
        self._item = self.create_image(0, 0, anchor="nw")
        self._imagem = None
        self._pedido = None
        self._estado = ((None,)*4, False, "Sem referência")
        self._desenho = self._partida = (0.,)*4
        self._inicio = self._duracao = 0.
        self.bind("<Configure>", self._solicitar)
        self.bind("<Map>", self._solicitar)
        self.bind("<Unmap>", self._cancelar)
        self.bind("<Destroy>", self._cancelar)

    def atualizar(self, azB, elB, confirmado=False, *, rotulo=None, az_tx=None, el_tx=None):
        """Recebe B (RX) e A (TX) em graus. None indica um eixo desconhecido."""
        leituras = tuple(map(_leitura, (az_tx, el_tx, azB, elB)))
        if rotulo is None:
            rotulo = "Sem referência" if all(v is None for v in leituras) else "Orientação das antenas"
        estado = (leituras, confirmado, rotulo)
        if estado == self._estado:
            return
        self._estado = estado
        inicio = list(self._desenho)
        for i, v in enumerate(leituras):
            if v is None:
                inicio[i] = 0.
            elif i in (0, 2):
                # Em 359° → 1°, anime pelo trajeto de 2°.
                inicio[i] = v + (inicio[i] - v + 180) % 360 - 180
        self._partida = tuple(inicio)
        self._inicio = monotonic()
        distancia = max(abs((v or 0) - origem) for v, origem in zip(leituras, self._partida))
        self._duracao = min(.46, .08+.003*distancia) if distancia else 0
        self._solicitar()

    def _cancelar(self, _=None):
        if self._pedido is not None:
            self.after_cancel(self._pedido)
            self._pedido = None

    def _solicitar(self, _=None):
        if self._pedido is None and self.winfo_ismapped():
            self._pedido = self.after(12, self._redessinar)

    def _redessinar(self):
        self._pedido = None
        w, h = self.winfo_width(), self.winfo_height()
        if not self.winfo_ismapped() or w < 165 or h < 85:
            return
        leituras, confirmado, rotulo = self._estado
        t = min(1, (monotonic()-self._inicio)/self._duracao) if self._duracao else 1
        peso = t*t*(3-2*t)
        self._desenho = tuple(origem + ((alvo or 0)-origem)*peso
                              for origem, alvo in zip(self._partida, leituras))
        quadro = _renderizar(w, h, self._desenho, leituras, rotulo, confirmado, self._compacto)
        self._imagem = ImageTk.PhotoImage(quadro, master=self)
        self.itemconfigure(self._item, image=self._imagem)
        if t < 1:
            self._pedido = self.after(24, self._redessinar)
