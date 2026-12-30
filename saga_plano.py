"""Grade angular das torres, independente do controlador e do LiteVNA."""

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

_GRAU = 1000
_VOLTA = 360 * _GRAU
_POLO = 90 * _GRAU
_MAX_POSICOES = 500_000


def _decimal(valor):
    try:
        n = Decimal(str(valor).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        raise ValueError("Informe um valor angular numérico em graus.") from None
    if not n.is_finite():
        raise ValueError("Informe um valor angular finito em graus.")
    return n


def _miligraus(valor):
    n = _decimal(valor)
    if n.copy_abs() > 360 or n != n.quantize(Decimal("0.001")):
        raise ValueError("Use ângulos entre −360° e 360° com até três casas decimais.")
    return int(n * _GRAU)


@dataclass(frozen=True)
class _Eixo:
    """Inteiros em miligraus para evitar acumular erro a cada passo."""
    inicio: int
    fim: int
    passo: int
    volta: bool = False

    @property
    def quantidade(self):
        intervalos = (abs(self.fim - self.inicio) + self.passo - 1) // self.passo
        return intervalos if self.volta else intervalos + 1

    def valor(self, indice):
        distancia = min(self.passo * indice, abs(self.fim - self.inicio))
        return self.inicio + (distancia if self.fim >= self.inicio else -distancia)


@dataclass(frozen=True)
class PlanoAngular:
    """Varredura em graus, incluindo os extremos exceto o fechamento de volta.

    O passo de cada eixo é positivo. A ordem dos extremos define o sentido.
    O último intervalo pode ser mais curto para alcançar o extremo solicitado.
    """
    az_inicio: float
    az_fim: float
    el_inicio: float
    el_fim: float
    passo_az: float = 1
    passo_el: float = 1
    _az: _Eixo = field(init=False, repr=False)
    _el: _Eixo = field(init=False, repr=False)

    def __post_init__(self):
        campos = ("az_inicio", "az_fim", "el_inicio", "el_fim", "passo_az", "passo_el")
        valores = tuple(_miligraus(getattr(self, nome)) for nome in campos)
        az0, az1, el0, el1, daz, de = valores
        arco = abs(az1 - az0)
        if arco > _VOLTA:
            raise ValueError("A faixa de azimute admite no máximo uma volta de 360°.")
        if max(abs(el0), abs(el1)) > _POLO:
            raise ValueError("Use elevações entre −90° e 90°.")
        if min(daz, de) <= 0:
            raise ValueError("Os passos de azimute e elevação devem ser positivos.")
        object.__setattr__(self, "_az", _Eixo(az0, az1, daz, arco == _VOLTA))
        object.__setattr__(self, "_el", _Eixo(el0, el1, de))
        for nome, valor in zip(campos, valores):
            object.__setattr__(self, nome, valor / _GRAU)
        if self.total > _MAX_POSICOES:
            raise ValueError("Mais de 500.000 posições. Aumente o passo ou reduza a faixa.")

    @property
    def _polos(self):
        # Cada polo só pode aparecer em um extremo do eixo de elevação.
        return len({el for el in (self._el.inicio, self._el.fim) if abs(el) == _POLO})

    @property
    def total(self):
        polos = self._polos
        return (self._el.quantidade - polos) * self._az.quantidade + polos

    def posicoes(self):
        """Alterna o percurso a cada corte. Nos polos conserva o azimute atual."""
        indices = range(self._az.quantidade)
        for linha in range(self._el.quantidade):
            el = self._el.valor(linha)
            if abs(el) == _POLO:
                yield self._az.valor(indices[0]) / _GRAU, el / _GRAU
                continue
            for i in indices:
                yield self._az.valor(i) / _GRAU, el / _GRAU
            indices = indices[::-1]

    def validar_limites(self, min_deg, max_deg):
        """Confere os extremos físicos visitados, sem normalização por 360°."""
        inferior, superior = _decimal(min_deg), _decimal(max_deg)
        if inferior > superior:
            raise ValueError("Os limites de azimute da torre estão invertidos.")
        ultimo = self._az.inicio
        if self._el.quantidade > self._polos:
            ultimo = self._az.valor(self._az.quantidade - 1)
        a, b = sorted((self._az.inicio, ultimo))
        if inferior > Decimal(a) / _GRAU or superior < Decimal(b) / _GRAU:
            raise ValueError(
                f"A varredura exige azimutes de {a/_GRAU:g}° a {b/_GRAU:g}°. "
                f"A torre permite de {inferior:g}° a {superior:g}°."
            )


PARES = "Em pares"
COMBINACOES = "Todas as combinações"


def _linhas(plano):
    """Patamares e índices dos azimutes, sem materializar uma grade grande."""
    indices=range(plano._az.quantidade)
    for i in range(plano._el.quantidade):
        el=plano._el.valor(i)
        if abs(el)==_POLO:
            yield el/_GRAU,indices[:1]
        else:
            yield el/_GRAU,indices
            indices=indices[::-1]


@dataclass(frozen=True)
class PlanoDuplo:
    a: PlanoAngular
    b: PlanoAngular
    ordem: str = PARES

    def __post_init__(self):
        if self.ordem not in (PARES, COMBINACOES):
            raise ValueError("Escolha como combinar os dois percursos.")
        if self.total > _MAX_POSICOES:
            raise ValueError(f"{self.total} pares excedem o limite de {_MAX_POSICOES}. Aumente os passos ou use Em pares.")

    @property
    def total(self):
        if self.ordem==PARES:
            return max(self.a.total, self.b.total)
        return self.a.total*self.b.total

    @property
    def ambas(self):
        return self.a.total>1 and self.b.total>1

    def plano(self,k):
        return self.a if k=="A" else self.b

    def posicoes(self):
        if self.ordem==PARES or not self.ambas:
            ai,bi=self.a.posicoes(),self.b.posicoes()
            a=b=None
            for _ in range(self.total):
                a,b=next(ai,a),next(bi,b)
                yield a,b
            return
        # Agrupe elevações para evitar trocas de pino a cada giro. Alterne o sentido
        # do eixo interno a cada linha, incluindo no retorno de um novo patamar.
        reverso=False
        for el_a,indices_a in _linhas(self.a):
            for j,(el_b,indices_b) in enumerate(_linhas(self.b)):
                for i in (indices_a[::-1] if j%2 else indices_a):
                    a=(self.a._az.valor(i)/_GRAU,el_a)
                    for k in (indices_b[::-1] if reverso else indices_b):
                        yield a,(self.b._az.valor(k)/_GRAU,el_b)
                    reverso=not reverso

    def validar_limites(self,motor):
        for k in "ab":
            try:
                self.plano(k.upper()).validar_limites(getattr(motor,"min_"+k)/1000,getattr(motor,"max_"+k)/1000)
            except ValueError as exc:
                raise ValueError(f"Torre {k.upper()}. {exc}") from exc

    def dados(self):
        chaves=("az_inicio","az_fim","passo_az","el_inicio","el_fim","passo_el")
        return {k:{nome:getattr(self.plano(k),nome) for nome in chaves} for k in "AB"}
