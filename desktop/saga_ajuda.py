"""Painéis de equações e dicas de leitura na interface do SAGA."""

from functools import lru_cache
from io import BytesIO
import tkinter as tk
from tkinter import ttk

from matplotlib.font_manager import FontProperties
from matplotlib.mathtext import math_to_image
from PIL import Image, ImageTk

from saga_equacoes import EQUACOES


TITULOS = {
    "inicio": "Plotter · parâmetros S",
    "mom": "Dipolos · método dos momentos",
    "litevna": "LiteVNA · aquisição e calibração",
    "torre": "Torre · elevação e polarização",
    "duas": "Ganho · duas antenas",
    "tres": "Ganho · três antenas",
    "friis": "Ganho · Friis",
    "polar": "Diagrama polar",
    "ambiente": "Ambiente · tempo de voo e distância",
    "cad": "Camadas e dimensões",
}


class DicaFlutuante:
    def __init__(self, widget, texto, tema):
        self.widget = widget
        self.texto = texto
        self.tema = tema
        self.janela = None
        self._timer = None
        for evento in ("<Enter>", "<FocusIn>"):
            widget.bind(evento, self._agendar, add="+")
        for evento in ("<Leave>", "<FocusOut>", "<Unmap>", "<Destroy>", "<Escape>"):
            widget.bind(evento, self._ocultar, add="+")
        for evento in ("<Button-1>", "<Return>", "<space>"):
            widget.bind(evento, self._mostrar, add="+")

    def _agendar(self, _evento=None):
        if self._timer is None and self.janela is None:
            self._timer = self.widget.after(300, self._mostrar)

    def _mostrar(self, _evento=None):
        if self._timer is not None:
            self.widget.after_cancel(self._timer)
            self._timer = None
        if self.janela is not None or not self.widget.winfo_viewable():
            return
        tip = self.janela = tk.Toplevel(self.widget)
        tip.withdraw()
        tip.overrideredirect(True)
        tip.configure(background=self.tema["borda"])
        largura = min(400, max(160, self.widget.winfo_toplevel().winfo_width() - 36))
        tk.Label(tip, text=self.texto, justify="left", anchor="w", wraplength=largura,
                 background=self.tema["quadro_fundo"], foreground=self.tema["texto"],
                 padx=10, pady=8, font=("Segoe UI", 10)).pack(padx=1, pady=1)
        tip.update_idletasks()
        raiz = self.widget.winfo_toplevel()
        esquerda = raiz.winfo_rootx()
        direita = esquerda + raiz.winfo_width()
        y_base = self.widget.winfo_rooty()
        chao = raiz.winfo_rooty() + raiz.winfo_height()
        x = max(esquerda, min(self.widget.winfo_rootx() + 8, direita - tip.winfo_reqwidth() - 8))
        y = y_base + self.widget.winfo_height() + 6
        if y + tip.winfo_reqheight() > chao:
            y = max(raiz.winfo_rooty(), y_base - tip.winfo_reqheight() - 6)
        tip.geometry(f"{x:+d}{y:+d}")
        tip.deiconify()

    def _ocultar(self, _evento=None):
        if self._timer is not None:
            self.widget.after_cancel(self._timer)
            self._timer = None
        if self.janela is not None:
            self.janela.destroy()
            self.janela = None


@lru_cache(maxsize=128)
def _imagem_equacao(formula, cor):
    with BytesIO() as arquivo:
        math_to_image(f"${formula}$", arquivo, prop=FontProperties(size=11),
                      dpi=125, format="png", color=cor)
        return arquivo.getvalue()


def _linha_equacao(pai, nome, formula, dica, tema):
    linha = ttk.Frame(pai, padding=(0, 4, 0, 6))
    linha.pack(fill="x", anchor="w")
    ttk.Label(linha, text=nome, foreground=tema["primaria_escura"]).pack(anchor="w")
    original = Image.open(BytesIO(_imagem_equacao(formula, tema["texto"]))).convert("RGBA")
    legenda = ttk.Label(linha, text=nome, takefocus=True, cursor="hand2", padding=(4, 3))
    legenda.pack(anchor="w")
    imagem = None
    largura_atual = None

    def ajustar(evento=None):
        nonlocal imagem, largura_atual
        largura = original.width if evento is None else min(original.width, max(1, evento.width - 8))
        if largura == largura_atual:
            return
        altura = max(1, round(original.height * largura / original.width))
        versao = original if largura == original.width else original.resize((largura, altura), getattr(Image, "Resampling", Image).LANCZOS)
        imagem = ImageTk.PhotoImage(versao, master=legenda)
        legenda.configure(image=imagem)
        largura_atual = largura

    ajustar()
    linha.bind("<Configure>", ajustar, add="+")
    DicaFlutuante(legenda, dica, tema)


def criar_painel_equacoes(parent, chave, tema, *, titulo=None):
    painel = ttk.Frame(parent)
    corpo = ttk.Frame(painel, padding=(10, 6, 10, 6))
    criado = False
    aberto = False
    titulo = titulo or TITULOS[chave]

    def alternar():
        nonlocal criado, aberto
        aberto = not aberto
        if aberto:
            if not criado:
                for nome, formula, dica in EQUACOES[chave]:
                    _linha_equacao(corpo, nome, formula, dica, tema)
                criado = True
            corpo.pack(fill="x")
        else:
            corpo.pack_forget()
        botao.configure(text=f"{'▾' if aberto else '▸'} {titulo}")

    botao = ttk.Button(painel, text=f"▸ {titulo}", command=alternar)
    botao.pack(anchor="w")
    return painel
