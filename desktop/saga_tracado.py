"""Varredura progressiva. Nenhuma prévia entra no histórico ou em arquivos."""
from queue import Empty, Queue
import tkinter as tk
import numpy as np

class Amostras:
    def __init__(self, grade, correcao=None):
        self.freq = (grade.inicio_hz + grade.passo_hz * np.arange(grade.pontos)) / 1e6
        self.correcao = correcao
        self.fila = Queue()
        self.z = np.zeros((2,grade.pontos),complex)
        self.n = np.zeros(grade.pontos,dtype=np.int32)
        self.ultimo = None

    def receber(self, indices, a, b):
        # Não chama Tk e não executa cálculos na thread da porta.
        self.fila.put((indices,a,b))

    def atualizar(self):
        novo = False
        while True:
            try:
                i,a,b = self.fila.get_nowait()
            except Empty:
                break
            i = np.asarray(i,int)
            a,b = np.asarray(a,complex),np.asarray(b,complex)
            if self.correcao is not None:
                a,b = self.correcao.corrigir_lote(i,a,b)
            self.z[:,i] += (a,b)
            self.n[i] += 1
            self.ultimo = i[-1]
            novo = True
        return novo

    def magnitude(self):
        db = np.full(self.z.shape,np.nan)
        ok = self.n>0
        db[:,ok] = 20*np.log10(np.maximum(np.abs(self.z[:,ok])/self.n[ok],1e-300))
        return db

class Tracado(tk.Canvas):
    """Camada sobre o plotter de análise. Desaparece ao terminar ou cancelar."""
    def __init__(self, previa, amostras, gate):
        super().__init__(previa._canvas.get_tk_widget(), background=previa.tema["eixos_fundo"],highlightthickness=0)
        self.amostras, self.tema, self.gate = amostras, previa.tema, gate
        self.previa = previa
        self.bind("<Configure>",lambda e:self.desenhar())

    def atualizar(self):
        if self.amostras.atualizar():
            if not self.winfo_manager():
                self.place(x=0,y=0,relwidth=1,relheight=1)
            self.desenhar()

    def desenhar(self):
        w,h = self.winfo_width(), self.winfo_height()
        pontos = self.amostras
        if w<240 or h<100 or pontos.ultimo is None:
            return
        self.delete("all")
        tema=self.tema
        x0,x1,y0,y1=58,w-32,49,h-46
        db=pontos.magnitude()
        f=pontos.freq
        canais=[i for i,k in enumerate(("S11","S21")) if self.previa._tracos[k][0].get()] or [0,1]
        topo=max(0,10*np.ceil(np.nanmax(db[canais])/10))
        fundo=max(-160,min(-40,10*np.floor(np.nanmin(db[canais])/10)))
        def texto(x,y,t,cor=tema["suave"],anc="center"):
            self.create_text(x,y,text=t,fill=cor,anchor=anc,font=("Consolas",10))
        for j in range(6):
            x=x0+j*(x1-x0)/5
            y=y0+j*(y1-y0)/5
            self.create_line(x,y0,x,y1,fill=tema["borda"])
            self.create_line(x0,y,x1,y,fill=tema["borda"])
            texto(x,y1+16,f"{f[0]+j*(f[-1]-f[0])/5:.6g}")
            texto(x0-8,y,f"{topo-j*(topo-fundo)/5:g}",anc="e")
        texto(w/2,h-10,"Frequência (MHz)")
        texto(20,25,"dB")
        X=np.linspace(x0,x1,len(f))
        p=pontos.ultimo
        self.create_line(X[p],y0,X[p],y1,fill=tema["suave"],dash=(3,4))
        for c in canais:
            cor=tema["linhas"][c]
            Y=y0+(y1-y0)*np.clip((topo-db[c])/(topo-fundo),0,1)
            texto(x0+165*c,22,f"S{c+1}1  {db[c,p]:+.2f} dB",cor,"w")
            # Não ligue através de lacunas se o aparelho enviar pontos fora de ordem.
            bordas=np.flatnonzero(np.diff(np.r_[False,np.isfinite(Y),False]))
            for a,b in bordas.reshape(-1,2):
                step=max(1,(b-a)//(w*3))
                if b-a==1:
                    self.create_oval(X[a]-1,Y[a]-1,X[a]+1,Y[a]+1,outline=cor)
                else:
                    self.create_line(*np.column_stack((X[a:b:step],Y[a:b:step])).ravel(),fill=cor,width=1.8)
            self.create_oval(X[p]-3,Y[p]-3,X[p]+3,Y[p]+3,fill=cor,outline=cor)
        texto(x1,22,f"Prévia{' antes do gate' if self.gate else ''}   {f[p]:.6f} MHz",tema["texto"],"e")
