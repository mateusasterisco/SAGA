"""Configurador do ESP32 clássico. Somente uma ação explícita usa uma porta USB."""
from collections import deque
import csv
from math import isfinite
from time import monotonic
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import saga_bancada as bancada
import saga_esp32 as esp
import saga_firmware as fw
from saga_ciclo_tk import AgendaTk, observar_escrita
from saga_visual import AMBAR, APOIO, AZUL, BARRA, FUNDO, TEXTO, VERDE


_MODELO = "ESP32 Dev Module (WROOM)"
_TIPOS = {"Desligado": "desligado", "Analógico": "analogico",
          "Digital": "digital", "Pulsos": "pulsos"}
_NOMES = {valor: nome for nome, valor in _TIPOS.items()}
_ERROS = (OSError, ValueError, ImportError, RuntimeError, OverflowError)
_MAX_AMOSTRAS = 10_000


def numero(texto):
    try:
        valor = float(str(texto).strip().replace(",", "."))
        if isfinite(valor):
            return valor
    except (TypeError, ValueError, OverflowError):
        pass
    raise ValueError("Preencha os campos numéricos com valores finitos.")


def calibracao(bruto1, real1, bruto2, real2):
    x1, y1, x2, y2 = map(numero, (bruto1, real1, bruto2, real2))
    if x1 == x2 or y1 == y2:
        raise ValueError("Use dois valores brutos distintos e duas referências diferentes.")
    ganho = (y2-y1)/(x2-x1)
    offset = y1-ganho*x1
    if not (0 < abs(ganho) <= 1e6 and abs(offset) <= 1e6):
        raise ValueError("Revise a escala e as referências da calibração.")
    return ganho, offset


def alvo_mdeg(texto, limite):
    graus = numero(texto)
    if abs(graus) > limite:
        raise ValueError(f"O alvo deve ficar entre −{limite:g}° e +{limite:g}°.")
    return round(graus*1000)


def exportar_csv(caminho, amostras, origem, perfil):
    """Colunas fixas, sem gravar nomes da porta ou identificadores USB."""
    if not amostras:
        raise ValueError("Ainda não há amostras disponíveis.")
    cab = ["origem", "perfil", "ms_esp32"]
    for eixo in "AB":
        cab.extend(eixo+"_"+nome for nome in ("tipo", "bruto", "valor", "pulsos",
                    "gx", "gy", "gz", "fim_min", "fim_max", "azimute_mdeg"))
    cab.extend(("referencia", "movimento", "erro"))
    with open(caminho, "x", encoding="utf-8-sig", newline="") as saida:
        gravar = csv.writer(saida, delimiter=";").writerow
        gravar(cab)
        identificador = esp.codigo_perfil(perfil)
        for q in amostras:
            dados = [origem, identificador, q["ms"]]
            motor = q.get("motor") or {}
            for eixo in "AB":
                t = q[eixo]
                dados.extend((perfil[eixo]["sensor"], t.get("bruto"), t.get("v"), t.get("p"),
                              *(t.get("g") or (None, None, None)), t.get("min"), t.get("max"),
                              motor.get(eixo.lower()) if motor.get("ref") else None))
            gravar([*dados, motor.get("ref"), motor.get("movendo"), motor.get("erro")])


def _faixa(pai):
    f = ttk.Frame(pai)
    f.pack(fill="x", pady=4)
    return f


def _texto(pai, texto, cor=APOIO):
    w = ttk.Label(pai, text=texto, foreground=cor, anchor="w", justify="left",
                  width=1, wraplength=760)
    w.pack(fill="x", pady=3)
    w.bind("<Configure>", lambda e: w.configure(wraplength=max(200, e.width-6)))
    return w


def _botao(pai, nome, acao, estilo="TButton", lado="left"):
    w = ttk.Button(pai, text=nome, command=acao, style=estilo)
    w.pack(side=lado, padx=(0, 6))
    return w


def _estado(w, ligado):
    w.state(["!disabled" if ligado else "disabled"])


def _pagina(livro, titulo):
    """O cabeçalho com parada permanece visível mesmo em telas pequenas."""
    pagina = ttk.Frame(livro)
    livro.add(pagina, text=titulo)
    pagina.columnconfigure(0, weight=1)
    pagina.rowconfigure(0, weight=1)
    tela = tk.Canvas(pagina, bg=FUNDO, highlightthickness=0, width=1, height=1)
    tela.grid(row=0, column=0, sticky="nsew")
    x = ttk.Scrollbar(pagina, orient="horizontal", command=tela.xview)
    y = ttk.Scrollbar(pagina, orient="vertical", command=tela.yview)
    x.grid(row=1, column=0, sticky="ew")
    y.grid(row=0, column=1, sticky="ns")
    tela.configure(xscrollcommand=x.set, yscrollcommand=y.set)
    p = ttk.Frame(tela, padding=(8, 6))
    item = tela.create_window(0, 0, window=p, anchor="nw")

    def ajustar(_):
        larg = max(p.winfo_reqwidth(), tela.winfo_width())
        alt = p.winfo_reqheight()
        tela.itemconfigure(item, width=larg)
        tela.configure(scrollregion=(0, 0, larg, alt))
        x.grid() if larg > tela.winfo_width() else x.grid_remove()
        y.grid() if alt > tela.winfo_height() else y.grid_remove()

    tela.bind("<Configure>", ajustar)
    p.bind("<Configure>", ajustar)
    return p


