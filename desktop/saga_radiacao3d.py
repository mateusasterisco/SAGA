"""Reconstrução angular de um diagrama de radiação em uma frequência."""

from dataclasses import dataclass

from matplotlib.tri import LinearTriInterpolator, Triangulation
import numpy as np
import pandas as pd


@dataclass(frozen=True, slots=True)
class SuperficieRadiacao:
    x: np.ndarray
    y: np.ndarray
    z: np.ndarray
    ganho_db: np.ndarray
    celulas_validas: np.ndarray
    x_medidos: np.ndarray
    y_medidos: np.ndarray
    z_medidos: np.ndarray
    ganho_medido_db: np.ndarray
    phi_medidos: np.ndarray
    theta_medidos: np.ndarray
    pico_db: float
    cobertura_percentual: float

    @property
    def pontos_medidos(self):
        """Direções únicas, incluindo um ponto por polo medido."""
        return len(self.ganho_medido_db)


def _amostras_unicas(dados, coordenadas):
    colunas = ["fase", "angulo", "ganho"]
    if not isinstance(dados, pd.DataFrame) or not set(colunas).issubset(dados):
        raise ValueError("A reconstrução 3D requer colunas de azimute ou φ, ângulo e ganho.")
    if not dados.columns.is_unique:
        raise ValueError("A tabela tem nomes de colunas repetidos.")
    if "freq" in dados and dados["freq"].nunique(dropna=False) > 1:
        raise ValueError("Selecione apenas uma frequência para reconstruir o diagrama 3D.")

    amostras = dados[colunas].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float, na_value=np.nan)
    if amostras.size == 0:
        raise ValueError("Nenhuma amostra disponível na frequência escolhida.")
    if not np.isfinite(amostras).all():
        raise ValueError("Há ângulos ou ganhos ausentes ou inválidos na frequência escolhida.")
    phi, theta, ganho = amostras.T
    phi = phi % 360
    if coordenadas in {"az_elev", "az_el"}:
        if np.any((theta < -90) | (theta > 90)):
            raise ValueError("Para azimute e elevação, use elevação entre −90° e 90°.")
        theta = 90 - theta
    elif coordenadas == "theta_phi":
        if np.any((theta < -180) | (theta > 180)):
            raise ValueError("Para θ e φ esféricos, use θ entre −180° e 180°. Se a coluna for elevação, escolha Azimute/Elevação.")
        # Cortes polares antigos podem registrar a metade oposta com θ
        # negativo. A direção esférica equivalente usa θ positivo e φ+180°.
        phi = np.where(theta < 0, (phi + 180) % 360, phi)
        theta = np.abs(theta)
    else:
        raise ValueError("Convenção angular desconhecida.")

    # Os azimutes coincidem em cada polo. Atribuir φ=0 permite juntar
    # medições repetidas da mesma direção (também 0° e 360° no equador).
    phi = np.where((theta == 0) | (theta == 180), 0, phi)
    unicos = pd.DataFrame({"phi": phi, "theta": theta, "ganho": ganho})
    unicos = unicos.groupby(["phi", "theta"], sort=True, as_index=False)["ganho"].mean()
    return tuple(unicos[coluna].to_numpy() for coluna in ("phi", "theta", "ganho"))


def _triangular(phi, theta, ganho, lacuna):
    polos = (theta == 0) | (theta == 180)
    azimutes = np.unique(phi[~polos])
    planos = np.round(azimutes % 180, 8) % 180
    if len(np.unique(planos)) < 2 or len(np.unique(theta)) < 2:
        raise ValueError("Um corte isolado não define a superfície. Inclua pontos em planos de azimute distintos e em pelo menos dois ângulos verticais.")

    # Replicar o valor único do polo apenas nos azimutes já amostrados
    # evita formar uma ponta inclinada ou completar um setor sem medições.
    phi_base = np.concatenate([phi[~polos], np.tile(azimutes, np.count_nonzero(polos))])
    theta_base = np.concatenate([theta[~polos], np.repeat(theta[polos], len(azimutes))])
    ganho_base = np.concatenate([ganho[~polos], np.repeat(ganho[polos], len(azimutes))])
    x = np.concatenate([phi_base - 360, phi_base, phi_base + 360])
    y = np.tile(theta_base, 3)
    valores = np.tile(ganho_base, 3)
    try:
        triangulacao = Triangulation(x, y)
    except RuntimeError as erro:
        raise ValueError("As direções medidas não delimitam uma área angular para interpolar.") from erro

    phis = x[triangulacao.triangles]
    thetas = y[triangulacao.triangles]
    # A condição em φ impede ligar setores através de um azimute vazio,
    # inclusive próximo dos polos. O limite geodésico também limita diagonais.
    dif_phi = phis - np.roll(phis, 1, axis=1)
    t = np.deg2rad(thetas)
    vizinho = np.roll(t, 1, axis=1)
    cos_dist = np.cos(t) * np.cos(vizinho) + np.sin(t) * np.sin(vizinho) * np.cos(np.deg2rad(dif_phi))
    dist = np.rad2deg(np.arccos(np.clip(cos_dist, -1, 1)))
    margem = 1e-8
    mask = (np.abs(dif_phi) > lacuna + margem).any(axis=1) | (dist > lacuna + margem).any(axis=1)
    if mask.all():
        raise ValueError("As amostras estão separadas por lacunas maiores que o limite. Adicione direções intermediárias ou ajuste o limite.")
    triangulacao.set_mask(mask)
    return LinearTriInterpolator(triangulacao, valores)


