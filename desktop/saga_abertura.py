"""Área inicial do Plotter. Não abre arquivos nem cria séries de demonstração."""
import tkinter as tk
from tkinter import ttk


class PlotterVazio(tk.Frame):
    def __init__(self, pai, tema, abrir, medir):
        fundo = tema["eixos_fundo"]
        super().__init__(pai, bg=fundo)
        centro = tk.Frame(self, bg=fundo)
        centro.place(relx=.5, rely=.5, anchor="center")
        icone = tk.Canvas(centro, bg=fundo, width=60, height=54, highlightthickness=0)
        icone.pack(pady=(0, 12))
        cor = tema["acento_1"]
        icone.create_line(14,45,14,6,36,6,46,16,46,45,14,45, fill=cor, width=2, joinstyle="round")
        icone.create_line(36,6,36,16,46,16, fill=cor, width=2)
        for y, x in ((23,39), (29,39), (35,33)):
            icone.create_line(21,y,x,y,fill=tema["suave"],width=2)
        self.titulo = tk.Label(centro, font=("Segoe UI", 14, "bold"), bg=fundo, fg=tema["texto"])
        self.titulo.pack()
        self.texto = tk.Label(centro, font=("Segoe UI", 10), bg=fundo, fg=tema["suave"], wraplength=490)
        self.texto.pack(pady=(3,16))
        acoes = tk.Frame(centro, bg=fundo)
        acoes.pack()
        ttk.Button(acoes, text="Abrir arquivos…   Ctrl+O", command=abrir,
                   style="BotaoAcento.TButton").pack(side="left", padx=4)
        ttk.Button(acoes, text="Ir para LiteVNA", command=medir).pack(side="left", padx=4)
        self.mensagem()

    def mensagem(self, aviso=None):
        self.titulo.configure(text="Configure a série" if aviso else "Abra uma medição")
        self.texto.configure(text=aviso or "Selecione um arquivo CSV, Touchstone ou Excel para visualizar os dados.")
