"""Identidade visual, comandos de navegação e tratamento de foco do SAGA."""
import tkinter as tk
from tkinter import ttk

FUNDO="#10171D"
BARRA="#0D141A"
CARTAO="#18242B"
BORDA="#344149"
TEXTO="#EFF2ED"
APOIO="#B6C6CD"
CIANO="#58D5AF"
AMBAR="#FFB963"
VERDE="#58D5AF"
AZUL="#87BFF2"
TEMA=dict(fundo=FUNDO, quadro_fundo=CARTAO, fig_fundo=FUNDO, eixos_fundo="#0D1418",
          texto=TEXTO, suave=APOIO, primaria="#11684F", primaria_escura="#BCD5CE",
          primaria_clara="#19785C", acento_1=VERDE, acento_2=BORDA, borda=BORDA,
          linhas=[CIANO,AMBAR,AZUL,"#ED8A81","#B59AE5","#F4DC88","#84DBE3","#DFAED0","#BADD8F","#FF976E"])

def entradas(s):
    for nome in ("TEntry","TCombobox","TSpinbox","White.TEntry","White.TCombobox","White.TSpinbox","ComboCols.TCombobox"):
        s.configure(nome,fieldbackground="#1A252B",foreground=TEXTO,background="#1F2D34",arrowcolor=APOIO,
                    lightcolor="#1A252B",darkcolor="#1A252B",bordercolor="#415159",insertcolor=TEXTO,
                    selectbackground="#285C50",selectforeground=TEXTO,padding=(5,3))
        s.map(nome,fieldbackground=[("disabled","#141D21"),("readonly","#1A252B")],
              foreground=[("disabled","#809098"),("readonly",TEXTO)],
              bordercolor=[("focus",VERDE),("active","#69838D")],
              selectbackground=[("readonly","#1A252B")],selectforeground=[("readonly",TEXTO)])
    s.configure("VNA.TNotebook.Tab",padding=(12,6),borderwidth=0)
    s.map("VNA.TNotebook.Tab",background=[("selected","#20433D"),("active","#253339")],
          foreground=[("selected","#99F0D2")])
    s.configure("VNA.TButton",padding=(8,4),background="#26343B")
    s.map("VNA.TButton",background=[("disabled","#1B252A"),("pressed","#34534A"),("active","#34474F")])