def _eixo_angular(limite, passo, amostras):
    eixo = np.linspace(0, limite, int(np.ceil(limite / passo)) + 1)
    # Incluir as coordenadas originais de grades pequenas dá resolução a
    # setores estreitos sem criar um produto cartesiano enorme em grades densas.
    extras = np.unique(amostras)
    if len(extras) > 60:
        extras = extras[[0, -1]]
    elif len(extras) > 1:
        extras = np.concatenate([extras, (extras[1:] + extras[:-1]) / 2])
    return np.union1d(eixo, extras)


def _cartesiano(phi, theta, ganho, pico):
    p, t = np.deg2rad(phi), np.deg2rad(theta)
    with np.errstate(over="ignore", invalid="ignore"):
        raio = 10 ** (np.clip(ganho - pico, -6000, 0) / 20)
    plano = np.where((theta == 0) | (theta == 180), 0.0, np.sin(t))
    return raio * plano * np.cos(p), raio * plano * np.sin(p), raio * np.cos(t)


def _celulas_e_cobertura(interpolar, phi, theta, valores):
    x, y = np.meshgrid((phi[1:] + phi[:-1]) / 2, (theta[1:] + theta[:-1]) / 2)
    centro_valido = ~np.ma.getmaskarray(interpolar(x, y))
    v = np.isfinite(valores)
    celulas = centro_valido & v[:-1, :-1] & v[:-1, 1:] & v[1:, :-1] & v[1:, 1:]
    areas = -np.diff(np.cos(np.deg2rad(theta)))[:, None] * np.diff(np.deg2rad(phi))[None, :]
    return celulas, float(np.sum(areas[celulas]) * 100 / (4 * np.pi))


def reconstruir_3d(dados, *, coordenadas="theta_phi", passo=5, lacuna_maxima=90):
    """Interpola ganho em dB nas células angulares delimitadas pelas medições.

    Para `theta_phi`, `angulo` é θ em graus a partir de +Z: θ negativo
    equivale à direção `abs(θ), φ+180°`. Para `az_elev`,
    `angulo` é a elevação a partir do plano XY. `fase` é sempre o ângulo
    geométrico em XY, contado a partir de +X no sentido de +Y. O raio
    representa amplitude linear relativa ao maior ganho medido.
    """
    try:
        passo, lacuna = float(passo), float(lacuna_maxima)
    except (TypeError, ValueError):
        raise ValueError("Informe passo e lacuna angular em graus.") from None
    if not 1 <= passo <= 90:
        raise ValueError("Use um passo de visualização entre 1° e 90°.")
    if not 0 < lacuna <= 180:
        raise ValueError("Use um limite de lacuna maior que 0° e de até 180°.")

    phi, theta, ganho = _amostras_unicas(dados, coordenadas)
    interpolar = _triangular(phi, theta, ganho, lacuna)
    eixo_phi = _eixo_angular(360, passo, phi)
    eixo_theta = _eixo_angular(180, passo, theta)
    grade_phi, grade_theta = np.meshgrid(eixo_phi, eixo_theta)
    valores = interpolar(grade_phi % 360, grade_theta).filled(np.nan)
    celulas, cobertura = _celulas_e_cobertura(interpolar, eixo_phi, eixo_theta, valores)
    if not celulas.any():
        raise ValueError("A malha da superfície ficou sem células. Reduza o passo de visualização.")

    pico = float(np.max(ganho))
    x, y, z = _cartesiano(grade_phi, grade_theta, valores, pico)
    xm, ym, zm = _cartesiano(phi, theta, ganho, pico)
    return SuperficieRadiacao(
        x, y, z, valores, celulas, xm, ym, zm, ganho, phi, theta, pico, cobertura,
    )
