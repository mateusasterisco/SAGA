"""Cálculos de visualização. A captura e o arquivo de entrada permanecem disponíveis."""

from dataclasses import dataclass
import numpy as np
import pandas as pd

CANAIS = ("S11", "S21", "S12", "S22")
MAG = "Magnitude (dB)"
FASE = "Fase (°)"
LINEAR = "Magnitude linear"
DESENROLADA = "Fase contínua (°)"
ATRASO = "Atraso de grupo (ns)"
ROE = "ROE (VSWR) · S11"
SMITH = "Carta de Smith · Z"
SMITH_Y = "Carta de Smith · Y"
POLAR = "Polar"
VETOR = "Vetor de fase"
IMP = "Impedância R/X (Ω) · S11"
PARALELO = "R/X paralelo (Ω) · S11"
ADMITANCIA = "Admitância G/B (mS) · S11"
COMPLEXOS = (SMITH, SMITH_Y, POLAR, VETOR)
FORMATOS = (
    MAG,
    FASE,
    LINEAR,
    DESENROLADA,
    ATRASO,
    ROE,
    SMITH,
    SMITH_Y,
    POLAR,
    VETOR,
    "Real / imaginário",
    IMP,
    "|Z| (Ω)",
    PARALELO,
    ADMITANCIA,
    "Resistência (Ω)",
    "Reatância (Ω)",
    "Fator Q",
    "Capacitância série (pF)",
    "Indutância série (nH)",
    "Perda de retorno (dB)",
    "Perda por descasamento (dB)",
    "Perda do cabo · OPEN/SHORT (dB)",
)
REFLEXAO = set(FORMATOS[11:]) | {ROE}


@dataclass(frozen=True)
class Ajustes:
    mediana: int = 1
    media: int = 1
    atraso_ps: float = 0
    offset_s21: float = 0

    def __post_init__(self):
        for janela in (self.mediana, self.media):
            if janela not in range(1, 102, 2):
                raise ValueError("Use janelas ímpares de 1 a 101 amostras.")
        if not abs(self.atraso_ps) <= 1e9 or not abs(self.offset_s21) <= 600:
            raise ValueError("Use atraso entre ±10⁹ ps e offset entre ±600 dB.")


def fasor(dados, canal):
    db = dados[canal + "_dB"].to_numpy(float)
    ang = dados[canal + "_ang_deg"].to_numpy(float)
    with np.errstate(over="ignore", invalid="ignore"):
        return np.where(db <= -6000, 0j, 10 ** (db / 20) * np.exp(1j * np.deg2rad(ang)))


def filtrar(dados, ajustes):
    if ajustes == Ajustes():
        return dados
    saida = dados.copy()
    freq = dados["freq_Hz"].to_numpy(float)
    for canal in CANAIS:
        if canal + "_dB" not in dados or canal + "_ang_deg" not in dados:
            continue
        z = fasor(dados, canal)
        # Atraso total do traço em ps, incluindo ida e volta para reflexão.
        z *= np.exp(2j * np.pi * freq * ajustes.atraso_ps * 1e-12)
        if canal == "S21":
            z *= 10 ** (ajustes.offset_s21 / 20)
        if ajustes.mediana > 1 or ajustes.media > 1:
            partes = pd.DataFrame({"real": z.real, "imag": z.imag})
            if ajustes.mediana > 1:
                partes = partes.rolling(ajustes.mediana, center=True, min_periods=1).median()
            if ajustes.media > 1:
                partes = partes.rolling(ajustes.media, center=True, min_periods=1).mean()
            z = partes["real"].to_numpy() + 1j * partes["imag"].to_numpy()
        saida[canal + "_dB"] = 20 * np.log10(np.maximum(abs(z), 1e-300))
        saida[canal + "_ang_deg"] = np.angle(z, deg=True)
    detalhes = f"mediana={ajustes.mediana}, media={ajustes.media}, atraso_ps={ajustes.atraso_ps:g}, S21_dB={ajustes.offset_s21:g}"
    anterior = dados.attrs.get("ajustes_saga")
    saida.attrs["ajustes_saga"] = (str(anterior)+" / " if anterior else "") + detalhes
    saida.attrs.pop("dispersao_lote",None)
    return saida


