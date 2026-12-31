"""Time Gate passa-faixa para as varreduras complexas do LiteVNA.

O eixo de tempo da IFFT é periódico. A primeira frequência medida é a
referência da envoltória complexa e não precisa ser 0 Hz. Não criamos
amostras de DC, frequências negativas nem fase artificial.
"""

from dataclasses import asdict, dataclass
import json
from pathlib import Path

import numpy as np

from saga_analise_rf import fasor
from saga_medicao import _escrita_atomica


_C_M_NS = 0.299792458
_CANAIS = ("S11", "S21")


def _frequencias(freq_hz):
    if np.iscomplexobj(freq_hz):
        raise ValueError("As frequências da varredura precisam ser reais.")
    f = np.asarray(freq_hz, dtype=float)
    if f.ndim != 1 or f.size < 4 or not np.isfinite(f).all() or f[0] < 0:
        raise ValueError("Use ao menos quatro frequências não negativas e finitas.")
    if np.any(np.diff(f) <= 0):
        raise ValueError("As frequências devem estar em ordem crescente e sem repetições.")
    return f


def _tolerancia_hz(f):
    passo = (f[-1] - f[0]) / (f.size - 1)
    return max(16 * np.spacing(f[-1]), passo * 1e-7)


def _grade_linear(freq_hz):
    f = _frequencias(freq_hz)
    erro = f - np.linspace(f[0], f[-1], f.size)
    if np.max(np.abs(erro)) > _tolerancia_hz(f):
        raise ValueError("O Time Gate exige espaçamento uniforme em Hz. Confira a grade e as lacunas.")
    resolucao = 1e9 / (f[-1] - f[0])
    periodo = (f.size - 1) * resolucao
    if not np.isfinite(periodo):
        raise ValueError("A largura da varredura é pequena demais.")
    return f, float(resolucao), float(periodo)


def grade(freq_hz):
    """Retorna em ns a escala nominal 1/B e o período sem ambiguidade 1/Δf."""
    _, resolucao, periodo = _grade_linear(freq_hz)
    return resolucao, periodo


def sinal(dados, canal):
    """Lê o canal em magnitude e fase, sem corrigir ou substituir pontos ausentes."""
    if dados is None or "freq_Hz" not in dados or not dados.columns.is_unique:
        raise ValueError("Meça ou abra uma varredura completa com frequências em Hz.")
    if dados.attrs.get("normalizacao_s11") or "S11_relativo_dB" in dados:
        raise ValueError("Volte à medição original antes de usar o Time Gate.")
    if canal not in _CANAIS or canal in dados.attrs.get("parametros_nao_medidos", ()):
        raise ValueError("Escolha um canal medido de S11 ou S21.")
    colunas = [canal + "_dB", canal + "_ang_deg"]
    if any(nome not in dados for nome in colunas):
        raise ValueError(f"É preciso medir magnitude e fase de {canal} em todas as frequências.")
    valores = dados[colunas].to_numpy(float, na_value=np.nan)
    if not np.isfinite(valores).all():
        raise ValueError(f"Há pontos sem magnitude ou fase válida em {canal}.")
    return _vetor(fasor(dados, canal), len(dados))


def _vetor(complexo, pontos):
    z = np.asarray(complexo, dtype=complex)
    if z.shape != (pontos,) or not np.isfinite(np.abs(z)).all():
        raise ValueError("Cada frequência precisa de um parâmetro S complexo finito.")
    return z


def perfil(freq_hz, complexo):
    """Envoltória em dB de 0 a T (exclusivo), para localizar os ecos na tela.

    Kaiser β=6 reduz os lóbulos laterais. A soma dos pesos normaliza o pico
    de um impulso unitário. Completar com zeros só interpola a curva.
    """
    _, periodo = grade(freq_hz)
    z = _vetor(complexo, len(freq_hz))
    pesos = np.kaiser(z.size, 6.0)
    n = z.size * 8
    resposta = np.fft.ifft(z * pesos, n=n) * (n / pesos.sum())
    t_ns = np.arange(n) * (periodo / n)
    return t_ns, 20 * np.log10(np.maximum(np.abs(resposta), 1e-300))