class PainelBancada(ttk.Frame):
    """Janela de comissionamento. Não abre a serial nem procura portas ao iniciar."""

    def __init__(self, pai, dono):
        super().__init__(pai, padding=(10, 8))
        self.dono = dono
        self.agenda = AgendaTk(self)
        self.sessao = self.comp = self.quadro = self.perfil_validado = None
        self.compilando = self.ocupado = self._travado = False
        self._carregando = True
        self._perfil_compilado = self._perfil = None
        self._instante = self._inicio = 0.
        self._pendente = None
        self._origem = ""
        self._fim_espera = 0.
        self._amostras = deque(maxlen=_MAX_AMOSTRAS)
        self._descartadas = 0
        self._vars, self._entradas, self._portas = {}, {}, {}
        self._acoes, self._usb = [], []
        self._padrao = esp.perfil_padrao()
        self.cli = tk.StringVar(self, fw.localizar_cli())
        self.porta = tk.StringVar(self)
        self.modelo = tk.StringVar(self, "Escolha o modelo")
        self.conferido = tk.BooleanVar(self, False)
        self._cabecalho()
        self.rodape = _texto(self, "", AMBAR)
        self.rodape.pack_configure(side="bottom")
        self.abas = ttk.Notebook(self, style="VNA.TNotebook")
        self.abas.pack(fill="both", expand=True, pady=(4, 0))
        self._motores(_pagina(self.abas, "1   Motores"))
        self._sensores(_pagina(self.abas, "2   Sensores"))
        self._firmware(_pagina(self.abas, "3   Firmware"))
        self._monitor(_pagina(self.abas, "4   Monitor"))
        for v in (self.modelo, self.porta):
            observar_escrita(self, v, lambda *_: self._estado())
        self._preencher(self._padrao)
        self._avisar("Comece com Exemplo virtual ou configure a sua bancada. Nenhuma porta foi aberta.", AZUL)
        self.bind("<Destroy>", self._destruir, add="+")

    def _cabecalho(self):
        f = _faixa(self)
        self.stop = _botao(f, "PARAR", self.parar, "Parar.TButton", "right")
        self.indicador = ttk.Label(f, text="DESCONECTADO", foreground=APOIO,
                                   font=("Segoe UI", 10, "bold"))
        self.indicador.pack(side="left", padx=(0, 16))
        for nome, acao in (("Abrir perfil…", self._abrir), ("Salvar…", self._salvar),
                           ("Padrão", self._restaurar), ("Validar", self._validar)):
            self._acoes.append(_botao(f, nome, acao))
        self.codigo = ttk.Label(f, foreground=VERDE)
        self.codigo.pack(side="left", padx=5)

    def _campo(self, pai, chave, nome, linha, coluna, opcoes=None, largura=8):
        ttk.Label(pai, text=nome).grid(row=linha, column=coluna, sticky="w", padx=4, pady=5)
        v = tk.StringVar(self)
        if opcoes:
            w = ttk.Combobox(pai, values=opcoes, textvariable=v, width=largura, state="readonly")
        else:
            w = ttk.Entry(pai, textvariable=v, width=largura)
        w.grid(row=linha, column=coluna+1, padx=(3, 9), pady=4, sticky="ew")
        pai.columnconfigure(coluna+1, weight=1)
        self._registrar(chave, v, w)

    def _marcar(self, pai, chave, nome):
        v = tk.BooleanVar(self)
        w = ttk.Checkbutton(pai, text=nome, variable=v)
        self._registrar(chave, v, w)
        return w

    def _registrar(self, chave, v, w):
        self._vars[chave] = v
        self._entradas[chave] = w
        observar_escrita(self, v, self._editar)

    def _dupla(self, pai, titulo):
        f = _faixa(pai)
        for j, eixo in enumerate("AB"):
            f.columnconfigure(j, weight=1, uniform="eixos")
            caixa = ttk.LabelFrame(f, text=titulo+" "+eixo, padding=(8, 5))
            caixa.grid(row=0, column=j, sticky="nsew", padx=(0, 6) if j == 0 else (6, 0))
            yield eixo, caixa

    def _motores(self, p):
        f = _faixa(p)
        self._marcar(f, "motores", "Incluir acionamento das duas torres no firmware").pack(side="left")
        self._acoes.append(_botao(f, "Exemplo virtual", lambda: self.conectar(exemplo=True),
                                  "BotaoAcento.TButton", "right"))
        _texto(p, "ESP32 clássico WROOM sem PSRAM e dois drivers STEP/DIR com ENABLE ativo em nível baixo. "
               "Os pinos abaixo são uma proposta. Confirme a montagem e os limites mecânicos.", AZUL)
        for eixo, grupo in self._dupla(p, "Torre"):
            campos = (("step", "STEP", esp.GPIO_SAIDA), ("dir", "DIR", esp.GPIO_SAIDA),
                      ("enable", "ENABLE", esp.GPIO_SAIDA), ("min", "Fim mín.", esp.GPIO_SAIDA),
                      ("max", "Fim máx.", esp.GPIO_SAIDA), ("limite", "Limite ±°", None),
                      ("passos", "Passos/volta", None), ("micro", "Micropassos", (1, 2, 4, 8, 16, 32, 64, 128, 256)),
                      ("reducao", "Redução", None), ("velocidade", "Pulsos/s", None))
            for i, (k, nome, opcoes) in enumerate(campos):
                self._campo(grupo, eixo+"."+k, nome, i//2, i%2*2, opcoes, 6)
            self._marcar(grupo, eixo+".inverter", "Inverter sentido").grid(
                row=5, column=0, columnspan=4, sticky="w", pady=4)
        _texto(p, "A redução é a razão entre voltas do motor e voltas da torre. Use 1 para acoplamento direto. "
               "Ajuste os micropassos conforme o driver. O limite é simétrico em torno do zero manual.")
        _texto(p, "Use quatro fins de curso normalmente fechados para GND e parada física independente. "
               "Confira os circuitos de proteção e o bloqueio dos drivers durante a inicialização.", AMBAR)
        self._acoes.append(_botao(_faixa(p), "Usar pinagem SAGA_Torre…", self._torre))

    def _sensores(self, p):
        _texto(p, "Ajuste cada canal com valor = bruto × ganho + deslocamento. A entrada analógica usa "
               "contagens de 0 a 4.095. O modo digital lê 0 ou 1. Pulsos conta bordas de subida.", AZUL)
        for eixo, grupo in self._dupla(p, "Entrada"):
            self._campo(grupo, eixo+".sensor", "Modo", 0, 0, tuple(_TIPOS), 11)
            self._campo(grupo, eixo+".pino", "GPIO", 0, 2, esp.GPIO_ENTRADA, 6)
            self._campo(grupo, eixo+".ganho", "Ganho", 1, 0)
            self._campo(grupo, eixo+".offset", "Deslocamento", 1, 2)
        f = ttk.LabelFrame(p, text="Acelerômetros de inclinação", padding=(8, 3))
        f.pack(fill="x", pady=6)
        for i, (nome, enderecos, outro) in enumerate((("mpu6050", "0x68 e 0x69", "adxl345"),
                                                      ("adxl345", "0x53 e 0x1D", "mpu6050"))):
            w = self._marcar(f, nome, nome.upper()+" em A e B ("+enderecos+")")
            w.configure(command=lambda k=outro: self._vars[k].set(False))
            w.grid(row=i, column=0, sticky="w")
        self._campo(f, "sda", "SDA", 0, 1, esp.GPIO_SAIDA, 5)
        self._campo(f, "scl", "SCL", 0, 3, esp.GPIO_SAIDA, 5)
        g = ttk.LabelFrame(p, text="Calibração por dois pontos", padding=(8, 6))
        g.pack(fill="x", pady=5)
        self.eixo_cal = tk.StringVar(self, "A")
        self.pontos = []
        for j, nome in enumerate(("Entrada", "Bruto 1", "Referência 1", "Bruto 2", "Referência 2")):
            ttk.Label(g, text=nome).grid(row=0, column=j, sticky="w", padx=4)
            if j == 0:
                w = ttk.Combobox(g, values=("A", "B"), width=4, state="readonly", textvariable=self.eixo_cal)
            else:
                v = tk.StringVar(self)
                self.pontos.append(v)
                w = ttk.Entry(g, textvariable=v, width=10)
            w.grid(row=1, column=j, padx=4, pady=3, sticky="ew")
            g.columnconfigure(j, weight=1)
            self._acoes.append(w)
        b = ttk.Button(g, text="Aplicar", command=self._calibrar, style="BotaoAcento.TButton")
        b.grid(row=1, column=5, padx=6)
        self._acoes.append(b)
        _texto(p, "Anote dois valores brutos no Monitor e as respectivas medidas de referência. "
               "Desconecte, preencha os pares acima e aplique. Para usar o novo ajuste na placa, grave o firmware atualizado.")
        _texto(p, "GPIO 34 e 35 só permitem entrada e não têm resistores internos de polarização. "
               "Confira os níveis elétricos e evite entradas flutuantes.", AMBAR)

    def _seletor_usb(self, p):
        a = _faixa(p)
        ttk.Label(a, text="Placa").pack(side="left", padx=(0, 5))
        m = ttk.Combobox(a, values=("Escolha o modelo", _MODELO), width=26, state="readonly",
                         textvariable=self.modelo)
        m.pack(side="left", padx=(0, 8))
        ttk.Label(a, text="USB").pack(side="left", padx=(0, 5))
        w = ttk.Combobox(a, textvariable=self.porta, width=18, state="readonly")
        w.pack(side="left", expand=True, fill="x", padx=(0, 8))
        self._usb.append(w)
        self._acoes.extend((w, m, _botao(a, "Listar portas", self._listar)))

    def _firmware(self, p):
        _texto(p, "Gere o programa da placa com os pinos e calibrações escolhidos. A compilação local usa o "
               "Arduino CLI com o pacote esp32:esp32 já instalado. Você pode exportar o código sem o CLI.", AZUL)
        a = _faixa(p)
        self._acoes.append(_botao(a, "Localizar CLI…", self._localizar))
        ttk.Entry(a, state="readonly", textvariable=self.cli, width=1).pack(side="left", fill="x", expand=True)
        self._seletor_usb(p)
        a = _faixa(p)
        self._acoes.append(_botao(a, "Exportar .ino…", self._exportar))
        self._acoes.append(_botao(a, "Verificar sem placa", self._verificar, "BotaoAcento.TButton"))
        self.gravar = _botao(a, "Gravar na placa…", self._gravar)
        _texto(p, "Gravar substitui o programa atual. Confirme a porta e o modelo. Mantenha a alimentação "
               "dos motores desligada e os drivers desconectados durante a gravação.", AMBAR)
        self.log = tk.Text(p, state="disabled", height=9, width=30, padx=9, pady=7, bg=BARRA,
                           fg=TEXTO, relief="flat", font=("Consolas", 9), wrap="word")
        self.log.pack(fill="x", pady=4)
        self._log("Selecione o modelo ESP32 e verifique o código. A placa só é necessária para gravar.")

    def _monitor(self, p):
        self._seletor_usb(p)
        a = _faixa(p)
        self._acoes.extend((_botao(a, "Simular perfil", self.conectar),
                            _botao(a, "Conectar USB…", lambda: self.conectar(real=True), "BotaoAcento.TButton")))
        self.sair = _botao(a, "Desconectar", self.desconectar)
        self.csv = _botao(a, "Exportar CSV…", self._csv, lado="right")
        self.contador = ttk.Label(a, text="0 amostras", foreground=APOIO)
        self.contador.pack(side="right", padx=10)
        self.leituras = {}
        self.alvos = {}
        self.giros = {}
        for eixo, grupo in self._dupla(p, "Torre"):
            valor = ttk.Label(grupo, text="—", foreground=VERDE if eixo == "A" else AZUL,
                              font=("Segoe UI", 17, "bold"))
            valor.pack(anchor="w")
            dados = ttk.Label(grupo, text="Sem amostras", foreground=APOIO, width=1,
                              justify="left", anchor="nw")
            dados.pack(fill="x", pady=(4, 8))
            self.leituras[eixo] = (valor, dados)
            a = _faixa(grupo)
            ttk.Label(a, text="Alvo em °").pack(side="left", padx=(0, 6))
            self.alvos[eixo] = tk.StringVar(self, "5")
            ttk.Entry(a, textvariable=self.alvos[eixo], width=8).pack(side="left", padx=(0, 7))
            self.giros[eixo] = _botao(a, "Mover "+eixo, lambda e=eixo: self._mover(e))
        a = _faixa(p)
        self.zero = _botao(a, "Definir zero A e B", self._zero)
        self.movimento = ttk.Label(a, foreground=APOIO, text="Sem referência")
        self.movimento.pack(side="left")
        self.seguranca = ttk.Checkbutton(p, variable=self.conferido,
            text="Conferi a referência física, os limites, a área de giro e a parada elétrica independente.")
        self.seguranca.pack(anchor="w", pady=5)
        _texto(p, "Azimutes estimados por pulsos. A parada por software depende da comunicação. "
               "Ao desconectar, confira a parada física. Exporte o CSV antes de iniciar outra sessão.", AMBAR)

    def _avisar(self, texto, cor=AMBAR):
        self.rodape.configure(text=str(texto).splitlines()[0][:240] if texto else "", foreground=cor)

    def _log(self, texto):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.insert("end", texto)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _perfil_atual(self):
        p = esp.perfil_padrao()
        for chave, v in self._vars.items():
            grupo, _, nome = chave.rpartition(".")
            d = p[grupo] if grupo else p
            tipo = type(d[nome])
            if nome == "sensor":
                d[nome] = _TIPOS[v.get()]
            elif nome in ("limite", "ganho", "offset", "reducao"):
                d[nome] = numero(v.get())
            else:
                try:
                    d[nome] = tipo(v.get())
                except ValueError:
                    raise ValueError(f"Confira o campo {chave}. Use um número inteiro.") from None
        return esp.validar_perfil(p)

    def _preencher(self, perfil):
        p = esp.validar_perfil(perfil)
        self._carregando = True
        try:
            for chave, v in self._vars.items():
                grupo, _, nome = chave.rpartition(".")
                valor = (p[grupo] if grupo else p)[nome]
                v.set(_NOMES[valor] if nome == "sensor" else valor)
            self.conferido.set(False)
            for v in self.pontos:
                v.set("")
        finally:
            self._carregando = False
        self._editar()
        self._validar()

    def _editar(self, *_):
        if not self._carregando:
            self.perfil_validado = None
            self._perfil_compilado = None
            self.codigo.configure(text="Por validar", foreground=AMBAR)
            self._estado()

    def _estado(self):
        livre = not self.ocupado
        for w in self._acoes:
            _estado(w, livre)
        for chave, w in self._entradas.items():
            eixo, _, nome = chave.rpartition(".")
            ativo = True
            if eixo:
                if nome in ("pino", "ganho", "offset"):
                    modo = self._vars[eixo+".sensor"].get()
                    ativo = modo != "Desligado"
                    if nome == "pino":
                        w.configure(values=esp.GPIO_ADC if modo == "Analógico" else esp.GPIO_ENTRADA)
                elif nome != "sensor":
                    ativo = self._vars["motores"].get()
            elif nome in ("sda", "scl"):
                ativo = self._vars["mpu6050"].get() or self._vars["adxl345"].get()
            _estado(w, livre and ativo)
        _estado(self.gravar, bool(livre and self.comp and self.comp.selo and self._perfil_compilado
                                  and self.porta.get() in self._portas and self.modelo.get() == _MODELO))
        _estado(self.sair, self.sessao is not None)
        _estado(self.stop, self.sessao is not None and self._perfil["motores"])
        _estado(self.csv, livre and bool(self._amostras))
        _estado(self.seguranca, self.sessao is not None and self._origem == "USB")
        self._estado_movimento()

    def _validar(self):
        try:
            p = self._perfil_atual()
            self.codigo.configure(text=esp.codigo_perfil(p), foreground=VERDE)
            self._avisar("Perfil válido. Confira o modelo e as ligações na bancada.", VERDE)
            return p
        except _ERROS as erro:
            self._avisar(erro)
            return None

    def _abrir(self):
        caminho = filedialog.askopenfilename(parent=self, title="Abrir perfil de bancada",
                                             filetypes=[("Perfil SAGA", "*.json")])
        if caminho:
            try:
                self._preencher(bancada.ler_perfil(caminho))
                self._avisar("Perfil carregado. Revise a pinagem da sua montagem antes de gravar.", AZUL)
            except _ERROS as erro:
                self._avisar(erro)

    def _salvar(self):
        p = self._validar()
        if p:
            caminho = filedialog.asksaveasfilename(parent=self, title="Salvar perfil como novo arquivo",
                          defaultextension=".json", filetypes=[("Perfil SAGA", "*.json")])
            if caminho:
                try:
                    bancada.salvar_perfil(caminho, p)
                    self._avisar("Perfil salvo em "+caminho, VERDE)
                except _ERROS as erro:
                    self._avisar(erro)

    def _restaurar(self):
        if self._confirmar("Substituir as configurações atuais?", "O perfil padrão começa sem motores nem sensores."):
            self._preencher(self._padrao)

    def _torre(self):
        if self._confirmar("Usar o perfil de referência SAGA_Torre?",
                "O perfil atual será substituído pelo modelo com dois ADXL345 e contadores de pulsos. "
                "Os motores permanecem desativados. Antes de habilitá-los, verifique se o seu driver "
                "aceita ENABLE ativo em nível baixo e STEP na borda de subida. Confira todos os pinos."):
            self._preencher(esp.perfil_torre())

    def _calibrar(self):
        eixo = self.eixo_cal.get()
        try:
            if self._vars[eixo+".sensor"].get() == "Desligado":
                raise ValueError("Ative o sensor da entrada "+eixo+" antes de calibrar.")
            ganho, offset = calibracao(*(v.get() for v in self.pontos))
            self._vars[eixo+".ganho"].set(str(ganho))
            self._vars[eixo+".offset"].set(str(offset))
            if self._validar():
                self._avisar(f"Entrada {eixo} ajustada. Ganho {ganho:g} e deslocamento {offset:g}. "
                             "Salve o perfil e atualize a placa para aplicar.", VERDE)
        except _ERROS as erro:
            self._avisar(erro)

    def _listar(self):
        self.porta.set("")
        self._portas.clear()
        try:
            self._portas = {d.rotulo: d for d in fw.dispositivos()}
            self._avisar("Escolha a porta da placa." if self._portas else "Nenhuma porta encontrada.")
        except _ERROS as erro:
            self._avisar(erro)
        for w in self._usb:
            w.configure(values=tuple(self._portas))
        self._estado()

    def _permitir(self, usb=False):
        t = self.dono
        if self.ocupado:
            raise ValueError("Termine a operação atual primeiro.")
        if self.modelo.get() != _MODELO:
            raise ValueError("Confirme o modelo da placa ESP32 WROOM.")
        if t is None:
            raise ValueError("Abra este configurador pelo SAGA para usar a placa.")
        if (t.inicio or t.varredura.ativa or t.varredura.giro or t.varredura.zero_pendente
                or not t.vna.livre() or t.vna._esta_conectado() or t.porta or t.demo
                or getattr(t, "_travado", False) or getattr(t, "_tarefa", None)
                or getattr(t, "_auditando", False)):
            raise ValueError("Encerre a operação da torre e desconecte sensores, demonstração e LiteVNA.")
        if usb:
            if t.vna.aviso_serial:
                raise ValueError("A conexão serial está indisponível nesta instalação.")
            alvo = self._portas.get(self.porta.get())
            if not alvo:
                raise ValueError("Liste as portas e selecione o ESP32 conectado.")
            return alvo

    def _travar(self, travar):
        if self._travado == travar:
            return
        self._travado = travar
        t = self.dono
        t.vna._firmware_ocupado = travar
        t.vna._atualizar_botoes()
        t.travar_sensores(travar)
        t.varredura._autorizar_giro()

    def _confirmar(self, titulo, mensagem):
        return messagebox.askyesno(titulo, mensagem, parent=self, default="no", icon="warning")

    def _localizar(self):
        caminho = filedialog.askopenfilename(parent=self, title="Localize o Arduino CLI oficial",
                                      filetypes=[("Arduino CLI", "arduino-cli.exe arduino-cli")])
        if caminho:
            self._limpar_compilacao()
            self.cli.set(caminho)
            self._estado()

    def _exportar(self):
        p = self._validar()
        if p:
            destino = filedialog.askdirectory(parent=self, title="Escolha onde salvar o firmware")
            if destino:
                try:
                    arq = esp.exportar(destino, p)
                    self._log(str(arq))
                    self._avisar("Firmware exportado para abrir na Arduino IDE.", VERDE)
                except _ERROS as erro:
                    self._avisar(erro)

    def _limpar_compilacao(self):
        if self.comp:
            self.comp.fechar()
            self.comp = self._perfil_compilado = None

    def _verificar(self):
        try:
            self._permitir()
            p = self._perfil_atual()
            self._limpar_compilacao()
            self.comp = esp.Compilacao(self.cli.get(), p)
            self.comp.verificar()
            self._perfil_compilado = p
            self._aguardar("Compilando localmente. A primeira verificação pode demorar.")
        except _ERROS as erro:
            self._avisar(erro)
            self._estado()

    def _gravar(self):
        try:
            alvo = self._permitir(usb=True)
            p = self._perfil_atual()
            if not self.comp or not self.comp.selo or self._perfil_compilado != p:
                raise ValueError("Verifique este perfil antes de gravar.")
            modos = "com dois motores" if p["motores"] else "com os motores desativados"
            if not self._confirmar("Substituir o programa da placa?",
                    f"{_MODELO}\n{alvo.rotulo}\n{esp.codigo_perfil(p)} • {modos}\n\n"
                    "A gravação substitui o firmware atual. Confirme que tem uma cópia do programa anterior, "
                    "que os motores estão sem alimentação e que os drivers estão desconectados.\n\nGravar agora?"):
                self._avisar("Gravação cancelada.")
                return
            if alvo != self._permitir(usb=True) or p != self._perfil_atual() or p != self._perfil_compilado:
                raise ValueError("A configuração mudou. Verifique o perfil e a porta novamente.")
            self.perfil_validado = None
            self.comp.gravar(alvo, confirmado=True)
            self._aguardar("Gravando em "+alvo.porta+". Aguarde sem desconectar a placa.")
        except _ERROS as erro:
            self._avisar(erro)
            self._estado()

    def _aguardar(self, mensagem):
        self.ocupado = self.compilando = True
        self._travar(True)
        self._estado()
        self._avisar(mensagem, AZUL)
        self._log(mensagem)
        self.agenda.agendar("cli", self._consultar, 160)

    def _consultar(self):
        try:
            log = self.comp.consultar()
            if log is None:
                self.agenda.agendar("cli", self._consultar, 160)
                return
            self._log(log)
            self._avisar("Perfil compilado. Selecione a porta para gravar." if self.comp.acao == "compile"
                         else "Gravação concluída. Confira as leituras na página Monitor.", VERDE)
        except _ERROS as erro:
            self._log(str(erro))
            self._avisar(erro)
        self.ocupado = self.compilando = False
        self._travar(False)
        self._estado()

    def conectar(self, *, real=False, exemplo=False):
        if self.ocupado:
            return
        try:
            if exemplo and not real:
                p = esp.perfil_padrao()
                p["motores"] = True
                p["A"]["sensor"], p["B"]["sensor"] = "analogico", "pulsos"
                p = esp.validar_perfil(p)
            else:
                p = self._perfil_atual()
            alvo = None
            if real:
                alvo = self._permitir(usb=True)
                if not self._confirmar("Abrir a porta do ESP32?",
                        f"{alvo.rotulo}\n{esp.codigo_perfil(p)}\n\nAbrir a porta pode reiniciar a placa. "
                        "Confirme o modelo, a pinagem e a proteção contra acionamentos na partida. "
                        "Aguarde a validação do perfil antes de usar os controles."):
                    return
                if alvo != self._permitir(usb=True) or p != self._perfil_atual():
                    raise ValueError("A porta ou o perfil mudou. Verifique novamente.")
                self.perfil_validado = None
            self.sessao = bancada.Sessao(p, porta=alvo)
        except _ERROS as erro:
            self._avisar(erro)
            return
        self._perfil = p
        self._codigo_ativo = esp.codigo_perfil(p)
        self.codigo.configure(text=self._codigo_ativo, foreground=VERDE)
        self._origem = "USB" if real else ("EXEMPLO VIRTUAL" if exemplo else "SIMULAÇÃO")
        self._amostras.clear()
        self._descartadas = 0
        self.contador.configure(text="0 amostras")
        self._pendente = self.quadro = None
        self.conferido.set(False)
        self._inicio = monotonic()
        self.ocupado = True
        if real:
            self._travar(True)
        self.abas.select(3)
        self.indicador.configure(text=self._origem, foreground=AMBAR if real else AZUL)
        self._avisar("Aguardando confirmação do perfil na USB." if real else
                     "Simulação local. Nenhum dado ou movimento é físico. O exemplo não altera o perfil.", AZUL)
        self._estado()
        self._ler()

    def _ler(self):
        s = self.sessao
        if s is None:
            return
        try:
            quadros = s.ler()
            if s.erro:
                raise ValueError(s.erro)
            agora = monotonic()
            if s.pronta and quadros:
                for q in quadros:
                    if q.get("perfil") != self._codigo_ativo:
                        raise ValueError("Perfil recebido diferente do configurado. Sessão encerrada.")
                    for eixo in "AB":
                        bruto, v = q[eixo].get("bruto"), q[eixo].get("v")
                        if ((bruto is not None and (type(bruto) is not int or not 0 <= bruto < 2**32))
                                or (v is not None and (type(v) not in (int, float) or not isfinite(v)))
                                or (bruto is None) != (v is None)):
                            raise ValueError(f"Amostra inválida no sensor {eixo}. Sessão encerrada.")
                    if len(self._amostras) == _MAX_AMOSTRAS:
                        self._descartadas += 1
                    self._amostras.append(q)
                self.quadro = quadros[-1]
                self._instante = agora
                if self._origem == "USB" and self.perfil_validado is None:
                    self.perfil_validado = self._codigo_ativo
                    self._avisar("Perfil confirmado na USB. Primeiro confira as leituras e os fins de curso.", VERDE)
                self._mostrar()
            if ((self.quadro is not None and (not s.pronta or agora-self._instante > 1.2))
                    or (self.quadro is None and agora-self._inicio > 10)):
                raise ValueError("Telemetria indisponível. Verifique a placa, a parada física e o perfil.")
            if self._pendente is not None and agora > self._fim_espera:
                raise ValueError("Comando sem confirmação. Confira a parada física e reconecte a placa.")
            self._estado_movimento()
        except (_ERROS + (KeyError, TypeError, AttributeError)) as erro:
            self.perfil_validado = None
            self.desconectar()
            self._avisar(erro)
            return
        self.agenda.agendar("monitor", self._ler, 75)

    def _mostrar(self):
        q = self.quadro
        motor = q.get("motor") or {}
        for eixo, (valor, dados) in self.leituras.items():
            t = q[eixo]
            pos = f"{motor[eixo.lower()]/1000:+.3f}°" if motor.get("ref") else "—"
            valor.configure(text=pos)
            modo = _NOMES[self._perfil[eixo]["sensor"]]
            leitura = f"Bruto {t['bruto']}   •   Valor {t['v']:.7g}" if t.get("v") is not None else "Sem leitura"
            g = t.get("g")
            gtxt = "   ".join(f"{v:+.2f}" for v in g) if g is not None else "—"
            fins = {False: "livre", True: "aberto", None: "—"}
            dados.configure(text=f"{modo}    {leitura}\nXYZ (g)    {gtxt}\n"
                                 f"Fim mín. {fins[t['min']]}    •    Fim máx. {fins[t['max']]}")
        if self._pendente is not None and self._pendente == motor.get("id"):
            self._pendente = None
            if motor.get("erro"):
                self._avisar(esp.ERROS.get(motor["erro"], "Falha no controlador."))
            else:
                self._avisar(f"{self._origem}    •    Pedido {motor['id']} confirmado.", VERDE)
        estado = ("Motores desligados" if not motor else
                  esp.ERROS.get(motor["erro"], "Falha no controlador") if motor.get("erro") else
                  "Em movimento" if motor.get("movendo") else
                  "Referência ativa" if motor.get("ref") else "Sem referência")
        self.movimento.configure(text=estado)
        self.contador.configure(text=f"{len(self._amostras)} amostras" if not self._descartadas
                                else f"Últimas {_MAX_AMOSTRAS} amostras")

    def _permitir_movimento(self, giro):
        if (not self.sessao or not self.sessao.pronta or not self.quadro
                or monotonic()-self._instante > .35 or self._pendente is not None):
            return False
        if self._origem == "USB" and (not self.perfil_validado or not self.conferido.get()):
            return False
        m = self.quadro.get("motor") or {}
        return (self._perfil["motores"] and m.get("habilitado") is True and m.get("movendo") is False
                and all(self.quadro[e][k] is False for e in "AB" for k in ("min", "max"))
                and (not giro or (m.get("ref") is True and not m.get("erro") and m.get("independente") is True)))

    def _estado_movimento(self):
        _estado(self.zero, self._permitir_movimento(False))
        for b in self.giros.values():
            _estado(b, self._permitir_movimento(True))

    def _zero(self):
        self._enviar("ZERO")

    def _mover(self, eixo):
        if self._perfil:
            try:
                alvo = alvo_mdeg(self.alvos[eixo].get(), self._perfil[eixo]["limite"])
                self._enviar("GIRO", eixo, alvo)
            except _ERROS as erro:
                self._avisar(erro)

    def _enviar(self, nome, *args):
        giro = nome == "GIRO"
        s = self.sessao
        if not self._permitir_movimento(giro):
            self._avisar("Confira referência, telemetria, parada e fins de curso.")
            return
        if self._origem == "USB":
            texto = (f"Mover fisicamente a torre {args[0]} até {args[1]/1000:g}°? "
                     "Confirme que o percurso está livre e a parada física está acessível."
                     if giro else "As torres A e B estão fisicamente na referência? "
                     "Este comando registra o zero manual e permite movimentos.")
            if not self._confirmar("Comando físico da bancada", texto):
                return
            # O diálogo nativo pode suspender a agenda do Tk. Leia as amostras
            # acumuladas e confira novamente o perfil e os fins de curso.
            if self.sessao is s:
                self._ler()
        if self.sessao is not s or not self._permitir_movimento(giro):
            self._avisar("O estado da bancada mudou. Confira a telemetria.")
            return
        try:
            self._pendente = s.pedir(nome, *args)
            self._fim_espera = monotonic()+1.2
            self._estado_movimento()
            self._avisar(f"{self._origem}    •    Pedido {self._pendente} enviado. Aguarde a confirmação.", AZUL)
        except _ERROS as erro:
            self._avisar(erro)

    def parar(self):
        if self.sessao:
            self.conferido.set(False)
            try:
                self._pendente = self.sessao.pedir("STOP")
                self._fim_espera = monotonic()+1.2
                self._avisar("Parada solicitada. Aguarde a confirmação e confira a posição das torres.")
            except _ERROS as erro:
                self.desconectar()
                self._avisar("Parada não confirmada. Confira a parada física. "+str(erro))
            self._estado_movimento()

    def desconectar(self):
        self.agenda.cancelar("monitor")
        s, self.sessao = self.sessao, None
        if s is None:
            return
        self.quadro = self._pendente = None
        self.ocupado = False
        try:
            s.fechar()
            self._avisar("Sessão encerrada. Confira a parada física e exporte as amostras antes de reconectar.")
        except _ERROS as erro:
            self.perfil_validado = None
            self._avisar("Confira a parada física. "+str(erro))
        finally:
            self._travar(False)
        self.conferido.set(False)
        if self._origem == "EXEMPLO VIRTUAL":
            try:
                self.codigo.configure(text=esp.codigo_perfil(self._perfil_atual()))
            except _ERROS:
                self.codigo.configure(text="Por validar", foreground=AMBAR)
        self.indicador.configure(text="DESCONECTADO", foreground=APOIO)
        self.movimento.configure(text="Sem referência")
        for valor, dados in self.leituras.values():
            valor.configure(text="—")
            dados.configure(text="Sem telemetria")
        self._estado()

    def _csv(self):
        caminho = filedialog.asksaveasfilename(parent=self, title="Exportar amostras em novo arquivo",
                       defaultextension=".csv", filetypes=[("Amostras", "*.csv")])
        if caminho:
            try:
                exportar_csv(caminho, self._amostras, self._origem, self._perfil)
                self._avisar("Amostras exportadas em "+caminho, VERDE)
            except _ERROS as erro:
                self._avisar(erro)

    def _destruir(self, evento):
        if evento.widget is self and self.sessao:
            self.sessao.fechar()
            self.sessao = None
            self._travar(False)

    def fechar(self):
        if self.compilando:
            self._avisar("Aguarde o Arduino CLI terminar antes de fechar.")
            return False
        self.desconectar()
        self.agenda.fechar()
        self._limpar_compilacao()
        return True
