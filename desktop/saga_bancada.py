"""Perfis locais, simulação determinística e sessão supervisionada do ESP32."""
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic

import saga_esp32 as esp
import saga_firmware as fw
from saga_sensores import LeitorSensores, _Controle, _quadro


def _sem_repetir(pares):
    dados = {}
    for k, v in pares:
        if k in dados:
            raise ValueError("Campo repetido no perfil da bancada.")
        dados[k] = v
    return dados


def ler_perfil(caminho):
    with Path(caminho).open("rb") as arq:
        dados = arq.read(32769)
    if len(dados) > 32768:
        raise ValueError("O perfil JSON deve ter no máximo 32 KiB.")
    try:
        p = json.loads(dados.decode("utf-8-sig"), object_pairs_hook=_sem_repetir)
    except (json.JSONDecodeError, UnicodeError, RecursionError) as erro:
        raise ValueError("Escolha um perfil JSON válido do SAGA.") from erro
    return esp.validar_perfil(p)


def salvar_perfil(caminho, perfil):
    destino = Path(caminho)
    texto = json.dumps(esp.validar_perfil(perfil), ensure_ascii=False, allow_nan=False, indent=2)
    # A substituição atômica só ocorre após a gravação completa.
    with NamedTemporaryFile(dir=destino.parent, delete=False, mode="w", encoding="utf-8") as f:
        temporario = Path(f.name)
        try:
            f.write(texto+"\n")
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(temporario, destino)
        finally:
            f.close()
            temporario.unlink(missing_ok=True)
    return destino


def _arredondar(v):
    return int(math.copysign(math.floor(abs(v)+.5), v))


class _Virtual:
    """Simula pulsos e leituras. Esta classe não enumera nem abre portas."""
    def __init__(self, perfil, inicio):
        self.perfil = perfil
        self.codigo = esp.codigo_perfil(perfil)
        self.comandos = _Controle()
        self.inicio = self.ultimo = self.contato = inicio
        self.anterior = None
        self.pos = dict(A=0, B=0)
        self.alvo = self.pos.copy()
        self.restos = dict(A=0., B=0.)
        self.volta = {k: fw.pulsos_por_volta(perfil[k]["passos"], perfil[k]["micro"],
                                           perfil[k]["reducao"]) for k in "AB"}
        self.limites = {k: math.floor(perfil[k]["limite"]*1000+1e-9) for k in "AB"}
        self.ref = False
        self.id = self.erro = 0
        self.fins = {k: [False, False] for k in "AB"}
        self._emitir(inicio)

    def _parar(self, erro):
        self.ref, self.erro = False, erro
        self.alvo = self.pos.copy()
        self.restos = dict(A=0., B=0.)

    def _livres(self):
        return not any(any(par) for par in self.fins.values())

    def atualizar(self, agora):
        dt = max(0., agora-self.ultimo)
        self.ultimo = agora
        if not self._livres():
            self._parar(1)
        elif self.ref and agora-self.contato >= (.75 if self.alvo != self.pos else 30):
            self._parar(2)
        elif self.alvo != self.pos:
            for k in "AB":
                saldo = self.alvo[k]-self.pos[k]
                total = self.restos[k]+dt*self.perfil[k]["velocidade"]
                self.pos[k] += (1 if saldo > 0 else -1)*min(abs(saldo), int(total))
                self.restos[k] = total-int(total) if self.pos[k] != self.alvo[k] else 0.
            self.contato = agora

    def pedir(self, nome, alvos, agora):
        self.atualizar(agora)
        self._emitir(agora)
        self.comandos.pedir(nome, alvos, agora)
        ordem = self.comandos.proximo(agora)
        self.id, self.contato = ordem.id, agora
        if nome == "STOP":
            self._parar(0)
        elif nome == "ZERO":
            self.ref, self.erro = True, 0
            self.pos = dict(A=0, B=0)
            self.alvo = self.pos.copy()
        else:
            metas = dict(zip("AB", alvos)) if nome == "MOVE" else {alvos[0]: alvos[1]}
            for k, valor in metas.items():
                passos = _arredondar(self.volta[k]*valor/360000)
                if abs(passos)*360000 > self.limites[k]*self.volta[k]+1e-6:
                    self._parar(5)
                    break
                self.alvo[k] = passos
        self.anterior = None
        self._emitir(agora)
        return self.id

    def _emitir(self, agora):
        t = max(0., agora-self.inicio)
        quadro = dict(saga=1, perfil=self.codigo, ms=int(t*1000) % 2**32)
        ativo = self.perfil["motores"]
        for i, k in enumerate("AB"):
            cfg = self.perfil[k]
            v = {"desligado": None, "analogico": round(2048+1200*math.sin(t+i)),
                 "digital": (int(t)+i) % 2, "pulsos": int(t*(20+i*5)) % 2**32}[cfg["sensor"]]
            fim = self.fins[k] if ativo else (None, None)
            imu = self.perfil["mpu6050"] or self.perfil.get("adxl345")
            quadro[k] = dict(g=[0., 0., 1.] if imu else None, p=v if cfg["sensor"]=="pulsos" else None,
                             min=fim[0], max=fim[1], bruto=v,
                             v=round(v*cfg["ganho"]+cfg["offset"], 6) if v is not None else None)
        if ativo:
            graus = {k: _arredondar(self.pos[k]*360000/self.volta[k]) for k in "AB"}
            quadro["motor"] = dict(versao=1, habilitado=True, ref=self.ref, a=graus["A"], b=graus["B"],
                                    min_a=-self.limites["A"], max_a=self.limites["A"],
                                    min_b=-self.limites["B"], max_b=self.limites["B"],
                                    movendo=self.alvo!=self.pos, id=self.id, erro=self.erro, independente=True)
        motor = _quadro(json.dumps(quadro, separators=(",", ":")))[3]
        self.comandos.atualizar(motor, agora, self._livres(), False)
        return quadro

    def ler(self, agora):
        self.atualizar(agora)
        if self.anterior is not None and agora-self.anterior < .08:
            return []
        self.anterior = agora
        return [self._emitir(agora)]