def sugestao(distancia_m, altura_tx_m, altura_rx_m, atraso_ns, resolucao_ns):
    """Estima o percurso direto e a primeira reflexão pelo piso plano em S21.

    A distância é medida em linha reta entre os centros das antenas. Ao
    espelhar a antena no piso, d_eco² = d_direto² + 4 h_tx h_rx. O atraso
    adicional inclui os cabos que ficaram fora dos planos de calibração.
    """
    valores = (distancia_m, altura_tx_m, altura_rx_m, atraso_ns, resolucao_ns)
    if not np.isfinite(valores).all() or distancia_m <= 0 or resolucao_ns <= 0:
        raise ValueError("Confira a distância direta, as alturas e o atraso adicional.")
    if min(altura_tx_m, altura_rx_m) < 0:
        raise ValueError("Use alturas a partir do piso, em metros.")
    if distancia_m < abs(altura_tx_m - altura_rx_m) - 1e-12:
        raise ValueError("A distância direta deve cobrir a diferença entre as alturas das antenas.")
    percurso = np.hypot(distancia_m, 2 * np.sqrt(altura_tx_m) * np.sqrt(altura_rx_m))
    direto = atraso_ns + distancia_m / _C_M_NS
    eco = atraso_ns + percurso / _C_M_NS
    # Terminar no meio do caminho até o eco, limitando a janela a 2–8/B.
    # O limite inferior não implica que ecos mais próximos sejam separáveis.
    meia = np.clip((eco - direto) / 2, resolucao_ns, 4 * resolucao_ns)
    tempos = (direto, eco, direto - meia, direto + meia)
    if not np.isfinite(tempos).all():
        raise ValueError("Os tempos previstos excedem a faixa numérica.")
    return tuple(map(float, tempos))


@dataclass(frozen=True)
class Gate:
    """Janela fixa associada a um canal e a uma grade linear de frequências."""

    canal: str
    inicio_ns: float
    fim_ns: float
    borda: float
    rejeitar: bool
    f0_hz: float
    f1_hz: float
    pontos: int

    @property
    def janelas(self):
        return (self,)

    @property
    def canais(self):
        return (self.canal,)

    def para_canal(self, canal):
        return self if canal == self.canal else None

    def rotulo(self):
        modo = "rejeitar" if self.rejeitar else "manter"
        return (
            f"Time Gate {self.canal} | {modo} {self.inicio_ns:.8g} a {self.fim_ns:.8g} ns"
            f" | borda {100 * self.borda:.4g}%"
        )

    def pesos(self, tempo_ns):
        """Pesos do filtro no eixo em ns, incluindo o trecho que cruza t = 0."""
        parametros = (self.inicio_ns, self.fim_ns, self.borda, self.f0_hz, self.f1_hz, self.pontos)
        if not np.isfinite(parametros).all() or self.canal not in _CANAIS:
            raise ValueError("Confira o canal e os valores do Time Gate.")
        if self.pontos < 4 or int(self.pontos) != self.pontos or not 0 <= self.f0_hz < self.f1_hz:
            raise ValueError("Confira os limites da varredura e a quantidade de pontos.")
        if not 0 <= self.borda <= 0.5:
            raise ValueError("Escolha entre 0% e 50% de transição em cada borda.")
        periodo = (self.pontos - 1) * 1e9 / (self.f1_hz - self.f0_hz)
        largura = self.fim_ns - self.inicio_ns
        tol = periodo * 1e-12
        if largura <= 0:
            raise ValueError("O início do Time Gate deve vir antes do fim.")
        if self.inicio_ns < -periodo - tol or self.fim_ns > periodo + tol or largura > periodo + tol:
            raise ValueError(f"Use apenas um período de {periodo:.8g} ns e limites entre ±{periodo:.8g} ns.")
        # A distância periódica ao centro inclui amostras próximas de T
        # quando o início da janela é negativo e o fim é positivo.
        centro = self.inicio_ns + largura / 2
        x = np.asarray(tempo_ns, dtype=float) - centro
        margem = largura / 2 - np.abs(x - periodo * np.rint(x / periodo))
        if self.borda == 0:
            w = (margem >= -tol).astype(float)
        else:
            transicao = np.clip(margem / (largura * self.borda), 0, 1)
            w = np.sin(np.pi / 2 * transicao) ** 2
        return 1 - w if self.rejeitar else w

    def validar(self, freq_hz):
        """Permite conferir o perfil antes de adquirir uma série de medições."""
        _mascara(freq_hz, self.janelas)

    def filtrar(self, freq_hz, complexo, canal=None):
        """Aplica a janela apenas na envoltória temporal complexa original."""
        if canal is not None and canal != self.canal:
            raise ValueError(f"O perfil não tem janela para {canal}.")
        return _filtrar(freq_hz, complexo, self.janelas)

    def aplicar(self, dados):
        """Retorna uma cópia com a magnitude e a fase filtradas apenas no canal escolhido."""
        return _aplicar(self, dados)


