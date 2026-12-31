"""Dois dipolos finos de PEC em espaço livre. EFIE de Galerkin, fasores exp(+jωt).

As duas colunas de correntes são soluções com portas adaptadas, uma onda
incidente de 1 W por vez. Convenções e limites em Modelo de dipolos.txt.
"""
from dataclasses import dataclass, field
import numpy as np


C0 = 299_792_458.
ETA0 = 376.730313412  # impedância do vácuo, ohm
_TAU = 2 * np.pi


def _real(v, rotulo):
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"Valor inválido para {rotulo}.") from None
    if not np.isfinite(x) or isinstance(v, (bool, np.bool_)):
        raise ValueError(f"Valor inválido para {rotulo}.")
    return x


def _eixo(az, el):
    az, el = np.deg2rad(az), np.deg2rad(el)
    return np.stack((np.cos(az)*np.cos(el), np.sin(az)*np.cos(el), np.sin(el)), axis=-1)


@dataclass(frozen=True)
class Dipolo:
    comprimento_mm: float = 60.
    raio_mm: float = .5
    az_deg: float = 0.
    el_deg: float = 90.

    def __post_init__(self):
        for campo in ("comprimento_mm", "raio_mm", "az_deg", "el_deg"):
            object.__setattr__(self, campo, _real(getattr(self, campo), campo))
        if not .001 <= self.comprimento_mm <= 1e6:
            raise ValueError("O comprimento total de cada fio deve estar entre 0,001 e 10⁶ mm.")
        if not self.comprimento_mm * 1e-9 <= self.raio_mm <= self.comprimento_mm / 50:
            raise ValueError("Use raio positivo entre 10⁻⁹ e 1/50 do comprimento total do fio.")
        if abs(self.el_deg) > 90 or abs(self.az_deg) > 360:
            raise ValueError("Use elevação entre −90° e 90° e azimute entre −360° e 360°.")

    @property
    def eixo(self):
        return _eixo(self.az_deg, self.el_deg)

    @property
    def comprimento_m(self):
        return self.comprimento_mm * .001


@dataclass(frozen=True)
class Resultado:
    freq_hz: np.ndarray
    s: np.ndarray
    z: np.ndarray
    a: Dipolo
    b: Dipolo
    distancia_m: float
    segmentos: int
    z0: float
    avisos: tuple
    correntes: np.ndarray = field(repr=False)

    @property
    def s11(self):
        return self.s[:, 0, 0]

    @property
    def s21(self):
        return self.s[:, 1, 0]

    @property
    def s12(self):
        return self.s[:, 0, 1]

    @property
    def s22(self):
        return self.s[:, 1, 1]

    @property
    def zin1(self):
        """Impedância da entrada 1 com a porta 2 terminada em z0."""
        return self.z0*(1 + self.s11)/(1 - self.s11)

    @property
    def zin2(self):
        return self.z0*(1 + self.s22)/(1 - self.s22)


def _proprio(dipolo, n):
    """Bloco de Toeplitz. Convolução de funções chapéu seguida de integração 1D.

    A substituição t = asinh(h(d+u)/a) absorve o pico 1/R da auto-interação.
    """
    h = dipolo.comprimento_m / n
    a = dipolo.raio_mm * .001
    x, w = np.polynomial.legendre.leggauss(20)
    d = np.arange(n-1)[:, None, None]
    limites = np.arcsinh((h/a) * (d + np.arange(-2., 3.)[:, None]))
    meio = np.diff(limites, axis=1) * .5
    t = limites[:, :-1] + meio*(x+1)
    u = np.abs((a/h) * np.sinh(t) - d)
    r = (a*np.cosh(t)).reshape(n-1, -1)
    c = np.where(u <= 1, 2/3 - u*u + .5*u**3, (2-u)**3 / 6)
    d2c = np.where(u <= 1, -2 + 3*u, 2-u)
    g = meio * w / h
    vetor = (g*h*h*c).reshape(n-1, -1)
    escalar = (g*d2c).reshape(n-1, -1)
    i = np.arange(n-1)
    indices = np.abs(i[:, None]-i)

    def calcular(k):
        linha = np.sum((vetor*k**2 + escalar)*np.exp(-1j*k*r), axis=1)
        return linha[indices]
    return calcular


