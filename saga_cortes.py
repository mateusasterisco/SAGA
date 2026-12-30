"""Seleção de um corte do enlace quando as duas torres mudam de posição."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog

from saga_indices_duplos import listar_cortes, ler_corte
from saga_ciclo_tk import AgendaTk
from saga_polar3d import abrir_diagrama_3d


def abrir_pares(pai,tema):
    nome=filedialog.askopenfilename(parent=pai,title="Índice de posições das duas torres",
        filetypes=[("Pares de S21","*pares_S21*.csv"),("CSV","*.csv")])
    if nome:
        Cortes(pai,tema,Path(nome))


class Cortes(tk.Toplevel):
    def __init__(self,pai,tema,path):
        super().__init__(pai)
        self.tema,self.path=tema,Path(path)
        self._agenda=AgendaTk(self)
        self.title("SAGA   ·   Cortes das duas torres")
        self.transient(pai.winfo_toplevel())
        self.configure(bg=tema["fundo"])
        self.geometry("690x480")
        self.minsize(545,370)
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="Cortes")
        self.bind("<Destroy>",self._fim,add="+")
        corpo=ttk.Frame(self,padding=14)
        corpo.pack(fill="both",expand=True)
        ttk.Label(corpo,text="S21 do enlace   ·   "+self.path.name,font=("Segoe UI",12,"bold")).pack(anchor="w")
        ttk.Label(corpo,text="Escolha a torre em teste. Cada linha reúne as medições feitas com a outra torre na mesma orientação programada.",wraplength=525).pack(anchor="w",pady=7)
        barra=ttk.Frame(corpo)
        barra.pack(fill="x",pady=(0,8))
        ttk.Label(barra,text="Torre em teste").pack(side="left")
        self.eixo=ttk.Combobox(barra,state="readonly",width=4,values=("A","B"))
        self.eixo.set("B")
        self.eixo.pack(side="left",padx=6)
        self.eixo.bind("<<ComboboxSelected>>",self._listar)
        self.botao=ttk.Button(barra,text="Abrir corte em 3D",style="BotaoAcento.TButton",command=self._abrir)
        self.botao.pack(side="right")
        tabela=ttk.Frame(corpo)
        tabela.pack(fill="both",expand=True)
        self.lista=ttk.Treeview(tabela,columns=("az","el","n"),show="headings",selectmode="browse")
        for c in self.lista["columns"]:
            self.lista.column(c,width=145,anchor="center")
        sb=ttk.Scrollbar(tabela,command=self.lista.yview)
        sb.pack(side="right",fill="y")
        self.lista.configure(yscrollcommand=sb.set)
        self.lista.pack(fill="both",expand=True)
        self.lista.bind("<Double-Button-1>",self._abrir)
        self.lista.bind("<<TreeviewSelect>>",self._selecionado)
        self.info=tk.StringVar(self)
        ttk.Label(corpo,textvariable=self.info,foreground="#ffc16a",wraplength=520).pack(anchor="w",pady=(8,0))
        self.ocupado=False
        self._listar()

    def _fim(self,evento):
        if evento.widget==self:
            self.pool.shutdown(wait=False,cancel_futures=True)

    def _executar(self,acao,concluir):
        self.ocupado=True
        self.botao.state(["disabled"])
        self.eixo.state(["disabled"])
        self.info.set("Lendo o índice de pares…")
        f=self.pool.submit(acao)
        def verificar():
            if not f.done():
                self._agenda.agendar("indice",verificar,75)
                return
            self.ocupado=False
            self.eixo.state(["!disabled"])
            try:
                concluir(f.result())
                self._selecionado()
            except Exception as exc:
                self.info.set(f"Confira o CSV de pares. {exc}")
        self._agenda.agendar("indice",verificar,70)

    def _listar(self,_=None):
        if self.ocupado:
            return
        self.lista.delete(*self.lista.get_children())
        teste=self.eixo.get()
        self.fixa="A" if teste=="B" else "B"
        for c,t in zip(("az","el","n"),("Azimute "+self.fixa,"Elevação "+self.fixa,"Posições de "+teste)):
            self.lista.heading(c,text=t)
        def preencher(cortes):
            self.itens=sorted(cortes.items(),key=lambda item:(-item[1],item[0]))
            for i,((az,el),n) in enumerate(self.itens):
                self.lista.insert("","end",iid=str(i),values=(f"{az:g}°",f"{el:g}°",n))
            if self.itens:
                self.lista.selection_set("0")
            else:
                self.info.set("Não há pares disponíveis para este corte.")
        self._executar(lambda:listar_cortes(self.path,teste),preencher)

    def _selecionado(self,_=None):
        if self.ocupado or not self.lista.selection():
            return
        _,n=self.itens[int(self.lista.selection()[0])]
        self.info.set("Este corte tem uma única direção. Para obter mais pontos, use Todas as combinações." if n<2 else
                      "A vista mostra S21 relativo para esta orientação da referência.")
        self.botao.state(["!disabled"])

    def _abrir(self,_=None):
        if self.ocupado or not self.lista.selection():
            return
        teste=self.eixo.get()
        chave,n=self.itens[int(self.lista.selection()[0])]
        nome=f"S21 de {teste} · {self.fixa} em Az {chave[0]:g}° / El {chave[1]:g}°"
        if self.path.name.startswith("SIMULACAO"):
            nome="SIMULAÇÃO · "+nome
        if "_gate" in self.path.name:
            nome+=" · Gate S21"
        self._executar(lambda:ler_corte(self.path,teste,chave),
                       lambda tabela:abrir_diagrama_3d(self,[(nome,tabela)],self.tema))
