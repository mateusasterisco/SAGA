"""Telemetria e controle opcional de dois azimutes. A thread serial nunca chama o Tk."""

from collections import deque
from dataclasses import dataclass
import json
from math import atan2, degrees, dist, hypot, isfinite
from threading import Event, Lock, Thread
from time import monotonic


_AMOSTRAS = 10
_MAX_LINHA = 512
_MAX_U32 = 0xFFFFFFFF
_TEMPO_LIMITE = 1.5
_FRESCO = 0.35
_ID_MAX = 0x7FFFFFFF
_MOVIMENTOS = ("MOVE", "GIRO")


@dataclass(frozen=True)
class LeituraTorre:
    elevacao_deg: float | None = None
    bruta_deg: float | None = None
    estavel: bool = False
    pulsos: int | None = None
    fim_min: bool | None = None
    fim_max: bool | None = None
    norma_g: float | None = None
    amostras: int = 0
    bruto: int | None = None
    valor: float | None = None


@dataclass(frozen=True)
class Motor:
    """Posições por contagem de passos e limites angulares em miligraus."""
    versao: int
    habilitado: bool
    ref: bool
    a: int
    b: int
    min_a: int
    max_a: int
    min_b: int
    max_b: int
    movendo: bool
    id: int
    erro: int
    independente: bool = False


def _motor(obj):
    if not isinstance(obj, dict):
        raise ValueError("Bloco do controlador de azimute inválido.")
    try:
        campos = {"independente": False, **obj}
        m = Motor(**{chave: campos[chave] for chave in Motor.__dataclass_fields__})
    except KeyError as erro:
        raise ValueError("Telemetria de motores incompleta.") from erro
    if (type(m.versao) is not int or m.versao != 1 or
            any(type(v) is not bool for v in (m.habilitado, m.ref, m.movendo, m.independente))
            or type(m.id) is not int or not 0 <= m.id <= _ID_MAX
            or type(m.erro) is not int or not 0 <= m.erro <= 255
            or any(type(v) is not int or abs(v) > 360_000
                   for v in (m.a, m.b, m.min_a, m.max_a, m.min_b, m.max_b))
            or not m.min_a <= 0 <= m.max_a or not m.min_b <= 0 <= m.max_b
            or (m.habilitado and (m.min_a == m.max_a or m.min_b == m.max_b))
            or (m.ref and not (m.min_a <= m.a <= m.max_a and m.min_b <= m.b <= m.max_b))):
        raise ValueError("Confira a versão, os estados e os limites do controlador.")
    return m


@dataclass(frozen=True)
class _Ordem:
    nome: str
    id: int
    alvos: tuple = ()

    def bytes(self):
        return (" ".join(map(str, ("SAGA", self.nome, self.id, *self.alvos))) + "\n").encode("ascii")


