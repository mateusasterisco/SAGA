"""Aquisição S11/S21 pelo protocolo binário USB do LiteVNA."""

from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from numbers import Integral
from struct import Struct, pack
from threading import Lock
from time import monotonic, time
from urllib.parse import urlsplit


FREQ_MIN_HZ = 50_000
FREQ_MAX_HZ = 6_300_000_000
PONTOS_MIN = 1
PONTOS_MAX = 65_535
MEDIA_MAX = 80

_FIFO = Struct("<6iH5xB")
_SINCRONIZAR = bytes(8)
_MODO_NORMAL = b"\x20\x26\x02"
_CABECALHO_TELA = Struct("<HHB")
_TAMANHO_BLOCO = Struct("<H")


class ErroLiteVNA(RuntimeError):
    """Comunicação ou dados de medição inválidos."""


class CapturaCancelada(ErroLiteVNA):
    """A aquisição foi interrompida pelo usuário."""


class _PortaMonitorada:
    """Espelha tráfego para a UI sem manter cópias de varreduras ou imagens."""

    def __init__(self, porta):
        self.serial = porta
        self._trava = Lock()
        self._linhas = deque(maxlen=500)
        self._tx = self._rx = 0

    @property
    def is_open(self):
        return self.serial.is_open

    def reset_input_buffer(self):
        self.serial.reset_input_buffer()

    def close(self):
        self.serial.close()

    def _registrar(self, sentido, dados):
        if not dados:
            return
        hora = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        amostra = dados[:48].hex(" ").upper() + (" …" if len(dados) > 48 else "")
        with self._trava:
            if sentido == "TX":
                self._tx += len(dados)
            else:
                self._rx += len(dados)
            self._linhas.append(f"{hora}  {sentido}  {len(dados):6} B  {amostra}")

    def write(self, dados):
        quantidade = self.serial.write(dados)
        self._registrar("TX", dados[:quantidade])
        return quantidade

    def read(self, tamanho):
        dados = self.serial.read(tamanho)
        self._registrar("RX", dados)
        return dados

    def historico(self, limpar=False):
        with self._trava:
            if limpar:
                self._linhas.clear()
                self._tx = self._rx = 0
            return self._tx, self._rx, tuple(self._linhas)