class Sessao:
    """A conexão física só aceita comandos com perfil e telemetria confirmados."""
    def __init__(self, perfil, porta=None, *, relogio=monotonic):
        perfil = esp.validar_perfil(perfil)
        self._relogio = relogio
        self._inicio = relogio()
        self._fechada = False
        self._erro = ""
        self._leitor = self._virtual = None
        self.simulada = porta is None
        self._recebeu = False
        if self.simulada:
            self._virtual = _Virtual(perfil, self._inicio)
        else:
            if not isinstance(porta, fw.Dispositivo):
                raise ValueError("Selecione uma porta USB identificada pelo SAGA.")
            fw.validar_porta(porta, fw.dispositivos())
            self._leitor = LeitorSensores(perfil_esperado=esp.codigo_perfil(perfil), coletar=True,
                                          relogio=relogio)
            self._leitor.conectar(porta.porta)

    @property
    def pronta(self):
        return not self._fechada and not self._erro and (self.simulada or self._leitor.confirmado())

    @property
    def erro(self):
        return self._erro

    def pedir(self, nome, *alvos):
        if self._fechada or (nome != "STOP" and not self.pronta):
            raise ValueError("Aguarde a confirmação do perfil e das leituras atuais do ESP32.")
        if self.simulada:
            return self._virtual.pedir(nome, alvos, self._relogio())
        return self._leitor._pedir(nome, *alvos)

    def ler(self):
        if self._fechada:
            return []
        agora = self._relogio()
        if self.simulada:
            return self._virtual.ler(agora)
        dados = self._leitor.consumir()
        estado = self._leitor.estado()
        if self.pronta:
            self._recebeu = True
        if not estado.conectado and estado.mensagem.startswith("Falha"):
            self._erro = estado.mensagem
        elif not self._recebeu and agora-self._inicio > 8:
            self._erro = "Sem confirmação do perfil. Confira o cabo, a porta e a gravação."
        elif self._recebeu and (not estado.conectado or estado.obsoleto):
            self._erro = "Conexão interrompida. Confira a bancada antes de conectar de novo."
        if self._erro:
            self.fechar()
            return []
        return dados

    def fechar(self):
        if not self._fechada:
            self._fechada = True
            if self.simulada:
                self._virtual._parar(0)
            else:
                self._leitor.fechar()
