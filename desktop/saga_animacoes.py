"""Aulas esquemáticas. Todos os quadros vêm de geometria local, sem dados da bancada."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import NamedTemporaryFile
import math
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from PIL import Image, ImageDraw, ImageFont, ImageTk
from saga_ciclo_tk import AgendaTk

TITULOS = ("S11 e S21", "Duas antenas", "Três antenas", "Time Gate")
TOTAL = 72
DURACAO = 90
BASE = "#0B141A"
LINHA = "#2A404A"
CINZA = "#9DB1BF"
BRANCO = "#ECF3F1"
VERDE = "#63D8B8"
AZUL = "#82C3F7"
AMBAR = "#FFC373"
TEXTOS = (
    "P1 transmite. S11 compara a onda refletida na entrada com a incidente. S21 relaciona a onda recebida em P2 à incidente em P1. Os dois parâmetros podem ser medidos na mesma varredura.",
    "Com uma antena conhecida e uma antena em teste, Friis permite estimar o ganho da segunda. Divida o resultado do enlace por dois em dB apenas se as duas antenas tiverem ganhos iguais.",
    "Meça os três pares nas mesmas condições. Cada enlace compensado estima a soma de dois ganhos. Ao somar os dois enlaces de X e subtrair o enlace AB, restam duas vezes o ganho de X.",
    "A IFFT do S21 complexo ajuda a localizar o percurso direto. A janela seleciona um intervalo de atrasos. A FFT devolve o traço filtrado. Ecos muito próximos podem ficar dentro da janela.",
)


from threading import local
_cache=local()


def fonte(tamanho, negrito):
    if not hasattr(_cache,"fontes"):
        _cache.fontes={}
    chave=(tamanho,negrito)
    if chave not in _cache.fontes:
        _cache.fontes[chave]=_obter_fonte(tamanho,negrito)
    return _cache.fontes[chave]


def _obter_fonte(tamanho, negrito):
    for nome in (("segoeuib.ttf" if negrito else "segoeui.ttf"),
                 ("DejaVuSans-Bold.ttf" if negrito else "DejaVuSans.ttf"), "arial.ttf"):
        try:
            return ImageFont.truetype(nome,tamanho)
        except OSError:
            continue
    return ImageFont.load_default()


def quadro(tema, indice):
    if tema not in range(len(TITULOS)):
        raise ValueError("Escolha um enlace.")
    i = indice % TOTAL
    img = Image.new("RGB",(800,306),BASE)
    d = ImageDraw.Draw(img)
    def linha(p,c=LINHA,l=2):
        d.line(p,fill=c,width=l)
    def ponto(x,y,r,c):
        d.ellipse((x-r,y-r,x+r,y+r),fill=c)
    def texto(x,y,s,c=BRANCO,t=16,b=False):
        d.text((x,y),s,font=fonte(t,b),fill=c)
    def antena(x,direcao,nome,c):
        # Mastro treliçado, corneta e alimentador.
        linha([(x-27,210),(x,111),(x+27,210)],c,3)
        for k in range(4):
            y = 126 + k*21
            z = 4 + k*5
            linha([(x-z,y),(x+z+5,y+21)],c)
            linha([(x+z,y),(x-z-5,y+21)],c)
        linha([(x-36,210),(x+36,210)],c,4)
        pts = [(x,94),(x+12*direcao,94),(x+46*direcao,76),
               (x+46*direcao,132),(x+12*direcao,114),(x,114),(x,94)]
        d.polygon(pts,fill="#19343E")
        linha(pts,c,3)
        linha([(x,104),(x-16*direcao,104),(x-16*direcao,152),(x-42*direcao,152)],c)
        ponto(x-42*direcao,152,4,c)
        texto(x-52,46,nome,c,17,True)
    def pulso(a,b,t,c):
        x = a[0]+(b[0]-a[0])*t
        y = a[1]+(b[1]-a[1])*t
        ang = math.degrees(math.atan2(b[1]-a[1],b[0]-a[0]))
        for raio in (8,16,24):
            d.arc((x-raio,y-raio,x+raio,y+raio),ang-44,ang+44,fill=c,width=3)
        ponto(x,y,4,c)

    for x in range(24,798,24):
        for y in range(48,220,24):
            ponto(x,y,1,"#182B33")
    texto(20,10,TITULOS[tema],BRANCO,18,True)
    texto(560,13,"Esquema   /   sem escala",CINZA,14)
    linha([(18,231),(782,231)])
    if tema == 3:
        # Eixo horizontal em unidades de tempo ilustrativas, sem valores RF inventados.
        linha([(62,58),(62,199),(754,199)],CINZA)
        texto(650,204,"atraso",CINZA,13)
        texto(75,50,"Impulso",CINZA,13)
        p = max(0.,min(1.,(i-16)/22.))
        if p>0:
            d.rectangle((205,55,380,198), fill="#12352F",outline=VERDE,width=2)
        for x,altura,cor,nome,larg in ((292,116,VERDE,"Direto",19),(565,64,AMBAR,"Eco",28)):
            texto(x-27,54,nome,cor,15,True)
            for k in range(x-86,x+86):
                if (k-x)%6 < 3:
                    v = altura*math.exp(-.5*((k-x)/larg)**2)
                    ponto(k,198-v,1,CINZA)
            valor = altura*(1.-p) if x>400 else altura
            linha([(k,198-valor*math.exp(-.5*((k-x)/larg)**2)) for k in range(x-86,x+86)],cor,3)
        texto(24,241,("1   Localize o sinal direto e as reflexões." if i<16 else
                        "2   Selecione uma janela ao redor do sinal direto." if i<42 else
                        "3   Compare S21 original e filtrado na mesma faixa."),VERDE,18,True)
        texto(24,272,"A largura de banda limita a separação temporal. O gate também altera a resposta.",CINZA,15)
    else:
        fase = i//24
        t = (i%24)/24
        if tema==0:
            a,b = "P1   /   TX","P2   /   RX"
            rotulo = ("Onda incidente","S11   /   reflexão","S21   /   transmissão")[fase]
            linha1 = ("O LiteVNA excita a porta 1.","Parte da onda retorna à porta 1.",
                      "A porta 2 recebe uma fração do sinal.")[fase]
            linha2 = "As etapas estão separadas apenas para explicar o percurso das ondas."
        elif tema==1:
            a,b = "A   /   REF","X   /   AUT"
            rotulo = ("1   Alinhar","2   Medir S21","3   Calcular")[fase]
            linha1 = ("Mesma polarização e distância conhecida R.",
                      "L = S21 (dB) + perda em espaço livre (dB)",
                      "G_X (dBi) = L - G_A (dBi)")[fase]
            linha2 = "Hipóteses de Friis, campo distante e planos de referência consistentes."
        else:
            a,b = (("A   /   R1","B   /   R2"),("A   /   R1","X   /   AUT"),("B   /   R2","X   /   AUT"))[fase]
            par = ("AB","AX","BX")[fase]
            rotulo = "Par "+par+"   /   "+str(fase+1)+" de 3"
            linha1 = "G_X = (L_AX + L_BX - L_AB) / 2"
            linha2 = "L de cada par = S21 em dB + perda em espaço livre da respectiva distância."
        linha([(94,211),(708,211)])
        antena(155,1,a,VERDE)
        antena(645,-1,b,AZUL)
        texto(310,52,rotulo,AMBAR,16,True)
        for x in range(210,590,14):
            linha([(x,104),(x+6,104)],LINHA)
        if tema==0 and fase<2:
            if fase==0:
                ponto(113+26*t,152,5,VERDE)
                pulso((139,145),(139,110),t,VERDE)
            else:
                pulso((139,110),(139,145),t,AMBAR)
                ponto(139-26*t,152,5,AMBAR)
        elif tema!=1 or fase==1:
            pulso((210,104),(573,104),t,VERDE)
        linha([(224,169),(576,169)],CINZA,1)
        for x in (224,576):
            linha([(x,162),(x,176)],CINZA)
        texto(325,179,"Distância R",CINZA,14)
        texto(24,241,linha1,VERDE,18,True)
        texto(24,272,linha2,CINZA,15)
    linha([(0,303),(round(800*(i+1)/TOTAL),303)],VERDE,3)
    return img


def salvar_gif(caminho, tema):
    destino=Path(caminho)
    if destino.suffix.lower() != ".gif":
        raise ValueError("Escolha um arquivo .gif.")
    imagens=[quadro(tema,i).convert("P",palette=getattr(Image,"Palette",Image).ADAPTIVE,colors=128)
             for i in range(TOTAL)]
    temporario=None
    try:
        with NamedTemporaryFile(dir=destino.parent,suffix=".gif",delete=False) as arq:
            temporario=Path(arq.name)
            imagens[0].save(arq,format="GIF",append_images=imagens[1:],save_all=True,
                            loop=0,duration=DURACAO,disposal=2,optimize=False)
        temporario.replace(destino)
    finally:
        if temporario:
            temporario.unlink(missing_ok=True)


class Aula(ttk.Frame):
    def __init__(self,pai):
        super().__init__(pai,padding=(0,8))
        self.agenda=AgendaTk(self)
        self.i=0
        self.rodando=False
        self.geracao=None
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="SAGA-GIF")
        self.bind("<Destroy>",self._fechar,add="+")
        barra=ttk.Frame(self)
        barra.pack(fill="x")
        self.tema=ttk.Combobox(barra,values=TITULOS,width=18,state="readonly")
        self.tema.current(0)
        self.tema.pack(side="left",padx=(0,6))
        self.tema.bind("<<ComboboxSelected>>",lambda _: self.reiniciar())
        self.play=ttk.Button(barra,text="Reproduzir",command=self.alternar,style="BotaoAcento.TButton")
        self.play.pack(side="left")
        ttk.Button(barra,text="Reiniciar",command=self.reiniciar).pack(side="left",padx=4)
        self.exportar=ttk.Button(barra,text="Salvar GIF…",command=self.salvar)
        self.exportar.pack(side="left")
        self.figura=tk.Canvas(self,height=306,width=1,bg=BASE,highlightthickness=0)
        self.figura.pack(fill="x",pady=(8,4))
        self.foto=None
        self.tag=self.figura.create_image(0,0,anchor="n")
        self.texto=ttk.Label(self,justify="left")
        self.texto.pack(fill="x")
        self.figura.bind("<Configure>",lambda _:self.agenda.agendar("desenhar",self.desenhar))
        self.bind("<Unmap>",lambda _:self.parar(),add="+")

    def _fechar(self,ev):
        if ev.widget is self:
            self.pool.shutdown(wait=False,cancel_futures=True)

    def desenhar(self):
        largura=self.figura.winfo_width()
        w=min(800,largura)
        if w<10:
            return
        h=round(w*306/800)
        img=quadro(self.tema.current(),self.i)
        if w<800:
            img=img.resize((w,h),getattr(Image,"Resampling",Image).LANCZOS)
        if int(self.figura.cget("height"))!=h:
            self.figura.configure(height=h)
        self.foto=ImageTk.PhotoImage(img,master=self.figura)
        self.figura.coords(self.tag,largura//2,0)
        self.figura.itemconfigure(self.tag,image=self.foto)
        self.texto.configure(text=TEXTOS[self.tema.current()],wraplength=max(100,largura-12))

    def parar(self):
        self.rodando=False
        self.agenda.cancelar("animar")
        self.play.configure(text="Reproduzir")

    def alternar(self):
        if self.rodando:
            self.parar()
        else:
            self.rodando=True
            self.play.configure(text="Pausar")
            self._avancar()

    def _avancar(self):
        if self.rodando:
            self.i=(self.i+1)%TOTAL
            self.desenhar()
            self.agenda.agendar("animar",self._avancar,DURACAO)

    def reiniciar(self):
        self.i=0
        self.desenhar()

    def salvar(self):
        if self.geracao is not None:
            return
        tema=self.tema.current()
        destino=filedialog.asksaveasfilename(parent=self,defaultextension=".gif",initialfile=TITULOS[tema]+".gif",
                                             filetypes=[("GIF animado","*.gif")])
        if destino:
            self.exportar.configure(text="Gerando…",state="disabled")
            self.geracao=self.pool.submit(salvar_gif,destino,tema)
            self._conferir()

    def _conferir(self):
        if not self.geracao.done():
            self.agenda.agendar("gif",self._conferir,150)
            return
        tarefa,self.geracao=self.geracao,None
        self.exportar.configure(text="Salvar GIF…",state="normal")
        try:
            tarefa.result()
        except Exception as exc:
            messagebox.showerror("GIF",str(exc),parent=self)
        else:
            messagebox.showinfo("GIF","Animação salva.",parent=self)