@dataclass(frozen=True, slots=True)
class Varredura:
    """Configuração de uma varredura e seleção do modo de aquisição USB.

    A opção de calibração solicita o uso da calibração ativa no LiteVNA.
    O protocolo não informa se há uma calibração ativa e válida para a faixa.
    """

    inicio_hz: int
    fim_hz: int
    pontos: int
    calibracao_aparelho: bool = False
    media: int | None = None

    def __post_init__(self):
        campos = (self.inicio_hz, self.fim_hz, self.pontos)
        if any(isinstance(x, bool) or not isinstance(x, Integral) for x in campos):
            raise ValueError("Informe frequências inteiras em Hz e um número inteiro de pontos.")
        if not FREQ_MIN_HZ <= self.inicio_hz <= self.fim_hz <= FREQ_MAX_HZ:
            raise ValueError("Use início e fim em ordem crescente, entre 50 kHz e 6,3 GHz.")
        if not PONTOS_MIN <= self.pontos <= PONTOS_MAX:
            raise ValueError(f"Informe entre {PONTOS_MIN} e {PONTOS_MAX} pontos.")
        if (self.pontos == 1) != (self.inicio_hz == self.fim_hz):
            raise ValueError("Para frequência fixa (CW), use início igual ao fim e 1 ponto.")
        if self.media is not None and (isinstance(self.media, bool) or not isinstance(self.media, Integral)
                                       or not 1 <= self.media <= MEDIA_MAX):
            raise ValueError(f"A média do LiteVNA deve estar entre 1 e {MEDIA_MAX}.")
        if self.fim_hz - self.inicio_hz < self.pontos - 1:
            raise ValueError("A faixa é estreita demais para esse número de pontos inteiros em Hz.")
        if not isinstance(self.calibracao_aparelho, bool):
            raise ValueError("A opção de calibração do aparelho deve estar ativada ou desativada.")

    @property
    def passo_hz(self):
        intervalos = int(self.pontos) - 1
        if intervalos == 0:
            return 0
        inicio = int(self.inicio_hz)
        largura = int(self.fim_hz) - inicio
        passo = (largura + intervalos // 2) // intervalos
        return min(passo, (FREQ_MAX_HZ - inicio) // intervalos)

    @property
    def fim_real_hz(self):
        return int(self.inicio_hz) + self.passo_hz * (int(self.pontos) - 1)


def _enviar(porta, comando):
    if porta.write(comando) != len(comando):
        raise ErroLiteVNA("O comando não foi enviado por inteiro na porta USB.")


def _sem_cancelamento():
    return False


def _sem_progresso(_recebidos, _total):
    pass


def _ler_exato(porta, tamanho, prazo, cancelado=_sem_cancelamento, espera_sem_dados=8.0):
    dados = bytearray()
    ultima_leitura = monotonic()
    fim = ultima_leitura + prazo
    while len(dados) < tamanho:
        if cancelado():
            raise CapturaCancelada("Medição cancelada.")
        agora = monotonic()
        if agora >= fim or agora - ultima_leitura >= espera_sem_dados:
            raise ErroLiteVNA("Tempo esgotado ao receber a resposta do LiteVNA.")
        trecho = porta.read(tamanho - len(dados))
        if trecho:
            ultima_leitura = monotonic()
            dados.extend(trecho)
    return dados


def _identificar(porta, cancelado=_sem_cancelamento):
    porta.reset_input_buffer()
    _enviar(porta, _SINCRONIZAR + b"\x0d")
    if _ler_exato(porta, 1, 2.0, cancelado) != b"2":
        raise ErroLiteVNA("A porta não respondeu como um LiteVNA. Confira a porta COM.")
    _enviar(porta, b"\x10\xf0\x10\xf1\x10\xf2\x10\xf3\x10\xf4")
    variante, protocolo, hardware, maior, menor = _ler_exato(porta, 5, 2.0, cancelado)
    if (variante, protocolo) != (2, 1):
        raise ErroLiteVNA(f"Protocolo USB incompatível (variante {variante}, protocolo {protocolo}).")
    if (hardware, maior) == (0, 255):
        raise ErroLiteVNA("O LiteVNA está no modo de atualização (DFU). Reinicie no modo normal.")
    # O NanoVNA-App usa esta assinatura para distinguir o LiteVNA do SAA2.
    if (hardware, maior) != (2, 2):
        raise ErroLiteVNA(f"Assinatura LiteVNA não reconhecida (hardware r{hardware}, firmware {maior}.{menor}).")
    return f"LiteVNA · firmware USB {maior}.{menor}"


def _decodificar(lote, s11, s21):
    indices = []
    for offset in range(0, len(lote), _FIFO.size):
        bloco = lote[offset:offset + _FIFO.size]
        checksum = 0x46
        for numero in bloco[:-1]:
            checksum = (checksum ^ ((checksum << 1) | 1) ^ numero) & 0xff
        ref_re, ref_im, r11, i11, r21, i21, indice, esperado = _FIFO.unpack(bloco)
        if checksum != esperado:
            raise ErroLiteVNA("Recebido um ponto com checksum inválido. Repita a medição.")
        if indice >= len(s11) or s11[indice] is not None:
            raise ErroLiteVNA("O LiteVNA retornou um índice de frequência fora da faixa ou repetido.")
        referencia = complex(ref_re, ref_im)
        if not referencia:
            raise ErroLiteVNA(f"O LiteVNA retornou uma referência nula no ponto {indice + 1}.")
        s11[indice] = complex(r11, i11) / referencia
        s21[indice] = complex(r21, i21) / referencia
        indices.append(indice)
    return indices


def _linha_rle(conteudo, largura, cores):
    """Expande uma linha da paleta RLE8 usada pelo firmware LiteVNA."""
    linha = bytearray()
    indice = 0
    while indice < len(conteudo):
        contador = conteudo[indice]
        indice += 1
        quantidade = contador + 1 if contador < 128 else 257 - contador
        tamanho = quantidade if contador < 128 else 1
        if indice + tamanho > len(conteudo) or len(linha) + quantidade > largura:
            raise ErroLiteVNA("Bloco RLE da tela excede os limites da linha.")
        if contador < 128:
            linha.extend(conteudo[indice:indice + tamanho])
        else:
            linha.extend(conteudo[indice:indice + 1] * quantidade)
        indice += tamanho
    if len(linha) != largura or max(linha) >= cores:
        raise ErroLiteVNA("Tamanho ou índice de cor inválido na tela RLE do LiteVNA.")
    return linha


def _receber_tela(porta, cancelado):
    import numpy as np
    from PIL import Image

    fim = monotonic() + 20

    def ler(tamanho):
        return _ler_exato(porta, tamanho, fim - monotonic(), cancelado, espera_sem_dados=3)

    def ler_bloco(limite):
        tamanho, = _TAMANHO_BLOCO.unpack(ler(2))
        if not 0 < tamanho <= limite:
            raise ErroLiteVNA("Bloco inválido na captura da tela do LiteVNA.")
        return ler(tamanho)

    largura, altura, formato = _CABECALHO_TELA.unpack(ler(_CABECALHO_TELA.size))
    if not (1 <= largura <= 4096 and 1 <= altura <= 4096 and largura * altura <= 2_500_000):
        raise ErroLiteVNA("Resolução de tela inválida ou incompatível.")
    if formato == 16:
        pixels = np.frombuffer(ler(largura * altura * 2), dtype=">u2").reshape(altura, largura)
    elif formato == 8:
        dados = ler_bloco(512)
        if len(dados) % 2:
            raise ErroLiteVNA("Paleta de tela RGB565 incompleta.")
        paleta = np.frombuffer(dados, dtype=">u2")
        pixels = np.empty((altura, largura), dtype=np.uint16)
        for indice in range(altura):
            linha = _linha_rle(ler_bloco(2 * largura), largura, len(paleta))
            pixels[indice] = paleta[np.frombuffer(linha, dtype=np.uint8)]
    else:
        raise ErroLiteVNA(f"Formato de tela desconhecido ({formato} bits).")

    rgb = np.empty((altura, largura, 3), dtype=np.uint8)
    rgb[:, :, 0] = (pixels >> 11) * 255 // 31
    rgb[:, :, 1] = ((pixels >> 5) & 63) * 255 // 63
    rgb[:, :, 2] = (pixels & 31) * 255 // 31
    return Image.fromarray(rgb)


def _abrir_porta(porta):
    import serial

    parametros = dict(baudrate=115200, timeout=0.15, write_timeout=1.5)
    if porta.startswith("socket://"):
        # Importação explícita para o empacotador do executável Windows.
        from serial.urlhandler import protocol_socket

        endereco = urlsplit(porta)
        if (not endereco.hostname or not endereco.port or endereco.username is not None
                or endereco.path or endereco.query or endereco.fragment):
            raise ValueError("Use socket://servidor:porta para a ponte TCP/IP.")
        return protocol_socket.Serial(porta, **parametros)
    return serial.Serial(porta, **parametros)


class LiteVNA:
    """Sessão USB serial. Use um mesmo worker para os comandos da sessão."""

    def __init__(self, porta, identificacao):
        self._porta = porta if isinstance(porta, _PortaMonitorada) else _PortaMonitorada(porta)
        self.porta = getattr(self._porta.serial, "port", "")
        self.identificacao = identificacao
        self._em_modo_usb = False

    @classmethod
    def conectar(cls, porta):
        try:
            conexao = _PortaMonitorada(_abrir_porta(porta))
        except (OSError, ValueError) as erro:
            raise ErroLiteVNA(f"Não foi possível abrir {porta}: {erro}") from erro
        try:
            identificacao = _identificar(conexao)
        except (OSError, ErroLiteVNA) as erro:
            try:
                conexao.close()
            except OSError:
                pass
            if isinstance(erro, ErroLiteVNA):
                raise
            raise ErroLiteVNA(f"Falha ao identificar o LiteVNA na porta {porta}: {erro}") from erro
        return cls(conexao, identificacao)

    @property
    def conectado(self):
        return self._porta.is_open

    def historico_usb(self, limpar=False):
        return self._porta.historico(limpar)

    @contextmanager
    def _comando_auxiliar(self, cancelado=_sem_cancelamento):
        if not self.conectado or self._em_modo_usb:
            raise ErroLiteVNA("Conecte o LiteVNA e aguarde o fim da varredura.")
        try:
            self.identificacao = _identificar(self._porta, cancelado)
            yield
        except OSError as erro:
            self.fechar()
            raise ErroLiteVNA(f"Erro de comunicação com o LiteVNA: {erro}") from erro
        except ErroLiteVNA:
            self.fechar()
            raise

    def consultar_identidade(self):
        with self._comando_auxiliar():
            return self.identificacao

    def consultar_bateria(self):
        """A leitura de 0x5C depende da versão de firmware."""
        with self._comando_auxiliar():
            _enviar(self._porta, b"\x11\x5c")
            try:
                mv = int.from_bytes(_ler_exato(self._porta, 2, 1.5), "little")
            except ErroLiteVNA:
                # Algumas versões ignoram a consulta. Ressincronize antes de prosseguir.
                _identificar(self._porta)
                return None
            return mv if 1000 <= mv <= 6000 else None

    def consultar_configuracao(self):
        """Lê os parâmetros do protocolo USB, independentes do visor do aparelho."""
        with self._comando_auxiliar():
            _enviar(self._porta, b"\x10\x40\x10\x41\x10\x42\x10\x44\x12\x58")
            dados = _ler_exato(self._porta, 8, 2.0)
            return (*dados[:4], int.from_bytes(dados[4:], "little"))

    def sincronizar_relogio(self):
        with self._comando_auxiliar():
            _enviar(self._porta, b"\x22\x58" + pack("<I", int(time())))

    def ajustar_potencia(self, baixa, alta):
        if any(type(nivel) is not int or not 1 <= nivel <= 3 for nivel in (baixa, alta)):
            raise ValueError("Os níveis de potência devem estar entre 1 e 3.")
        with self._comando_auxiliar():
            _enviar(self._porta, bytes((0x20, 0x41, baixa, 0x20, 0x42, alta)))

    def capturar_tela(self, compactada=False, cancelado=_sem_cancelamento):
        """Obtém o visor físico pelo registro EE em RGB565 ou paleta RLE8."""
        with self._comando_auxiliar(cancelado):
            _enviar(self._porta, bytes((0x20, 0xEE, int(bool(compactada)))))
            return _receber_tela(self._porta, cancelado)

    def medir(self, varredura, cancelado=_sem_cancelamento, progresso=_sem_progresso, *, parcial=None):
        """Retorna a grade em Hz e S11/S21 complexos, em ordem de frequência."""
        if not self.conectado:
            raise ErroLiteVNA("Conecte o LiteVNA antes de medir.")
        if cancelado():
            raise CapturaCancelada("Medição cancelada.")

        pontos = int(varredura.pontos)
        s11 = [None] * pontos
        s21 = [None] * pontos
        try:
            # Consulte a identidade de novo antes de alterar o modo do instrumento.
            _identificar(self._porta, cancelado)
            if cancelado():
                raise CapturaCancelada("Medição cancelada.")
            self._em_modo_usb = True
            modo_usb = 3 if varredura.calibracao_aparelho else 0
            comando = (
                _SINCRONIZAR
                + bytes((0x20, 0x26, modo_usb))
                + b"\x20\x44\x00"  # Medir os dois canais.
                + b"\x23\x00" + pack("<Q", varredura.inicio_hz)
                + b"\x23\x10" + pack("<Q", varredura.passo_hz)
                + b"\x21\x20" + pack("<H", pontos)
                + b"\x21\x22\x01\x00"
                + (bytes((0x20, 0x40, varredura.media)) if varredura.media is not None else b"")
                + b"\x20\x30\x00"  # Limpar dados anteriores da FIFO.
            )
            _enviar(self._porta, comando)
            progresso(0, pontos)
            segundos_ponto = max(0.2, (varredura.media or 1) * 0.01)
            fim = monotonic() + 30 + pontos * segundos_ponto
            for coletados in range(0, pontos, 255):
                if cancelado():
                    raise CapturaCancelada("Medição cancelada.")
                quantidade = min(255, pontos - coletados)
                _enviar(self._porta, bytes((0x18, 0x30, quantidade)))
                prazo = min(fim - monotonic(), 15 + quantidade * segundos_ponto)
                sem_dados = max(8.0, 2.0 + quantidade * (varredura.media or 1) * 0.003)
                # A solicitação USB permanece a mesma. Fracione somente a leitura local.
                passo = min(32, max(4, pontos//12)) if parcial is not None else quantidade
                limite = monotonic() + prazo
                for pos in range(0, quantidade, passo):
                    n = min(passo, quantidade-pos)
                    lote = _ler_exato(self._porta, n * _FIFO.size, limite-monotonic(), cancelado, sem_dados)
                    indices = _decodificar(lote, s11, s21)
                    if parcial is not None:
                        parcial(indices, [s11[i] for i in indices], [s21[i] for i in indices])
                    progresso(coletados+pos+n, pontos)

            if cancelado():
                raise CapturaCancelada("Medição cancelada.")
            self._restaurar_modo_normal()
        except OSError as erro:
            self.fechar()
            raise ErroLiteVNA(f"Falha de comunicação USB durante a varredura: {erro}") from erro
        except Exception:
            self.fechar()
            raise

        inicio_hz = int(varredura.inicio_hz)
        passo_hz = varredura.passo_hz
        frequencias = [inicio_hz + passo_hz * i for i in range(pontos)]
        return frequencias, s11, s21

    def _restaurar_modo_normal(self):
        _enviar(self._porta, _SINCRONIZAR + _MODO_NORMAL)
        self._em_modo_usb = False

    def fechar(self):
        if not self._porta.is_open:
            return
        try:
            if self._em_modo_usb:
                self._restaurar_modo_normal()
        except (OSError, ErroLiteVNA):
            pass
        finally:
            try:
                self._porta.close()
            except OSError:
                pass
