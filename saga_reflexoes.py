"""Previsão vetorial de S21 por raios de primeira ordem. Ver Ambiente.txt."""
from dataclasses import dataclass
from pathlib import Path
import csv
import math

import numpy as np
import pandas as pd

from saga_medicao import _escrita_atomica


C = 299792458.
# ITU-R P.2040-4, Tabela 3. ε' constante, σ = c f_GHz^d em S/m.
# Últimos campos são limites indicativos de frequência em GHz.
_DIELETRICOS = {
    "Concreto": (5.24, .0462, .7822, 1., 100.),
    "Madeira": (1.99, .0047, 1.0718, .001, 100.),
    "Vidro": (6.31, .0036, 1.3394, .1, 100.),
    "Tijolo": (3.91, .0238, .16, 1., 40.),
    "Gesso": (2.73, .0085, .9395, 1., 100.),
}
MATERIAIS = (*_DIELETRICOS, "Metal ideal", "Sem reflexão")
_EIXOS = {nome: eixo for nome, eixo in zip("XYZ", np.eye(3))}
_ROTULOS = {m.casefold(): m for m in MATERIAIS}
_ROTULOS.update({n: "Metal ideal" for n in ("metal", "aço", "alumínio", "cobre", "copper", "pec")})


def material(nome):
    return _ROTULOS.get(str(nome).strip().casefold())


@dataclass(frozen=True)
class Modelo:
    inicio_mhz: float = 2000.
    fim_mhz: float = 6000.
    pontos: int = 1601
    eixo_tx: str = "Z"
    eixo_rx: str = "Z"
    paredes: str = "Concreto"
    piso: str = "Concreto"
    teto: str = "Gesso"

    def __post_init__(self):
        if (any(type(f) not in (float, int) for f in (self.inicio_mhz, self.fim_mhz)) or
                not 1 <= self.inicio_mhz < self.fim_mhz <= 100000):
            raise ValueError("Use início e fim crescentes entre 1 e 100 000 MHz.")
        if type(self.pontos) is not int or not 4 <= self.pontos <= 16001:
            raise ValueError("Informe de 4 a 16 001 frequências.")
        if any(m not in MATERIAIS for m in (self.paredes, self.piso, self.teto)):
            raise ValueError("Escolha os materiais das paredes, do piso e do teto.")
        if any(e not in _EIXOS for e in (self.eixo_tx, self.eixo_rx)):
            raise ValueError("Use X, Y ou Z para indicar o eixo de cada dipolo.")

    @property
    def frequencias(self):
        return np.linspace(self.inicio_mhz*1e6, self.fim_mhz*1e6, self.pontos)

    def superficie(self, raio):
        if len(raio.pontos) == 2:
            return ""
        if raio.material:
            nome = material(raio.material)
            if nome is None:
                raise ValueError(f"Edite o material de {raio.nome}. Escolha um item da lista para simular.")
            return nome
        return {"Teto": self.teto, "Piso": self.piso}.get(raio.nome, self.paredes)


def fresnel(nome, coseno, hz):
    """Incidência do ar sobre meio semi-infinito. Fasores exp(+jωt)."""
    if nome == "Sem reflexão":
        return 0., 0.
    if nome == "Metal ideal":
        return -1., 1.
    er, c, d, _, _ = _DIELETRICOS[nome]
    ghz = hz*1e-9
    eps = er - 1j*17.98*c*ghz**(d-1)
    q = np.sqrt(eps - 1 + coseno**2)
    return (coseno-q)/(coseno+q), (eps*coseno-q)/(eps*coseno+q)


def _polarizacao(raio, meio, hz, tx, rx):
    pts = np.asarray(raio.pontos)
    a = pts[1]-pts[0]
    a /= np.linalg.norm(a)
    direto = rx @ (tx-a*(tx@a))
    if len(pts) == 2:
        return direto
    b = pts[2]-pts[1]
    b /= np.linalg.norm(b)
    normal = np.linalg.norm(b-a)/2
    te, tm = fresnel(meio, min(1., normal), hz)
    s = np.cross(a, b)
    modulo = np.linalg.norm(s)
    if modulo < 1e-12:
        # Incidência normal. O plano de incidência é indeterminado.
        return direto*te
    s /= modulo
    return (s@tx)*(s@rx)*te + (np.cross(s,a)@tx)*(np.cross(s,b)@rx)*tm


def _db(v):
    return 20*np.log10(np.maximum(abs(v), 1e-300))


