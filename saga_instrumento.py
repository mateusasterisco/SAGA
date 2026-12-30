"""Instrumento LiteVNA, captura do visor e monitor da comunicação."""

from datetime import datetime, timezone
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import ImageTk

from saga_litevna import MEDIA_MAX
from saga_visor import VisorAoVivo
from saga_ciclo_tk import AgendaTk


class MonitorInstrumento:
    """Usa o mesmo worker da aba LiteVNA para todas as transações com a placa."""

    def __init__(self, aba, tema):
        self._aba = aba
        self._tema = tema
        self._janela = None
        self._instrumento = None
        self._imagem = None
        self._foto = None
        self._agenda = None
        self._ultimo_log = None
        self._ao_vivo = VisorAoVivo(aba, tema)

    @property
    def tarefa_visor(self):
        """Leitura já iniciada que a torre precisa aguardar antes de usar a porta."""
        return self._ao_vivo.tarefa

    def abrir_visor(self):
        self._ao_vivo.abrir()

    def fechar_visor(self):
        self._ao_vivo.fechar()

    def entre_varreduras(self):
        self._ao_vivo.entre_varreduras()

    def estado_visor(self):
        return self._ao_vivo.estado

    def abrir(self):
        if getattr(self._aba, "aviso_serial", ""):
            self._aba._status.set(self._aba.aviso_serial)
            return
        if self._janela is not None:
            self._janela.deiconify()
            self._janela.lift()
            return
        janela = self._janela = tk.Toplevel(self._aba)
        self._agenda = AgendaTk(janela)
        janela.bind("<Destroy>", self._destruida, add="+")
        janela.title("SAGA · Instrumento e comunicação")
        janela.configure(background=self._tema["fundo"])
        janela.transient(self._aba.winfo_toplevel())
        janela.protocol("WM_DELETE_WINDOW", self._fechar)
        largura = min(830, janela.winfo_screenwidth() - 60)
        altura = min(570, janela.winfo_screenheight() - 96)
        janela.geometry(f"{largura}x{altura}")
        janela.minsize(min(largura, 680), min(altura, 450))
        self._botoes = []
        self._conexao = tk.StringVar(janela)
        self._retorno = tk.StringVar(janela, value="Conecte o instrumento na aba LiteVNA.")
        ttk.Label(janela, textvariable=self._conexao, padding=(12, 10, 12, 6)).pack(anchor="w")
        ttk.Label(janela, textvariable=self._retorno, wraplength=640, padding=(12, 6, 12, 12)).pack(
            side="bottom", anchor="w"
        )
        paginas = ttk.Notebook(janela)
        paginas.pack(fill="both", expand=True, padx=12, pady=4)
        for titulo, montar in (
            ("Instrumento", self._montar_instrumento),
            ("Visor do LiteVNA", self._montar_visor),
            ("Monitor serial", self._montar_monitor),
            ("Manutenção", self._montar_manutencao),
        ):
            pagina = ttk.Frame(paginas, padding=12)
            paginas.add(pagina, text=titulo)
            montar(pagina)
        self.atualizar()
        self._acompanhar()

    def _fechar(self):
        if self._janela is not None:
            self._janela.destroy()

    def _destruida(self, evento):
        if evento.widget is not self._janela:
            return
        self._janela = None
        self._agenda = None
        self._foto = None
        self._imagem = None
        self._ultimo_log = None

    def _botao(self, pai, texto, acao):
        botao = ttk.Button(pai, text=texto, command=acao)
        botao.pack(side="left", padx=(0, 7))
        self._botoes.append(botao)

    def _montar_instrumento(self, pai):
        consultas = ttk.LabelFrame(pai, text="Diagnóstico USB ou TCP/IP", padding=10, style="Card.TLabelframe")
        consultas.pack(fill="x", pady=(0, 10))
        linha = ttk.Frame(consultas)
        linha.pack(anchor="w")
        self._botao(linha, "Testar conexão", self._testar_conexao)
        self._botao(linha, "Ler ajustes USB", self._ler_ajustes)
        self._botao(linha, "Consultar bateria", self._consultar_bateria)
        self._botao(linha, "Sincronizar relógio", self._sincronizar_relogio)
        self._dados = tk.StringVar(pai, value="Use Ler ajustes USB para consultar os registros do instrumento.")
        ttk.Label(consultas, textvariable=self._dados, wraplength=630, justify="left").pack(
            anchor="w", pady=(9, 0)
        )

        potencia = ttk.LabelFrame(pai, text="Potência dos geradores", padding=10, style="Card.TLabelframe")
        potencia.pack(fill="x", pady=(0, 10))
        linha = ttk.Frame(potencia)
        linha.pack(anchor="w")
        self._baixa = tk.StringVar(pai)
        self._alta = tk.StringVar(pai)
        for texto, variavel in (("Baixa frequência", self._baixa), ("Alta frequência", self._alta)):
            ttk.Label(linha, text=texto).pack(side="left", padx=(0, 5))
            ttk.Combobox(linha, state="readonly", width=4, textvariable=variavel, values=(1, 2, 3)).pack(
                side="left", padx=(0, 14)
            )
        self._botao(linha, "Aplicar níveis", self._aplicar_potencia)
        ttk.Label(
            potencia,
            wraplength=620,
            text="Níveis de 1 a 3. Alterar a potência remove a calibração ativa no SAGA. "
            "Refaça a calibração após o ajuste.",
        ).pack(anchor="w", pady=(8, 0))
        ttk.Label(
            pai,
            wraplength=620,
            justify="left",
            text=f"A média USB de 1 a {MEDIA_MAX} ajusta a largura de banda do filtro intermediário "
            "(IFBW). Configure a média em Varredura. A leitura dos registros depende da versão "
            "do firmware.",
        ).pack(anchor="w")

    def _montar_visor(self, pai):
        opcoes = ttk.Frame(pai)
        opcoes.pack(fill="x", pady=(0, 10))
        ttk.Button(opcoes, text="Visor ao vivo…", command=self.abrir_visor,
                   style="BotaoAcento.TButton").pack(side="left", padx=(0, 8))
        self._botao(opcoes, "Capturar visor", self._capturar_visor)
        self._rle = tk.BooleanVar(pai)
        ttk.Checkbutton(opcoes, text="Compactar em RLE8", variable=self._rle).pack(side="left", padx=(0, 12))
        self._salvar_png = ttk.Button(opcoes, text="Salvar PNG…", command=self._gravar_png, state="disabled")
        self._salvar_png.pack(side="left")
        ttk.Label(
            pai, wraplength=675, foreground=self._tema["suave"],
            text="O visor ao vivo abre em uma janela independente. A leitura depende do firmware e "
                 "pausa durante as medições, a calibração e o uso da torre.",
        ).pack(anchor="w", pady=(0, 8))
        self._visor = tk.Canvas(
            pai, background=self._tema["eixos_fundo"], highlightthickness=0, width=480, height=220
        )
        self._visor.pack(fill="both", expand=True)
        self._visor.bind("<Configure>", self._redesenhar)

    def _montar_monitor(self, pai):
        opcoes = ttk.Frame(pai)
        opcoes.pack(fill="x", pady=(0, 6))
        self._contadores = tk.StringVar(pai, value="TX 0 B · RX 0 B")
        ttk.Label(opcoes, textvariable=self._contadores).pack(side="left", padx=(0, 8))
        self._seguir = tk.BooleanVar(pai, value=True)
        ttk.Checkbutton(opcoes, text="Seguir", variable=self._seguir).pack(side="left", padx=(0, 8))
        ttk.Button(opcoes, text="Limpar", command=self._limpar).pack(side="right")
        ttk.Button(opcoes, text="Salvar TXT…", command=self._gravar_log).pack(side="right", padx=7)
        ttk.Button(opcoes, text="Copiar", command=self._copiar).pack(side="right")
        ttk.Label(pai, text="Últimos 500 blocos · até 48 bytes em hexadecimal por bloco").pack(
            side="bottom", anchor="w", pady=(5, 0)
        )
        quadro = ttk.Frame(pai)
        quadro.pack(fill="both", expand=True)
        quadro.columnconfigure(0, weight=1)
        quadro.rowconfigure(0, weight=1)
        self._texto = tk.Text(
            quadro,
            state="disabled",
            wrap="none",
            font=("Consolas", 10),
            background=self._tema["eixos_fundo"],
            foreground=self._tema["texto"],
            width=60,
            height=10,
            borderwidth=0,
            padx=6,
            pady=6,
        )
        vertical = ttk.Scrollbar(quadro, orient="vertical", command=self._texto.yview)
        horizontal = ttk.Scrollbar(quadro, orient="horizontal", command=self._texto.xview)
        self._texto.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self._texto.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")

    def _montar_manutencao(self, pai):
        quadro = ttk.LabelFrame(pai, text="Firmware do LiteVNA", padding=12, style="Card.TLabelframe")
        quadro.pack(fill="x")
        ttk.Label(
            quadro,
            wraplength=610,
            justify="left",
            text="Desconecte o instrumento na aba LiteVNA. Em seguida, selecione o NanoVNA-App.exe "
            "instalado no computador para abrir o utilitário externo. O NanoVNA-App conduz o "
            "procedimento de atualização em modo DFU e a seleção do firmware do seu modelo.",
        ).pack(anchor="w", pady=(0, 10))
        self._manutencao = ttk.Button(
            quadro, text="Selecionar e abrir NanoVNA-App…", command=self._abrir_utilitario
        )
        self._manutencao.pack(anchor="w")
        ttk.Label(
            pai,
            wraplength=610,
            justify="left",
            text="Para consultar medições do microSD, conecte o cartão ao computador por um leitor. "
            "Use Abrir arquivo na aba LiteVNA e selecione a medição Touchstone.",
        ).pack(anchor="w", pady=(14, 0))

    def _manutencao_disponivel(self):
        return (
            not self._aba._esta_conectado()
            and self._aba._tarefa is None
            and not self._aba._reserva_torre
            and self._aba._encerrar is None
        )

    def _abrir_utilitario(self):
        if not self._manutencao_disponivel():
            return
        caminho = filedialog.askopenfilename(
            parent=self._janela,
            title="Selecione o NanoVNA-App instalado para abrir o utilitário de manutenção",
            filetypes=[("NanoVNA-App", "NanoVNA-App*.exe")],
        )
        if not caminho or not self._manutencao_disponivel():
            return
        try:
            programa = Path(caminho).resolve(strict=True)
            if (
                not programa.is_file()
                or programa.suffix.lower() != ".exe"
                or not programa.stem.lower().startswith("nanovna-app")
            ):
                raise ValueError("Escolha o executável NanoVNA-App.exe.")
            subprocess.Popen([str(programa)], cwd=programa.parent)
        except (OSError, ValueError) as erro:
            self._retorno.set(f"Falha ao abrir o NanoVNA-App. {erro}")
        else:
            self._retorno.set("NanoVNA-App aberto. Encerre a conexão nele antes de reconectar o SAGA.")

    def _disponivel(self):
        vna = self._aba._vna
        return (
            vna is not None
            and vna.conectado
            and self._aba._tarefa is None
            and not self._aba._reserva_torre
            and self._aba._encerrar is None
        )

    def atualizar(self):
        vna = self._aba._vna
        mudou = vna is not None and vna is not self._instrumento
        if mudou:
            self._instrumento = vna
        if self._janela is None:
            return
        if mudou:
            self._baixa.set("")
            self._alta.set("")
            self._dados.set("Use Ler ajustes USB para consultar os registros do instrumento.")
            self._imagem = None
            self._salvar_png.state(["disabled"])
            self._redesenhar()
        disponivel = self._disponivel()
        if vna is None or not vna.conectado:
            self._conexao.set("LiteVNA desconectado")
        else:
            estado = "Disponível" if disponivel else "Em uso"
            self._conexao.set(f"{vna.identificacao} · {getattr(vna, 'porta', '')} · {estado}")
            if self._retorno.get() == "Conecte o instrumento na aba LiteVNA.":
                self._retorno.set("Selecione uma ação para consultar o aparelho.")
        for botao in self._botoes:
            botao.state(["!disabled"] if disponivel else ["disabled"])
        self._manutencao.state(["!disabled"] if self._manutencao_disponivel() else ["disabled"])

    def _executar(self, operacao, concluir):
        if not self._disponivel():
            return
        vna = self._aba._vna
        self._retorno.set("Aguardando o LiteVNA…")

        def terminou(resultado):
            mensagem = concluir(resultado)
            self._aba._status.set(mensagem)
            if self._janela is not None:
                self._retorno.set(mensagem)

        def falhou(erro):
            if self._janela is not None:
                self._retorno.set(f"Falha ao consultar o instrumento. {erro}")

        self._aba._enviar(lambda: operacao(vna), terminou, falhou)

    def _testar_conexao(self):
        self._executar(
            lambda vna: vna.consultar_identidade(),
            lambda nome: f"{nome} · protocolo 1 · hardware USB r2 · até 65.535 pontos.",
        )

    def _ler_ajustes(self):
        def mostrar(dados):
            media, baixa, alta, canais, unix = dados
            canal = {0: "S11 e S21", 1: "S11", 2: "S21"}.get(canais, "indisponível")
            relogio = datetime.fromtimestamp(unix, timezone.utc).strftime("%d/%m/%Y %H:%M UTC") if unix else "—"
            if self._janela is not None:
                self._baixa.set(str(baixa) if 1 <= baixa <= 3 else "")
                self._alta.set(str(alta) if 1 <= alta <= 3 else "")
                self._dados.set(
                    f"Média USB {media if 1 <= media <= MEDIA_MAX else '—'} · "
                    f"canais {canal} · relógio {relogio}"
                )
            return "Registros de aquisição USB consultados."

        self._executar(lambda vna: vna.consultar_configuracao(), mostrar)

    def _consultar_bateria(self):
        self._executar(
            lambda vna: vna.consultar_bateria(),
            lambda mv: (
                f"Bateria medida em {mv / 1000:.3f} V."
                if mv is not None
                else "O firmware não informou a tensão da bateria."
            ),
        )

    def _sincronizar_relogio(self):
        self._executar(
            lambda vna: vna.sincronizar_relogio(), lambda _: "Horário do computador enviado ao LiteVNA em UTC."
        )

    def _aplicar_potencia(self):
        if not self._baixa.get() or not self._alta.get():
            self._retorno.set("Escolha os níveis dos dois geradores.")
            return
        baixa, alta = int(self._baixa.get()), int(self._alta.get())
        self._aba._calibracao_saga = None
        self._aba._grade_calibrada = None
        self._aba._calibracao.current(0)
        self._executar(
            lambda vna: vna.ajustar_potencia(baixa, alta),
            lambda _: "Níveis enviados. Recalibre antes de medir.",
        )

    def _capturar_visor(self):
        compactada = self._rle.get()

        def mostrar(imagem):
            if self._janela is not None:
                self._imagem = imagem
                self._salvar_png.state(["!disabled"])
                self._redesenhar()
            return f"Visor capturado em {imagem.width} × {imagem.height} pixels."

        self._aba._cancelamento.clear()
        self._executar(lambda vna: vna.capturar_tela(compactada, self._aba._cancelamento.is_set), mostrar)

    def _redesenhar(self, _evento=None):
        self._visor.delete("all")
        largura = self._visor.winfo_width()
        altura = self._visor.winfo_height()
        if self._imagem is None:
            self._visor.create_text(
                largura // 2, altura // 2, text="Capture a tela do LiteVNA conectado.", fill=self._tema["suave"]
            )
            return
        miniatura = self._imagem.copy()
        miniatura.thumbnail((max(1, largura), max(1, altura)))
        self._foto = ImageTk.PhotoImage(miniatura, master=self._visor)
        self._visor.create_image(largura // 2, altura // 2, image=self._foto)

    def _gravar_png(self):
        if self._imagem is not None:
            self._salvar("png", lambda arquivo: self._imagem.save(arquivo, format="PNG"))

    def _acompanhar(self):
        if hasattr(self._instrumento, "historico_usb"):
            tx, rx, linhas = self._instrumento.historico_usb()
            if (tx, rx, linhas) != self._ultimo_log:
                self._ultimo_log = tx, rx, linhas
                self._contadores.set(f"TX {tx} B · RX {rx} B")
                posicao = self._texto.yview()[0]
                self._texto.configure(state="normal")
                self._texto.delete("1.0", "end")
                self._texto.insert("1.0", "\n".join(linhas))
                self._texto.configure(state="disabled")
                self._texto.yview_moveto(1 if self._seguir.get() else posicao)
        if self._agenda is not None:
            self._agenda.agendar("monitor", self._acompanhar, 450)

    def _limpar(self):
        if hasattr(self._instrumento, "historico_usb"):
            self._instrumento.historico_usb(limpar=True)

    def _copiar(self):
        self._janela.clipboard_clear()
        self._janela.clipboard_append(self._texto.get("1.0", "end-1c"))
        self._retorno.set("Histórico copiado.")

    def _gravar_log(self):
        dados = self._texto.get("1.0", "end").encode("utf-8")
        self._salvar("txt", lambda arquivo: arquivo.write(dados))

    def _salvar(self, extensao, escrever):
        caminho = filedialog.asksaveasfilename(
            parent=self._janela,
            defaultextension=f".{extensao}",
            filetypes=[(extensao.upper(), f"*.{extensao}")],
        )
        if not caminho:
            return
        destino = Path(caminho)
        temporario = None
        try:
            with NamedTemporaryFile(dir=destino.parent, prefix=".saga-", delete=False) as arquivo:
                temporario = Path(arquivo.name)
                escrever(arquivo)
            temporario.replace(destino)
        except OSError as erro:
            messagebox.showerror("Falha ao salvar", str(erro), parent=self._janela)
        else:
            self._retorno.set(f"Arquivo salvo em {destino}.")
        finally:
            if temporario is not None:
                temporario.unlink(missing_ok=True)
