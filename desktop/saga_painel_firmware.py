"""Treino sem USB e gravação supervisionada do diagnóstico SAGA."""
import math
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path

from saga_ciclo_tk import AgendaTk
from saga_visual import VERDE, AZUL, AMBAR, TEXTO, APOIO, BARRA, BORDA
import saga_firmware as fw


def linha(pai, texto, cor=APOIO, **opcoes):
    w = ttk.Label(pai, text=texto, foreground=cor, wraplength=855, justify="left", **opcoes)
    w.pack(anchor="w", pady=3)
    return w


def faixa(pai):
    w = ttk.Frame(pai)
    w.pack(fill="x", pady=5)
    return w


def botao(pai, nome, acao, estilo="TButton"):
    w = ttk.Button(pai, text=nome, command=acao, style=estilo)
    w.pack(side="left", padx=(0, 7))
    return w


def campo(pai, nome, valor, largura=7, opcoes=None):
    ttk.Label(pai, text=nome).pack(side="left", padx=(0,5))
    s = tk.StringVar(pai, valor)
    if opcoes:
        w = ttk.Combobox(pai, textvariable=s, values=opcoes, width=largura, state="readonly")
    else:
        w = ttk.Entry(pai, textvariable=s, width=largura)
    w.pack(side="left", padx=(0,14))
    return s