def estilos(s,tema):
    s.configure(".",foreground=TEXTO,background=FUNDO,bordercolor=BORDA,font=("Segoe UI",9),
                selectbackground="#20594A",selectforeground=TEXTO,focuscolor=VERDE)
    for nome in ("TFrame","TLabel","TLabelframe","TLabelframe.Label","Card.TLabelframe","Card.TLabelframe.Label"):
        s.configure(nome,background=FUNDO,foreground=TEXTO)
    for nome in ("TLabelframe","Card.TLabelframe"):
        s.configure(nome,borderwidth=1,relief="solid",bordercolor=BORDA,darkcolor=BORDA,lightcolor=BORDA)
        s.configure(nome+".Label",font=("Segoe UI",10,"bold"),foreground="#D5E2DF")
    s.configure("TNotebook",borderwidth=0,tabmargins=0,background=FUNDO,bordercolor=FUNDO,
                lightcolor=FUNDO,darkcolor=FUNDO)
    s.layout("TNotebook.Tab",[("Notebook.padding",{"sticky":"nswe","children":[("Notebook.label",{"sticky":"nswe"})]})])
    s.configure("TNotebook.Tab",padding=(11,6),background=CARTAO,foreground=APOIO,
                font=("Segoe UI",9),focuscolor=VERDE,borderwidth=0)
    s.map("TNotebook.Tab",background=[("selected","#20433D"),("active","#26343B")],
          foreground=[("selected","#99F0D2"),("active",TEXTO)])
    s.layout("Principal.TNotebook.Tab",[("null",{})])
    s.configure("Principal.TNotebook",padding=0,borderwidth=0,tabmargins=0)
    s.configure("TSeparator",background=BORDA,bordercolor=BORDA,lightcolor=BORDA,darkcolor=BORDA)
    s.configure("TButton",borderwidth=0,relief="flat",padding=(10,5),background="#26343B",
                foreground=TEXTO,font=("Segoe UI",9),focuscolor=VERDE)
    s.map("TButton",background=[("disabled","#1B252A"),("pressed","#34534A"),("active","#34474F")],
          foreground=[("disabled","#86949A")])
    for nome,cor,ativo in (("BotaoAcento.TButton",VERDE,"#7BE5C4"),("Parar.TButton","#FFA797","#FFB9AD")):
        s.configure(nome,background=cor,foreground="#09241B",font=("Segoe UI",9,"bold"),padding=(11,5))
        s.map(nome,foreground=[("disabled","#81928F"),("!disabled","#09241B")],
              background=[("disabled","#20302F"),("pressed","#57B49C"),("active",ativo)])
    # Ferramentas agrupadas, com o estado selecionado visível também pelo teclado.
    s.layout("Ferramenta.TRadiobutton", s.layout("TButton"))
    s.configure("Ferramenta.TRadiobutton", padding=(9,5), anchor="center",
                font=("Segoe UI",9,"bold"), background="#18242B", foreground="#C6D5DC")
    s.map("Ferramenta.TRadiobutton",
          background=[("disabled","#151E23"),("selected","#65D5B5"),("active","#2B4348")],
          foreground=[("disabled","#76848B"),("selected","#08201A"),("active","#F0F9FC")])
    for nome in ("TCheckbutton","TRadiobutton"):
        s.configure(nome,background=FUNDO,foreground=TEXTO,focuscolor=BORDA,indicatorbackground="#33464F")
        s.map(nome,background=[("active","#1D2F30")],foreground=[("disabled","#829094")],
              indicatorbackground=[("selected","#157D62")],indicatorforeground=[("selected","white")])
    s.configure("Horizontal.TProgressbar",troughcolor="#1F3038",bordercolor=FUNDO,
                background=VERDE,lightcolor=VERDE,darkcolor=VERDE,thickness=8)
    s.configure("Treeview",rowheight=28,background=CARTAO,fieldbackground=CARTAO,borderwidth=0)
    s.configure("Treeview.Heading",background="#23363E",foreground="#D5E8E6",relief="flat",padding=(5,6),font=("Segoe UI",9,"bold"))
    s.map("Treeview.Heading",background=[("active","#2A4C48")])
    s.map("Treeview",background=[("selected","#23544B")],foreground=[("selected","white")])
    for nome in ("Vertical.TScrollbar","Horizontal.TScrollbar"):
        s.configure(nome,background="#384951",troughcolor=FUNDO,arrowcolor=APOIO,
                    borderwidth=0,arrowsize=11,lightcolor=FUNDO,darkcolor=FUNDO,bordercolor=FUNDO)
        s.map(nome,background=[("active","#5E747B")])
    s.configure("Horizontal.TProgressbar",background=VERDE,troughcolor="#253338",thickness=6,
                borderwidth=0,bordercolor=FUNDO,darkcolor=VERDE,lightcolor=VERDE)
    s.configure("Monitor.TCheckbutton",background=BARRA)
    s.configure("Linha.TButton",background=CARTAO,foreground=TEXTO,anchor="w",padding=5)
    s.configure("Barra.TButton",background="#223037",padding=(10,6),font=("Segoe UI",9))
    entradas(s)

