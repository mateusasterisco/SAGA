"""Correção SOL de S11 e resposta THRU opcional de S21 no plano dos padrões."""

import numpy as np

from saga_medicao import MedicaoVNA


_TOLERANCIA_NUMERICA = 64 * np.finfo(float).eps


def _rejeitar_pontos(invalidos, frequencias, mensagem):
    indices = np.flatnonzero(invalidos)
    if indices.size:
        frequencia = frequencias[indices[0]]
        raise ValueError(f"{mensagem} Primeiro ponto afetado: {frequencia:.12g} Hz.")


class CalibracaoSAGA:
    """Padrões ideais OPEN (+1), SHORT (−1), LOAD (0) e THRU (S21=1).

    A correção de reflexão usa três termos de uma porta. Em transmissão,
    o THRU normaliza a resposta direta após remover a isolação, se medida.
    """

    def __init__(self, aberto: MedicaoVNA, curto: MedicaoVNA, carga: MedicaoVNA,
                 thru: MedicaoVNA | None = None, *, isolacao: MedicaoVNA | None = None,
                 reflexao_thru_medida=True):
        self._frequencias_hz = aberto.frequencias_hz
        padroes = {"SHORT": curto, "LOAD": carga}
        if thru is not None:
            padroes["THRU"] = thru
        if isolacao is not None:
            if thru is None:
                raise ValueError("A correção por isolação requer uma medição THRU.")
            padroes["ISOLN"] = isolacao
        for nome, padrao in padroes.items():
            if not np.array_equal(padrao.frequencias_hz, self._frequencias_hz):
                raise ValueError(f"O padrão {nome} não está na mesma grade de frequências do OPEN.")

        # Medido = diretividade + resposta_reflexao * gamma / (1 - casamento * gamma).
        diretividade = carga.s11
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            aberto_relativo = aberto.s11 - diretividade
            curto_relativo = curto.s11 - diretividade
            separacao = aberto_relativo - curto_relativo
            escala = np.maximum(1.0, np.maximum(np.abs(aberto_relativo), np.abs(curto_relativo)))
            limite = _TOLERANCIA_NUMERICA * escala
            indistintos = (
                ~np.isfinite(escala)
                | ~np.isfinite(np.abs(separacao))
                | (np.abs(separacao) <= limite)
                | (np.abs(aberto_relativo) <= limite)
                | (np.abs(curto_relativo) <= limite)
            )
            _rejeitar_pontos(indistintos, self._frequencias_hz,
                             "OPEN, SHORT e LOAD não têm respostas distintas.")
            casamento = aberto_relativo / separacao + curto_relativo / separacao
            reflexao = -2.0 * (curto_relativo / separacao) * aberto_relativo

        _rejeitar_pontos(~np.isfinite(casamento) | ~np.isfinite(reflexao) | (np.abs(reflexao) <= limite),
                         self._frequencias_hz, "A calibração SOL resultou em uma correção singular.")
        self._isolacao = isolacao.s21 if isolacao is not None else None
        self._thru = thru
        self._reflexao_thru_medida = reflexao_thru_medida
        self._transmissao = None
        if thru is not None:
            with np.errstate(over="ignore", invalid="ignore"):
                self._transmissao = thru.s21 if isolacao is None else thru.s21 - isolacao.s21
                amplitude = np.abs(self._transmissao)
            _rejeitar_pontos(~np.isfinite(amplitude) | (amplitude <= _TOLERANCIA_NUMERICA), self._frequencias_hz,
                             "A transmissão do THRU é nula ou insuficiente para normalização.")
        self._aberto = aberto.s11
        self._curto = curto.s11
        self._diretividade = diretividade
        self._casamento = casamento
        self._reflexao = reflexao
        self.origem = aberto.origem

        # Limiares de triagem, não especificações metrológicas do instrumento.
        avisos = []
        if (np.abs(casamento) >= 1).any():
            avisos.append("Casamento estimado com módulo ≥ 1. Confira a ordem dos padrões e os contatos.")
        if (np.abs(reflexao) < 0.01).any():
            avisos.append("Resposta de reflexão abaixo de −40 dB. A correção pode amplificar o ruído.")
        if self.tem_thru and (np.abs(self._transmissao) < 0.01).any():
            avisos.append("THRU abaixo de −40 dB. Confira a interligação entre as portas.")
        self.avisos = tuple(avisos)

    @property
    def tem_thru(self):
        return self._transmissao is not None

    @property
    def descricao(self):
        if not self.tem_thru:
            return "SOL em S11 · S21 bruto"
        correcao = "THRU + isolação" if self._isolacao is not None else "THRU"
        return f"SOL em S11 e resposta {correcao} em S21"

    @property
    def padroes(self):
        """Apenas as respostas complexas usadas na calibração, na ordem da grade."""
        resposta = {"OPEN": self._aberto, "SHORT": self._curto, "LOAD": self._diretividade}
        if self.tem_thru:
            resposta["THRU"] = self._thru.s21
            if self._reflexao_thru_medida:
                resposta["THRU_REF"] = self._thru.s11
        if self._isolacao is not None:
            resposta["ISOLN"] = self._isolacao
        return resposta

    @property
    def frequencias_hz(self):
        return self._frequencias_hz

    def aplicar(self, medicao: MedicaoVNA) -> MedicaoVNA:
        """Aplica a correção a uma captura bruta na grade exata dos padrões."""
        if not np.array_equal(medicao.frequencias_hz, self._frequencias_hz):
            raise ValueError("A medida precisa ter a mesma grade de frequências da calibração.")

        s11, s21 = self.corrigir_lote(slice(None), medicao.s11, medicao.s21)

        origem = f"{medicao.origem} | SAGA: {self.descricao} (padrões ideais)"
        return MedicaoVNA(medicao.frequencias_hz, s11, s21, origem)

    def corrigir_lote(self, indices, bruto11, bruto21):
        """Mesma correção da varredura em índices validados da grade calibrada."""
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            relativo = bruto11 - self._diretividade[indices]
            termo_casamento = self._casamento[indices] * relativo
            divisor = self._reflexao[indices] + termo_casamento
            escala = np.maximum(np.abs(self._reflexao[indices]), np.abs(termo_casamento))
            singular = ~np.isfinite(np.abs(divisor)) | (np.abs(divisor) <= _TOLERANCIA_NUMERICA * escala)
            _rejeitar_pontos(singular, self._frequencias_hz[indices],
                             "A correção SOL tem um divisor singular para a medição.")
            s11 = relativo / divisor
            s21 = bruto21
            if self._isolacao is not None:
                s21 = s21 - self._isolacao[indices]
            if self.tem_thru:
                s21 = s21 / self._transmissao[indices]
            _rejeitar_pontos(~np.isfinite(np.abs(s11)) | ~np.isfinite(np.abs(s21)),
                             self._frequencias_hz[indices], "A medição corrigida excede o intervalo numérico.")

        return s11, s21