class _Controle:
    """Somente uma ordem por vez. Nunca retransmite um alvo sem confirmação."""

    def __init__(self):
        self.pendente = self.enviada = self.motor = None
        self.ultimo_id = self.ultimo_ping = self.inicio = 0
        self.anterior = 0
        self.contatos_livres = False
        self.instante = None
        self.retencao = False

    def _nova(self, nome, alvos=()):
        # Não reutilizar o identificador informado pelo ESP32, inclusive após reconexão.
        self.ultimo_id = self.ultimo_id % _ID_MAX + 1
        if self.motor and self.motor.id == self.ultimo_id:
            self.ultimo_id = self.ultimo_id % _ID_MAX + 1
        self.pendente = _Ordem(nome, self.ultimo_id, alvos)
        self.enviada = None
        return self.ultimo_id

    def atualizar(self, motor, instante, livres, reinicio):
        # Um novo firmware passivo nunca recebe dados, mesmo se a placa reiniciou.
        if not motor or reinicio:
            self.pendente = self.enviada = None
        if not motor or reinicio or not motor.ref:
            self.retencao = False
        self.motor, self.instante, self.contatos_livres = motor, instante, livres
        if self.enviada and motor.id == self.enviada.id:
            if not motor.movendo or self.enviada.nome not in _MOVIMENTOS:
                self.enviada = None

    def _validar(self, nome, alvos, agora):
        if nome not in ("ZERO", "STOP", "MOVE", "GIRO") or len(alvos) != (2 if nome in _MOVIMENTOS else 0):
            raise ValueError("Comando de motor ou número de parâmetros inválido.")
        m = self.motor
        if not m:
            raise ValueError("O firmware precisa enviar telemetria de controle dos azimutes.")
        if nome == "STOP":
            return
        if agora - self.instante > _FRESCO:
            raise ValueError("Telemetria dos motores atrasada. Confira a conexão.")
        if not m.habilitado:
            raise ValueError("Acionamento bloqueado no firmware do ESP32.")
        if m.movendo:
            raise ValueError("Aguarde a parada dos dois azimutes.")
        if not self.contatos_livres:
            raise ValueError("Os quatro fins de curso devem estar instalados, monitorados e livres.")
        if nome in _MOVIMENTOS and (m.erro or not m.ref):
            raise ValueError("Confira o ESP32 e referencie fisicamente os dois azimutes.")
        if nome == "GIRO":
            if not m.independente:
                raise ValueError("O firmware conectado não oferece giro independente das torres.")
            torre, alvo = alvos
            if type(torre) is not str or torre not in ("A", "B"):
                raise ValueError("Escolha a torre A ou B.")
            minimo, maximo = (m.min_a, m.max_a) if torre == "A" else (m.min_b, m.max_b)
            if type(alvo) is not int or not minimo <= alvo <= maximo:
                raise ValueError(f"Informe o azimute da torre {torre} em miligraus inteiros dentro dos limites do ESP32.")
        elif nome == "MOVE":
            a, b = alvos
            if (type(a) is not int or type(b) is not int
                    or not m.min_a <= a <= m.max_a or not m.min_b <= b <= m.max_b):
                raise ValueError("Informe os dois azimutes em miligraus inteiros dentro dos limites do ESP32.")

    def pedir(self, nome, alvos, agora):
        self._validar(nome, alvos, agora)
        if nome != "STOP" and (self.pendente or self.enviada):
            raise ValueError("O controlador ainda não confirmou o comando anterior.")
        return self._nova(nome, alvos)

    def proximo(self, agora):
        m = self.motor
        if self.pendente:
            ordem = self.pendente
            self.pendente = None
            try:
                # Confirmar novamente após a espera na fila USB.
                self._validar(ordem.nome, ordem.alvos, agora)
            except ValueError:
                return None
            self.anterior = m.id
            self.enviada = ordem
            if ordem.nome in _MOVIMENTOS or ordem.nome == "STOP":
                self.retencao = ordem.nome in _MOVIMENTOS
            self.ultimo_ping = self.inicio = agora
            return ordem
        ordem = self.enviada
        if not ordem:
            return None
        if ordem.nome not in _MOVIMENTOS:
            if agora - self.inicio > 1.2:
                self.enviada = None
            return None
        # Heartbeat somente para movimento solicitado nesta conexão.
        if (agora - self.instante > _FRESCO or not self.contatos_livres or
                not m.habilitado or not m.ref or m.erro or
                (ordem.nome == "GIRO" and not m.independente) or
                (m.id != ordem.id and (m.id != self.anterior or agora - self.inicio > .6))):
            self._nova("STOP")
            return self.proximo(agora)
        if m.id == ordem.id and m.movendo and agora - self.ultimo_ping >= .2:
            self.ultimo_ping = agora
            return _Ordem("PING", ordem.id)
        return None

    def ao_fechar(self):
        if self.pendente and self.pendente.nome == "STOP":
            return self.pendente
        # O driver pode continuar em retenção mesmo após atingir o alvo.
        if self.retencao:
            self._nova("STOP")
            return self.pendente
        return None


@dataclass(frozen=True)
class EstadoSensores:
    conectado: bool
    obsoleto: bool
    mensagem: str
    idade_s: float | None
    a: LeituraTorre
    b: LeituraTorre
    simulado: bool = False
    ms: int | None = None
    motor: Motor | None = None
    perfil: str = ""


def _contador(n):
    return type(n) is int and 0 <= n <= _MAX_U32