def _mutuo(a, b, distancia, n):
    """Interações entre eixos de fio em 3D por quadratura em pares de segmentos."""
    ha, hb = a.comprimento_m/n, b.comprimento_m/n
    # A separação mínima projetada em X limita inferiormente a distância 3D.
    espaco = distancia - (abs(a.eixo[0])*a.comprimento_m + abs(b.eixo[0])*b.comprimento_m)/2
    if espaco < max(ha, hb)*.5:
        raise ValueError("Aumente a separação em X. Deixe ao menos meio segmento entre as projeções dos fios.")
    ordem = 6 if espaco < 2*max(ha, hb) else 4
    x, w = np.polynomial.legendre.leggauss(ordem)
    u, w = (x+1)*.5, w*.5
    s = (np.arange(n)[:, None] - n/2 + u).reshape(-1)
    pontos_a = (s*ha)[:, None]*a.eixo
    pontos_b = (s*hb)[:, None]*b.eixo + [distancia, 0, 0]
    r = np.linalg.norm(pontos_a[:, None, :] - pontos_b, axis=-1)
    forma = (n, ordem, n, ordem)
    escala = ha*hb*np.dot(a.eixo, b.eixo)
    # Para cada nó, o segmento anterior contribui com u, o seguinte com 1−u.
    subir, descer = w*u, w*(1-u)

    def calcular(k):
        g = (np.exp(-1j*k*r)/r).reshape(forma)
        def bloco(v, z):
            return np.einsum('ipjq,p,q->ij', g, v, z)
        p = bloco(w, w)
        escalar = p[:-1, :-1] - p[:-1, 1:] - p[1:, :-1] + p[1:, 1:]
        vetor = (bloco(subir, subir)[:-1, :-1] + bloco(subir, descer)[:-1, 1:]
                 + bloco(descer, subir)[1:, :-1] + bloco(descer, descer)[1:, 1:])
        return k*k*escala*vetor - escalar
    return calcular


def _validar_malha(a, b, n, f):
    avisos = []
    for nome, dip in (("A", a), ("B", b)):
        if not isinstance(dip, Dipolo):
            raise ValueError(f"Informe a geometria do dipolo {nome}.")
        h = dip.comprimento_m/n
        raio = dip.raio_mm*.001
        if h < 2*raio*(1-1e-12):
            raise ValueError(f"Dipolo {nome} · reduza os segmentos ou o raio. O passo deve ser ≥ 2 raios.")
        if h*f[-1] > C0/8*(1+1e-12):
            raise ValueError(f"Dipolo {nome} · aumente os segmentos. O passo deve ser ≤ λ mínima/8.")
        if raio*f[-1] > C0/50:
            raise ValueError(f"Dipolo {nome} · raio excessivo para essa banda. Use raio ≤ λ mínima/50.")
        if dip.comprimento_m*f[0] < C0*1e-4:
            raise ValueError(f"Dipolo {nome} · comprimento menor que 0,0001 λ. Aumente a frequência inicial.")
        if raio*f[-1] > C0/100:
            avisos.append(f"{nome} · raio acima de λ mínima/100. A aproximação de fio fino perde precisão.")
        if h < 4*raio:
            avisos.append(f"{nome} · passo inferior a 4 raios. Verifique a sensibilidade ao número de segmentos.")
        if h*f[-1] > C0/20:
            avisos.append(f"{nome} · passo maior que λ mínima/20. Verifique a convergência com malha mais fina.")
    return avisos


def validar_configuracao(freq_hz, a, b, distancia_m, segmentos, z0):
    """Valida a geometria e a malha sem montar nem resolver o sistema."""
    if np.iscomplexobj(freq_hz):
        raise ValueError("Use frequências reais em Hz.")
    f = np.array(freq_hz, float, ndmin=1, copy=True)
    if f.ndim != 1 or not 1 <= f.size <= 2001 or not np.all(np.isfinite(f)) or f[0] <= 0 or np.any(np.diff(f) <= 0):
        raise ValueError("Use de 1 a 2001 frequências positivas e crescentes em Hz.")
    d = _real(distancia_m, "a distância entre centros")
    z0 = _real(z0, "a impedância de referência")
    n = _real(segmentos, "a quantidade de segmentos")
    if not n.is_integer() or n % 2 or not 6 <= n <= 64:
        raise ValueError("Selecione entre 6 e 64 segmentos por fio, em número par.")
    n = int(n)
    if not 0 < z0 <= 1000:
        raise ValueError("Use impedância de referência positiva até 1000 Ω.")
    avisos = _validar_malha(a, b, n, f)
    if d <= .5*(a.comprimento_m + b.comprimento_m) or d > 1.e6*C0/f[-1]:
        raise ValueError("A distância entre centros deve superar a soma dos semicomprimentos e ser ≤ 10⁶ λ mínimas.")
    return f, d, n, z0, avisos


