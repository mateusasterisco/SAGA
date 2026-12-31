"""Compilação e gravação supervisionada. O padrão é o diagnóstico passivo."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import math
import os
import shutil
import subprocess
import sys
import tempfile

from saga_sensores import _Ordem

PLACA = "esp32:esp32:esp32"
NOME = "SAGA_USB"
FONTE = r"""
// SAGA 15.2, lote 6.6. Diagnóstico USB para ESP32 clássico.
// Somente a serial. Não configura GPIO de motor nem inventa leituras.
#include <Arduino.h>
#if !defined(CONFIG_IDF_TARGET_ESP32)
#error "Use o perfil ESP32 Dev Module para o ESP32 classico"
#endif

void setup() {
  Serial.begin(115200);
}

void loop() {
  Serial.print(F("{\"saga\":1,\"perfil\":\"SAGA_USB_66\",\"ms\":"));
  Serial.print(millis());
  Serial.println(F(",\"A\":{\"g\":null,\"p\":null,\"min\":null,\"max\":null},"
                   "\"B\":{\"g\":null,\"p\":null,\"min\":null,\"max\":null}}"));
  delay(125);
}
""".lstrip()

def exportar(destino, fonte=FONTE):
    if not isinstance(fonte, str) or not fonte.strip():
        raise ValueError("O programa da placa está vazio.")
    pasta = Path(destino) / NOME
    pasta.mkdir(exist_ok=True)
    arq = pasta / (NOME + ".ino")
    with arq.open("xb") as saida:
        saida.write(fonte.encode("utf-8"))
    return arq


def localizar_cli():
    nome = "arduino-cli.exe" if os.name == "nt" else "arduino-cli"
    candidatos = []
    for base in ("ProgramFiles", "LOCALAPPDATA"):
        if os.environ.get(base):
            raiz = Path(os.environ[base])
            if base == "LOCALAPPDATA":
                raiz /= "Programs"
            candidatos += [raiz / "Arduino CLI" / nome,
                           raiz / "Arduino IDE/resources/app/lib/backend/resources" / nome]
    for caminho in os.get_exec_path():
        if Path(caminho).is_absolute() and Path(caminho) != Path.cwd():
            candidatos.append(Path(caminho) / nome)
    for candidato in candidatos:
        try:
            if candidato.is_file():
                return str(candidato)
        except OSError:
            # Uma instalação inacessível não deve impedir a abertura offline.
            continue
    return ""


@dataclass(frozen=True)
class Dispositivo:
    porta: str
    descricao: str
    identidade: str

    @property
    def rotulo(self):
        return f"{self.porta}  ·  {self.descricao}"


def dispositivos():
    from serial.tools.list_ports import comports
    return [Dispositivo(p.device, p.description, str((p.hwid, p.serial_number, p.location)))
            for p in sorted(comports()) if p.device and not p.device.startswith("-")]


def validar_porta(alvo, atuais):
    if not alvo or [d for d in atuais if d.porta == alvo.porta] != [alvo]:
        raise ValueError("A porta mudou ou foi desconectada. Atualize a lista e selecione a placa de novo.")


class Compilacao:
    """O Tk consulta poll(). Nenhuma tarefa de fundo possui widgets ou objetos Tcl."""
    def __init__(self, cli, fonte=FONTE):
        p = Path(cli)
        if not p.is_absolute() or not p.is_file() or p.name.lower() not in ("arduino-cli.exe", "arduino-cli"):
            raise ValueError("Localize o Arduino CLI. Para treinar, abra a aba Simulador, sem instalar nada.")
        self.cli = p
        self.temp = tempfile.TemporaryDirectory(prefix="saga66-", ignore_cleanup_errors=True)
        self.raiz = Path(self.temp.name)
        self.ino = exportar(self.raiz, fonte)
        self._fonte = fonte.encode("utf-8")
        self.build = self.raiz / "build"
        self.registro = self.raiz / "saida.log"
        self.processo = None
        self.selo = None
        self.acao = None

    def _selo(self):
        self._validar_fonte()
        arquivos = sorted(self.build.glob("*.bin"))
        if not (self.build / "SAGA_USB.ino.bin").is_file() or not arquivos:
            raise ValueError("A compilação não produziu o binário esperado.")
        return [(p.name, sha256(p.read_bytes()).digest()) for p in [self.ino, self.cli, *arquivos]]

    def _iniciar(self, acao, extras):
        if self.processo is not None:
            raise ValueError("Aguarde a operação em andamento.")
        self.acao = acao
        cmd = [str(self.cli), acao, "--fqbn", PLACA, "--build-path", str(self.build),
               *extras, str(self.ino.parent)]
        env = dict(os.environ, ARDUINO_UPDATER_ENABLE_NOTIFICATION="false")
        congelado = os.name == "nt" and hasattr(sys, "_MEIPASS")
        if congelado:
            import ctypes
            dll = ctypes.windll.kernel32.SetDllDirectoryW
            dll(None)
        try:
            with self.registro.open("wb") as log:
                self.processo = subprocess.Popen(cmd, cwd=self.raiz, env=env, stdin=subprocess.DEVNULL,
                    stdout=log, stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        finally:
            if congelado:
                dll(sys._MEIPASS)

    def _validar_fonte(self):
        if self.ino.read_bytes() != self._fonte:
            raise ValueError("O programa da placa mudou. Gere e verifique o perfil novamente.")

    def verificar(self):
        self.selo = None
        self._validar_fonte()
        # Limitar a concorrência deixa recursos para a interface no PC do laboratório.
        self._iniciar("compile", ["--jobs", "3", "--verbose"])

    def gravar(self, alvo, *, confirmado=False):
        if confirmado is not True:
            raise ValueError("Confirme a gravação na placa selecionada.")
        if self.selo is None or self.selo != self._selo():
            raise ValueError("Verifique o firmware de novo antes de gravar.")
        validar_porta(alvo, dispositivos())
        self.selo = None
        self._iniciar("upload", ["--port", alvo.porta])

    def consultar(self):
        if self.processo is None:
            raise ValueError("Nenhuma operação em execução.")
        retorno = self.processo.poll()
        if retorno is None:
            return None
        self.processo = None
        with self.registro.open("rb") as f:
            f.seek(max(0, self.registro.stat().st_size-10000))
            log = f.read().decode("utf-8", errors="replace").strip()
        if retorno:
            raise ValueError(f"Arduino CLI encerrou com código {retorno}.\n" + log)
        if self.acao == "compile":
            self.selo = self._selo()
        return log

    def fechar(self):
        if self.processo is not None:
            raise ValueError("Aguarde o Arduino CLI terminar.")
        self.temp.cleanup()


def pulsos_por_volta(passos, micro, reducao):
    try:
        p, m, r = int(str(passos)), int(str(micro)), float(str(reducao).replace(",", "."))
        if not (1 <= p <= 10000 and 1 <= m <= 256 and 0 < r <= 10000):
            raise ValueError
        total = p*m*r
        if total < 1:
            raise ValueError
        return total
    except (ValueError, OverflowError):
        raise ValueError("Revise passos (1 a 10000), micropassos (1 a 256) e redução positiva até 10000.") from None


class Simulador:
    """Modelo de treino isolado, sem acesso a portas, arquivos ou à bancada."""
    def __init__(self):
        self.angulos = {"A": 0., "B": 0.}
        self.referencia = False
        self.id = 0
        self.em_curso = None
        self.total = None

    def _comando(self, nome, *args):
        self.id += 1
        return _Ordem(nome, self.id, args).bytes().decode("ascii").strip()

    def zero(self):
        if self.em_curso:
            raise ValueError("Pare o giro antes de definir o zero.")
        self.referencia = True
        self.angulos = dict(A=0., B=0.)
        self.total = None
        return self._comando("ZERO")

    def parar(self):
        self.em_curso = None
        self.referencia = False
        return self._comando("STOP")

    def girar(self, eixo, alvo, passos, micro, reducao):
        if not self.referencia:
            raise ValueError("Primeiro clique em Zerar A e B.")
        if self.em_curso:
            raise ValueError("Já há um giro em andamento.")
        try:
            graus = float(str(alvo).replace(",", "."))
        except ValueError:
            raise ValueError("Digite o ângulo em graus.") from None
        if eixo not in self.angulos or not -180 <= graus <= 180:
            raise ValueError("No simulador, escolha A ou B e um alvo de −180° a +180°.")
        total = pulsos_por_volta(passos, micro, reducao)
        if self.total is not None and self.total != total:
            raise ValueError("Após trocar a transmissão, zere as duas torres.")
        mdeg = round(graus*1000)
        destino = round(total*mdeg/360000)
        real = destino*360/total
        if abs(real) > 180:
            raise ValueError("A resolução escolhida ultrapassa o limite de treino.")
        delta = destino - round(self.angulos[eixo]*total/360)
        self.total = total
        self.em_curso = eixo, real
        return self._comando("GIRO", eixo, mdeg), delta, real

    def avancar(self):
        if self.em_curso:
            eixo, fim = self.em_curso
            delta = fim - self.angulos[eixo]
            if abs(delta) <= 3:
                self.angulos[eixo] = fim
                self.em_curso = None
            else:
                self.angulos[eixo] += math.copysign(3, delta)