def _fase_continua(freq, graus):
    fase = np.full(len(freq), np.nan)
    atraso = fase.copy()
    validos = np.flatnonzero(np.isfinite(graus) & np.isfinite(freq))
    quebras = np.flatnonzero((np.diff(validos) > 1) | (np.diff(freq[validos]) <= 0)) + 1
    for trecho in np.split(validos, quebras):
        if not trecho.size:
            continue
        rad = np.unwrap(np.deg2rad(graus[trecho]))
        fase[trecho] = np.rad2deg(rad)
        if trecho.size >= 2:
            atraso[trecho] = -np.gradient(rad, freq[trecho]) * 1e9 / (2 * np.pi)
    return fase, atraso


def impedancia(gamma, z0):
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        return np.where(abs(1 - gamma) > 1e-14, z0 * (1 + gamma) / (1 - gamma), np.nan + 1j * np.nan)


def curvas(dados, formato, canais):
    """As grandezas de porta são calculadas exclusivamente a partir de S11 absoluto."""
    saida = {}
    f = dados["freq_Hz"].to_numpy(float)
    if formato in REFLEXAO:
        if "S11_dB" not in dados or dados.attrs.get("normalizacao_s11"):
            return {}
        db = dados["S11_dB"].to_numpy(float)
        z0 = dados.attrs.get("impedancias_ohm", (50,))[0]
        with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
            rho = 10 ** (db / 20)
            if formato == ROE:
                return {"S11": np.where(rho < 1, (1 + rho) / (1 - rho), np.nan)}
            if formato == "Perda de retorno (dB)":
                return {"S11": -db}
            if formato == "Perda por descasamento (dB)":
                return {"S11": np.where(rho < 1, -10 * np.log10(1 - rho**2), np.nan)}
            if formato.startswith("Perda do cabo"):
                return {"S11": -db / 2}
            gamma = fasor(dados, "S11")
            z = impedancia(gamma, z0)
            r, x = z.real, z.imag
            if formato == IMP:
                return {"R": r, "X": x}
            if formato == PARALELO or formato == ADMITANCIA:
                y = np.where(abs(1 + gamma) > 1e-14, (1 - gamma) / (z0 * (1 + gamma)), np.nan + 1j * np.nan)
                if formato == PARALELO:
                    return {
                        "Rp": np.where(abs(y.real) > 1e-15, 1 / y.real, np.nan),
                        "Xp": np.where(abs(y.imag) > 1e-15, -1 / y.imag, np.nan),
                    }
                return {"G": y.real * 1e3, "B": y.imag * 1e3}
            if formato == "|Z| (Ω)":
                return {"|Z|": abs(z)}
            if formato == "Resistência (Ω)":
                return {"R": r}
            if formato == "Reatância (Ω)":
                return {"X": x}
            if formato == "Fator Q":
                return {"Q": np.where(r > 1e-12, abs(x) / r, np.nan)}
            if formato.startswith("Capacitância"):
                return {"Cs": np.where(x < -1e-12, -1e12 / (2 * np.pi * f * x), np.nan)}
            if formato.startswith("Indutância"):
                return {"Ls": np.where(x > 1e-12, 1e9 * x / (2 * np.pi * f), np.nan)}
        return {}
    for canal in canais:
        if canal + "_dB" not in dados:
            continue
        if formato in (SMITH, SMITH_Y) and (canal not in ("S11", "S22") or dados.attrs.get("normalizacao_s11")):
            continue
        db = dados[canal + "_dB"].to_numpy(float)
        if formato == MAG:
            saida[canal] = db
        elif formato == LINEAR:
            with np.errstate(over="ignore"):
                saida[canal] = np.where(db <= -6000, 0, 10 ** (db / 20))
        elif canal + "_ang_deg" in dados:
            fase = np.where(db <= -6000, np.nan, dados[canal + "_ang_deg"].to_numpy(float))
            if formato == FASE:
                saida[canal] = (fase + 180) % 360 - 180
            elif formato in (DESENROLADA, ATRASO):
                continua, atraso = _fase_continua(f, fase)
                saida[canal] = atraso if formato == ATRASO else continua
            elif formato == "Real / imaginário":
                z = fasor(dados, canal)
                saida[f"Re {canal}"] = z.real
                saida[f"Im {canal}"] = z.imag
            elif formato == VETOR:
                saida[canal] = np.exp(1j * np.deg2rad(fase))
            elif formato in COMPLEXOS:
                saida[canal] = fasor(dados, canal)
    return saida


