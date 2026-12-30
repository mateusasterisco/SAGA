"""Sinais de operação locais. Um reprodutor independente de Tk, USB e motores."""
from io import BytesIO
from pathlib import Path
from threading import Thread, Condition
from time import monotonic
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import wave
import numpy as np

try:
    import winsound
except (ImportError, OSError):
    winsound = None


# Frequências em Hz e tempos em milissegundos. Sons originais do SAGA.
EVENTOS = {
    "medicao": ("Medição / AVG", [(740,75), (1109,115)]),
    "giro": ("Giro confirmado", [(1030,32)]),
    "ponto": ("Posição salva", [(622,45), (831,48)]),
    "fim": ("Varredura completa", [(554,65),(740,70),(1109,145)]),
    "erro": ("Falha na operação", [(415,115), (277,170)]),
}


def gerar(chave):
    taxa = 22050
    amostras = []
    for f, ms in EVENTOS[chave][1]:
        t = np.arange(round(taxa*ms/1000))/taxa
        env = np.minimum(1., t/.004)*np.minimum(1., (t[-1]-t)/.010)
        onda = np.sin(2*np.pi*f*t)+.13*np.sin(4*np.pi*f*t)
        amostras.extend((onda * env * np.exp(-1.6*t/(ms*.001)), np.zeros(330)))
    return taxa, (np.concatenate(amostras)*18000).astype("<i2")


def ler_wav(caminho):
    arquivo = Path(caminho)
    if arquivo.stat().st_size > 512000:
        raise ValueError("Escolha um som curto de até 500 KiB.")
    try:
        with wave.open(str(arquivo),"rb") as w:
            n, taxa, canais, bits = w.getnframes(), w.getframerate(), w.getnchannels(), w.getsampwidth()
            if (w.getcomptype() != "NONE" or bits != 2 or canais not in (1,2)
                    or not 8000 <= taxa <= 48000 or not 0 < n <= taxa):
                raise ValueError("Use WAV PCM de 16 bits, mono ou estéreo, 8 a 48 kHz, até 1 segundo.")
            b = w.readframes(n)
            if len(b) != 2*canais*n:
                raise ValueError("Áudio incompleto.")
            s = np.frombuffer(b, dtype="<i2").reshape(-1,canais).mean(axis=1)
            return taxa, s.astype("<i2")
    except (EOFError, wave.Error) as exc:
        raise ValueError("Arquivo WAV inválido.") from exc


def codificar(som, volume):
    taxa, s = som
    buf = BytesIO()
    with wave.open(buf,"wb") as w:
        w.setparams((1,2,taxa,0,"NONE","not compressed"))
        w.writeframes((s * (max(0,min(100,volume)) / 100.)).astype("<i2").tobytes())
    return buf.getvalue()


def evento_serie(acao, simulado, parado):
    if not simulado and not parado:
        return {"ponto":"ponto","giro_ok":"giro"}.get(acao)