_GRUPOS=(("BANCADA", (0,1,2)),("ANÁLISE", (3,4,5,6)),("FERRAMENTAS",(8,9)),("GUIA",(7,)))
_NOMES=("Plotter","LiteVNA","Torres","Duas antenas","Três antenas","Friis","Polar e 3D","Sobre e roteiro","Desenho","Enlaces")
class Navegacao(tk.Frame):
    def __init__(self, pai, app):
        super().__init__(pai,bg=BARRA,bd=0,width=165)
        self.app=app
        self.pack_propagate(False)
        self.compacta=self.manual=None
        self.atual=-1
        self.marca=tk.Button(self,text="  SAGA",image=app.icones[8],compound="left",command=self.alternar,
                font=("Segoe UI",16,"bold"),fg=TEXTO,bd=0,activeforeground=VERDE,
                activebackground=CARTAO,bg=BARRA,cursor="hand2",relief="flat",pady=6)
        self.marca.pack(fill="x")
        self.base=tk.Frame(self,bg=BARRA)
        self.base.pack(side="bottom",fill="x")
        self.toggle=tk.Button(self.base,fg=APOIO,bg=BARRA,activebackground=CARTAO,activeforeground=VERDE,bd=0,
                  command=self.alternar,relief="flat",cursor="hand2",font=("Segoe UI",9),pady=7)
        self.toggle.pack(fill="x")
        self.rotulos=[]
        self.botoes={}
        self.barras={}
        for titulo,ids in _GRUPOS:
            rotulo=tk.Label(self,text=titulo,bg=BARRA,fg="#90A3A9",font=("Segoe UI",8,"bold"),anchor="w",padx=17)
            rotulo.pack(fill="x",pady=(13,4))
            self.rotulos.append((rotulo,titulo))
            for i in ids:
                linha=tk.Frame(self,bg=BARRA)
                linha.pack(fill="x",pady=1)
                self.barras[i]=tk.Frame(linha,bg=BARRA,width=3)
                self.barras[i].pack(side="left",fill="y")
                b=tk.Button(linha,text="   "+_NOMES[i],image=app.icones_abas[i],compound="left",
                            anchor="w",padx=13,pady=7,cursor="hand2",font=("Segoe UI",10),
                            bg=BARRA,fg=TEXTO,relief="flat",bd=0,highlightthickness=0,
                            activebackground="#26373C",activeforeground=VERDE,command=lambda n=i:app.caderno.select(n))
                b.bind("<Enter>",lambda _,n=i:self._dica(n))
                b.bind("<Leave>",lambda _:self._fim())
                b.pack(side="left",fill="x",expand=True)
                self.botoes[i]=b
                pai.bind(f"<Control-KeyPress-{(i+1)%10}>",
                         lambda event, n=i: self._ir(n), add="+")
        self.dica=None
        pai.bind("<Configure>",lambda e: self.ajustar() if e.widget is pai else None,add="+")
        pai.bind("<Control-b>",lambda e:self.alternar(),add="+")
        self.ajustar()
    def _ir(self, i):
        self._fim()
        self.app.caderno.select(i)
        self.app.caderno.focus_set()
        return "break"

    def _fim(self):
        if self.dica is not None:
            self.dica.destroy()
            self.dica=None
    def _dica(self,i):
        self._fim()
        b=self.botoes[i]
        self.dica=tk.Label(self.app.raiz,text=f"{_NOMES[i]}   ·   Ctrl+{(i+1)%10}",fg=TEXTO,bg="#294049",padx=9,pady=5)
        self.dica.place(x=self.winfo_width()+3,y=b.winfo_rooty()-self.app.raiz.winfo_rooty())
        self.dica.lift()
    def alternar(self):
        self.manual=not self.compacta
        self._fim()
        self.ajustar()
    def ajustar(self,e=None):
        w,h=self.app.raiz.winfo_width(),self.app.raiz.winfo_height()
        pequena=w<1220 if self.manual is None else self.manual
        curta=h<720
        mini=h<590
        estado=(pequena,curta,mini)
        if estado==getattr(self,"_estado",None): return
        self._estado=estado
        self.compacta=pequena
        self.configure(width=53 if pequena else 174)
        self.marca.configure(text="" if pequena else "  SAGA",pady=3 if curta else 8)
        self.toggle.configure(text="»" if pequena else "‹   Recolher   ·   Ctrl+B")
        for lab,titulo in self.rotulos:
            lab.configure(text="·" if pequena else titulo,anchor="center" if pequena else "w",pady=0)
            if mini:
                lab.pack_forget()
            else:
                if not lab.winfo_manager():
                    grupo = next(ids for nome,ids in _GRUPOS if nome == titulo)
                    lab.pack(fill="x",before=self.botoes[grupo[0]].master)
                lab.pack_configure(pady=(1 if curta else 10,1 if curta else 4))
        for i,b in self.botoes.items():
            b.configure(text="" if pequena else "   "+_NOMES[i],anchor="center" if pequena else "w",
                        pady=1 if mini else 4 if curta else 7,padx=0 if pequena else 13)
    def selecionar(self,i):
        if self.atual==i: return
        self.atual=i
        for j,b in self.botoes.items():
            b.configure(bg="#193D36" if i==j else BARRA,fg="#AEF9DC" if i==j else "#D0DEE2",
                        font=("Segoe UI",10,"bold" if i==j else "normal"))
            self.barras[j].configure(bg=VERDE if i==j else BARRA)

def barra_grafico(barra):
    """Integra a barra do Matplotlib à paleta do instrumento."""
    def pintar(w):
        try:
            if "background" in w.keys(): w.configure(background=CARTAO)
            if "foreground" in w.keys(): w.configure(foreground=TEXTO)
            if isinstance(w,(tk.Button,tk.Checkbutton)):
                w.configure(activebackground="#34514C",activeforeground=TEXTO,relief="flat",
                            highlightthickness=0,bd=1)
                if isinstance(w,tk.Checkbutton): w.configure(selectcolor="#246554")
                if getattr(w,"_image_file",None) and hasattr(barra,"_set_image_for_button"):
                    barra._set_image_for_button(w)
        except (ValueError,tk.TclError,AttributeError):
            pass
        for child in w.winfo_children(): pintar(child)
    pintar(barra)
    return barra