def combinar(janelas):
    """Mantém a API e os arquivos da versão de uma janela quando possível."""
    janelas = tuple(janelas)
    return janelas[0] if len(janelas) == 1 else ConjuntoGate(janelas)


@dataclass(frozen=True)
class ConjuntoGate:
    """Janelas simultâneas. Cada canal tem seu próprio eixo temporal e máscara."""

    janelas: tuple[Gate, ...]

    def __post_init__(self):
        object.__setattr__(self, "janelas", tuple(self.janelas))
        if not self.janelas or any(not isinstance(g, Gate) or g.canal not in _CANAIS for g in self.janelas):
            raise ValueError("Selecione ao menos uma janela válida de S11 ou S21.")

    @property
    def canais(self):
        return tuple(c for c in _CANAIS if any(g.canal == c for g in self.janelas))

    @property
    def canal(self):
        """Compatibilidade com a aquisição de S21 na torre."""
        return "S21" if "S21" in self.canais else "S11"

    def rotulo(self):
        return " / ".join(g.rotulo() for c in self.canais for g in self.janelas if g.canal == c)

    def para_canal(self, canal):
        grupo = tuple(g for g in self.janelas if g.canal == canal)
        return combinar(grupo) if grupo else None

    def _grupo(self, canal):
        canal = self.canal if canal is None else canal
        grupo = tuple(g for g in self.janelas if g.canal == canal)
        if not grupo:
            raise ValueError(f"O perfil não tem janela para {canal}.")
        return grupo

    def validar(self, freq_hz):
        for canal in self.canais:
            _mascara(freq_hz, self._grupo(canal))

    def pesos(self, tempo_ns, canal=None):
        return _pesos_combinados(tempo_ns, self._grupo(canal))

    def filtrar(self, freq_hz, complexo, canal=None):
        return _filtrar(freq_hz, complexo, self._grupo(canal))

    def aplicar(self, dados):
        return _aplicar(self, dados)


def _pesos_combinados(tempo_ns, janelas, validar=False):
    # União dos trechos mantidos. As rejeições limitam a passagem inclusive
    # nas sobreposições. Duplicar ou reordenar janelas não altera o resultado.
    manter = None
    teto = None
    for g in janelas:
        pesos = g.pesos(tempo_ns)
        if g.rejeitar:
            if validar and np.all(pesos >= 1 - 1e-12):
                raise ValueError(f"A rejeição de {g.canal} não atinge nenhuma amostra. Amplie o trecho.")
            teto = pesos if teto is None else np.minimum(teto, pesos)
        else:
            if validar and not np.any(pesos > 1e-12):
                raise ValueError(f"O trecho de {g.canal} não contém amostras. Amplie a janela.")
            manter = pesos if manter is None else np.maximum(manter, pesos)
    if manter is None:
        return teto
    return manter if teto is None else np.minimum(manter, teto)


