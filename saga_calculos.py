"""Cálculos compartilhados pelas abas de ganho e de diagrama polar."""

import numpy as np


def descasamento_db(s11_db):
    """10 log₁₀(1 − |Γ|²) para antenas passivas com potência aceita positiva."""
    valores = np.asarray(s11_db, dtype=float)
    if not np.all(np.isfinite(valores) & (valores < 0)):
        raise ValueError("Para corrigir o descasamento, S11 precisa estar abaixo de 0 dB "
                         "em todos os pontos. Confira a calibração ou restrinja a faixa.")
    # expm1 preserva a precisão quando |Γ| está muito próximo de um.
    aceita = -np.expm1(valores*(np.log(10.)/10))
    if not np.all(aceita > 0):
        raise ValueError("S11 muito próximo de 0 dB para estimar potência aceita.")
    return 10*np.log10(aceita)


def correcao_friis_db(s11_ref_db, s11_aut_db):
    """Remove da potência medida os fatores de desadaptação das duas antenas."""
    return -descasamento_db(s11_ref_db) - descasamento_db(s11_aut_db)


def limites_hpbw(angulos, ganhos) -> tuple[float, float] | None:
    """Devolve os cruzamentos de −3 dB que delimitam o lóbulo com o pico global.

    Os limites ficam em graus, contínuos ao redor do pico, e podem exceder
    ±180°. Amostras repetidas em um mesmo ângulo são combinadas pela média.
    """
    angulos = np.asarray(angulos, dtype=float)
    ganhos = np.asarray(ganhos, dtype=float)
    if angulos.ndim != 1 or ganhos.ndim != 1 or angulos.shape != ganhos.shape:
        raise ValueError("Ângulos e ganhos devem ser vetores de mesmo tamanho.")

    validos = np.isfinite(angulos) & np.isfinite(ganhos)
    angulos = (angulos[validos] + 180.0) % 360.0 - 180.0
    ganhos = ganhos[validos]
    ordem = np.argsort(angulos, kind="stable")
    angulos, grupos, contagens = np.unique(angulos[ordem], return_index=True, return_counts=True)
    n = len(angulos)
    if n < 3:
        return None

    ganhos = np.add.reduceat(ganhos[ordem], grupos) / contagens
    pico = int(np.argmax(ganhos))
    nivel = ganhos[pico] - 3.0
    if not np.any(ganhos < nivel):
        return None

    # Dobre a grade nos dois sentidos para procurar os limites ao redor do pico.
    angulos = np.concatenate((angulos - 360, angulos, angulos + 360))
    ganhos = np.tile(ganhos, 3)
    pico += n
    esq = int(np.flatnonzero(ganhos[pico - n:pico] <= nivel)[-1]) + pico - n
    dir = int(np.flatnonzero(ganhos[pico + 1:pico + n + 1] <= nivel)[0]) + pico + 1

    esquerda = np.interp(nivel, ganhos[esq:esq + 2], angulos[esq:esq + 2])
    direita = np.interp(nivel, ganhos[dir - 1:dir + 1][::-1], angulos[dir - 1:dir + 1][::-1])
    return float(esquerda), float(direita)