class Sons:
    def __init__(self):
        self.ativos = {k: True for k in EVENTOS}
        self.ligado = True
        self.volume = 38
        self.amostras = {k: gerar(k) for k in EVENTOS}
        self.trava = Condition()
        self.pendente = None
        self.fim = False
        self.thread = None
        self.aviso = "" if winsound else "Saída de áudio indisponível. Os avisos visuais permanecem."
        self.nomes = {k:"Original" for k in EVENTOS}
        self.janela = None

    def emitir(self, chave, teste=False):
        if winsound is None or chave not in EVENTOS or self.volume == 0:
            return
        if not self.ligado or (not teste and not self.ativos[chave]):
            return
        with self.trava:
            if self.fim:
                return
            prioridade = {"erro":3, "fim":2, "medicao":1}.get(chave,0)
            if self.pendente and self.pendente[0] > prioridade:
                return
            # Um único aviso pendente. Não reproduza uma fila atrasada de giros.
            self.pendente = (prioridade,monotonic(),self.amostras[chave],self.volume)
            if self.thread is None:
                t = Thread(target=self._tocar, daemon=True, name="SAGA-sons")
                t.start()
                self.thread = t
            self.trava.notify()

    def _tocar(self):
        while True:
            with self.trava:
                self.trava.wait_for(lambda: self.fim or self.pendente is not None)
                if self.fim:
                    return
                prioridade,quando,som,volume = self.pendente
                self.pendente = None
            if not self.ligado or (prioridade == 0 and monotonic()-quando > .26):
                continue
            try:
                winsound.PlaySound(codificar(som,min(volume,self.volume)),
                                   winsound.SND_MEMORY | winsound.SND_NODEFAULT)
                self.aviso = ""
            except Exception as erro:
                self.aviso = "Confira a saída de áudio. " + str(erro)

    def fechar(self):
        with self.trava:
            self.pendente = None
            self.fim = True
            self.trava.notify_all()

    def configurar(self, pai):
        if self.janela is not None and self.janela.winfo_exists():
            self.janela.lift()
            return
        from saga_ciclo_tk import AgendaTk
        j = self.janela = tk.Toplevel(pai)
        j.title("SAGA   ·   Sons da bancada")
        j.transient(pai)
        agenda = AgendaTk(j)
        p = ttk.Frame(j,padding=18)
        p.pack(fill="both",expand=True)
        p.columnconfigure(1,weight=1)
        ligado = tk.BooleanVar(j,self.ligado)
        ttk.Checkbutton(p,text="Ativar sons",variable=ligado,
                        command=lambda:setattr(self,"ligado",ligado.get())).grid(row=0,column=0,sticky="w")
        ttk.Label(p,text="Volume do SAGA").grid(row=0,column=1,padx=8)
        ttk.Scale(p,from_=0,to=100,value=self.volume,command=lambda v:setattr(self,"volume",round(float(v)))).grid(
            row=0,column=2,columnspan=3,sticky="ew")
        ttk.Separator(p).grid(row=1,column=0,columnspan=5,sticky="ew",pady=12)

        def escolher(k, nome, original=False):
            caminho = None if original else filedialog.askopenfilename(
                parent=j,title="Som de "+EVENTOS[k][0],filetypes=[("WAV PCM", "*.wav")])
            if not original and not caminho:
                return
            try:
                self.amostras[k] = gerar(k) if original else ler_wav(caminho)
                self.nomes[k] = "Original" if original else Path(caminho).name
                nome.set(self.nomes[k][:22])
            except (OSError,ValueError) as exc:
                messagebox.showerror("Sons",str(exc),parent=j)

        for i,(k,(rotulo,_)) in enumerate(EVENTOS.items(),2):
            ativo = tk.BooleanVar(j,self.ativos[k])
            nome = tk.StringVar(j,self.nomes[k][:22])
            ttk.Checkbutton(p,text=rotulo,variable=ativo,command=lambda k=k,v=ativo:
                self.ativos.update({k:v.get()})).grid(row=i,column=0,sticky="w",pady=4)
            ttk.Label(p,textvariable=nome,width=22).grid(row=i,column=1,padx=8,sticky="w")
            ttk.Button(p,text="Ouvir",command=lambda k=k:self.emitir(k,True)).grid(row=i,column=2,padx=3)
            ttk.Button(p,text="WAV…",command=lambda k=k,n=nome:escolher(k,n)).grid(row=i,column=3,padx=3)
            ttk.Button(p,text="Restaurar",command=lambda k=k,n=nome:escolher(k,n,True)).grid(row=i,column=4,padx=3)
        ttk.Label(p,text="Os ajustes valem nesta sessão. Use WAV PCM de 16 bits com até 1 segundo. "
                  "O giro indica a posição estimada por passos confirmada pelo ESP32. "
                  "Em uma sequência de 1°, há um aviso por movimento confirmado. "
                  "Para sequências rápidas, mantenha apenas os avisos de falha e conclusão.",
                  wraplength=540,justify="left").grid(row=8,column=0,columnspan=5,sticky="w",pady=12)
        status = ttk.Label(p,wraplength=460,foreground="#FFB963")
        status.grid(row=9,column=0,columnspan=4,sticky="w")
        def atualizar():
            status.configure(text=self.aviso if self.ligado and self.volume else "Sons silenciados")
            agenda.agendar("estado",atualizar,500)
        atualizar()
        ttk.Button(p,text="Fechar",command=j.destroy).grid(row=9,column=4)


def avisar(widget, evento):
    if evento and isinstance(widget, tk.Misc):
        try:
            sons = getattr(widget._root(), "sons_saga", None)
            if sons:
                sons.emitir(evento)
        except (tk.TclError, AttributeError, RuntimeError, OSError):
            pass