class PainelFirmware(ttk.Frame):
    def __init__(self, pai, dono):
        super().__init__(pai, padding=(12,8))
        self.dono = dono
        self.agenda = AgendaTk(self)
        self.ocupado = False
        self.bancada = None
        self._perfil_anterior = None
        self.comp = None
        self.opcoes = {}
        self.sim = fw.Simulador()
        abertura = faixa(self)
        botao(abertura, "Configurar bancada", self.abrir_bancada, "BotaoAcento.TButton")
        ttk.Label(abertura, text="Motores A e B, sensores, calibração e firmware do ESP32",
                  foreground=APOIO).pack(side="left")
        self.paginas = ttk.Notebook(self, style="VNA.TNotebook")
        self.paginas.pack(fill="x")
        treino, gravar, guia = [ttk.Frame(self.paginas, padding=(12,8)) for _ in range(3)]
        self.paginas.add(treino, text="1   Simulador")
        self.paginas.add(gravar, text="2   Firmware e USB")
        self.paginas.add(guia, text="3   Guia e projetos")
        self._treino(treino)
        self._usb(gravar)
        self._guia(guia)

    @property
    def perfil_validado(self):
        return self.bancada.perfil_validado if self.bancada else self._perfil_anterior

    @property
    def programando(self):
        return self.ocupado or bool(self.bancada and self.bancada.compilando)

    def abrir_bancada(self):
        if self.bancada:
            janela = self.bancada.winfo_toplevel()
            janela.deiconify()
            janela.lift()
            janela.focus_set()
            return self.bancada
        if self.ocupado:
            messagebox.showinfo("ESP32", "Aguarde o Arduino CLI terminar.", parent=self)
            return
        from saga_bancada_ui import PainelBancada
        janela = tk.Toplevel(self)
        janela.title("Configurar bancada | SAGA 15.2 • ESP32")
        largura = min(1060, max(620, janela.winfo_screenwidth()-54))
        altura = min(680, max(450, janela.winfo_screenheight()-112))
        janela.geometry(f"{largura}x{altura}")
        janela.minsize(min(760, largura), min(540, altura))
        try:
            self.bancada = PainelBancada(janela, self.dono)
            self.bancada.pack(fill="both", expand=True)
        except Exception:
            janela.destroy()
            self.bancada = None
            raise
        self._perfil_anterior = None
        janela.protocol("WM_DELETE_WINDOW", self.fechar_bancada)
        return self.bancada

    def fechar_bancada(self):
        painel = self.bancada
        if painel and painel.fechar() is not False:
            self._perfil_anterior = painel.perfil_validado
            self.bancada = None
            painel.winfo_toplevel().destroy()

    def _treino(self, p):
        linha(p, "TREINO LOCAL    /    Sem placa, sem USB e sem movimento físico", VERDE,
              font=("Segoe UI",10,"bold"))
        linha(p, "Zere as torres e simule 90° na torre A. Depois selecione B e experimente −45°. Os alvos são absolutos.")
        self.tela = tk.Canvas(p, height=179, width=640, bg=BARRA, highlightthickness=0)
        self.tela.pack(fill="x", pady=6)
        self.tela.bind("<Configure>", self._desenhar)
        a = faixa(p)
        self.passos = campo(a,"Passos por volta","200")
        self.micro = campo(a,"Micropassos","8",5,("1","2","4","8","16","32","64","128","256"))
        self.reducao = campo(a,"Redução (motor / torre)","1")
        a = faixa(p)
        self.eixo = campo(a,"Torre","A",3,("A","B"))
        self.alvo = campo(a,"Alvo (°)","90")
        botao(a,"Zerar A e B",self.zerar)
        botao(a,"Simular giro",self.girar,"BotaoAcento.TButton")
        botao(a,"Parar simulação",self.parar,"Parar.TButton")
        self.retorno = linha(p,"Aguardando referência. Limite do exercício de −180° a +180°.", AMBAR)
        self.canal = tk.Text(p, height=4, width=60, wrap="word", bg=BARRA, fg=TEXTO,
                              relief="flat", padx=10,pady=6,font=("Consolas",10), state="disabled")
        self.canal.pack(fill="x",pady=(3,6))
        self._anotar("Exemplo com redução 1:1    ·    200 × 8 × 1 = 1.600 pulsos por volta    ·    90° = 400 pulsos")
        linha(p,"O exemplo usa 200 passos por volta. Um pulso avança um micropasso. O círculo mostra a posição calculada, sem medir o eixo. A velocidade da animação é ilustrativa.")

    def _anotar(self, texto):
        self.canal.configure(state="normal")
        self.canal.insert("end",texto+"\n")
        if int(self.canal.index("end-1c").split(".")[0]) > 100:
            self.canal.delete("1.0","2.0")
        self.canal.see("end")
        self.canal.configure(state="disabled")

    def _desenhar(self, evento=None):
        c = self.tela
        c.delete("all")
        largura = max(560, c.winfo_width())
        c.create_line(largura/2,20,largura/2,160,fill=BORDA)
        for j, (k, cor) in enumerate((("A", VERDE), ("B", AZUL))):
            x = largura*(j+.5)/2-48
            y = 91
            a = self.sim.angulos[k]
            for raio in (43,60):
                c.create_oval(x-raio,y-raio,x+raio,y+raio,outline=BORDA)
            for i in range(0,360,15):
                dx,dy = math.sin(math.radians(i)), -math.cos(math.radians(i))
                r = 53 if i%45==0 else 57
                c.create_line(x+r*dx,y+r*dy,x+60*dx,y+60*dy,fill=APOIO if i%45==0 else BORDA)
            c.create_text(x,17,text="0°",fill=APOIO)
            c.create_text(x,164,text="±180°",fill=APOIO)
            c.create_line(x,y,x+54*math.sin(math.radians(a)),y-54*math.cos(math.radians(a)),
                          fill=cor,width=3,arrow="last")
            c.create_oval(x-4,y-4,x+4,y+4,fill=cor,outline="")
            c.create_text(x+83,70,anchor="w",text="TORRE "+k,fill=APOIO,font=("Segoe UI",10,"bold"))
            c.create_text(x+83,101,anchor="w",text=f"{a:+.2f}°".replace(".",","),fill=cor,font=("Segoe UI",17,"bold"))

    def zerar(self):
        try:
            self._anotar(self.sim.zero()+"    ·    zero virtual confirmado")
            self._desenhar()
            self.retorno.config(text="A e B em 0°. Escolha uma torre e clique em Simular giro.",foreground=VERDE)
        except ValueError as erro:
            self.retorno.config(text=str(erro),foreground=AMBAR)

    def girar(self):
        try:
            cmd, pulsos, pos = self.sim.girar(self.eixo.get(),self.alvo.get(),self.passos.get(),
                                              self.micro.get(),self.reducao.get())
            self._anotar(f"{cmd}    ·    {pulsos:+d} pulsos    ·    posição prevista {pos:+.3f}°")
            self.resultado = f"{self.sim.total:g} pulsos/volta    ·    deslocamento {pulsos:+d} pulsos    ·    alvo realizável {pos:+.3f}°"
            self.retorno.config(text="Simulando…    "+self.resultado,foreground=VERDE)
            self._animar()
        except ValueError as erro:
            self.retorno.config(text=str(erro),foreground=AMBAR)

    def _animar(self):
        self.sim.avancar()
        self._desenhar()
        if self.sim.em_curso:
            self.agenda.agendar("passos",self._animar,40)
        else:
            self.retorno.config(text="Concluído    ·    "+self.resultado,foreground=VERDE)

    def parar(self):
        self.agenda.cancelar("passos")
        self._anotar(self.sim.parar()+"    ·    treino interrompido")
        self.retorno.config(text="Simulação parada. Zere A e B para recomeçar.",foreground=AMBAR)

    def _usb(self,p):
        linha(p,"DIAGNÓSTICO USB    /    ESP32 clássico com módulo WROOM, sem PSRAM",VERDE,font=("Segoe UI",10,"bold"))
        linha(p,"Este firmware só envia telemetria de teste a 115200 baud. Use uma placa isolada, sem motores nem drivers. Não use este perfil para C3, S2, S3 ou WROVER.",AMBAR)
        a=faixa(p)
        self.cli = tk.StringVar(p, fw.localizar_cli())
        ttk.Label(a,text="Arduino CLI").pack(side="left", padx=(0,6))
        self.entrada = ttk.Entry(a,textvariable=self.cli,width=46,state="readonly")
        self.entrada.pack(side="left",fill="x",expand=True,padx=(0,8))
        self.procurar = botao(a,"Localizar…", self._escolher)
        botao(a,"Exportar .ino…",self._exportar)
        a=faixa(p)
        self.perfil = campo(a,"Placa","Selecione o modelo",28,("Selecione o modelo","ESP32 Dev Module (WROOM)"))
        self.verificar=botao(a,"Verificar sem placa",self._verificar,"BotaoAcento.TButton")
        linha(p,"A verificação compila o programa localmente. Requer o Arduino CLI e o pacote esp32:esp32. Nenhum deles é instalado automaticamente.")
        a=faixa(p)
        ttk.Label(a,text="USB").pack(side="left",padx=(0,6))
        self.porta=ttk.Combobox(a,width=37,state="readonly")
        self.porta.pack(side="left",fill="x",expand=True,padx=(0,6))
        self.listar=botao(a,"Atualizar portas",self._portas)
        self.gravar=botao(a,"Gravar na placa…",self._gravar)
        self.aviso=linha(p,"",AMBAR)
        self.log=tk.Text(p,bg=BARRA,fg=TEXTO,relief="flat",font=("Consolas",9),height=7,width=70,
                         wrap="word",state="disabled",padx=10,pady=7)
        self.log.pack(fill="x",pady=5)
        self._log("Selecione o modelo e verifique o firmware." if self.cli.get() else
                  "Localize o Arduino CLI para compilar. Sem placa, você pode usar o Simulador.",
                  "Perfil de compilação    "+fw.PLACA+"\nO programa da placa é separado do aplicativo no PC.")
        self._estado()
        linha(p,"Após gravar, abra Sensores e pinos, atualize as portas e conecte a mesma USB. Aguarde a mensagem “Diagnóstico USB confirmado”. Os valores de movimento e dos sensores ficam indisponíveis.")
        botao(faixa(p),"Abrir Sensores e pinos",lambda:self.dono.abas.select(0))

    def _log(self,msg,texto="",cor=AMBAR):
        self.aviso.config(text=msg,foreground=cor)
        self.log.config(state="normal")
        self.log.delete("1.0","end")
        self.log.insert("1.0",texto)
        self.log.see("end")
        self.log.config(state="disabled")

    def _estado(self):
        for b in (self.procurar,self.listar,self.verificar):
            b.state(["disabled" if self.ocupado else "!disabled"])
        self.porta.configure(state="disabled" if self.ocupado else "readonly")
        pronto = self.comp and self.comp.selo and not self.ocupado and not self.dono.vna.aviso_serial
        self.gravar.state(["!disabled" if pronto else "disabled"])

    def _escolher(self):
        caminho=filedialog.askopenfilename(parent=self,title="Selecione o Arduino CLI oficial",
                    filetypes=[("Arduino CLI","arduino-cli.exe arduino-cli"),("Todos","*")])
        if caminho:
            self._limpar()
            self.cli.set(caminho)
            self._log("Arduino CLI selecionado. Verifique o firmware com o perfil correto.")
            self._estado()

    def _limpar(self):
        if self.comp:
            self.comp.fechar()
            self.comp=None

    def _exportar(self):
        destino=filedialog.askdirectory(parent=self,title="Salvar a pasta SAGA_USB em…")
        if destino:
            try:
                self._log("Fonte exportado para abrir na Arduino IDE.",str(fw.exportar(destino)),VERDE)
            except FileExistsError:
                self._log("Já existe um SAGA_USB.ino nesse local. Escolha outra pasta.")
            except OSError as erro:
                self._log("Não foi possível exportar.",str(erro))

    def _portas(self):
        self.porta.set("")
        self.opcoes={}
        try:
            self.opcoes={p.rotulo:p for p in fw.dispositivos()}
            self._log("Escolha a porta que pertence ao ESP32." if self.opcoes else "Nenhuma porta encontrada. Verifique a conexão USB.")
        except (OSError,ImportError,ValueError) as erro:
            self._log("Falha ao listar as portas.",str(erro))
        self.porta.config(values=list(self.opcoes))

    def _permitir(self):
        t=self.dono
        if getattr(self, "bancada", None) or getattr(t.vna, "_firmware_ocupado", False):
            raise ValueError("Encerre a configuração da bancada antes de usar o diagnóstico.")
        if self.ocupado or t.inicio or t.varredura.ativa or t.varredura.giro or t.varredura.zero_pendente:
            raise ValueError("Aguarde a conclusão da operação da torre.")
        if not t.vna.livre() or t.vna._esta_conectado() or t.porta or t.demo:
            raise ValueError("Desconecte o LiteVNA, os sensores e a demonstração antes de programar.")
        if self.perfil.get()!="ESP32 Dev Module (WROOM)":
            raise ValueError("Escolha o perfil ESP32 Dev Module (WROOM).")

    def _bloquear(self,valor):
        self.ocupado=valor
        self.dono.vna._firmware_ocupado=valor
        self.dono.vna._atualizar_botoes()
        self.dono.travar_sensores(valor)
        self.dono.varredura._autorizar_giro()
        self._estado()

    def _verificar(self):
        try:
            self._permitir()
            self._limpar()
            self.comp=fw.Compilacao(self.cli.get())
            self.comp.verificar()
            self._aguardar("Compilando o diagnóstico. A primeira compilação pode demorar alguns minutos.")
        except (OSError,ValueError) as erro:
            self._log(str(erro))
            self._estado()

    def _gravar(self):
        try:
            self._permitir()
            alvo=self.opcoes.get(self.porta.get())
            if not alvo or not self.comp or not self.comp.selo:
                raise ValueError("Verifique o firmware e selecione a porta do ESP32.")
            if not messagebox.askyesno("Substituir o programa da placa?",
                 f"ESP32 Dev Module (WROOM)\n{alvo.rotulo}\n\nO diagnóstico USB substituirá o programa atual. "
                 "Confirme o modelo e a porta, guarde o programa anterior e desconecte motores e drivers.\n\nGravar agora?",
                 parent=self,default="no",icon="warning"):
                self._log("Gravação cancelada. Nenhum programa foi enviado.")
                return
            self._permitir()
            self.comp.gravar(alvo,confirmado=True)
            self._perfil_anterior = None
            self._aguardar("Gravando em "+alvo.porta+". Aguarde a conclusão sem desconectar a placa.")
        except (OSError,ValueError) as erro:
            self._log(str(erro))
            self._estado()

    def _aguardar(self,msg):
        self._bloquear(True)
        self._log(msg)
        self.agenda.agendar("cli",self._consultar,180)

    def _consultar(self):
        try:
            log=self.comp.consultar()
            if log is None:
                self.agenda.agendar("cli",self._consultar,180)
                return
            self._log("Verificação concluída. Nenhuma porta foi usada." if self.comp.acao=="compile" else
                      "Gravação concluída. Confirme o sinal em Sensores e pinos.",log,VERDE)
        except (OSError, ValueError) as erro:
            self._log("Operação incompleta. Confira o pacote ESP32, o perfil e o registro abaixo.",str(erro))
        self._bloquear(False)

    def _guia(self,p):
        linha(p,"Do primeiro giro virtual à leitura USB",VERDE,font=("Segoe UI",13,"bold"))
        for nome,txt in (
            ("01    Aprenda sem placa","No simulador, SAGA ZERO 1 define a referência. SAGA GIRO 2 A 90000 pede o alvo de 90° em miligraus. O número depois do comando identifica o pedido. STOP interrompe o exercício."),
            ("02    Prepare a ferramenta","Instale o Arduino CLI e o pacote esp32 da Espressif. Se já usa Arduino IDE 2, procure arduino-cli.exe na pasta da IDE. Use o perfil do ESP32 clássico apenas para conferir o exemplo."),
            ("03    Confira o programa","Verificar compila sem placa. Exportar salva o código da placa para leitura. Gravar substitui o programa na placa escolhida, após confirmação. Feche o monitor serial antes de usar a porta."),
            ("04    Entenda o resultado","A mensagem de diagnóstico confirma o fluxo de dados USB. Para giro físico, ainda é preciso configurar o firmware do controlador, a pinagem, o driver, os limites e a referência mecânica da sua montagem.")):
            linha(p,nome,TEXTO,font=("Segoe UI",10,"bold"))
            linha(p,txt)
        linha(p,"Leitura complementar    ·    selecione um link para abrir no navegador",VERDE)
        import webbrowser
        for nome,url in [("Instalação do ESP32", "https://docs.espressif.com/projects/arduino-esp32/en/latest/installing.html"),
                         ("Arduino CLI","https://docs.arduino.cc/arduino-cli/installation/"),
                         ("Bancada AoX","https://github.com/jakkra/AoXAntennaTestRig"),
                         ("Rotor ESP32","https://github.com/EU1KY/rotator"),
                         ("K3NG","https://github.com/k3ng/k3ng_rotator_controller")]:
            if nome=="Instalação do ESP32":
                a=faixa(p)
            botao(a,nome,lambda u=url:webbrowser.open(u))

    def fechar(self):
        self.fechar_bancada()
        self.agenda.fechar()
        self._limpar()