@dataclass
class Previsao:
    modelo: Modelo
    raios: tuple
    hz: np.ndarray
    s21: np.ndarray
    direto: np.ndarray
    avisos: tuple
    contrib: tuple

    def dados(self):
        d = pd.DataFrame(dict(freq_Hz=self.hz, S21_dB=_db(self.s21),
                              S21_ang_deg=np.angle(self.s21, deg=True)))
        d.attrs["perfil_saga"] = "SIMULAÇÃO · Ambiente 3D · 1ª ordem"
        return d

    def salvar_csv(self, caminho):
        d = self.dados()
        d["perfil_saga"] = "Perfil: " + d.attrs["perfil_saga"]
        d["direto_dB"] = _db(self.direto)
        d["direto_ang_deg"] = np.angle(self.direto, deg=True)
        with _escrita_atomica(Path(caminho), encoding="utf-8-sig") as arq:
            d.to_csv(arq, index=False, float_format="%.17g", lineterminator="\n")

    def salvar_raios(self, caminho):
        def texto(s):
            return "'"+s if s[:1] in ("=", "+", "-", "@") else s
        i = len(self.hz)//2
        with _escrita_atomica(Path(caminho), encoding="utf-8-sig") as arq:
            w = csv.writer(arq)
            w.writerow(("origem","percurso","material","interceptado_por","distancia_m","t_ns",
                        "excesso_ns","reflexao_x_m","reflexao_y_m","reflexao_z_m","freq_Hz",
                        "S21_raio_dB","S21_raio_ang_deg"))
            for raio, ganho in zip(self.raios, self.contrib):
                ref = len(raio.pontos) == 3
                obst = ", ".join(raio.interceptado_por)
                tipo = raio.material or self.modelo.superficie(raio)
                w.writerow(("SIMULACAO", texto(raio.nome), texto(tipo), texto(obst),
                            raio.comprimento_m, raio.tempo_ns, raio.tempo_ns-self.raios[0].tempo_ns,
                            *(raio.pontos[1] if ref else ("",)*3), self.hz[i],
                            _db(ganho) if ganho else "", np.angle(ganho,deg=True) if ganho else ""))


def simular(raios, modelo):
    """Soma de campos em espaço livre, dipolos curtos casados sem perdas."""
    raios = tuple(raios)
    if not raios or len(raios[0].pontos) != 2:
        raise ValueError("Informe primeiro o percurso direto.")
    f = modelo.frequencias
    tx, rx = _EIXOS[modelo.eixo_tx], _EIXOS[modelo.eixo_rx]
    soma = np.zeros(len(f), complex)
    direto = soma.copy()
    avisos = []
    contrib = []
    tmax = 0.
    menor = math.inf
    for raio in raios:
        if raio.interceptado_por:
            contrib.append(0j)
            continue
        meio = modelo.superficie(raio)
        if meio == "Sem reflexão":
            contrib.append(0j)
            continue
        if meio in _DIELETRICOS:
            lo, hi = _DIELETRICOS[meio][-2:]
            if f[0] < lo*1e9 or f[-1] > hi*1e9:
                avisos.append(f"{meio} fora de {lo:g}–{hi:g} GHz. Há extrapolação.")
        fator = _polarizacao(raio, meio, f, tx, rx)
        d = raio.comprimento_m
        ganho = 1.5*C/(4*np.pi*d*f)*np.exp(-2j*np.pi*f*d/C)*fator
        if not np.isfinite(ganho).all():
            raise ValueError("Confira dimensões, frequências e posição das antenas.")
        if len(raio.pontos) == 2:
            direto = ganho.copy()
        if np.any(ganho):
            tmax = max(tmax, d/C)
            menor = min(menor, *(math.dist(a,b) for a,b in zip(raio.pontos, raio.pontos[1:])))
        soma += ganho
        contrib.append(ganho[len(f)//2])
    if raios[0].interceptado_por:
        avisos.append("Caminho direto obstruído.")
    if not np.any(soma):
        avisos.append("Sinal nulo no modelo. Confira eixos e bloqueios.")
    if max(abs(soma)) > 1:
        avisos.append("S21 acima de 0 dB. Geometria fora do regime do modelo.")
    if menor < 2*C/f[0]:
        avisos.append("Trecho menor que 2 λ. Confira a aproximação de campo distante.")
    if tmax >= 1/(f[1]-f[0]):
        avisos.append("Eco além do período do gate. Aumente o número de pontos.")
    return Previsao(modelo, raios, f, soma, direto, tuple(dict.fromkeys(avisos)), tuple(contrib))
