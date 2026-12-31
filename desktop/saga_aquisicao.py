"""Aba do LiteVNA. A comunicação serial ocorre fora da thread do Tk."""

from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from queue import Empty, Queue
from threading import Event
import tkinter as tk
import saga_saidas as saidas

from saga_sons import avisar
from tkinter import filedialog, messagebox, simpledialog, ttk
from tempfile import mkdtemp
import json
import numpy as np

from saga_tracado import Tracado, Amostras
from saga_ciclo_tk import AgendaTk
from saga_instrumento import MonitorInstrumento
from saga_perfis_vna import PainelPerfis
from saga_exportar_vna import exportar_dados
from saga_janela_gate import abrir_gate
from saga_analise_rf import Ajustes
from saga_medicao import _escrita_atomica

from saga_calibracao import CalibracaoSAGA
from saga_litevna import CapturaCancelada, LiteVNA, Varredura
from saga_medicao import MedicaoVNA
from saga_normalizacao import normalizar_s11, reabrir_normalizacao_csv, salvar_normalizacao_csv
from saga_previa_vna import PreviaVNA
from saga_lote_vna import abrir_serie
from saga_reabrir import abrir_medicao


def diagnostico_serial():
    """Distingue dependência ausente de computador sem portas. Nunca abre uma porta."""
    try:
        from serial import Serial
        from serial.tools.list_ports import comports
    except (ImportError, OSError):
        return ("Modo offline · pyserial indisponível neste Python. "
                "LiteVNA e ESP32 desativados. Desenho, arquivos e análise continuam disponíveis.")
    if not callable(Serial) or not callable(comports):
        return "Modo offline · módulo serial incompatível com pyserial. LiteVNA e ESP32 desativados."
    return ""


def listar_portas():
    if diagnostico_serial():
        return {}
    from serial.tools.list_ports import comports
    return {f"{porta.device} · {porta.description}": porta.device for porta in sorted(comports())}


TIPOS_MEDICAO_VNA = [("Medições do VNA", "*.csv *.s1p *.s2p *.npz registro.json"), ("CSV", "*.csv"), ("Touchstone", "*.s1p *.s2p")]


from saga_lote_vna import ControleAVG, medir_media as _medir_media
from saga_perfis_vna import dados_de_bancada, conferir_instrumento


class _VNAParaTorre:
    def __init__(self, vna, modo, correcao, repeticoes, gate=None, quadro_pendente=None):
        self._quadro_pendente = quadro_pendente
        self.pasta_brutos = None
        self.ultimo_registro = self.ultimo_avg = None
        self.gate = gate
        self._vna = vna
        self._modo = modo
        self._correcao = correcao
        self._repeticoes = repeticoes
        self.identificacao = f"{vna.identificacao} | {modo}"

    def medir(self, varredura, cancelado):
        # O visor usa o executor da bancada. A torre tem outro executor.
        # Deixe terminar qualquer leitura já iniciada antes de usar o USB.
        if self._quadro_pendente is not None:
            if not self._quadro_pendente.done():
                wait([self._quadro_pendente])
            self._quadro_pendente = None
            if cancelado():
                raise CapturaCancelada("Varredura cancelada.")
            if not self._vna.conectado:
                raise ValueError("O visor perdeu a conexão com o LiteVNA. Reconecte para medir.")
        ctrl = ControleAVG(self._repeticoes)
        self.ultimo_registro = self.ultimo_avg = None
        resultado = _medir_media(
            self._vna, varredura, self._modo, self._correcao, self._repeticoes, cancelado, lambda _: None,
            pasta=self.pasta_brutos, controle=ctrl
        )
        self.ultimo_registro = ctrl.registro
        self.ultimo_avg = ctrl
        return resultado


def abrir_medicao_ou_normalizacao(caminho):
    if Path(caminho).suffix.lower() == ".csv":
        resultado = reabrir_normalizacao_csv(caminho)
        if resultado is not None:
            return resultado
    return abrir_serie(caminho)


def mhz_para_hz(texto):
    try:
        mhz = Decimal(texto.strip().replace(",", "."))
    except InvalidOperation:
        raise ValueError("Informe uma frequência em MHz, por exemplo 2400 ou 0,05.") from None
    if not mhz.is_finite() or not Decimal("0.05") <= mhz <= 6300:
        raise ValueError("A frequência deve estar na faixa do LiteVNA, com resolução de 1 Hz.")
    hz = mhz * 1_000_000
    if hz != hz.to_integral_value():
        raise ValueError("A resolução da frequência é de 1 Hz (0,000001 MHz).")
    return int(hz)