def _torre(obj):
    if not isinstance(obj, dict) or not {"g", "p", "min", "max"} <= obj.keys():
        raise ValueError("Faltam os campos g, p, min ou max da torre.")
    g, p = obj["g"], obj["p"]
    v, bruto = obj.get("v"), obj.get("bruto")
    if ((v is not None and (type(v) not in (float, int) or not -1e30 <= v <= 1e30))
            or (bruto is not None and not _contador(bruto))):
        raise ValueError("Amostra de sensor inválida.")
    if g is not None:
        if (not isinstance(g, list) or len(g) != 3
                or any(type(v) not in (int, float) or not -4 <= v <= 4 for v in g)):
            raise ValueError("Vetor de aceleração inválido.")
        g = tuple(g)
    if (p is not None and not _contador(p)) or any(
        type(obj[k]) not in (bool, type(None)) for k in ("min", "max")
    ):
        raise ValueError("Pulsos ou estados de fim de curso inválidos.")
    return g, p, obj["min"], obj["max"]


def interpretar_quadro(linha):
    """Mantém a interface original para consumidores somente de sensores."""
    return _quadro(linha)[:3]


def _quadro(linha):
    return _decodificar(linha)[0]


def _decodificar(linha):
    """Valida uma linha completa antes de alterar o estado de qualquer torre."""
    if not isinstance(linha, (bytes, str)) or len(linha) > _MAX_LINHA:
        raise ValueError("A linha de telemetria é inválida ou excede 512 bytes.")
    try:
        obj = json.loads(linha)
    except (ValueError, RecursionError) as erro:
        raise ValueError("Linha de telemetria inválida.") from erro
    if (not isinstance(obj, dict) or type(obj.get("saga")) is not int
            or obj["saga"] != 1 or not _contador(obj.get("ms"))):
        raise ValueError("Confira a versão do protocolo SAGA e o contador ms.")
    motor = _motor(obj["motor"]) if "motor" in obj else None
    perfil = obj.get("perfil", "")
    if not isinstance(perfil, str) or len(perfil) > 64 or not perfil.isascii() or not perfil.isprintable():
        raise ValueError("Identificação inválida do firmware.")
    return (obj["ms"], _torre(obj.get("A")), _torre(obj.get("B")), motor), obj


class _Canal:
    def __init__(self):
        self.vetores = deque(maxlen=_AMOSTRAS)
        self.pulsos = self.minimo = self.maximo = None
        self.valor = self.bruto = None

    def receber(self, g, p, minimo, maximo):
        if p != self.pulsos or g is None:
            self.vetores.clear()
        self.pulsos, self.minimo, self.maximo = p, minimo, maximo
        if g is not None:
            self.vetores.append(g)

    def leitura(self, zero, sentido):
        n = len(self.vetores)
        estado = dict(pulsos=self.pulsos, fim_min=self.minimo, fim_max=self.maximo, amostras=n,
                      bruto=self.bruto, valor=self.valor)
        if not n:
            return LeituraTorre(**estado)
        media = tuple(sum(eixo)/n for eixo in zip(*self.vetores))
        norma = hypot(*media)
        estavel = n == _AMOSTRAS and all(
            0.90 <= hypot(*v) <= 1.10 and dist(v, media) <= 0.025 for v in self.vetores
        )
        x, y, z = media
        bruto = degrees(atan2(x, hypot(y, z))) if norma > 0.01 else None
        angulo = sentido * (bruto-zero) if estavel else None
        return LeituraTorre(angulo, bruto, estavel, norma_g=norma, **estado)


def _abrir_serial(porta):
    import serial
    # Abrir a porta pode causar reset de algumas placas pelo circuito USB.
    # O firmware de telemetria passiva nunca recebe comandos.
    canal = serial.Serial(port=None, baudrate=115200, timeout=.04, write_timeout=.10)
    canal.dtr = False
    canal.rts = False
    canal.port = porta
    canal.open()
    return canal


