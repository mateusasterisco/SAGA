"""Visor do LiteVNA em janela independente, com uma só leitura por vez."""

from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk
from saga_ciclo_tk import AgendaTk


_INTERVALOS = {"250 ms": 0.25, "500 ms": 0.5, "1 s": 1.0, "2 s": 2.0, "5 s": 5.0}
_ESCALAS = ("Ajustar", "100%", "150%", "200%", "300%")
_CIANO, _VERDE, _AMBAR = "#65c7ff", "#58dfbb", "#ffbe69"


class VisorAoVivo:
    """Todas as operações de interface são feitas no Tk.

    A captura usa a fila serial da aquisição. Uma leitura iniciada termina
    antes de outra operação. Cancelar uma tela no meio do fluxo serial pode
    deixar bytes residuais, por isso fechar o visor só suspende novos quadros.
    """

    def __init__(self, aba, tema):
        self._aba = aba
        self._tema = tema
        self._janela = None
        self._agenda = AgendaTk(aba)
        self._tela_agenda = None
        self._imagem = self._foto = None
        self._instrumento = None
        self._falha = ""
        self._iniciado = 0
        self._estado = "Fechado"
        self._pausado = False
        self._fixo = tk.BooleanVar(aba, value=True)
        self._rle = tk.BooleanVar(aba, value=False)
        self._intervalo = tk.StringVar(aba, value="1 s")
        self._escala = tk.StringVar(aba, value="Ajustar")
        self.tarefa = None

    @property
    def estado(self):
        return self._estado

    def abrir(self):
        if getattr(self._aba, "aviso_serial", ""):
            self._aba._status.set(self._aba.aviso_serial)
            return
        if self._janela is not None:
            self._janela.deiconify()
            self._janela.lift()
            return
        janela = self._janela = tk.Toplevel(self._aba)
        self._tela_agenda = AgendaTk(janela)
        janela.bind("<Destroy>", self._destruida, add="+")
        janela.title("SAGA  ·  Visor ao vivo do LiteVNA")
        janela.configure(background=self._tema["fundo"])
        janela.protocol("WM_DELETE_WINDOW", self.fechar)
        janela.bind("<Escape>", lambda _: self.fechar())
        janela.geometry(f"{min(620, janela.winfo_screenwidth()-32)}x{min(525, janela.winfo_screenheight()-80)}")
        self._pausado = False
        self._falha = ""
        self._iniciado = 0
        self._acima = None
        self._origem = (0, 0)
        self._mensagem = None
        self._deslocamento = (0, 0)

        cabecalho = ttk.Frame(janela, padding=(12, 10, 12, 8))
        cabecalho.pack(fill="x")
        self._indicador = ttk.Label(cabecalho, font=("Segoe UI", 10, "bold"))
        self._indicador.pack(side="left")
        ttk.Checkbutton(cabecalho, text="Sempre visível", variable=self._fixo,
                        command=self._fixar).pack(side="right")
        self._hora = ttk.Label(cabecalho, foreground=self._tema["suave"])
        self._hora.pack(side="left", padx=10)

        rodape = ttk.Frame(janela, padding=(12, 8, 12, 9))
        rodape.pack(side="bottom", fill="x")
        linha = ttk.Frame(rodape)
        linha.pack(fill="x")
        self._alternar = ttk.Button(linha, text="Pausar", command=self._pausar, width=8)
        self._alternar.pack(side="left", padx=(0, 8))
        ttk.Label(linha, text="Intervalo").pack(side="left")
        ttk.Combobox(linha, state="readonly", width=7, values=tuple(_INTERVALOS),
                     textvariable=self._intervalo).pack(side="left", padx=(5, 9))
        ttk.Checkbutton(linha, text="RLE8", variable=self._rle).pack(side="left")
        self._salvar = ttk.Button(linha, text="Salvar PNG…", command=self._exportar,
                                  state="disabled", style="VNA.TButton")
        self._salvar.pack(side="right")
        zoom = ttk.Combobox(linha, state="readonly", width=7, values=_ESCALAS,
                            textvariable=self._escala)
        zoom.pack(side="right", padx=(10, 7))
        zoom.bind("<<ComboboxSelected>>", self._ajustar)
        self._detalhe = ttk.Label(rodape, wraplength=475, justify="left")
        self._detalhe.pack(anchor="w", pady=(6, 0))
        rodape.bind("<Configure>", lambda e: self._detalhe.configure(wraplength=max(240, e.width-28)))
        janela.minsize(475, 285)
        linha.bind("<Map>", lambda _: janela.minsize(max(475, linha.winfo_reqwidth()+25), 285))

        self._tela = tk.Canvas(janela, background="#090f16", highlightthickness=1,
                               highlightbackground="#26394c", width=480, height=250)
        self._tela.pack(fill="both", expand=True, padx=10)
        self._tela.bind("<Configure>", self._redesenhar)
        self._tela.bind("<MouseWheel>", self._zoom)
        self._tela.bind("<ButtonPress-1>", self._segurar)
        self._tela.bind("<B1-Motion>", self._arrastar)
        self._tela.bind("<Double-Button-1>", lambda _: self._ajustar())
        self._limpar_imagem()
        self._fixar()
        self._ciclo()

    def fechar(self):
        if self._janela is not None:
            self._janela.destroy()
        if self._aba._encerrar is not None:
            self._agenda.cancelar("visor")

    def _destruida(self, evento):
        if evento.widget is not self._janela:
            return
        self._janela = self._tela_agenda = None
        self._imagem = self._foto = None
        self._estado = "Fechado"
        self._agenda.cancelar("visor")
        # Termine apenas a consulta ao resultado de uma leitura já em trânsito.
        if self.tarefa is not None and self._aba._encerrar is None:
            self._agenda.agendar("visor", self._ciclo, 60)

    def _fixar(self):
        alvo = self._fixo.get() and not self._modal()
        if alvo != self._acima:
            self._janela.attributes("-topmost", alvo)
            self._acima = alvo

    def _modal(self):
        try:
            return self._aba.grab_current() is not None
        except (KeyError, tk.TclError):
            return True

    def _pausar(self):
        self._pausado = not self._pausado
        self._falha = ""
        self._alternar.configure(text="Retomar" if self._pausado else "Pausar")
        self._iniciado = 0
        self._ciclo()

    def _informar(self, estado, cor, detalhe):
        if self._mensagem == (estado, cor, detalhe):
            return
        self._mensagem = estado, cor, detalhe
        self._estado = estado
        self._indicador.configure(text=f"●  {estado}", foreground=cor)
        self._detalhe.configure(text=detalhe)

    def _limpar_imagem(self):
        self._imagem = self._foto = None
        self._deslocamento = (0, 0)
        self._hora.configure(text="Sem quadro")
        self._salvar.state(["disabled"])
        self._redesenhar()

    def _receber(self):
        tarefa, self.tarefa = self.tarefa, None
        try:
            quadro = tarefa.result()
        except Exception as erro:
            if self._instrumento is self._aba._vna:
                self._falha = str(erro) or "Falha na leitura da tela."
                if not self._aba._esta_conectado():
                    self._aba._atualizar_botoes()
            return
        if (self._janela is None or self._pausado or self._instrumento is not self._aba._vna
                or not self._aba._esta_conectado()):
            return
        self._imagem = quadro
        self._instante = datetime.now()
        self._hora.configure(text=f"Último quadro {self._instante:%H:%M:%S}   ·   {quadro.width} × {quadro.height}")
        self._salvar.state(["!disabled"])
        self._redesenhar()

    def _ciclo(self):
        self._agenda.cancelar("visor")
        if self._aba._encerrar is not None:
            return
        if self.tarefa is not None and self.tarefa.done():
            self._receber()
        if self._janela is not None:
            self._fixar()
            self._verificar()
        if self._janela is not None or self.tarefa is not None:
            self._agenda.agendar("visor", self._ciclo, 50 if self.tarefa is not None else 120)

    def entre_varreduras(self):
        """Um quadro opcional entre duas transações completas no mesmo executor."""
        if self._janela is not None and self._aba.livre():
            self._ciclo()

    def _verificar(self):
        aba = self._aba
        vna = aba._vna
        if self.tarefa is None and vna is not None and vna is not self._instrumento:
            self._instrumento = vna
            self._falha = ""
            self._iniciado = 0
            self._limpar_imagem()
        if self._suspenso():
            return
        if aba._reserva_torre:
            self._informar("Em espera", _AMBAR, "Torre em uso. Acompanhe o último ponto salvo em Visão geral.")
            return
        if aba._capturando and aba._continua.get():
            self._informar("Contínua", _CIANO, "O visor recebe quadros nos intervalos entre varreduras completas.")
            return
        if not aba.livre() or self._modal():
            self._informar("Em espera", _AMBAR, "O SAGA retoma o visor após a operação ou o diálogo atual.")
            return
        if self.tarefa is None and monotonic()-self._iniciado >= _INTERVALOS[self._intervalo.get()]:
            self._iniciado = monotonic()
            self.tarefa = aba._executor.submit(vna.capturar_tela, self._rle.get())
        if self._imagem is None:
            self._informar("Recebendo", _CIANO, "Aguardando o primeiro quadro. A leitura depende do firmware.")
        elif self.tarefa is not None and monotonic() - self._iniciado > 1.5:
            self._informar("Recebendo", _CIANO, "Transferência em andamento. Exibindo o último quadro completo.")
        else:
            self._informar("Ao vivo", _VERDE, "A taxa depende da conexão. Use a roda para ampliar e arraste para mover.")

    def _suspenso(self):
        if self._falha:
            self._pausado = True
            self._alternar.configure(text="Retomar")
            dica = "Reconecte o LiteVNA." if not self._aba._esta_conectado() else "Use Retomar para repetir."
            self._informar("Interrompido", _AMBAR, f"{self._falha} {dica} Verifique o suporte do firmware.")
        elif not self._aba._esta_conectado():
            self._informar("Desconectado", _AMBAR, "Conecte o aparelho na aba LiteVNA.")
        elif self._pausado:
            self._informar("Pausado", _AMBAR, "A atualização está suspensa. Clique em Retomar para receber novos quadros.")
        else:
            return False
        return True

    def _ajustar(self, evento=None):
        if evento is None:
            self._escala.set("Ajustar")
        self._deslocamento = (0, 0)
        self._redesenhar()

    def _zoom(self, evento):
        if self._imagem is not None:
            indice = _ESCALAS.index(self._escala.get()) + (1 if evento.delta > 0 else -1)
            self._escala.set(_ESCALAS[max(0, min(indice, len(_ESCALAS)-1))])
            self._ajustar(evento)
        return "break"

    def _segurar(self, evento):
        dx, dy = self._deslocamento
        self._origem = evento.x - dx, evento.y - dy

    def _arrastar(self, evento):
        if self._imagem is not None and self._escala.get() != "Ajustar":
            x, y = self._origem
            self._deslocamento = evento.x-x, evento.y-y
            self._redesenhar()

    def _redesenhar(self, _evento=None):
        if self._tela_agenda is not None:
            self._tela_agenda.agendar("quadro", self._renderizar)

    def _renderizar(self):
        if self._tela_agenda is None:
            return
        self._tela_agenda.cancelar("quadro")
        tela = self._tela
        largura, altura = max(tela.winfo_width()-2, 1), max(tela.winfo_height()-2, 1)
        x, y = largura//2+1, altura//2+1
        tela.delete("all")
        if self._imagem is None:
            tela.create_rectangle(x-43, y-35, x+43, y+20, outline=_CIANO, width=2)
            tela.create_rectangle(x-33, y-26, x+17, y+10, outline=_CIANO, width=2)
            for dy in (-21, -8, 5):
                tela.create_oval(x+26, y+dy-2, x+30, y+dy+2, outline=_CIANO, width=2)
            for dx in (-23, 23):
                tela.create_rectangle(x+dx-5, y+20, x+dx+5, y+28, outline=_CIANO, width=2)
            tela.create_text(x, y+52, text="Visor do LiteVNA", fill=self._tema["suave"])
            return
        imagem = self._imagem
        ajuste = self._escala.get()
        fator = (min(largura/imagem.width, altura/imagem.height) if ajuste == "Ajustar"
                 else int(ajuste.rstrip("%"))/100)
        w, h = max(1, round(imagem.width*fator)), max(1, round(imagem.height*fator))
        # Recorta no original antes de ampliar para limitar o uso de memória.
        corte = []
        deslocamento = []
        tamanho = []
        for original, ampliado, limite, posicao in zip(imagem.size, (w, h), (largura, altura), self._deslocamento):
            margem = max(0, (ampliado - limite)/2)
            valor = max(-margem, min(posicao, margem))
            deslocamento.append(valor)
            visivel = min(ampliado, limite)
            tamanho.append(visivel)
            inicio = (margem-valor)*original/ampliado
            corte.append((inicio, min(original, inicio+visivel*original/ampliado)))
        self._deslocamento = tuple(deslocamento)
        caixa = (*[v[0] for v in corte], *[v[1] for v in corte])
        metodo = getattr(Image, "Resampling", Image).LANCZOS if fator < 1 else getattr(Image, "Resampling", Image).NEAREST
        visivel = imagem.resize(tuple(tamanho), resample=metodo, box=caixa)
        self._foto = ImageTk.PhotoImage(visivel, master=tela)
        tela.create_image(x, y, image=self._foto)
        tela.configure(cursor="fleur" if w>largura or h>altura else "")

    def _exportar(self):
        if self._imagem is None:
            return
        quadro = self._imagem
        caminho = filedialog.asksaveasfilename(
            parent=self._janela, title="Salvar o quadro exibido", defaultextension=".png",
            initialfile=f"LiteVNA_{self._instante:%Y%m%d_%H%M%S}.png", filetypes=[("PNG", "*.png")])
        if not caminho:
            return
        destino = Path(caminho)
        temporario = None
        try:
            with NamedTemporaryFile(dir=destino.parent, prefix=".saga-", delete=False) as arquivo:
                temporario = Path(arquivo.name)
                quadro.save(arquivo, format="PNG")
            temporario.replace(destino)
        except OSError as erro:
            messagebox.showerror("Falha ao salvar o visor", str(erro), parent=self._janela)
        finally:
            if temporario is not None:
                temporario.unlink(missing_ok=True)