def simular(freq_hz, a=Dipolo(), b=Dipolo(), distancia_m=1., segmentos=24,
            z0=50., progresso=None, cancelar=None):
    """Duas portas de referência real comum. Cada coluna de S corresponde a uma excitação.

    progresso(i,total) recebe o número de pontos já calculados. cancelar() verdadeiro
    causa InterruptedError. O vetor de frequências é estritamente crescente em Hz.
    """
    f, d, n, z0, avisos = validar_configuracao(freq_hz, a, b, distancia_m, segmentos, z0)
    proprio_a = _proprio(a, n)
    iguais = (a.comprimento_mm, a.raio_mm) == (b.comprimento_mm, b.raio_mm)
    proprio_b = None if iguais else _proprio(b, n)
    mutuo = _mutuo(a, b, d, n)
    m = n-1
    portas = np.array([n//2-1, n//2-1+m])
    tensao = np.zeros((2*m, 2), complex)
    tensao[portas, [0, 1]] = 2*np.sqrt(z0)
    sistema = np.empty((2*m, 2*m), complex)
    correntes = np.empty((len(f), 2*m, 2), complex)
    for i, freq in enumerate(f):
        if cancelar is not None and cancelar():
            raise InterruptedError("Simulação interrompida.")
        k = _TAU*(freq/C0)
        sistema[:m, :m] = proprio_a(k)
        sistema[m:, m:] = sistema[:m, :m] if iguais else proprio_b(k)
        sistema[:m, m:] = mutuo(k)
        sistema[m:, :m] = sistema[:m, m:].T
        sistema *= 1j*ETA0/(4*np.pi*k)
        sistema[portas, portas] += z0
        try:
            correntes[i] = np.linalg.solve(sistema, tensao)
        except np.linalg.LinAlgError:
            raise ValueError(f"Sistema singular em {freq/1e6:g} MHz. Revise a geometria e a malha.") from None
        if progresso is not None:
            progresso(i+1, f.size)
    if cancelar is not None and cancelar():
        raise InterruptedError("Simulação interrompida.")
    i_portas = correntes[:, portas]
    s = np.eye(2) - np.sqrt(z0)*i_portas
    try:
        z = 2*np.sqrt(z0)*np.linalg.inv(i_portas) - z0*np.eye(2)
    except np.linalg.LinAlgError:
        raise ValueError("Matriz de portas singular. Revise a banda e a geometria.") from None
    if not (np.isfinite(s).all() and np.isfinite(z).all() and np.isfinite(correntes).all()):
        raise ValueError("O cálculo não convergiu. Revise a banda e a geometria.")
    if np.max(np.linalg.svd(s, compute_uv=False)) > 1.000001:
        avisos.append("Falha no teste de passividade. Reveja a geometria e a malha antes de usar os valores.")
    return Resultado(f, s, z, a, b, d, n, z0, tuple(avisos), correntes)


def _excitacao(resultado, indice, porta):
    if not isinstance(indice, (int, np.integer)) or not 0 <= indice < resultado.freq_hz.size:
        raise ValueError("Índice da frequência fora do resultado.")
    if porta not in (1, 2):
        raise ValueError("Selecione a porta 1 ou 2.")
    k = _TAU*resultado.freq_hz[indice]/C0
    return k, resultado.correntes[indice, :, int(porta)-1].reshape(2, resultado.segmentos-1)


def diagrama(resultado, indice, az_deg, el_deg, porta=1):
    """Ganho realizado total em dBi. Incidência na porta indicada, outra casada.

    Soma os campos vetoriais complexos dos dois fios, incluindo as correntes
    induzidas no dipolo vizinho. Azimute e elevação usam broadcasting NumPy.
    """
    k, correntes = _excitacao(resultado, indice, porta)
    az, el = np.broadcast_arrays(np.asarray(az_deg, float), np.asarray(el_deg, float))
    if not np.all(np.isfinite(az)) or not np.all(np.abs(el) <= 90):
        raise ValueError("Confira o azimute e a elevação das direções de observação.")
    direcoes = _eixo(az, el).reshape(-1, 3)
    n = resultado.segmentos
    e = np.zeros((len(direcoes), 3), complex)
    for j, dip in enumerate((resultado.a, resultado.b)):
        h = dip.comprimento_m/n
        s = np.arange(1, n)-n/2
        for ini in range(0, len(e), 4096):
            d = direcoes[ini:ini+4096]
            proj = d @ dip.eixo
            fase = k*h*proj
            # Transformada exata do chapéu linear, com fase referida ao centro A.
            i = np.exp(1j*fase[:, None]*s) @ correntes[j]
            i *= h*np.sinc(fase/_TAU)**2
            if j:
                i *= np.exp(1j*k*resultado.distancia_m*d[:, 0])
            e[ini:ini+4096] += i[:, None]*(dip.eixo - proj[:, None]*d)
    ganho = k*k*ETA0/(4*np.pi)*np.sum(np.abs(e)**2, axis=1)
    return 10*np.log10(np.maximum(ganho.reshape(az.shape), 1e-30))


def campo_eletrico(resultado, indice, pontos_m, porta=1):
    """E radiado em V/m RMS, XYZ complexo para 1 W incidente na porta indicada.

    pontos_m tem forma (..., 3) em metros. Devolve a mesma forma. Pontos a
    menos de max(3 raios, 0,6 segmento) de qualquer fio ficam com NaN.
    """
    k, correntes = _excitacao(resultado, indice, porta)
    if np.iscomplexobj(pontos_m):
        raise ValueError("Informe coordenadas cartesianas reais em metros.")
    xyz = np.asarray(pontos_m, float)
    if xyz.shape[-1:] != (3,) or not np.all(np.isfinite(xyz)):
        raise ValueError("Cada ponto precisa de três coordenadas finitas em metros.")
    if np.any(np.abs(xyz) > 1e9*C0/resultado.freq_hz[indice]):
        raise ValueError("O plano de observação está muito distante para o cálculo do campo.")
    pontos = xyz.reshape(-1, 3)
    n = resultado.segmentos
    campo = np.zeros((len(pontos), 3), complex)
    excluidos = np.zeros(len(pontos), bool)
    x, w = np.polynomial.legendre.leggauss(8)
    u, w = (x+1)*.5, w*.5
    lote = 65536//(len(x)*n)
    for j, dip in enumerate((resultado.a, resultado.b)):
        h = dip.comprimento_m/n
        eixo = dip.eixo
        centro = np.array([j*resultado.distancia_m, 0., 0.])
        s = h*(np.arange(n)[:, None] - n/2 + u).reshape(-1)
        corrente = np.r_[0., correntes[j], 0.]
        delta = np.diff(corrente)[:, None]
        pesos_i = (w*h*(corrente[:-1, None] + delta*u)).ravel()
        pesos_di = (w*delta).ravel()
        # A integral é de linha. A componente transversal da distância independe
        # da abscissa s. A integração de A e do gradiente de Φ usa o mesmo G.
        for ini in range(0, len(pontos), lote):
            fatia = slice(ini, ini+lote)
            v = pontos[fatia] - centro
            proj = v @ eixo
            perp = v - proj[:, None]*eixo
            rho2 = (perp**2).sum(axis=1)
            ponta = np.maximum(0., np.abs(proj)-dip.comprimento_m/2)
            mascara = rho2 + ponta**2 < max(.003*dip.raio_mm, .6*h)**2
            excluidos[fatia] |= mascara
            dz = proj[:, None] - s
            r2 = rho2[:, None] + dz**2
            r2[mascara] = 1.  # evita avaliar o núcleo na singularidade
            r = np.sqrt(r2)
            g = np.exp(-1j*k*r)/r
            a = np.sum(g*pesos_i, axis=1)
            c = g*pesos_di*(1+1j*k*r)/r2
            axial = k*k*a - np.sum(dz*c, axis=1)
            campo[fatia] += axial[:, None]*eixo - np.sum(c, axis=1)[:, None]*perp
    campo *= -1j*ETA0/(4*np.pi*k)
    campo[excluidos] = complex(np.nan, np.nan)
    return campo.reshape(xyz.shape)