class AbaLiteVNA(ttk.Frame):
    def __init__(self, container, exibir_medicao, tema, *, criar_painel_equacoes=None):
        super().__init__(container)
        self._agenda = AgendaTk(self)
        self.aviso_serial = diagnostico_serial()
        self._exibir_medicao = exibir_medicao
        self._executor = ThreadPoolExecutor(max_workers=1)
        self._tarefa = None
        self._ao_concluir = None
        self._ao_falhar = None
        self._encerrar = None
        self._firmware_ocupado = False
        self._reserva_torre = False
        self._cancelamento = Event()
        self._progresso_pendente = Queue()
        self._capturando = False
        self._vna = None
        self._medicao = None
        self._calibracao_saga = None
        self._grade_calibrada = None
        self._dados_capturados = None
        self._dados_exibidos = None
        self.gate = None
        self._base_gate = None
        self._geometria_gate = {}
        self._automatico_gate = tk.BooleanVar(self, value=False)
        self._referencia_s11 = None
        self._origem_da_normalizacao = None
        self._numero = 0
        self._erro_gravacao = None
        self._tema = tema
        self._monitor = MonitorInstrumento(self, tema)
        self._pasta_gravacao = None
        self._gravacao = tk.BooleanVar(value=False)
        self._lotes = tk.StringVar(value="1")
        self._avg = None
        self._ultimo_lote = None
        self._contador = tk.StringVar(value="AVG   —")
        self._raiz_usb = Path.home() / "SAGA" / "Capturas"
        self._diretorio_usb = tk.StringVar(value=str(self._raiz_usb))
        self._faixas = {
            "2,4 GHz": (2400000000, 2500000000, 501),
            "5,8 GHz": (5700000000, 5900000000, 501),
            "2 a 6 GHz": (2000000000, 6000000000, 1001),
        }
        estilo = ttk.Style(self)
        estilo.configure("VNA.TButton", background="#20364a", foreground=tema["texto"], padding=(8, 4))
        estilo.map("VNA.TButton", background=[("active", "#285375"), ("disabled", "#18212a")])
        estilo.configure("VNA.TNotebook.Tab", padding=(13, 5))
        estilo.map("VNA.TNotebook.Tab", background=[("selected", "#174a70"), ("active", "#20364a")])
        estilo.map(
            "TCombobox",
            fieldbackground=[("readonly", "#1b2530"), ("disabled", "#1a1a1a")],
            foreground=[("readonly", "#f1f5f9"), ("disabled", "#9099a5")],
        )
        self.option_add("*TCombobox*Listbox.background", "#182431")
        self.option_add("*TCombobox*Listbox.foreground", "#f3f6fa")
        self._portas = {}
        self.rowconfigure(2, weight=1)
        self._tracado = None
        self.columnconfigure(0, weight=1)

        pagina = tk.Canvas(self, background=tema["fundo"], highlightthickness=0)
        rolagem = ttk.Scrollbar(self, orient="vertical", command=pagina.yview)
        horizontal = ttk.Scrollbar(self, orient="horizontal", command=pagina.xview)
        pagina.configure(yscrollcommand=rolagem.set, xscrollcommand=horizontal.set)
        self.pagina = pagina
        self.voltar_topo = lambda: (pagina.xview_moveto(0), pagina.yview_moveto(0))
        pagina.grid(row=2, column=0, sticky="nsew")
        rolagem.grid(row=2, column=1, sticky="ns")
        horizontal.grid(row=3, column=0, sticky="ew")
        conteudo = ttk.Frame(pagina, padding=(12, 10))
        janela = pagina.create_window(0, 0, window=conteudo, anchor="nw")
        conteudo.columnconfigure(0, weight=1)

        def ajustar_pagina(_evento=None):
            largura = max(pagina.winfo_width(), conteudo.winfo_reqwidth())
            if int(float(pagina.itemcget(janela, "width"))) != largura:
                pagina.itemconfigure(janela, width=largura)
            pagina.configure(scrollregion=pagina.bbox(janela))

        conteudo.bind("<Configure>", ajustar_pagina)
        pagina.bind("<Configure>", ajustar_pagina)

        def rolar(evento):
            if evento.widget.winfo_toplevel() != self.winfo_toplevel():
                return
            if evento.widget == self._previa._canvas.get_tk_widget():
                return
            if isinstance(evento.widget, (ttk.Combobox, ttk.Treeview)):
                return
            if container.select() == str(self) and evento.delta:
                passos = max(1, abs(evento.delta) // 120)
                pagina.yview_scroll(-passos if evento.delta > 0 else passos, "units")

        self.bind_all("<MouseWheel>", rolar, add="+")

        cabecalho = ttk.Frame(self, padding=(12,8,10,0))
        cabecalho.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self._medir = ttk.Button(
            cabecalho, text="Varredura  ·  S11 e S21", style="BotaoAcento.TButton", command=self._medir_vna
        )
        self._medir.pack(side="left", padx=(0, 6))
        self._cancelar = ttk.Button(
            cabecalho, text="Parar", command=self._cancelar_varredura, style="Parar.TButton"
        )
        self._cancelar.pack(side="left", padx=(0, 6))
        self._continua = tk.BooleanVar(value=False)
        self._controles_continua = ttk.Checkbutton(cabecalho, text="Contínua", variable=self._continua)
        self._controles_continua.pack(side="left", padx=(0, 12))
        self._reabrir = ttk.Button(
            cabecalho, text="Abrir arquivo…", command=self._reabrir_arquivo, style="VNA.TButton"
        )
        self._reabrir.pack(side="left", padx=(0, 6))
        self._usb = ttk.Button(cabecalho, text="Instrumento e USB…", command=self._monitor.abrir, style="VNA.TButton")
        self._usb.pack(side="left")
        self._progressivo = tk.BooleanVar(self, True)
        self._cb_previa = ttk.Checkbutton(cabecalho, text="Traçar ao vivo", variable=self._progressivo)
        self._cb_previa.pack(side="left", padx=(9,0))
        self._foco = tk.BooleanVar(self,False)
        ttk.Checkbutton(cabecalho,text="Foco",variable=self._foco,command=self._focar).pack(side="left",padx=(6,0))
        self._barra = ttk.Progressbar(cabecalho, orient="horizontal", mode="determinate", length=30)
        self._barra.pack(side="left", padx=(14, 0), fill="x", expand=True)
        self._status = tk.StringVar(value="Selecione uma porta ou abra uma medição.")
        estado = ttk.Frame(self)
        estado.grid(row=1, column=0, sticky="ew", padx=13, pady=(0,4))
        self._zerar = ttk.Button(estado, text="Reiniciar AVG", state="disabled",
                                 command=self._reset_avg, style="VNA.TButton")
        self._zerar.pack(side="right", padx=(8, 0))
        ttk.Label(estado, textvariable=self._contador, width=16,
                  foreground="#76DFBD", anchor="e").pack(side="right")
        aviso = ttk.Label(estado, textvariable=self._status, foreground=tema["primaria_escura"])
        aviso.pack(side="left", fill="x", expand=True)
        aviso.bind("<Configure>",lambda e: aviso.configure(wraplength=max(250,e.width-8)))
        self._abas = ttk.Notebook(conteudo, style="VNA.TNotebook")
        self._abas.grid(row=2, column=0, sticky="ew")

        def subaba(nome):
            frame = ttk.Frame(self._abas, padding=(8, 7))
            self._abas.add(frame, text=nome)
            frame.columnconfigure(0, weight=1)
            return frame

        bancada = subaba("Conexão e varredura")
        resultado = subaba("Análise")
        calibrar = subaba("Calibração")
        comparar = subaba("Normalização S11")
        self._pagina_normalizacao = comparar
        self._pagina_analise = resultado
        self._pagina_bancada = bancada

        def adaptar_altura(_evento=None):
            aba = self._abas.nametowidget(self._abas.select())
            altura = aba.winfo_reqheight()
            if int(self._abas.cget("height") or 0) != altura:
                self._abas.configure(height=altura)

        self._abas.bind("<<NotebookTabChanged>>", adaptar_altura)
        for aba in (bancada, resultado, calibrar, comparar):
            aba.bind("<Configure>", adaptar_altura, add="+")
        self._ajustar_altura = adaptar_altura
        conexao = ttk.LabelFrame(bancada, text="LiteVNA 64", padding=8, style="Card.TLabelframe")
        conexao.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        conexao.columnconfigure(1, weight=1)
        ttk.Label(conexao, text="Porta serial").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self._porta = ttk.Combobox(conexao, state="readonly", width=35)
        self._porta.grid(row=0, column=1, sticky="ew", padx=(0, 8))
        self._porta.bind("<<ComboboxSelected>>", lambda _: self._atualizar_botoes())
        self._atualizar = ttk.Button(conexao, text="Atualizar portas", command=self._atualizar_portas)
        self._atualizar.grid(row=0, column=2, padx=(0, 8))
        self._conectar = ttk.Button(conexao, text="Conectar", command=self._conectar_vna)
        self._conectar.grid(row=0, column=3, padx=(0, 8))
        self._desconectar = ttk.Button(conexao, text="Desconectar", command=self._desconectar_vna)
        self._desconectar.grid(row=0, column=4)
        self._tcp = ttk.Button(conexao, text="TCP/IP…", command=self._conectar_tcp, style="VNA.TButton")
        self._tcp.grid(row=0, column=5, padx=(6, 0))
        self._instrumento = tk.StringVar(value="Desconectado")
        ttk.Label(conexao, textvariable=self._instrumento).grid(
            row=1, column=0, columnspan=5, sticky="w", pady=(8, 0)
        )

        varredura = ttk.LabelFrame(bancada, text="Varredura", padding=8, style="Card.TLabelframe")
        varredura.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        varredura.columnconfigure(6, weight=1)
        self._inicio = tk.StringVar()
        self._fim = tk.StringVar()
        self._pontos = tk.StringVar()
        self._media = tk.StringVar(value="")
        self._campos = []
        for coluna, (rotulo, valor) in enumerate(
            (
                ("Início (MHz)", self._inicio),
                ("Fim (MHz)", self._fim),
                ("Pontos", self._pontos),
                ("Média USB", self._media),
            )
        ):
            ttk.Label(varredura, text=rotulo).grid(row=0, column=coluna * 2, sticky="w")
            campo = ttk.Entry(varredura, textvariable=valor, width=13, style="White.TEntry")
            campo.grid(row=0, column=coluna * 2 + 1, sticky="w", padx=(6, 16))
            self._campos.append(campo)
        ajustes = ttk.Frame(varredura)
        ajustes.grid(row=1, column=0, columnspan=8, sticky="ew", pady=(8, 8))
        ttk.Label(ajustes, text="Calibração").pack(side="left", padx=(0, 6))
        self._calibracao = ttk.Combobox(
            ajustes,
            state="readonly",
            width=24,
            values=("Bruta", "Do LiteVNA (USB 3)", "Do SAGA (perfil local)"),
        )
        self._calibracao.current(0)
        self._calibracao.pack(side="left", padx=(0, 8))
        self._calibrar = ttk.Button(ajustes, text="Calibrar no SAGA…", command=self._calibrar_no_saga)
        self._calibrar.pack(side="left")
        self._banda = ttk.Button(
            ajustes, text="Centro, span e CW…", command=self._grade_alternativa, style="VNA.TButton"
        )
        self._banda.pack(side="left", padx=6)
        self._presets = ttk.Button(ajustes, text="Faixas…", command=self._editar_faixas, style="VNA.TButton")
        self._presets.pack(side="left")
        extras = ttk.Frame(varredura)
        extras.grid(row=2, column=0, columnspan=8, sticky="ew")
        ttk.Label(extras, text="Média vetorial (varreduras)").pack(side="left", padx=(0, 5))
        lotes = ttk.Entry(extras, textvariable=self._lotes, width=5, style="White.TEntry")
        lotes.pack(side="left", padx=(0, 12))
        self._campos.append(lotes)
        registro = ttk.Frame(varredura)
        registro.grid(row=4, column=0, columnspan=8, sticky="ew", pady=3)
        escolher = ttk.Button(registro, text="Pasta USB…", command=self._destino_usb,
                              style="VNA.TButton")
        escolher.pack(side="left")
        self._campos.append(escolher)
        self._abrir_lote = ttk.Button(registro, text="Reabrir último AVG", state="disabled",
            command=lambda: self._reabrir_arquivo(self._ultimo_lote), style="VNA.TButton")
        self._abrir_lote.pack(side="left", padx=6)
        self._sigma_csv = ttk.Button(registro, text="Dispersão AVG…", style="VNA.TButton",
                                     command=self._exportar_dispersao)
        self._sigma_csv.pack(side="left", padx=3)
        ttk.Label(registro, text="Leituras USB").pack(side="left", padx=6)
        ttk.Label(registro, textvariable=self._diretorio_usb, wraplength=480).pack(side="left")
        self._gravar = ttk.Checkbutton(
            extras,
            text="Exportar S2P + CSV",
            variable=self._gravacao,
            command=self._escolher_gravacao,
        )
        self._gravar.pack(side="left", padx=(0, 5))
        self._pasta = ttk.Button(
            extras, text="Pasta…", command=lambda: self._escolher_gravacao(True), style="VNA.TButton"
        )
        self._pasta.pack(side="left")
        self.identificar_ensaio=lambda:saidas.identificar(self)
        ttk.Button(extras,text="Ensaio e antenas…",command=self.identificar_ensaio,
                   style="VNA.TButton").pack(side="left",padx=6)
        self._detalhe_grade = tk.StringVar()
        ttk.Label(varredura, textvariable=self._detalhe_grade, wraplength=930).grid(
            row=3, column=0, columnspan=8, sticky="w", pady=(6, 0)
        )
        for texto in (self._inicio, self._fim, self._pontos, self._media, self._lotes):
            texto.trace_add("write", self._descrever_grade)
        self._descrever_grade()
        self._perfis = PainelPerfis(calibrar, self)
        self._perfis.grid(row=1, column=0, sticky="ew")
        self._novo_perfil = ttk.Button(calibrar, text="Calibrar no SAGA…", command=self._calibrar_no_saga)
        self._novo_perfil.grid(row=0, column=0, sticky="w", pady=(0, 6))

        self._resumo = tk.StringVar(value="Abra um arquivo ou capture uma varredura.")
        ttk.Label(resultado, textvariable=self._resumo, wraplength=870).pack(anchor="w", pady=(0, 8))
        acoes = ttk.Frame(resultado)
        acoes.pack(fill="x")
        self._ver = ttk.Button(acoes, text="Ver no plotter", command=self._abrir_plotter)
        self._ver.pack(side="left", padx=(0, 8))
        self._voltar = ttk.Button(acoes, text="Voltar à captura", command=self._mostrar_captura)
        self._voltar.pack(side="left", padx=(0, 12))
        self._exportar = []
        for ext, rotulo in (
            (".csv", "Salvar CSV"),
            (".s1p", "Salvar S1P"),
            (".s2p", "Salvar S2P"),
        ):
            botao = ttk.Button(acoes, text=rotulo, command=lambda formato=ext: self._salvar(formato))
            botao.pack(side="left", padx=(0, 8))
            self._exportar.append(botao)
        self._formato_saida = ttk.Combobox(acoes, state="readonly", values=("DB", "MA", "RI"), width=5)
        self._formato_saida.current(0)
        self._formato_saida.pack(side="left", padx=4)
        self._usar_ajustes = tk.BooleanVar(value=False)
        self._processar_saida = ttk.Checkbutton(
            acoes, text="Incluir filtros e ajustes", variable=self._usar_ajustes
        )
        self._processar_saida.pack(side="left", padx=4)
        self._repetibilidade = ttk.Button(acoes, text="Repetibilidade…", command=self._avaliar_repeticao)
        self._repetibilidade.pack(side="left", padx=4)
        linha_gate = ttk.Frame(resultado)
        linha_gate.pack(fill="x", pady=(7, 0))
        self._editar_gate = ttk.Button(
            linha_gate, text="Time Gate…", style="BotaoAcento.TButton", command=self._abrir_gate
        )
        self._editar_gate.pack(side="left")

        self._original_gate = ttk.Button(linha_gate, text="Ver original", command=self._alternar_gate)
        self._original_gate.pack(side="left", padx=6)
        self._repetir_gate = ttk.Checkbutton(
            linha_gate, text="Repetir nas medições", variable=self._automatico_gate,
            command=self._atualizar_botoes
        )
        self._repetir_gate.pack(side="left")
        self._limpar_gate = ttk.Button(linha_gate, text="Remover gate", command=self._remover_gate)
        self._limpar_gate.pack(side="left", padx=6)
        self._resumir_lote = ttk.Button(linha_gate, text="Relatório CSV…", command=self.relatorio_lote)
        self._resumir_lote.pack(side="left", padx=4)
        self._btn_limites = ttk.Button(linha_gate, text="Limites…",command=self.limites_faixa)
        self._btn_limites.pack(side="left",padx=4)
        self._info_gate = tk.StringVar(self)
        ttk.Label(linha_gate, textvariable=self._info_gate, foreground=tema["primaria_escura"],
                  wraplength=425).pack(side="left", padx=4)
        normalizacao = ttk.LabelFrame(
            comparar, text="Normalização S11 · Cabo aberto", padding=8, style="Card.TLabelframe"
        )
        normalizacao.pack(fill="x", pady=(10, 0))
        self._rotulo_referencia = tk.StringVar(
            value="Sem referência. Use a medição do cabo aberto ou abra o arquivo."
        )
        ttk.Label(normalizacao, textvariable=self._rotulo_referencia, wraplength=800).pack(anchor="w")
        operacoes = ttk.Frame(normalizacao)
        operacoes.pack(fill="x", pady=(6, 0))
        self._usar_referencia = ttk.Button(
            operacoes, text="Usar curva exibida", command=self._usar_curva_como_referencia
        )
        self._abrir_referencia = ttk.Button(
            operacoes, text="Abrir referência…", command=self._abrir_arquivo_referencia
        )
        self._alternar_normalizacao = ttk.Button(operacoes, text="Normalizar S11", command=self._alternar_s11)
        self._salvar_relativo = ttk.Button(
            operacoes, text="Salvar normalização (CSV)", command=self._salvar_normalizacao
        )
        for botao in (
            self._usar_referencia,
            self._abrir_referencia,
            self._alternar_normalizacao,
            self._salvar_relativo,
        ):
            botao.pack(side="left", padx=(0, 6))
        ttk.Label(
            normalizacao,
            text="A divisão pela referência mostra S11 relativo. Vales no cabo podem gerar picos acima de 0 dB.",
            wraplength=920,
        ).pack(anchor="w", pady=(5, 0))
        self._previa = PreviaVNA(conteudo, tema, self)
        self._previa.grid(row=3, column=0, sticky="ew", pady=(9, 0))
        self._equacoes = criar_painel_equacoes(conteudo, "litevna") if criar_painel_equacoes else None
        if self._equacoes:
            self._equacoes.grid(row=4,column=0,sticky="ew",pady=(7,0))
        pagina.bind("<Configure>",lambda e:self._altura_foco() if self._foco.get() else None,add="+")
        def foco_tecla(e):
            if self.master.select()==str(self):
                self._foco.set(not self._foco.get())
                self._focar()
        self.winfo_toplevel().bind("<F8>",foco_tecla,add="+")
        self._atualizar_portas()

    def _avaliar_repeticao(self):
        from saga_repetibilidade import abrir
        if self.livre():
            abrir(self,self._tema,self._dados_exibidos)

    def _altura_foco(self):
        if self._foco.get():
            self._previa._canvas.get_tk_widget().configure(height=max(250,self.pagina.winfo_height()-166))

    def _focar(self):
        if self._foco.get():
            self._abas.grid_remove()
            if self._equacoes: self._equacoes.grid_remove()
            self._previa.ferramentas.pack_forget()
            self._altura_foco()
        else:
            self._abas.grid()
            if self._equacoes: self._equacoes.grid()
            self._previa.ferramentas.pack(fill="x",before=self._previa.leitura_label)
            self._previa._canvas.get_tk_widget().configure(height=570 if self._previa.layout.current()>=2 else 405)
        self.pagina.yview_moveto(0)
        self.pagina.xview_moveto(0)

    def livre(self):
        return self._tarefa is None and self._encerrar is None and not self._reserva_torre and not self._firmware_ocupado

    def _pronto_para_aquisicao(self):
        if self.aviso_serial:
            raise ValueError(self.aviso_serial)
        if not self.livre() or not self._esta_conectado():
            raise ValueError("Conecte o LiteVNA e aguarde a bancada ficar livre.")

    def _conectar_tcp(self):
        if self.aviso_serial or not self.livre() or self._esta_conectado():
            return
        texto = simpledialog.askstring(
            "Ponte TCP/IP", "Endereço e porta da ponte serial do LiteVNA (host:porta)", parent=self
        )
        if texto and self.livre() and not self._esta_conectado():
            endereco = "socket://" + texto.strip().removeprefix("socket://")
            self._status.set("Identificando o LiteVNA na ponte TCP/IP…")
            self._enviar(lambda: LiteVNA.conectar(endereco), self._conectado)

    def _numero_medias(self):
        try:
            numero = int(self._lotes.get())
        except ValueError:
            numero = 0
        if not 1 <= numero <= 256:
            raise ValueError("Use 1 a 256 varreduras para a média vetorial.")
        return numero

    def _destino_usb(self):
        valor = filedialog.askdirectory(parent=self, title="Destino das varreduras USB individuais")
        if valor:
            self._raiz_usb = Path(valor)
            self._diretorio_usb.set(valor)

    def _reset_avg(self):
        if self._avg is not None and self._avg.reiniciar():
            self._barra.configure(value=0)
            if self._tracado is not None:
                self._tracado.place_forget()
                self._tracado.delete("all")
                self._tracado.amostras = Amostras(*self._base_previa)
            self._status.set("AVG reiniciada. Leituras completas anteriores ficam no arquivo USB.")
            self._exibir_avg()

    def _exibir_avg(self):
        if self._avg is None:
            return
        epoca, n, fim = self._avg.estado()
        self._contador.set(f"AVG {n}/{self._avg.alvo}" + (f" ↺{epoca}" if epoca else ""))
        habilitar = (self._capturando and not fim and not self._cancelamento.is_set()
                     and self._avg.alvo > 1 and self._avg_editavel)
        self._zerar.state(["!disabled"] if habilitar else ["disabled"])

    def _escolher_gravacao(self, abrir=False):
        if not abrir and not self._gravacao.get():
            self._status.set("Gravação automática desligada.")
            return
        pasta = filedialog.askdirectory(parent=self, title="Pasta para os resultados S2P e CSV")
        if pasta:
            try:
                self._pasta_gravacao = Path(
                    mkdtemp(prefix=saidas.nome("LiteVNA") + "_", dir=pasta)
                )
                self._status.set(f"Resultados S2P e CSV em {self._pasta_gravacao}")
            except OSError as erro:
                self._status.set(f"Falha ao criar a pasta de gravação. {erro}")
                self._pasta_gravacao = None
        self._gravacao.set(self._pasta_gravacao is not None)

    def _descrever_grade(self, *_):
        try:
            grade = self._configurar_varredura()
            lotes = self._numero_medias()
        except ValueError as erro:
            self._detalhe_grade.set(str(erro))
            return
        tipo = "CW" if grade.pontos == 1 else f"Passo {grade.passo_hz} Hz"
        temporal = ""
        if grade.pontos > 1:
            escala = 1e9 / (grade.fim_real_hz - grade.inicio_hz)
            temporal = f" · Time Gate  1/B ≈ {escala:.4g} ns · período {1e9 / grade.passo_hz:.5g} ns"
        self._detalhe_grade.set(
            f"{tipo} · fim efetivo {grade.fim_real_hz / 1e6:.10g} MHz · média USB de 1 a 80 ou em branco para manter a do aparelho"
            + temporal
            + f" · USB ≥ {40*grade.pontos*lotes/1048576:.3f} MiB por lote, sem perfil e exportações"
        )

    def _usar_grade(self, inicio, fim, pontos):
        if not self.livre():
            self._status.set("Finalize a operação para alterar a grade.")
            return False
        try:
            grade = Varredura(int(inicio), int(fim), int(pontos))
        except (ValueError, OverflowError) as erro:
            self._status.set(str(erro))
            return False
        self._inicio.set(f"{grade.inicio_hz / 1e6:.6f}")
        self._fim.set(f"{grade.fim_hz / 1e6:.6f}")
        self._pontos.set(str(grade.pontos))
        self._abas.select(self._pagina_bancada)
        self._status.set("Faixa atualizada. Confira o perfil de calibração antes de medir.")
        return True

    def usar_frequencia(self, tipo, hz):
        try:
            grade = self._configurar_varredura()
        except ValueError as erro:
            if tipo in ("Início", "Fim") and self.livre():
                campo = self._inicio if tipo == "Início" else self._fim
                campo.set(f"{hz / 1e6:.6f}")
                self._abas.select(self._pagina_bancada)
                self._status.set(self._detalhe_grade.get())
                return
            self._status.set(str(erro))
            return
        inicio, fim = grade.inicio_hz, grade.fim_hz
        if tipo == "Centro":
            span = fim - inicio
            inicio = round(hz) - span // 2
            fim = inicio + span
        elif tipo == "Início":
            inicio = round(hz)
        else:
            fim = round(hz)
        self._usar_grade(inicio, fim, 1 if inicio == fim else max(2, grade.pontos))

    def usar_faixa(self, dados):
        f = dados["freq_Hz"]
        self._usar_grade(round(f.min()), round(f.max()), len(f))

    def _grade_alternativa(self):
        try:
            grade = self._configurar_varredura()
            centro = (grade.inicio_hz + grade.fim_hz) // 2
            span = grade.fim_hz - grade.inicio_hz
        except ValueError:
            centro = span = None
        janela = tk.Toplevel(self)
        janela.title("Centro, largura e frequência fixa")
        painel = ttk.Frame(janela, padding=14)
        painel.pack()
        campos = []
        for i, (nome, valor) in enumerate(
            (("Centro / CW (MHz)", "" if centro is None else centro / 1e6), ("Span (MHz)", "" if span is None else span / 1e6), ("Pontos", self._pontos.get()))
        ):
            ttk.Label(painel, text=nome).grid(row=i, column=0, sticky="w", pady=4)
            campo = ttk.Entry(painel, width=18, style="White.TEntry")
            campo.insert(0, str(valor))
            campo.grid(row=i, column=1, padx=6)
            campos.append(campo)
        aviso = ttk.Label(painel, wraplength=340)
        aviso.grid(row=3, columnspan=2, sticky="w")

        def aplicar(cw):
            try:
                f = mhz_para_hz(campos[0].get())
                span = Decimal(0) if cw else Decimal(campos[1].get().strip().replace(",", ".")) * 1_000_000
                if not span.is_finite() or not 0 <= span <= 6300000000 or span != span.to_integral_value():
                    raise ValueError("Span inválido. Informe uma largura em MHz com resolução de 1 Hz.")
                pontos = 1 if cw else int(campos[2].get())
                inicio = f - int(span) // 2
                grade = Varredura(inicio, inicio + int(span), pontos)
            except (ValueError, InvalidOperation) as erro:
                aviso.configure(text=f"Confira os valores. {erro}")
                return
            if self._usar_grade(grade.inicio_hz, grade.fim_hz, grade.pontos):
                janela.destroy()

        ttk.Button(painel, text="Usar CW", command=lambda: aplicar(True)).grid(row=4, column=0, pady=6)
        ttk.Button(painel, text="Usar centro e span", command=lambda: aplicar(False)).grid(row=4, column=1)
        janela.transient(self.winfo_toplevel())
        janela.grab_set()

    def _editar_faixas(self):
        janela = tk.Toplevel(self)
        janela.title("Faixas de frequência")
        painel = ttk.Frame(janela, padding=12)
        painel.pack(fill="both", expand=True)
        tabela = ttk.Treeview(
            painel, columns=("Faixa", "Início (MHz)", "Fim (MHz)", "Pontos"), show="headings", height=7
        )
        for c in tabela.cget("columns"):
            tabela.heading(c, text=c)
            tabela.column(c, width=155)
        tabela.pack(fill="both", expand=True)

        def atualizar():
            tabela.delete(*tabela.get_children())
            for nome, (inicio, fim, n) in self._faixas.items():
                tabela.insert("", "end", iid=nome, values=(nome, inicio / 1e6, fim / 1e6, n))

        def escolher(_evento=None):
            if tabela.selection() and self._usar_grade(*self._faixas[tabela.selection()[0]]):
                janela.destroy()

        def adicionar():
            try:
                grade = self._configurar_varredura()
            except ValueError as erro:
                messagebox.showerror("Faixa inválida", str(erro), parent=janela)
                return
            nome = simpledialog.askstring("Nova faixa", "Nome para a faixa da aba de varredura", parent=janela)
            if nome and nome.strip():
                self._faixas[nome.strip()] = grade.inicio_hz, grade.fim_hz, grade.pontos
                atualizar()

        def excluir():
            if tabela.selection():
                del self._faixas[tabela.selection()[0]]
                atualizar()

        def salvar():
            destino = filedialog.asksaveasfilename(
                parent=janela, defaultextension=".json", filetypes=[("Faixas", "*.json")]
            )
            if destino:
                try:
                    with _escrita_atomica(Path(destino), "utf-8") as arquivo:
                        json.dump(self._faixas, arquivo, ensure_ascii=False, indent=2)
                except OSError as erro:
                    messagebox.showerror("Falha ao salvar", str(erro), parent=janela)

        def abrir():
            caminho = filedialog.askopenfilename(parent=janela, filetypes=[("Faixas", "*.json")])
            if not caminho:
                return
            try:
                faixas = json.loads(Path(caminho).read_text(encoding="utf-8-sig"))
                if not isinstance(faixas, dict):
                    raise ValueError("O arquivo deve conter uma coleção de faixas.")
                for nome, valores in faixas.items():
                    if not nome.strip() or not isinstance(valores, list) or len(valores) != 3:
                        raise ValueError("Confira os nomes e as três colunas da faixa.")
                    Varredura(*valores)
                self._faixas.update(faixas)
                atualizar()
            except (ValueError, TypeError, OSError) as erro:
                messagebox.showerror("Falha ao abrir", str(erro), parent=janela)

        atualizar()
        tabela.bind("<Double-1>", escolher)
        for nome, acao in (
            ("Usar faixa", escolher),
            ("Adicionar atual", adicionar),
            ("Excluir", excluir),
            ("Importar…", abrir),
            ("Salvar lista…", salvar),
        ):
            ttk.Button(painel, text=nome, command=acao).pack(side="left", padx=(0, 6), pady=(8, 0))
        janela.transient(self.winfo_toplevel())
        janela.grab_set()

    def _esta_conectado(self):
        return self._vna is not None and self._vna.conectado

    def _atualizar_botoes(self):
        ocupado = not self.livre()
        conectado = self._esta_conectado()
        if not conectado:
            self._instrumento.set("Desconectado")
        self._porta.configure(state="disabled" if ocupado or conectado else "readonly")
        self._atualizar.state(["disabled"] if ocupado or conectado else ["!disabled"])
        pode_conectar = not ocupado and not conectado and self._porta.get() in self._portas
        self._conectar.state(["!disabled"] if pode_conectar else ["disabled"])
        for botao in (self._desconectar, self._medir):
            botao.state(["!disabled"] if conectado and not ocupado else ["disabled"])
        pode_cancelar = self._capturando and not self._cancelamento.is_set()
        self._cancelar.state(["!disabled"] if pode_cancelar else ["disabled"])
        self._exibir_avg()
        for campo in self._campos:
            campo.state(["disabled"] if ocupado else ["!disabled"])
        self._calibracao.configure(state="disabled" if ocupado else "readonly")
        self._calibrar.state(["!disabled"] if conectado and not ocupado else ["disabled"])
        self._controles_continua.state(["disabled"] if ocupado else ["!disabled"])
        self._cb_previa.state(["disabled"] if ocupado else ["!disabled"])
        self._repetibilidade.state(["disabled"] if ocupado else ["!disabled"])
        self._resumir_lote.state(["disabled"] if ocupado else ["!disabled"])
        self._sigma_csv.state(["disabled"] if ocupado else ["!disabled"])
        self._reabrir.state(["disabled"] if ocupado else ["!disabled"])
        self._abrir_lote.state(["disabled"] if ocupado or not self._ultimo_lote else ["!disabled"])
        pode_ver = self._dados_exibidos is not None and not ocupado
        self._btn_limites.state(["!disabled"] if pode_ver else ["disabled"])
        self._ver.state(["!disabled"] if pode_ver else ["disabled"])
        exibindo_captura = self._dados_exibidos is self._dados_capturados
        pode_voltar = self._dados_capturados is not None and not exibindo_captura and not ocupado
        self._voltar.state(["!disabled"] if pode_voltar else ["disabled"])
        relativa = pode_ver and self._dados_exibidos.attrs.get("normalizacao_s11", False)
        marcado = self._dados_exibidos is not None and self._dados_exibidos.attrs.get("gate_saga")
        editavel = pode_ver and not relativa and (not marcado or self._base_gate is not None)
        self._editar_gate.state(["!disabled"] if editavel else ["disabled"])
        self._original_gate.configure(text="Ver original" if marcado else "Aplicar gate")
        self._original_gate.state(["!disabled"] if editavel and self.gate else ["disabled"])
        for botao in (self._repetir_gate, self._limpar_gate):
            botao.state(["!disabled"] if self.gate and not ocupado else ["disabled"])
        info = "Selecione o sinal direto ou retire ecos."
        if marcado and self._base_gate is None:
            info = "Arquivo filtrado. Abra o original para editar a janela."
        elif self.gate:
            info = ("Automático" if self._automatico_gate.get() else "Manual") + " · " + self.resumo_gate()
        self._info_gate.set(info)
        for botao, requisito in zip(self._exportar, ((), ("S11_ang_deg",), ("S11_ang_deg", "S21_ang_deg"))):
            permitido = pode_ver and not relativa and all(c in self._dados_exibidos for c in requisito)
            botao.state(["!disabled"] if permitido else ["disabled"])
        s21_filtrado = bool(marcado) and str(marcado).startswith("Time Gate S21 ")
        self._exportar[1].configure(text="S1P · S11 original" if s21_filtrado else "Salvar S1P")
        for botao in (self._banda, self._presets, self._gravar, self._pasta, self._processar_saida):
            botao.state(["disabled"] if ocupado else ["!disabled"])
        self._formato_saida.configure(state="disabled" if ocupado else "readonly")
        self._novo_perfil.state(["!disabled"] if conectado and not ocupado else ["disabled"])
        self._tcp.state(["disabled"] if conectado or ocupado else ["!disabled"])
        self._perfis.atualizar(ocupado)
        self._monitor.atualizar()
        if self.aviso_serial:
            self._instrumento.set("Offline · pyserial indisponível")
            self._porta.configure(state="disabled")
            for controle in (self._atualizar, self._conectar, self._tcp, self._usb, self._medir,
                             self._desconectar, self._calibrar, self._novo_perfil, self._cb_previa,
                             self._gravar, self._pasta, self._controles_continua, self._repetir_gate):
                controle.state(["disabled"])
        self._agenda.agendar("altura", self._ajustar_altura)
        tem_s11_absoluto = pode_ver and not relativa and not marcado and "S11_dB" in self._dados_exibidos
        pode_alternar = (
            tem_s11_absoluto
            and self._referencia_s11 is not None
            or (pode_ver and self._origem_da_normalizacao is not None)
        )
        self._usar_referencia.state(["!disabled"] if tem_s11_absoluto else ["disabled"])
        self._abrir_referencia.state(["disabled"] if ocupado else ["!disabled"])
        self._alternar_normalizacao.configure(
            text="Mostrar original" if self._origem_da_normalizacao else "Normalizar S11"
        )
        self._alternar_normalizacao.state(["!disabled"] if pode_alternar else ["disabled"])
        self._salvar_relativo.state(["!disabled"] if relativa else ["disabled"])

    def _atualizar_portas(self):
        anterior = self._porta.get()
        if self.aviso_serial:
            self._portas = {}
            self._porta.configure(values=())
            self._porta.set("")
            self._status.set(self.aviso_serial)
            self._atualizar_botoes()
            return
        try:
            self._portas = listar_portas()
        except (ImportError, OSError) as erro:
            self._portas = {}
            self._status.set(f"Não foi possível listar as portas: {erro}")
        else:
            self._status.set(
                "Selecione a porta do LiteVNA."
                if self._portas
                else "Nenhuma porta serial detectada. Conecte o LiteVNA e atualize a lista."
            )
        self._porta.configure(values=tuple(self._portas))
        if anterior in self._portas:
            self._porta.set(anterior)
        elif len(self._portas) == 1:
            self._porta.current(0)
        else:
            self._porta.set("")
        self._atualizar_botoes()

    def _enviar(self, acao, ao_concluir, ao_falhar=None):
        self._ao_concluir = ao_concluir
        self._ao_falhar = ao_falhar
        self._tarefa = self._executor.submit(acao)
        self._atualizar_botoes()
        self._agenda.agendar("worker", self._consultar, 70)

    def _consultar(self):
        pronta = self._tarefa.done()
        self._exibir_avg()
        while True:
            try:
                epoca, evento = self._progresso_pendente.get_nowait()
            except Empty:
                break
            if self._avg is None or epoca != self._avg.estado()[0]:
                continue
            if len(evento) == 3:
                if self._tracado is not None and not pronta and not self._cancelamento.is_set():
                    self._tracado.amostras.receber(*evento)
                continue
            recebidos, total = evento
            self._barra.configure(value=recebidos, maximum=total)
            if not self._cancelamento.is_set():
                self._status.set(f"Recebendo pontos: {recebidos} de {total}")
        if self._tracado is not None:
            if pronta or self._cancelamento.is_set():
                self._tracado.destroy()
                self._tracado = None
            else:
                try:
                    self._tracado.atualizar()
                except (ValueError, ArithmeticError, tk.TclError, IndexError) as exc:
                    self._tracado.destroy()
                    self._tracado = None
                    self._status.set(f"Prévia indisponível. A aquisição continua. {exc}")
        if not pronta:
            self._agenda.agendar("worker", self._consultar, 55)
            return

        tarefa = self._tarefa
        self._tarefa = None
        if self._capturando:
            self._previa.leitura.set(self._previa.nome or "Abra uma medição ou conecte o LiteVNA.")
        if (self._capturando and self._avg is not None and self._avg_editavel
                and self._avg.registro is not None):
            self._ultimo_lote = self._avg.registro
        self._capturando = False
        try:
            self._ao_concluir(tarefa.result())
        except CapturaCancelada as erro:
            self._status.set("Varredura cancelada. Reconecte o LiteVNA antes de medir novamente.")
            if self._ao_falhar:
                self._ao_falhar(erro)
        except Exception as erro:
            self._status.set(f"Falha: {erro}")
            if self._ao_falhar:
                self._ao_falhar(erro)
        self._atualizar_botoes()
        if self._encerrar is not None:
            self._fechar_quando_pronto()

    def _conectar_vna(self):
        if self.aviso_serial or not self.livre() or self._esta_conectado():
            return
        if self._porta.get() not in self._portas:
            self._status.set("Atualize a lista e selecione uma porta serial.")
            return
        porta = self._portas[self._porta.get()]
        if porta == getattr(self, "_porta_sensores", None):
            self._status.set("Essa porta está reservada aos sensores do ESP32. Escolha a porta do LiteVNA.")
            return
        self._status.set(f"Identificando instrumento em {porta}…")
        self._enviar(lambda: LiteVNA.conectar(porta), self._conectado)

    def _conectado(self, vna):
        self._vna = vna
        self._instrumento.set(vna.identificacao)
        self._status.set("LiteVNA pronto. Configure a faixa e selecione Varredura · S11 e S21.")

    def _desconectar_vna(self):
        self._status.set("Encerrando a conexão…")
        vna, self._vna = self._vna, None
        self._enviar(vna.fechar, self._desconectado)

    def _desconectado(self, _):
        self._status.set("Conexão encerrada.")

    def _configurar_varredura(self, calibracao_aparelho=False):
        if not all(v.get().strip() for v in (self._inicio, self._fim, self._pontos)):
            raise ValueError("Informe início, fim e número de pontos ou escolha uma faixa em Faixas…")
        try:
            pontos = int(self._pontos.get())
            media = int(self._media.get()) if self._media.get().strip() else None
        except ValueError:
            raise ValueError("Informe valores inteiros em Pontos e Média USB.") from None
        return Varredura(
            mhz_para_hz(self._inicio.get()),
            mhz_para_hz(self._fim.get()),
            pontos,
            calibracao_aparelho=calibracao_aparelho,
            media=media,
        )

    def _selecionar_varredura(self):
        escolha = self._calibracao.current()
        varredura = self._configurar_varredura(escolha == 1)
        if escolha == 2 and self._calibracao_saga is None:
            raise ValueError("Abra um perfil local ou faça a calibração no SAGA.")
        if escolha == 2 and self._grade_calibrada != varredura:
            raise ValueError("Calibre no SAGA com a mesma faixa, quantidade de pontos e média.")
        modo, sufixo = (
            ("Calibração do aparelho solicitada (USB 3)", "cal_USB3")
            if escolha == 1
            else (f"Calibração do SAGA · {self._calibracao_saga.descricao}", "cal_SAGA")
            if escolha == 2
            else ("Sem calibração do usuário", "bruto")
        )
        correcao = self._calibracao_saga if escolha == 2 else None
        if correcao is not None and self._esta_conectado():
            conferir_instrumento(correcao, self._vna.identificacao)
        return varredura, modo, sufixo, correcao

    def resumo_para_torre(self):
        if self.aviso_serial:
            return self.aviso_serial
        if self._reserva_torre:
            return "LiteVNA em uso pela torre."
        if self._tarefa is not None:
            return "LiteVNA ocupado na aba de aquisição."
        if not self._esta_conectado():
            return "Conecte o aparelho e configure a varredura na aba LiteVNA."
        try:
            varredura, modo, _, _ = self._selecionar_varredura()
        except ValueError as erro:
            return str(erro)
        return (
            f"{varredura.inicio_hz / 1e6:g} a {varredura.fim_real_hz / 1e6:g} MHz"
            f" · {varredura.pontos} pontos · média vetorial {self._lotes.get()} · {modo}"
        )

    def reservar_para_torre(self):
        if self.aviso_serial:
            raise ValueError(self.aviso_serial)
        if self._reserva_torre or self._tarefa is not None or self._encerrar is not None:
            raise ValueError("O LiteVNA está ocupado. Encerre a medição em andamento.")
        if not self._esta_conectado():
            raise ValueError("Conecte o aparelho na aba LiteVNA antes de iniciar.")
        varredura, modo, _, correcao = self._selecionar_varredura()
        repeticoes = self._numero_medias()
        self._reserva_torre = True
        self._status.set("LiteVNA em uso pela torre.")
        self._atualizar_botoes()
        return _VNAParaTorre(self._vna, modo, correcao, repeticoes, self.gate,
                            self._monitor.tarefa_visor), varredura

    def liberar_da_torre(self):
        self._reserva_torre = False
        self._status.set(
            "Configuração disponível." if self._esta_conectado() else "Reconecte o LiteVNA para medir."
        )
        self._atualizar_botoes()

    def _medir_vna(self, *, ao_medir=None, ao_falhar=None):
        try:
            self._pronto_para_aquisicao()
            varredura, modo, sufixo, correcao = self._selecionar_varredura()
            repeticoes = self._numero_medias()
            gate = self.gate if self._automatico_gate.get() else None
            if gate is not None:
                eixo = varredura.inicio_hz + varredura.passo_hz * np.arange(varredura.pontos)
                gate.validar(eixo)
            if self._gravacao.get() and (not self._pasta_gravacao or not self._pasta_gravacao.is_dir()):
                raise ValueError("Escolha uma pasta existente para a gravação automática.")
        except ValueError as erro:
            self._status.set(f"Configuração inválida: {erro}")
            if ao_falhar:
                ao_falhar(erro)
            return

        def concluir(medicao):
            completa = self._medicao_concluida(medicao, modo, sufixo, gate, controle=self._avg)
            self._captura_completa = completa is not False and not self._erro_gravacao
            if ao_medir:
                ao_medir(medicao)
            if self._erro_gravacao:
                avisar(self, "erro")
                self._continua.set(False)
                self._gravacao.set(False)
                self._status.set(f"Captura mantida no histórico. Gravação interrompida. {self._erro_gravacao}")
                return
            if completa is False:
                avisar(self,"erro")
            elif not ao_medir and not self._continua.get() and not self._cancelamento.is_set() and self._encerrar is None:
                avisar(self,"medicao")
            if not ao_medir and self._continua.get() and not self._cancelamento.is_set() and self._encerrar is None:
                self._monitor.entre_varreduras()
                self._medir_vna()

        self._abas.select(self._pagina_analise)
        gravar = self._pasta_gravacao if self._gravacao.get() else None
        def falha(exc):
            if not isinstance(exc,CapturaCancelada) and self._encerrar is None:
                avisar(self,"erro")
            if ao_falhar:
                ao_falhar(exc)
        self._capturar(varredura, modo, concluir, correcao=correcao, repeticoes=repeticoes,
                       gravar=gravar, gate=gate, ao_falhar=falha, previa=self._progressivo.get())

    def _capturar(
        self, varredura, modo, ao_concluir, *, correcao=None, ao_falhar=None, repeticoes=1, gravar=None, gate=None, previa=False,
        padrao=False
    ):
        self._cancelamento.clear()
        self._capturando = True
        controle = self._avg = ControleAVG(repeticoes)
        self._avg_editavel = not padrao
        pasta = self._raiz_usb
        self._erro_gravacao = None
        self._barra.configure(value=0, maximum=varredura.pontos * repeticoes)
        self._status.set(f"Iniciando a varredura… {modo}.")
        if previa:
            self._previa.leitura.set("Recebendo S11 e S21   ·   A curva completa entra no histórico ao final.")
        vna = self._vna
        parcial = None
        if previa and varredura.pontos > 1 and isinstance(vna, LiteVNA):
            amostras = Amostras(varredura, correcao)
            self._tracado = Tracado(self._previa, amostras, gate)
            self._base_previa = (varredura, correcao)
            parcial = self._progresso_pendente.put

        ids = self._ids_captura = saidas.rotulos(self)
        self._alerta_indice = ""
        def capturar():
            medicao = _medir_media(
                vna,
                varredura,
                modo,
                correcao,
                repeticoes,
                self._cancelamento.is_set,
                self._progresso_pendente.put,
                parcial, controle=controle, pasta=pasta, identificar_epoca=True,
            )
            if gravar is not None:
                agora=datetime.now()
                base=saidas.nome("S11-S21",ids,medicao.frequencias_hz,repeticoes,agora)
                nome=base+agora.strftime("_%f_original.s2p")
                gate_path=gravar / (base+agora.strftime("_%f_com-gate.s2p"))
                try:
                    tabela = medicao.para_dataframe()
                    tabela.attrs.update(descricao_origem=medicao.origem,media_lote=repeticoes)
                    if correcao is not None or varredura.calibracao_aparelho:
                        tabela.attrs["perfil_saga"] = modo
                    exportar_dados(tabela, gravar / nome)
                    exportar_dados(tabela, (gravar / nome).with_suffix(".csv"))
                    if gate is not None:
                        exportar_dados(gate.aplicar(tabela),gate_path)
                    self._alerta_indice = saidas.catalogar(gravar,"LiteVNA",ids,medicao.frequencias_hz,modo,
                        avg=repeticoes,arquivos={"csv":(gravar/nome).with_suffix(".csv"),"s2p":gravar/nome,
                        "s2p_gate":gate_path if gate is not None else None,"usb":controle.registro})
                except (OSError, ValueError) as erro:
                    self._erro_gravacao = str(erro)
            return medicao

        self._enviar(capturar, ao_concluir, ao_falhar)

    def _cancelar_varredura(self):
        self._cancelamento.set()
        self._status.set("Cancelando a varredura…")
        self._atualizar_botoes()

    def _medicao_concluida(self, medicao, modo, modo_arquivo, gate=None, *, controle=None):
        self._modo_captura = modo
        self._medicao = medicao
        self._dados_capturados = medicao.para_dataframe()
        self._dados_capturados.attrs.update(descricao_origem=medicao.origem,
                                            impedancias_ohm=(50., 50.),
                                            parametros_nao_medidos=("S12", "S22"))
        # O controlador da torre pertence à posição aceita, não à medição manual anterior.
        self._avg = controle
        if controle is None:
            self._contador.set("AVG   —")
            self._ultimo_lote = None
        else:
            self._avg_editavel = False
            self._ultimo_lote = controle.registro
        if controle is not None:
            self._dados_capturados.attrs["media_lote"] = controle.alvo
        if controle is not None and controle.registro is not None:
            self._dados_capturados.attrs.update(
                lote_saga=controle.registro.parent.name, media_lote=controle.alvo,
                registro_avg=str(controle.registro.resolve()), assinatura_registro=controle.assinatura_registro,
                usb_modo=controle.usb_modo,
                origem_lote=modo, instrumento_lote=controle.instrumento,
                media_usb_lote=controle.media_usb, reinicios_lote=controle.estado()[0])
            if controle.dispersao:
                self._dados_capturados.attrs["dispersao_lote"] = controle.dispersao
        if modo != "Sem calibração do usuário":
            self._dados_capturados.attrs["perfil_saga"] = modo
        self._numero += 1
        agora = datetime.now()
        self._nome_captura = f"LiteVNA {agora:%H-%M-%S} · {self._numero}"
        ids=() if modo_arquivo=="torre" else getattr(self,"_ids_captura",())
        self._arquivo = saidas.nome("LiteVNA",ids,medicao.frequencias_hz,
                                   controle.alvo if controle is not None else None,agora)+f"_{self._numero}_{modo_arquivo}"
        if gate is None:
            self._mostrar_captura()
        else:
            base = self._dados_capturados, self._nome_captura, self._modo_captura
            try:
                self._aplicar_gate(base, gate, registrar=True)
            except ValueError as erro:
                self._continua.set(False)
                self._mostrar_captura()
                self._status.set(f"Captura original mantida. Confira o Time Gate. {erro}")
                return False
        detalhe = (" · última posição aceita das Torres" if modo_arquivo == "torre" else
                   f" · Gravação em {self._pasta_gravacao}" if self._gravacao.get() else "")
        if gate is not None:
            detalhe += f" · Time Gate em {' e '.join(gate.canais)}"
        media = f" · média vetorial {controle.alvo}" if controle is not None else ""
        if modo_arquivo!="torre" and getattr(self,"_alerta_indice",""):
            detalhe+=" · "+self._alerta_indice
        self._status.set(f"Medição concluída{media}{detalhe}")
        return True

    def _calibrar_no_saga(self):
        try:
            self._pronto_para_aquisicao()
            grade = self._configurar_varredura()
            media = self._numero_medias()
        except ValueError as erro:
            self._status.set(f"Configuração inválida: {erro}")
            return

        janela = tk.Toplevel(self)
        janela.title("Calibração do SAGA")
        janela.transient(self.winfo_toplevel())
        janela.grab_set()
        painel = ttk.Frame(janela, padding=16)
        painel.pack(fill="both", expand=True)
        ttk.Label(painel, text="S11 · SOL     |     S21 · resposta THRU").pack(anchor="w")
        ttk.Label(painel, text=f"Padrões ideais de 50 Ω · AVG {media} por padrão · sem SOLT completo").pack(anchor="w")
        ttk.Label(painel, text=f"{grade.inicio_hz / 1e6:g} MHz · passo {grade.passo_hz} Hz · "
                  f"{grade.pontos} pontos · média USB {grade.media or 'mantida'}").pack(anchor="w")
        kit, plano = tk.StringVar(), tk.StringVar()
        campos = []
        for titulo, variavel in (("Identificação do kit", kit), ("Plano de referência", plano)):
            linha = ttk.Frame(painel)
            linha.pack(fill="x", pady=3)
            ttk.Label(linha, text=titulo, width=22).pack(side="left")
            campo = ttk.Entry(linha, textvariable=variavel, style="White.TEntry")
            campo.pack(side="left", expand=True, fill="x")
            campos.append(campo)
        fluxo = ttk.Frame(painel)
        fluxo.pack(fill="x", pady=(8, 3))
        etapas = []
        for i in range(4):
            fluxo.columnconfigure(i, weight=1, uniform="padrao")
            passo = tk.Label(fluxo, pady=6, font=("Segoe UI", 10, "bold"))
            passo.grid(row=0, column=i, sticky="ew", padx=2)
            etapas.append(passo)
        ttk.Label(painel, textvariable=self._contador).pack(anchor="w")
        descricao = tk.StringVar(value="")
        ttk.Label(painel, textvariable=descricao, wraplength=420).pack(anchor="w", pady=(8, 8))
        status = tk.StringVar(value="")
        ttk.Label(painel, textvariable=status, wraplength=420).pack(anchor="w", pady=(0, 8))
        isolar = tk.BooleanVar(value=False)
        opcao_isolar = ttk.Checkbutton(
            painel, variable=isolar, text="Medir isolação no LOAD · use cargas de 50 Ω nas duas portas"
        )
        opcao_isolar.pack(anchor="w", pady=(0, 8))
        acoes = ttk.Frame(painel)
        acoes.pack(fill="x")
        padroes = (
            ("OPEN", "Conecte o padrão aberto ao plano de referência da porta 1."),
            ("SHORT", "Conecte o padrão curto ao mesmo plano de referência da porta 1."),
            ("LOAD", "Conecte a carga de 50 Ω ao mesmo plano de referência da porta 1."),
            ("THRU", "Interligue as portas 1 e 2 nos planos de referência com a conexão THRU."),
        )
        capturas = []

        def voltar():
            if capturas and self._tarefa is None:
                capturas.pop()
                orientar()
                status.set("Repita o padrão indicado. As leituras anteriores continuam no arquivo USB.")

        def orientar():
            anterior.configure(state="normal" if capturas else "disabled")
            for campo in campos:
                campo.configure(state="disabled" if capturas else "normal")
            for i, (rotulo, _) in enumerate(padroes):
                feito, atual = i < len(capturas), i == len(capturas)
                etapas[i].configure(text=("✓ " if feito else f"{i+1}  ") + rotulo,
                                    fg="#081d19" if atual else "#86e8cc" if feito else "#b2c1cb",
                                    bg="#61d4b2" if atual else "#183831" if feito else "#202e38")
            padrao, orientacao = padroes[len(capturas)]
            descricao.set(f"{len(capturas) + 1} de {len(padroes)} · {padrao}\n{orientacao}")
            botao.configure(text=f"Capturar {padrao}", state="normal")
            so_sol.configure(state="normal" if len(capturas) == 3 else "disabled")
            opcao_isolar.configure(state="disabled" if len(capturas) >= 3 else "normal")
            if len(capturas) == 2 and isolar.get():
                descricao.set("3 de 4 · LOAD e isolação. Conecte uma carga de 50 Ω em cada porta.")

        opcao_isolar.configure(command=orientar)

        def falhou(erro):
            status.set(str(erro))
            if self._esta_conectado():
                orientar()

        def continuar(medicao):
            capturas.append(medicao)
            if len(capturas) < len(padroes):
                status.set(f"{padroes[len(capturas)-1][0]} capturado. "
                           "Troque o padrão antes de prosseguir.")
                orientar()
                return
            concluir()

        def concluir():
            try:
                perfil = CalibracaoSAGA(
                    *capturas, isolacao=capturas[2] if isolar.get() and len(capturas) == 4 else None
                )
            except ValueError as erro:
                capturas.clear()
                orientar()
                status.set(f"{erro} Repita a calibração.")
                return
            perfil.metadados = dados_de_bancada(
                kit.get(), plano.get(), self._vna.identificacao, media, perfil.padroes)
            if perfil.avisos and not messagebox.askyesno(
                    "Revisar os padrões", "\n".join(perfil.avisos) + "\nAplicar mesmo assim?",
                    parent=janela, default="no"):
                capturas.clear()
                orientar()
                status.set("Perfil anterior mantido. Refaça os padrões.")
                return
            self._calibracao_saga = perfil
            self._grade_calibrada = grade
            self._calibracao.current(2)
            self._status.set(f"{perfil.descricao} · {plano.get().strip()}. Confira um padrão "
                             "independente antes de conectar o dispositivo a medir.")
            janela.destroy()
            self._abas.select(self._perfis.master)
            self._atualizar_botoes()

        def capturar_padrao():
            try:
                self._pronto_para_aquisicao()
                dados_de_bancada(kit.get(), plano.get(), self._vna.identificacao, media, ())
            except ValueError as erro:
                status.set(str(erro))
                return
            for campo in campos:
                campo.configure(state="disabled")
            anterior.configure(state="disabled")
            so_sol.configure(state="disabled")
            opcao_isolar.configure(state="disabled")
            botao.configure(state="disabled")
            status.set("Capturando o padrão…")
            self._capturar(grade, padroes[len(capturas)][0], continuar, ao_falhar=falhou,
                           repeticoes=media, padrao=True)

        def fechar():
            if self._tarefa is not None:
                self._cancelar_varredura()
                status.set("Cancelando…")
            else:
                janela.destroy()

        anterior = ttk.Button(acoes, text="Voltar", command=voltar)
        anterior.pack(side="left", padx=(0, 6))
        botao = ttk.Button(acoes, command=capturar_padrao, style="BotaoAcento.TButton")
        botao.pack(side="left", padx=(0, 8))
        so_sol = ttk.Button(acoes, text="Concluir só SOL", command=concluir, state="disabled")
        so_sol.pack(side="left", padx=(0, 6))
        ttk.Button(acoes, text="Cancelar", command=fechar).pack(side="left")
        janela.protocol("WM_DELETE_WINDOW", fechar)
        orientar()

    def _mostrar_captura(self):
        detalhes = self._modo_captura
        for canal, resumo in self._dados_capturados.attrs.get("dispersao_lote", {}).items():
            detalhes += (f" · σ máx. {canal} {resumo['sigma_max']:.4g} linear "
                         f"em {resumo['f_Hz']/1e6:.6g} MHz")
        self._mostrar_dados(self._dados_capturados, self._nome_captura, detalhes)
        self._atualizar_botoes()

    def abrir_simulacao(self, dados, nome):
        if not self.livre():
            messagebox.showinfo("Simulação","Aguarde o término da operação no LiteVNA.",parent=self)
            return False
        tabela = dados.copy()
        tabela.attrs["simulacao_saga"] = True
        tabela.attrs.setdefault("perfil_saga", "SIMULAÇÃO · "+nome)
        self.master.select(self)
        self._abas.select(self._pagina_analise)
        self._previa._formato.set("Magnitude (dB)")
        for canal,(v,_) in self._previa._tracos.items():
            v.set(canal in ("S11","S21") and canal+"_dB" in tabela)
        self._mostrar_dados(tabela,nome,"Simulação")
        self._status.set(f"{nome}   ·   Dados simulados. A última captura física foi preservada.")
        self.pagina.yview_moveto(0)
        self._atualizar_botoes()
        return True

    def _reabrir_arquivo(self, caminho=None):
        if not self.livre():
            self._status.set("Aguarde o fim da operação antes de abrir um arquivo.")
            return
        if caminho is None:
            caminho = filedialog.askopenfilename(
                parent=self, title="Abrir medição ou registro.json", filetypes=TIPOS_MEDICAO_VNA)
        if not caminho:
            return
        if not self.livre():
            self._status.set("Aguarde a operação atual e abra o arquivo novamente.")
            return
        nome = Path(caminho).name
        self._status.set(f"Abrindo {nome}…")

        def carregar_previa(dados):
            formato = dados.attrs.get("formato_arquivo", Path(caminho).suffix.upper())
            if dados.attrs.get("normalizacao_s11"):
                formato = f"S11 relativo · Ref.: {dados.attrs.get('nome_referencia') or 'não identificada'}"
            descartados = dados.attrs.get("pontos_zero_descartados", 0)
            detalhe = f"{formato} · {descartados} registros a 0 Hz descartados" if descartados else formato
            for canal, resumo in dados.attrs.get("dispersao_lote", {}).items():
                detalhe += (f" · σ máx. {canal} {resumo['sigma_max']:.4g} linear "
                            f"em {resumo['f_Hz']/1e6:.6g} MHz")
            self._mostrar_dados(dados, nome, detalhe)
            if dados.attrs.get("normalizacao_s11"):
                self._abas.select(self._pagina_normalizacao)
            else:
                self._abas.select(self._pagina_analise)
            self._status.set(("SIMULAÇÃO   ·   " if dados.attrs.get("simulacao_saga") else "Arquivo aberto   ·   ")+nome)

        self._enviar(lambda: abrir_medicao_ou_normalizacao(caminho), carregar_previa)

    def _mostrar_dados(self, dados, nome, detalhe, *, base_gate=None, nova_captura=False):
        registrar = dados is self._dados_capturados and getattr(self, "_ultima_registrada", None) is not dados
        self._base_gate = base_gate
        if registrar or nova_captura:
            self._ultima_registrada = self._dados_capturados
        if nova_captura:
            self._previa.registrar(self._nome_captura, self._dados_capturados)
        if dados.attrs.get("gate_saga") and base_gate is None:
            detalhe = f"{detalhe} · {dados.attrs['gate_saga']}"
        self._previa.mostrar(dados, nome, registrar=registrar, manter_picos=nova_captura)
        if self._abas.select() == str(self._pagina_bancada):
            self._abas.select(self._pagina_analise)
        self._origem_da_normalizacao = None
        self._dados_exibidos = dados
        self._nome_exibido = nome
        self._detalhe_exibido = detalhe
        freq = dados["freq_Hz"]
        self._resumo.set(
            f"{nome} · {len(freq)} pontos · {freq.min() / 1e6:.6f} a {freq.max() / 1e6:.6f} MHz · {detalhe}"
        )

    def resumo_gate(self):
        if self.gate is None:
            return "Sem janela"
        if len(self.gate.janelas) == 1:
            return self.gate.rotulo()
        return "  ·  ".join(
            f"{c} × {sum(j.canal == c for j in self.gate.janelas)}" for c in self.gate.canais
        )

    def _fonte_gate(self):
        return self._base_gate or (self._dados_exibidos, self._nome_exibido, self._detalhe_exibido)

    def _abrir_gate(self):
        if not self.livre() or self._dados_exibidos is None:
            return
        base = self._fonte_gate()

        def aplicar(gate, geometria):
            if not self.livre() or self._fonte_gate()[0] is not base[0]:
                raise ValueError("A medição mudou. Reabra o Time Gate para continuar.")
            self._aplicar_gate(base, gate)
            self._geometria_gate = geometria

        abrir_gate(self, base[0], self._tema, self.gate, self._geometria_gate, aplicar)

    def _aplicar_gate(self, base, gate, *, registrar=False):
        dados, nome, detalhe = base
        filtrado = gate.aplicar(dados)
        self.gate = gate
        for canal in gate.canais:
            self._previa._tracos[canal][0].set(True)
        canais = " e ".join(gate.canais)
        self._mostrar_dados(filtrado, nome + " · Time Gate " + canais, detalhe,
                            base_gate=base, nova_captura=registrar)
        self._status.set(f"Time Gate em {canais}. Use Ver original para comparar.")
        self._atualizar_botoes()

    def _alternar_gate(self):
        if not self.livre():
            return
        if self._base_gate is not None:
            self._mostrar_dados(*self._base_gate)
            self._status.set("Exibindo o original. A janela continua disponível.")
            self._atualizar_botoes()
        elif self.gate:
            try:
                self._aplicar_gate(self._fonte_gate(), self.gate)
            except ValueError as erro:
                self._status.set(f"Time Gate · {erro}")

    def _remover_gate(self):
        if not self.livre():
            return
        self.gate = None
        self._automatico_gate.set(False)
        if self._base_gate is not None:
            self._mostrar_dados(*self._base_gate)
        self._status.set("Janela removida. A gravação automática usará só as capturas originais.")
        self._atualizar_botoes()

    def _exportar_dispersao(self):
        from saga_lote_vna import exportar_dispersao
        if not self.livre():
            return
        pai = self.winfo_toplevel()
        opcoes = {}
        if self._ultimo_lote:
            opcoes["initialdir"] = str(Path(self._ultimo_lote).parent)
        registro = filedialog.askopenfilename(parent=pai,
            title="Dispersão antes do gate · escolha um AVG com duas ou mais leituras",
            filetypes=[("Lote AVG do SAGA", "registro.json"), ("JSON", "*.json")], **opcoes)
        if not registro:
            return
        perfil = assinatura = None
        atual = self._dados_exibidos
        if (atual is not None and atual is self._perfis._corrigida
                and atual.attrs.get("reprocessado_por_leitura")
                and Path(registro).resolve() == Path(atual.attrs["registro_avg"]).resolve()):
            perfil = self._perfis._perfil_aplicado
            assinatura = atual.attrs["assinatura_registro"]
        sufixo = "SOL_" if perfil is not None else ""
        destino = filedialog.asksaveasfilename(parent=pai, title="Desvio amostral dos fasores por frequência",
            defaultextension=".csv", filetypes=[("Dispersão linear", "*.csv")],
            initialfile="dispersao_" + sufixo + Path(registro).parent.name + ".csv")
        if not destino or not self.livre():
            return

        def pronto(resumo):
            pontos, n = resumo
            self._status.set(f"Dispersão AVG · {pontos} frequências · {n} leituras · {destino}")
            messagebox.showinfo("Dispersão AVG",
                f"{n} leituras aceitas após o último reset. {pontos} frequências.\n\n"
                "O CSV inclui a média complexa de S11 e S21 e o desvio amostral dos fasores "
                "em escala linear, antes do Time Gate. A dispersão descreve a repetibilidade "
                "deste lote. A incerteza de calibração exige avaliação separada.", parent=pai)

        def falhou(exc):
            self._status.set("Dispersão AVG não exportada.")
            messagebox.showerror("Dispersão AVG", str(exc), parent=pai)
        self._status.set("Conferindo o registro e reconstruindo as leituras do AVG…")
        self._enviar(lambda: exportar_dispersao(registro, destino, perfil_externo=perfil, assinatura=assinatura), pronto, falhou)

    def limites_faixa(self):
        from saga_limites import abrir
        if self.livre():
            abrir(self,self._dados_exibidos,getattr(self,"_nome_exibido",""))

    def relatorio_lote(self):
        from saga_relatorio import relatorio
        if not self.livre():
            messagebox.showinfo("Relatório", "Aguarde a bancada ficar livre.", parent=self.winfo_toplevel())
            return
        pai = self.winfo_toplevel()
        caminhos = filedialog.askopenfilenames(parent=pai, title="Medições para o relatório",
                                               filetypes=TIPOS_MEDICAO_VNA)
        if not caminhos:
            return
        texto = simpledialog.askstring("Banda de S11",
            "Limiar para as faixas amostradas de S11 em dB. "
            "Deixe vazio para calcular apenas os extremos.", parent=pai)
        if texto is None:
            return
        try:
            limiar = float(texto.replace(",", ".")) if texto.strip() else None
            if limiar is not None and (limiar > 0 or not np.isfinite(limiar)):
                raise ValueError
        except ValueError:
            messagebox.showwarning("Relatório", "Use um limiar não positivo em dB ou deixe em branco.", parent=pai)
            return
        todas = False
        if limiar is not None:
            todas = messagebox.askyesnocancel("Antenas multibanda",
                "Salvar uma linha por faixa de S11 no limiar ou abaixo dele?\n\n"
                "Sim inclui todas as faixas em ordem de frequência.\n"
                "Não mantém uma linha por arquivo com a faixa do menor S11.",
                parent=pai, default="no")
            if todas is None:
                return
        nome = filedialog.asksaveasfilename(parent=pai, title="Salvar relatório",
                   defaultextension=".csv", filetypes=[("Relatório CSV","*.csv")])
        if not nome or not self.livre():
            return

        def pronto(contagem):
            ok, erros = contagem
            texto = f"{ok} medições processadas · {erros} para revisar. Relatório salvo em {nome}"
            self._status.set(texto)
            messagebox.showinfo("Relatório do lote", texto, parent=pai)

        def falha(exc):
            messagebox.showerror("Relatório do lote", str(exc), parent=pai)

        self._status.set(f"Processando {len(caminhos)} medições…")
        self._enviar(lambda: relatorio(caminhos, nome, limiar, todas_bandas=todas), pronto, falha)

    def _abrir_plotter(self):
        self._exibir_medicao(self._dados_exibidos, self._nome_exibido)

    def _definir_referencia(self, dados, nome):
        if dados.attrs.get("gate_saga"):
            raise ValueError("Use o cabo aberto antes do Time Gate para definir a referência.")
        if "S11_dB" not in dados or dados.attrs.get("normalizacao_s11"):
            raise ValueError("Selecione uma medição absoluta de S11 para usar como referência.")
        self._referencia_s11 = dados, nome
        minimo = dados.loc[dados["S11_dB"].idxmin()]
        self._rotulo_referencia.set(
            f"{nome} · {len(dados)} pontos · mínimo {minimo['S11_dB']:.2f} dB "
            f"em {minimo['freq_Hz'] / 1e6:.7g} MHz. Selecione agora a curva da antena."
        )
        self._atualizar_botoes()

    def _usar_curva_como_referencia(self):
        self._definir_referencia(self._dados_exibidos, self._nome_exibido)

    def _abrir_arquivo_referencia(self):
        caminho = filedialog.askopenfilename(
            parent=self, title="Abrir medição do cabo aberto", filetypes=TIPOS_MEDICAO_VNA
        )
        if caminho:
            self._enviar(
                lambda: abrir_medicao_ou_normalizacao(caminho),
                lambda dados: self._definir_referencia(dados, Path(caminho).name),
                lambda erro: self._erro_normalizacao("Falha ao abrir referência", erro),
            )

    def _alternar_s11(self):
        if self._origem_da_normalizacao is not None:
            self._mostrar_dados(*self._origem_da_normalizacao)
            self._atualizar_botoes()
            return
        medicao, nome, detalhe = self._dados_exibidos, self._nome_exibido, self._detalhe_exibido
        referencia, nome_ref = self._referencia_s11

        def mostrar(resultado):
            self._mostrar_dados(
                resultado,
                f"{nome} · S11 normalizado",
                f"Relativo a {nome_ref} · {len(resultado)} de {len(medicao)} pontos em comum",
            )
            self._origem_da_normalizacao = medicao, nome, detalhe

        self._enviar(
            lambda: normalizar_s11(medicao, referencia, nome_medicao=nome, nome_referencia=nome_ref),
            mostrar,
            lambda erro: self._erro_normalizacao("Falha ao normalizar", erro),
        )

    def _erro_normalizacao(self, titulo, erro):
        if self._encerrar is None:
            messagebox.showerror(titulo, str(erro), parent=self)

    def _salvar_normalizacao(self):
        dados = self._dados_exibidos
        nome = dados.attrs.get("nome_medicao") or "S11"
        destino = filedialog.asksaveasfilename(
            parent=self,
            title="Salvar S11 normalizado",
            initialfile=Path(nome).stem + "_normalizado.csv",
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
        )
        if not destino:
            return
        try:
            salvar_normalizacao_csv(dados, destino)
        except (ValueError, OSError) as erro:
            self._erro_normalizacao("Falha ao salvar normalização", erro)
        else:
            self._status.set(f"S11 relativo salvo em {Path(destino).name}.")

    def _salvar(self, extensao):
        formato = self._formato_saida.get()
        ajustado = self._usar_ajustes.get() and self._previa.ajustes != Ajustes()
        dados = self._previa.aplicados[0][1] if ajustado else self._dados_exibidos
        nome = self._arquivo if self._dados_exibidos is self._dados_capturados else "SAGA_exportado"
        if extensao == ".s1p" and str(dados.attrs.get("gate_saga")).startswith("Time Gate S21 "):
            nome += "_S11_original"
        elif dados.attrs.get("gate_saga"):
            nome += "_gate"
        nome += ("_processado_" if ajustado else "_") + formato
        caminho = filedialog.asksaveasfilename(
            parent=self,
            title=f"Salvar {extensao.upper()} em {formato}",
            defaultextension=extensao,
            initialfile=nome + extensao,
            filetypes=[(extensao[1:].upper(), f"*{extensao}")],
        )
        if caminho:
            self._enviar(
                lambda: exportar_dados(dados, caminho, formato),
                lambda _: self._status.set(f"Medição salva em {Path(caminho).name}."),
            )

    def fechar_com_app(self, ao_fechar):
        self._encerrar = ao_fechar
        self._monitor.fechar_visor()
        self._cancelamento.set()
        self._atualizar_botoes()
        self._fechar_quando_pronto()

    def _fechar_quando_pronto(self):
        if self._tarefa is not None:
            return
        if self._esta_conectado():
            self._desconectar_vna()
            return
        self._agenda.fechar()
        self._executor.shutdown(wait=False)
        self._encerrar()