class LeitorSensores:
    """Uma porta física ou uma simulação por vez, com filas de tamanho limitado."""

    def __init__(self, *, relogio=monotonic, abrir=_abrir_serial, perfil_esperado=None,
                 coletar=False):
        self._relogio, self._abrir = relogio, abrir
        self._lock = Lock()
        self._parada = self._thread = None
        self._ajuste = {"A": (0.0, 1), "B": (0.0, 1)}
        self._esperado = perfil_esperado
        self._fila = deque(maxlen=64) if coletar else None
        self._limpar("Sensores desconectados.")

    def _limpar(self, mensagem):
        self._perfil = ""
        self._certas = 0
        self._visto = self._relogio()
        if self._fila is not None:
            self._fila.clear()
        self._diagnosticos = 0
        self._entrada = _Canal(), _Canal()
        self._controle = _Controle()
        self._conectado = self._simulado = False
        self._instante = self._ms = None
        self._mensagem = mensagem

    def configurar(self, torre, zero_deg=0.0, sinal=1):
        try:
            zero_deg = float(zero_deg)
        except (ValueError, TypeError, OverflowError):
            raise ValueError("Use um número para o zero da elevação.") from None
        if (torre not in ("A", "B") or not isfinite(zero_deg) or abs(zero_deg) > 90
                or isinstance(sinal, bool) or sinal not in (-1, 1)):
            raise ValueError("Escolha A ou B, zero de −90° a +90° e sinal +1 ou −1.")
        with self._lock:
            self._ajuste[torre] = zero_deg, int(sinal)

    def _registrar(self, quadro, obj=None):
        ms, a, b, motor = quadro
        obj = obj or {}
        perfil = obj.get("perfil", "")
        if self._esperado and perfil != self._esperado:
            raise ValueError("A placa não usa o perfil selecionado. Confira a porta e o programa gravado.")
        if self._ms is not None and self._perfil != perfil:
            raise ValueError("O firmware mudou durante a sessão. Reconecte a placa.")
        reinicio = False
        agora = self._relogio()
        if self._ms is not None:
            salto = (ms - self._ms) & _MAX_U32
            if salto == 0:
                return False  # Duplicatas não prolongam a validade.
            reinicio = salto > _MAX_U32 // 2
            if salto > 250 or agora-self._instante > _TEMPO_LIMITE:
                self._diagnosticos = 0
                self._certas = 0
                self._entrada = _Canal(), _Canal()
        self._perfil = perfil
        self._certas = min(3, self._certas + 1)
        if self._fila is not None:
            self._fila.append(obj)
        # O painel clássico continua compatível com o protocolo das torres antigas.
        # A bancada configurável só libera saídas após conferir o perfil no PC.
        bloqueado = bool(motor and perfil.startswith("BANCADA_") and
                        (not self._esperado or self._certas < 3))
        if bloqueado:
            motor = None
        livres = all(contato is False for contato in (*a[2:], *b[2:]))
        self._controle.atualizar(motor, agora, livres, reinicio)
        if motor and motor.movendo:
            self._entrada = _Canal(), _Canal()
        self._entrada[0].receber(*a)
        self._entrada[1].receber(*b)
        for canal, nome in zip(self._entrada, "AB"):
            canal.valor = obj.get(nome, {}).get("v")
            canal.bruto = obj.get(nome, {}).get("bruto")
        self._instante, self._ms = agora, ms
        self._mensagem = "Simulação local." if self._simulado else "Recebendo telemetria do ESP32."
        if bloqueado:
            self._mensagem = ("Conferindo perfil da bancada…" if self._esperado else
                              "Somente leitura. Valide o perfil em Configurar bancada e reconecte.")
        return True

    def alimentar(self, linha):
        """Injeta uma linha para teste local, sem misturar com uma porta ativa."""
        quadro, obj = _decodificar(linha)
        with self._lock:
            if self._parada is not None:
                raise ValueError("Desconecte a porta de sensores antes de simular.")
            self._simulado = True
            return self._registrar(quadro, obj)

    def consumir(self):
        with self._lock:
            self._visto = self._relogio()
            dados = list(self._fila or ())
            if self._fila is not None:
                self._fila.clear()
            return dados

    def confirmado(self):
        with self._lock:
            return bool(self._conectado and self._certas >= 3 and self._instante is not None
                        and self._relogio()-self._instante <= _FRESCO)

    def estado(self):
        with self._lock:
            idade = None if self._instante is None else max(0., self._relogio()-self._instante)
            atrasado = idade is None or idade > _TEMPO_LIMITE
            mensagem = self._mensagem
            if atrasado:
                a = b = LeituraTorre()
                if idade is not None:
                    mensagem = "Telemetria vencida. Aguarde novas amostras."
            else:
                a, b = (canal.leitura(*self._ajuste[nome])
                        for canal, nome in zip(self._entrada, ("A", "B")))
            return EstadoSensores(self._conectado, atrasado, mensagem, idade,
                                  a, b, self._simulado, self._ms,
                                  None if atrasado else self._controle.motor, self._perfil)

    def _pedir(self, nome, *alvos):
        with self._lock:
            if self._simulado or not self._conectado or self._parada is None:
                raise ValueError("Conecte uma porta real do ESP32 para comandos de movimento.")
            return self._controle.pedir(nome, alvos, self._relogio())

    def zerar_azimutes(self):
        """Define as posições físicas de ambos os suportes como zero, sem deslocamento."""
        return self._pedir("ZERO")

    def mover(self, a_mdeg, b_mdeg):
        """Solicita dois alvos absolutos em miligraus. O retorno é o ID para confirmação."""
        return self._pedir("MOVE", a_mdeg, b_mdeg)

    def mover_eixo(self, torre: str, alvo_mdeg: int) -> int:
        """Move somente o eixo solicitado, com alvo absoluto e sem comando para o outro."""
        return self._pedir("GIRO", torre, alvo_mdeg)

    def parar(self):
        """Substitui qualquer ordem pendente por STOP, mesmo com telemetria vencida."""
        return self._pedir("STOP")

    def conectar(self, porta):
        if not isinstance(porta, str) or not porta.strip():
            raise ValueError("Selecione a porta serial do ESP32.")
        with self._lock:
            if self._parada is not None:
                raise ValueError("Feche a conexão de sensores em uso.")
            self._limpar("Abrindo a porta do ESP32…")
            parada = self._parada = Event()
            thread = Thread(target=self._ler, args=(porta.strip(), parada, self._thread, self._controle),
                            name="SAGA-sensores", daemon=True)
            self._thread = thread
            thread.start()

    def fechar(self):
        with self._lock:
            if self._parada is not None:
                self._parada.set()
            self._parada = None
            self._limpar("Sensores desconectados.")
            thread = self._thread
        # Dá ao único dono da serial a oportunidade de transmitir STOP antes de sair.
        if thread and thread.is_alive():
            thread.join(timeout=.3)

    @staticmethod
    def _enviar(canal, ordem):
        if ordem is not None:
            dados = ordem.bytes()
            if canal.write(dados) != len(dados):
                raise OSError("O comando para a torre não foi enviado por completo.")

    def _ler(self, porta, parada, anterior, controle):
        falha = "Sensor desconectado."
        try:
            if anterior is not None and anterior.is_alive():
                anterior.join(timeout=1)
            if parada.is_set():
                return
            with self._abrir(porta) as canal:
                with self._lock:
                    if parada.is_set():
                        return
                    self._conectado = True
                    self._mensagem = "Porta aberta. Aguardando o protocolo de sensores SAGA."
                try:
                    self._fluxo(canal, parada, controle)
                finally:
                    with self._lock:
                        self._enviar(canal, controle.ao_fechar())
        except (OSError, ValueError, ImportError) as erro:
            falha = f"Falha ao ler {porta}. {erro}"
        finally:
            with self._lock:
                if self._parada is parada:
                    self._parada = None
                    self._limpar(falha)

    def _fluxo(self, canal, parada, controle):
        parcial = bytearray()
        descartar = False
        while not parada.is_set():
            bloco = canal.read(max(1, min(2048, canal.in_waiting)))
            for valor in bloco:
                if valor != 10:
                    if len(parcial) >= _MAX_LINHA:
                        descartar = True
                    elif not descartar:
                        parcial.append(valor)
                    continue
                linha = bytes(parcial)
                parcial.clear()
                if descartar:
                    descartar = False
                    continue
                try:
                    quadro, obj = _decodificar(linha)
                except ValueError:
                    continue  # Ex.: mensagens de inicialização da placa.
                with self._lock:
                    if parada.is_set():
                        return
                    if self._registrar(quadro, obj):
                        if (quadro[3] is None and obj.get("perfil") == "SAGA_USB_66"
                                and quadro[1] == quadro[2] == (None, None, None, None)):
                            self._diagnosticos += 1
                            if self._diagnosticos >= 3:
                                self._mensagem = "Diagnóstico USB confirmado. Motores e sensores indisponíveis."
                        else:
                            self._diagnosticos = 0
            with self._lock:
                if not parada.is_set():
                    agora = self._relogio()
                    if (self._fila is not None and agora-self._visto > .65 and
                            not (controle.enviada and controle.enviada.nome == "STOP") and
                            controle.motor and (controle.retencao or controle.motor.movendo or
                                                controle.pendente and controle.pendente.nome != "STOP")):
                        controle.pedir("STOP", (), agora)
                    self._enviar(canal, controle.proximo(agora))