def _mascara(freq_hz, janelas):
    f, _, periodo = _grade_linear(freq_hz)
    tol = _tolerancia_hz(f)
    for g in janelas:
        if f.size != g.pontos or abs(f[0] - g.f0_hz) > tol or abs(f[-1] - g.f1_hz) > tol:
            raise ValueError("A varredura mudou. Refaça o Time Gate para esta faixa e quantidade de pontos.")
    # Uma grade por canal. A primeira janela mantida no tempo serve de
    # referência fracionária. Se há só rejeições, usa-se a primeira delas.
    referencia = min(janelas, key=lambda g: (g.rejeitar, g.inicio_ns + g.fim_ns))
    passo_ns = periodo / f.size
    centro = (referencia.inicio_ns + referencia.fim_ns) / 2
    fracao = centro / passo_ns - np.rint(centro / passo_ns)
    pesos = _pesos_combinados((np.arange(f.size) + fracao) * passo_ns, janelas, validar=True)
    if not np.any(pesos > 1e-12):
        raise ValueError(f"O filtro de {referencia.canal} elimina todas as amostras. Confira as rejeições.")
    return pesos, fracao


def _filtrar(freq_hz, complexo, janelas):
    w, fracao = _mascara(freq_hz, janelas)
    z = _vetor(complexo, w.size)
    if np.all(w == 1):
        return z.copy()
    # Uma única transformação por canal. A Kaiser é só da prévia.
    deslocamento = np.exp((2j * np.pi * fracao / w.size) * np.arange(w.size))
    envoltoria = np.fft.ifft(z * deslocamento)
    filtrado = np.fft.fft(envoltoria * w) * deslocamento.conj()
    return _vetor(filtrado, w.size)


def _aplicar(filtro, dados):
    if dados is None or dados.attrs.get("gate_saga"):
        raise ValueError("Abra a medição original para alterar o Time Gate.")
    saida = dados.copy()
    for canal in filtro.canais:
        z = sinal(dados, canal)
        resposta = filtro.filtrar(dados["freq_Hz"], z, canal)
        saida[canal + "_dB"] = 20 * np.log10(np.maximum(np.abs(resposta), 1e-300))
        saida[canal + "_ang_deg"] = np.where(resposta == 0, 0.0, np.angle(resposta, deg=True))
    saida.attrs["gate_saga"] = filtro.rotulo()
    return saida


def salvar_janela(caminho, filtro):
    if len(filtro.janelas) == 1:
        obj = {"tipo": "SAGA-TimeGate-1", "janela": asdict(filtro.janelas[0])}
    else:
        obj = {"tipo": "SAGA-TimeGate-2", "janelas": [asdict(g) for g in filtro.janelas]}
    with _escrita_atomica(Path(caminho), encoding="utf-8") as arq:
        json.dump(obj, arq, indent=2, allow_nan=False)


def ler_janela(caminho, freq, canais):
    """Importa todos os trechos ou recusa o perfil antes de modificar a prévia."""
    try:
        obj = json.loads(Path(caminho).read_text(encoding="utf-8-sig"))
        if obj["tipo"] == "SAGA-TimeGate-1":
            registros = [obj["janela"]]
        elif obj["tipo"] == "SAGA-TimeGate-2":
            registros = obj["janelas"]
        else:
            raise ValueError
        if not isinstance(registros, list) or not registros:
            raise ValueError
        janelas = []
        for registro in registros:
            g = Gate(**registro)
            valores = (g.inicio_ns, g.fim_ns, g.borda, g.f0_hz, g.f1_hz)
            if (type(g.rejeitar) is not bool or type(g.pontos) is not int or g.canal not in _CANAIS
                    or any(type(v) not in (float, int) for v in valores)
                    or not np.isfinite(np.asarray(valores, dtype=float)).all()):
                raise ValueError
            janelas.append(g)
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        raise ValueError("Selecione um perfil JSON válido do Time Gate do SAGA.") from None
    filtro = combinar(janelas)
    for canal in filtro.canais:
        if canal not in canais:
            raise ValueError(f"O perfil inclui {canal}, ausente nesta medição. Abra a curva com esse canal.")
    filtro.validar(freq)
    return filtro
