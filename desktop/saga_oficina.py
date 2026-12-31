"""Janela do editor para importar rasters, triangular e construir fractais em mm."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import ttk, filedialog
from PIL import Image, ImageDraw, ImageTk

from saga_editor import numero, gravar_documento
from saga_ciclo_tk import AgendaTk, observar_escrita
from saga_visual import FUNDO, BARRA, BORDA, TEXTO, VERDE, AMBAR, APOIO, AZUL
import saga_malha as m

IMAGENS = "*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp"
MODOS = ("Contorno", "Cobre", "Malha", "Fractalizar")
FRACTAIS = ("Triângulo de Sierpinski", "Gravata de Sierpinski", "Floco de Koch", "Tapete de Sierpinski")
OPERACOES = ("União","Diferença","Interseção","Exclusão","Traço em área","Faces atuais")


def _inteiro(v):
    n=numero(v)
    if n!=int(n):
        raise ValueError("Use números inteiros nos níveis, pontos, limiar e ruído.")
    return int(n)


def _fmt(v):
    return f"{v:,.3f}".rstrip("0").rstrip(".").translate(str.maketrans({",":".",".":","}))


def _n(n):
    return f"{n:,}".replace(",",".")


def _localizar():
    for chave in ("ProgramFiles","ProgramFiles(x86)","LOCALAPPDATA"):
        if not os.environ.get(chave):
            continue
        p=Path(os.environ[chave])
        if chave=="LOCALAPPDATA":
            p=p/"Programs"
        for rel in ("Inkscape/bin/inkscape.exe","Inkscape/inkscape.exe"):
            if (p/rel).is_file():
                return str(p/rel)
    return shutil.which("inkscape",path=os.pathsep.join(p for p in os.get_exec_path()
                         if Path(p).is_absolute() and Path(p)!=Path.cwd()))


def inkscape(editor):
    if not editor._ocioso():
        return
    app=_localizar()
    if not app:
        app=filedialog.askopenfilename(parent=editor,title="Localize o Inkscape instalado para abrir a cópia SVG",
              filetypes=[("Inkscape","inkscape.exe inkscape")])
        if not app:
            editor.mensagem.set("Sem Inkscape, use Vetorizar, Fractais e Malha diretamente no SAGA.")
            return
    if Path(app).name.lower() not in ("inkscape","inkscape.exe") or not Path(app).is_file():
        editor._erro(ValueError("Selecione o executável do Inkscape."))
        return
    path=filedialog.asksaveasfilename(parent=editor,title="Salvar uma cópia SVG para editar no Inkscape",
          defaultextension=".svg",initialfile="SAGA-edicao.svg",filetypes=[("Cópia SVG","*.svg")])
    if not path:
        return
    try:
        path=Path(path).resolve()
        if path.suffix.lower()!=".svg" or path.exists():
            raise ValueError("Escolha um nome SVG novo para preservar os arquivos existentes.")
        gravar_documento(path, editor.doc)
        if os.name=="nt" and hasattr(sys,"_MEIPASS"):
            import ctypes
            dll=ctypes.windll.kernel32.SetDllDirectoryW
            dll(None)
        else:
            dll=None
        try:
            subprocess.Popen([str(app),str(path)],cwd=path.parent,stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        finally:
            if dll:
                dll(sys._MEIPASS)
        editor.mensagem.set("Cópia enviada ao Inkscape. Para voltar, salve um SVG simples e use Abrir no SAGA.")
    except (ValueError,OSError) as exc:
        editor._erro(exc)


class Oficina(tk.Toplevel):
    def __init__(self,editor,pagina=0,path=None):
        super().__init__(editor)
        self.withdraw()
        self.editor=editor
        self.base=editor.doc
        self.ids=set(editor.sel)
        self.agenda=AgendaTk(self)
        self.title("SAGA    /    Vetorização, malhas e fractais")
        self.transient(editor.winfo_toplevel())
        self.configure(bg=FUNDO)
        self.geometry(f"{min(1080,self.winfo_screenwidth()-40)}x{min(688,self.winfo_screenheight()-90)}")
        self.minsize(760,510)
        self.imagem=self.arquivo=self.resultado=self.foto=self.cache=None
        self.variaveis=[]
        self._pronto=False
        self._zoom=1.
        self._dx=self._dy=0
        self._ancora=None
        self._layout()
        self.abas.select(pagina)
        self.bind("<Escape>",lambda _:self.destroy())
        self.bind("<Return>",lambda _:self.atualizar())
        self.bind("<Destroy>", self._encerrar,add="+")
        self.deiconify()
        self.grab_set()
        self._pronto=True
        if path:
            self.carregar(path)
        else:
            self.alterou()

    def _encerrar(self,ev):
        if ev.widget is self:
            self._pronto=False
            self.foto=self.imagem=self.cache=self.resultado=None

    def _texto(self,pai,msg,cor=APOIO,**kw):
        l=ttk.Label(pai,text=msg,foreground=cor,wraplength=295,justify="left",**kw)
        l.pack(fill="x",pady=(5,4))
        return l

    def _campo(self,pai,titulo,valor,opcoes=None):
        f=ttk.Frame(pai)
        f.pack(fill="x",pady=4)
        v=tk.StringVar(self,str(valor))
        self.variaveis.append(v)
        ttk.Label(f,text=titulo).pack(side="left")
        if opcoes:
            w=ttk.Combobox(f,textvariable=v,values=opcoes,state="readonly",width=max(9,min(23,max(map(len,opcoes))+1)))
        else:
            w=ttk.Entry(f,textvariable=v,width=10,justify="right")
        w.pack(side="right")
        observar_escrita(self,v,self.alterou)
        return v,w

    def _saida(self,pai,padrao):
        saida,self.saida_s_w=self._campo(pai,"Resultado",padrao,MODOS)
        nivel,w=self._campo(pai,"Subdivisões",0,tuple(map(str,range(0,10))))
        return saida,nivel,w

    def _layout(self):
        barra=ttk.Frame(self,padding=(15,10))
        barra.pack(fill="x")
        ttk.Label(barra,text="Geometria de antenas",font=("Segoe UI",15,"bold")).pack(side="left")
        ttk.Label(barra,text="DESENHO VETORIAL    /    mm",foreground=VERDE,font=("Segoe UI",9,"bold")).pack(side="right")
        rodape=ttk.Frame(self,padding=(15,9))
        rodape.pack(side="bottom",fill="x")
        self.inserir=ttk.Button(rodape,text="Inserir no desenho",style="BotaoAcento.TButton",command=self.aplicar)
        self.inserir.pack(side="right")
        ttk.Button(rodape,text="Cancelar",command=self.destroy).pack(side="right",padx=9)
        self.exportar=ttk.Button(rodape,text="Exportar malha…",command=self._exportar)
        self.exportar.pack(side="left")
        ttk.Button(rodape,text="Atualizar prévia",command=self.atualizar).pack(side="left",padx=7)
        self.aviso=ttk.Label(self,wraplength=745,foreground=AMBAR,justify="left")
        self.aviso.pack(side="bottom",fill="x",padx=16,pady=(3,1))
        corpo=ttk.Frame(self,padding=(12,0,12,4))
        corpo.pack(fill="both",expand=True)
        self.abas=ttk.Notebook(corpo,style="VNA.TNotebook",width=338)
        self.abas.pack(side="left",fill="y",padx=(0,12))
        img,fr,sel=[self._rolagem(n) for n in ("Imagem","Fractais","Seleção")]
        self.abas.bind("<<NotebookTabChanged>>",self._mudou_aba)
        ttk.Button(img,text="Escolher imagem…",style="BotaoAcento.TButton",command=self.escolher).pack(fill="x",pady=4)
        self.titulo=self._texto(img,"PNG, JPEG, BMP, TIFF ou WebP")
        self.saida_i,_=self._campo(img,"Resultado","Malha",MODOS+("Mosaico colorido",))
        self.largura_i,_=self._campo(img,"Largura final (mm)","100")
        self.limiar,self.limiar_w=self._campo(img,"Limiar   ·   0 a 255","128")
        self.inverter=tk.BooleanVar(self,False)
        self.inv=ttk.Checkbutton(img,text="Vetorizar as partes claras",variable=self.inverter,command=self.alterou)
        self.inv.pack(anchor="w",pady=2)
        self.ruido,self.ruido_w=self._campo(img,"Remover ruído (px)","2")
        self.tol,self.tol_w=self._campo(img,"Simplificar (px)","0,8")
        self.nivel_i,self.nivel_i_w=self._campo(img,"Subdivisões","1",tuple(map(str,range(10))))
        self.pontos,self.pontos_w=self._campo(img,"Pontos do mosaico","1200")
        self.dica_i=self._texto(img,"")
        self._texto(img,"VTracer    /    Shapely + GEOS",AZUL)
        self.modelo,_=self._campo(fr,"Modelo",FRACTAIS[0],FRACTAIS)
        self.largura_f,_=self._campo(fr,"Largura total (mm)","100")
        self.ordem,_=self._campo(fr,"Iterações","4",tuple(map(str,range(10))))
        self.ponte,self.ponte_w=self._campo(fr,"Recuo por lado (mm)","0")
        self.folga,self.folga_w=self._campo(fr,"Abertura central (mm)","2")
        self.refinar,self.refinar_w=self._campo(fr,"Refino da malha","0",tuple(map(str,range(6))))
        self.dica_f=self._texto(fr,"")
        self._texto(fr,"O desenho é centralizado na página. Verifique a alimentação, as ligações entre regiões e as dimensões antes de simular ou fabricar.",AMBAR)
        self._texto(sel,f"{len(self.ids)} objeto(s) selecionado(s)",VERDE,font=("Segoe UI",11,"bold"))
        padrao="Faces atuais" if m.sao_faces(self.editor._selecionados()) else "União"
        self.op,_=self._campo(sel,"Operação",padrao,OPERACOES)
        self.saida_s,self.nivel_s,self.nivel_s_w=self._saida(sel,"Malha")
        self.tol_s,self.tol_s_w=self._campo(sel,"Tolerância da curva (mm)","0,05")
        self.expandir,self.expandir_w=self._campo(sel,"Expandir / recuar (mm)","0")
        self.trocar=tk.BooleanVar(self,False)
        self.trocar_w=ttk.Checkbutton(sel,text="Substituir os objetos selecionados",variable=self.trocar,command=self.alterou)
        self.trocar_w.pack(anchor="w",pady=8)
        self._texto(sel,"Faces atuais exporta a seleção como está. Para recalcular a malha ou criar outra camada, escolha União ou outra operação.",VERDE)
        self._texto(sel,"O resultado vai para uma nova camada, na posição original. Sem substituição, as formas de origem continuam no desenho. Oculte a camada original para conferir os vazios.")
        self._texto(sel,"Diferença subtrai as demais formas da primeira na ordem do documento. Exclusão preserva recortes aninhados. Traço em área dá espessura a curvas abertas.")
        self._texto(sel,"Fractalizar remove o triângulo central de cada face a cada iteração. Malha preserva a área.",AZUL)
        painel=ttk.Frame(corpo)
        painel.pack(side="right",fill="both",expand=True)
        top=ttk.Frame(painel)
        top.pack(fill="x",pady=(0,5))
        self.legenda=ttk.Label(top,text="PRÉVIA",foreground=VERDE,font=("Segoe UI",9,"bold"))
        self.legenda.pack(side="left")
        ttk.Button(top,text="Ajustar",command=self.ajustar).pack(side="right")
        self.arestas=tk.BooleanVar(self,True)
        ttk.Checkbutton(top,text="Arestas",variable=self.arestas,command=self.desenhar).pack(side="right",padx=7)
        self.original=tk.BooleanVar(self,False)
        self.ver_original=ttk.Checkbutton(top,text="Original",variable=self.original,command=self.ajustar)
        self.ver_original.pack(side="right")
        self.info=ttk.Label(painel,text="",font=("Segoe UI",10,"bold"),foreground=TEXTO,wraplength=400)
        self.info.pack(side="bottom",anchor="w",pady=(7,0))
        self.cv=tk.Canvas(painel,bg=BARRA,highlightthickness=1,highlightbackground=BORDA,
                          width=350,height=270,cursor="fleur")
        self.cv.pack(fill="both",expand=True)
        painel.bind("<Configure>",lambda e:self.info.configure(wraplength=max(160,e.width-6)))
        self.cv.bind("<Configure>",lambda ev:self._repintar())
        self.cv.bind("<ButtonPress-1>",lambda e:setattr(self,"_ancora",(e.x-self._dx,e.y-self._dy)))
        self.cv.bind("<B1-Motion>",self._pan)
        self.cv.bind("<MouseWheel>",lambda e:self._ampliar(e,1.25 if e.delta>0 else .8))
        self.cv.bind("<Button-4>",lambda e:self._ampliar(e,1.25))
        self.cv.bind("<Button-5>",lambda e:self._ampliar(e,.8))
        self.cv.bind("<Double-Button-1>",lambda e:self.ajustar())

    def _rolagem(self,titulo):
        tab=ttk.Frame(self.abas)
        self.abas.add(tab,text=titulo)
        c=tk.Canvas(tab,bg=FUNDO,highlightthickness=0,width=300,height=300)
        sc=ttk.Scrollbar(tab,orient="vertical",command=c.yview)
        sc.pack(side="right",fill="y")
        c.pack(fill="both",expand=True)
        c.configure(yscrollcommand=sc.set)
        p=ttk.Frame(c,padding=(8,7))
        ident=c.create_window((0,0),window=p,anchor="nw")
        c.bind("<Configure>",lambda e:c.itemconfigure(ident,width=e.width))
        p.bind("<Configure>",lambda e:c.configure(scrollregion=c.bbox("all")))
        return p

    def _mudou_aba(self,e=None):
        if self._pronto:
            self.original.set(False)
            self._zoom=1.
            self._dx=self._dy=0
            self.alterou()

    def escolher(self):
        path=filedialog.askopenfilename(parent=self,title="Imagem para vetorizar",filetypes=[("Imagens",IMAGENS)])
        if path:
            self.carregar(path)

    def carregar(self,path):
        try:
            im=m.carregar(path)
        except (ValueError,OSError,OverflowError) as exc:
            self.agenda.cancelar("calcular")
            self.imagem=self.arquivo=self.cache=self.resultado=None
            self.titulo.config(text="PNG, JPEG, BMP, TIFF ou WebP")
            self.atualizar()
            self.aviso.config(text="Não foi possível abrir a imagem. "+str(exc))
            return
        self.imagem=im
        self.arquivo=Path(path)
        self.titulo.config(text=f"{self.arquivo.name[:35]}    ·    {im.width} × {im.height} px")
        self.cache=None
        self._mudou_aba()

    def _estado(self):
        i=self.abas.index("current")
        def ligar(w,sim):
            w.state(["!disabled" if sim else "disabled"])
        ligar(self.ver_original,i==0 and self.imagem is not None)
        if i==0:
            modo=self.saida_i.get()
            foto=modo=="Mosaico colorido"
            for w in (self.limiar_w,self.ruido_w,self.tol_w,self.inv):
                ligar(w,not foto)
            ligar(self.pontos_w,foto)
            ligar(self.nivel_i_w,modo in ("Malha","Fractalizar"))
            self.dica_i.config(text={
                "Malha":"Delaunay respeita o contorno e os vazios. Cada subdivisão multiplica as faces por quatro.",
                "Fractalizar":"Retira o centro de cada triângulo. Comece com uma subdivisão e confira os pontos de contato.",
                "Contorno":"Cria linhas fechadas editáveis. Limiar maior inclui mais tons escuros. Use 0 na simplificação para seguir os pixels.",
                "Cobre":"Preenche a silhueta e conserva os furos. A largura é medida na forma vetorizada, sem as margens.",
                "Mosaico colorido":"Imagem inteira em triângulos coloridos. Transparência sobre branco. Para geometria de cobre, escolha Malha."}[modo])
        elif i==1:
            j=FRACTAIS.index(self.modelo.get())
            ligar(self.ponte_w,j<2)
            ligar(self.folga_w,j==1)
            self.dica_f.config(text=("Com 0, os triângulos se encontram nos vértices. Para deixar cobre entre os vazios, tente recuar cada lado dos furos em 0,25 mm. Até 9 iterações, ou 6 com recuo."
                if j<2 else "Cada lado é dividido em três e recebe uma ponta externa. Até 6 iterações." if j==2 else
                "Cada quadrado é dividido em nove e o centro fica vazio. Até 4 iterações."))
        else:
            editar=self.op.get()!="Faces atuais"
            for w in (self.saida_s_w,self.tol_s_w,self.expandir_w,self.trocar_w):
                ligar(w,editar)
            ligar(self.nivel_s_w,editar and self.saida_s.get() in ("Malha","Fractalizar"))

    def alterou(self,*_):
        if not self._pronto:
            return
        self.resultado=None
        self.inserir.state(["disabled"])
        self.exportar.state(["disabled"])
        self._estado()
        self.agenda.cancelar("calcular")
        self.agenda.agendar("calcular",self.atualizar,320)
        self.aviso.config(text="Atualizando geometria…",foreground=APOIO)

    def calcular(self):
        centro=(self.base["w"]/2,self.base["h"]/2)
        i=self.abas.index("current")
        if i==0:
            if self.imagem is None:
                raise ValueError("Escolha uma imagem ou abra Fractais para gerar uma geometria sem arquivo.")
            largura=numero(self.largura_i.get())
            saida=self.saida_i.get()
            if saida=="Mosaico colorido":
                t,cores=m.mosaico(self.imagem,largura,centro,_inteiro(self.pontos.get()))
                return m.da_malha("Mosaico",t,cores,"Mosaico ilustrativo. As cores não definem as regiões de cobre.")
            chave=(_inteiro(self.limiar.get()),self.inverter.get(),_inteiro(self.ruido.get()),numero(self.tol.get()))
            if not self.cache or chave!=self.cache[0]:
                self.cache=(chave,m.vetorizar(self.imagem,*chave))
            g=m.dimensionar(self.cache[1],largura,centro)
            return m.da_regiao("Imagem · "+saida,g,saida,_inteiro(self.nivel_i.get()))
        if i==1:
            largura=numero(self.largura_f.get())
            nome=self.modelo.get()
            n,ref=_inteiro(self.ordem.get()),_inteiro(self.refinar.get())
            if nome in FRACTAIS[:2]:
                duplo=nome==FRACTAIS[1]
                g=m.sierpinski(largura,centro,n,2*numero(self.ponte.get()),duplo,numero(self.folga.get()) if duplo else 0.)
                if not hasattr(g,"geom_type"):
                    return m.da_malha(nome,m.subdividir(g,ref),aviso=(
                        "Contato apenas em vértices. Use recuo positivo para formar pontes de cobre." if n else ""))
            else:
                g=m.dimensionar(m.koch(n) if nome==FRACTAIS[2] else m.tapete(n),largura,centro)
            return m.da_regiao(nome,g,"Malha",ref)
        if self.editor.doc is not self.base or self.editor.sel!=self.ids:
            raise ValueError("A seleção mudou. Feche a prévia e selecione novamente.")
        if self.op.get()=="Faces atuais":
            return m.faces_atuais(self.editor._selecionados())
        g=m.selecao(self.editor._selecionados(),self.op.get(),numero(self.tol_s.get()),numero(self.expandir.get()))
        return m.da_regiao(self.op.get()+" · "+self.saida_s.get(),g,self.saida_s.get(),_inteiro(self.nivel_s.get()))

    def atualizar(self):
        self.agenda.cancelar("calcular")
        self.resultado=None
        self.inserir.state(["disabled"])
        self.exportar.state(["disabled"])
        self._estado()
        try:
            r=self.calcular()
            self.resultado=r
            x,y,X,Y=r.caixa
            direta=self.abas.index("current")==2 and self.op.get()=="Faces atuais"
            substituir=self.abas.index("current")==2 and self.trocar.get()
            manter=[s for s in self.base["items"] if not substituir or s["id"] not in self.ids]
            cabe=(len(manter)+len(r.caminhos)<=10000 and r.nos+sum(len(s["nodes"]) for s in manter)<=30000)
            avisos=[]
            if not cabe and not direta:
                avisos.append("Acima da capacidade da página. Reduza o detalhe ou exporte a malha diretamente.")
            if min(x,y)<-1e-7 or X>self.base["w"]+1e-7 or Y>self.base["h"]+1e-7:
                avisos.append("A geometria ultrapassa a página. Confira a escala.")
            if r.aviso:
                avisos.append(r.aviso)
            self.aviso.config(text=" ".join(avisos) or "Pronto para inserir em nova camada. Use a roda para ampliar e arraste a prévia.",
                              foreground=AMBAR if avisos else VERDE)
            tipo="TRIÂNGULO" if r.faces is not None else "CAMINHO"
            self.legenda.config(text=_n(len(r.caminhos))+"  "+tipo+("S" if len(r.caminhos)!=1 else ""))
            self.info.config(text=f"{_fmt(X-x)} × {_fmt(Y-y)} mm    ·    {_fmt(r.area)} mm²    ·    {_n(r.nos)} nós")
            if cabe and not direta:
                self.inserir.state(["!disabled"])
            if r.faces is not None:
                self.exportar.state(["!disabled"])
        except (ValueError,ArithmeticError,ImportError,OSError,m.geo.GEOSException,RuntimeError) as exc:
            self.aviso.config(text=str(exc),foreground=AMBAR)
            self.legenda.config(text="PRÉVIA")
            self.info.config(text="")
            self.resultado=None
        self.desenhar()

    def _pan(self,e):
        if self._ancora:
            self._dx,self._dy=e.x-self._ancora[0],e.y-self._ancora[1]
            self._repintar()

    def _ampliar(self,e,mult):
        z=max(1.,min(16.,self._zoom*mult))
        ratio=z/self._zoom
        self._dx=self._dx*ratio+(e.x-self.cv.winfo_width()/2)*(1-ratio)
        self._dy=self._dy*ratio+(e.y-self.cv.winfo_height()/2)*(1-ratio)
        self._zoom=z
        if z==1.:
            self._dx=self._dy=0
        self._repintar()

    def ajustar(self):
        self._dx=self._dy=0
        self._zoom=1.
        self.desenhar()

    def _repintar(self):
        self.agenda.agendar("desenhar",self.desenhar,34)

    def desenhar(self):
        self.agenda.cancelar("desenhar")
        cv=self.cv
        w,h=cv.winfo_width(),cv.winfo_height()
        if min(w,h)<50:
            return
        cv.delete("all")
        r=self.resultado
        if self.original.get() and self.imagem is not None and self.abas.index("current")==0:
            im=self.imagem
            escala=min((w-36)/im.width,(h-36)/im.height)*self._zoom
            x0=(w-im.width*escala)/2+self._dx
            y0=(h-im.height*escala)/2+self._dy
            tela=im.transform((w,h),Image.Transform.AFFINE,(1/escala,0,-x0/escala,0,1/escala,-y0/escala),
                              Image.Resampling.BILINEAR,fillcolor=(13,20,26,255))
        elif r is None:
            cv.create_text(w/2,h/2-13,text="Escolha uma imagem" if not self.imagem and self.abas.index("current")==0
                           else "Confira os parâmetros",font=("Segoe UI",15,"bold"),fill=TEXTO)
            cv.create_text(w/2,h/2+18,text="A prévia será exibida aqui",fill=APOIO)
            return
        else:
            tela=Image.new("RGB",(w,h),BARRA)
            d=ImageDraw.Draw(tela)
            for x in range(w//2%28,w,28):
                for y in range(h//2%28,h,28):
                    d.point((x,y),fill="#2d4049")
            x,y,X,Y=r.caixa
            escala=min((w-54)/max(X-x,1e-10),(h-54)/max(Y-y,1e-10))*self._zoom
            ox=(w-escala*(x+X))/2+self._dx
            oy=(h-escala*(y+Y))/2+self._dy
            borda="#6e4832" if self.arestas.get() else None
            if r.faces is not None:
                lote=(r.faces*escala+[ox,oy]).round().astype(int).reshape(-1,6).tolist()
            else:
                lote=[(a*escala+[ox,oy]).round().astype(int).ravel().tolist() for a in r.caminhos]
            for pts,cor in zip(lote,r.cores):
                if cor=="none":
                    d.line(pts+pts[:2],fill=VERDE,width=2)
                else:
                    d.polygon(pts,fill=cor,outline=borda)
        self.foto=ImageTk.PhotoImage(tela,master=self)
        cv.create_image(0,0,image=self.foto,anchor="nw")

    def aplicar(self):
        if self.resultado is None or self.inserir.instate(["disabled"]):
            return
        try:
            if self.editor.doc is not self.base or self.editor.sel!=self.ids:
                raise ValueError("O desenho mudou. Feche a prévia e tente novamente.")
            if m.inserir_resultado(self.editor,self.resultado,self.abas.index("current")==2 and self.trocar.get()):
                self.destroy()
        except (ValueError,OverflowError) as exc:
            self.aviso.config(text=str(exc),foreground=AMBAR)

    def _exportar(self):
        if self.resultado is None or self.resultado.faces is None:
            return
        path=filedialog.asksaveasfilename(parent=self,title="Exportar triangulação em milímetros",
                defaultextension=".csv",filetypes=[("Vértices, área e cor","*.csv"),("Malha plana OBJ","*.obj")])
        if not path:
            return
        try:
            m.exportar(self.resultado,path,self.base["h"])
            self.aviso.config(text="Malha salva em "+str(path),foreground=VERDE)
        except (OSError,ValueError) as exc:
            self.aviso.config(text=str(exc),foreground=AMBAR)