def largura(f, db, limite, abaixo):
    """Faixa contígua do extremo, com interpolação linear dos cruzamentos em dB."""
    validos = np.isfinite(db) & np.isfinite(f)
    if not validos.any():
        raise ValueError("Sem pontos finitos para a análise.")
    valores = db if abaixo else -db
    nivel = limite if abaixo else -limite
    centro = int(np.argmin(np.where(validos, valores, np.inf)))
    if valores[centro] > nivel:
        raise ValueError("O traço não cruza o nível escolhido.")

    def cruzar(passo):
        atual = centro
        vizinho = atual + passo
        while 0 <= vizinho < len(f) and validos[vizinho]:
            if valores[vizinho] > nivel:
                frac = (nivel - valores[atual]) / (valores[vizinho] - valores[atual])
                return f[atual] + frac * (f[vizinho] - f[atual])
            atual = vizinho
            vizinho += passo
        return None

    return centro, cruzar(-1), cruzar(1)


def redes_l(z, z0):
    """Soluções L ideais vistas da fonte para uma carga Z, com Z0 real positivo."""
    if not np.isfinite(z) or z.real <= 0 or z0 <= 0:
        raise ValueError("A rede L requer uma carga com resistência positiva e finita.")
    r, x = z.real, z.imag
    g, b = (1 / z).real, (1 / z).imag
    redes = []
    if r <= z0:
        for total in np.unique([np.sqrt(r * (z0 - r)), -np.sqrt(r * (z0 - r))]):
            redes.append((("paralelo", total / (r * z0)), ("série", total - x)))
    if g * z0 <= 1:
        for total in np.unique([np.sqrt(g * (1 / z0 - g)), -np.sqrt(g * (1 / z0 - g))]):
            redes.append((("série", total * z0 / g), ("paralelo", total - b)))
    return redes


def casamento(dados, indice):
    z0 = dados.attrs.get("impedancias_ohm", (50,))[0]
    z = impedancia(fasor(dados, "S11"), z0)[indice]
    omega = 2 * np.pi * dados["freq_Hz"].iloc[indice]

    def componente(tipo, valor):
        if abs(valor) < 1e-13:
            return "ligação direta" if tipo == "série" else "ramo aberto"
        x = valor if tipo == "série" else -1 / valor
        return (f"L {x * 1e9 / omega:.5g} nH" if x > 0 else f"C {-1e12 / (omega * x):.5g} pF") + " " + tipo

    textos = [f"Z = {z.real:.6g} {z.imag:+.6g}j Ω   ·   alvo {z0:g} Ω"]
    for rede in redes_l(z, z0):
        textos.append(" → ".join(componente(*item) for item in rede))
    return "\n".join(dict.fromkeys(textos))


def diferencas(atual, referencia):
    """Razão complexa nas amostras comuns de cada parâmetro S."""
    if any(d.attrs.get("normalizacao_s11") for d in (atual, referencia)):
        raise ValueError("Escolha duas medições absolutas para calcular a diferença.")

    def referencias(dados):
        z = dados.attrs.get("impedancias_ohm", (50,))
        return z[0], z[-1]

    if any(d["freq_Hz"].duplicated().any() for d in (atual, referencia)):
        raise ValueError("Há frequências duplicadas na comparação.")
    f, idx, ref = np.intersect1d(atual["freq_Hz"], referencia["freq_Hz"], return_indices=True)
    if not len(f):
        raise ValueError("As duas medições não têm frequências em comum.")
    saida = {"freq_Hz": f}
    for canal in CANAIS:
        db, ang = canal + "_dB", canal + "_ang_deg"
        if db not in atual or db not in referencia:
            continue
        za, zb = referencias(atual), referencias(referencia)
        if any(za[int(i) - 1] != zb[int(i) - 1] for i in canal[1:]):
            raise ValueError(f"As impedâncias de referência diferem em {canal}.")
        a, b = atual[db].to_numpy()[idx], referencia[db].to_numpy()[ref]
        validos = (a > -1000) & (b > -1000)
        if not validos.any():
            continue
        saida["delta_" + canal + "_dB"] = np.where(validos, a - b, np.nan)
        if ang in atual and ang in referencia:
            fase = atual[ang].to_numpy()[idx] - referencia[ang].to_numpy()[ref]
            saida["delta_" + canal + "_graus"] = np.where(validos, (fase + 180) % 360 - 180, np.nan)
    if len(saida) == 1:
        raise ValueError("Selecione canais em comum com amplitudes diferentes de zero.")
    return pd.DataFrame(saida)
