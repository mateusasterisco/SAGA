"""Medições de reflexão e transmissão direta e arquivos do LiteVNA."""

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd


_MAGNITUDE_MINIMA = 1e-300  # Piso finito também usado pelo leitor Touchstone.
_DB_ZERO = 20 * np.log10(_MAGNITUDE_MINIMA)


def contagem_avg(valor):
    token = str(valor).strip()
    if not token.isascii() or not token.isdecimal() or len(token) > 9 or int(token) < 1:
        raise ValueError("Contagem AVG inválida.")
    return int(token)


def proteger_fontes(dados, destino):
    """Nunca substitua o próprio arquivo de entrada nem a referência de normalização."""
    if dados is None:
        return
    destino = Path(destino)
    origens = (dados.attrs.get("caminho_local"), *dados.attrs.get("arquivos_origem", ()))
    for nome in filter(None, origens):
        fonte = Path(nome)
        if (fonte.resolve() == destino.resolve()
                or (destino.exists() and fonte.exists() and fonte.samefile(destino))):
            raise ValueError("Escolha outro arquivo. A medição original e as referências são preservadas.")


@contextmanager
def _escrita_atomica(destino, encoding):
    temporario = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding=encoding, newline="", dir=destino.parent,
            prefix=".saga-", suffix=".tmp", delete=False,
        ) as arquivo:
            temporario = Path(arquivo.name)
            yield arquivo
        temporario.replace(destino)
    finally:
        if temporario is not None:
            temporario.unlink(missing_ok=True)


def _magnitude(fasores):
    with np.errstate(over="ignore"):
        return np.abs(fasores)


@dataclass(frozen=True, eq=False)
class MedicaoVNA:
    """Uma varredura completa com S11 e S21 complexos referenciados a 50 Ω."""

    frequencias_hz: np.ndarray
    s11: np.ndarray
    s21: np.ndarray
    origem: str

    def __post_init__(self):
        try:
            if np.iscomplexobj(self.frequencias_hz):
                raise ValueError
            frequencias = np.array(self.frequencias_hz, dtype=float, copy=True)
            s11 = np.array(self.s11, dtype=complex, copy=True)
            s21 = np.array(self.s21, dtype=complex, copy=True)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("A medição deve conter frequências reais e parâmetros S numéricos.") from None

        if frequencias.ndim != 1 or not frequencias.size or s11.shape != frequencias.shape or s21.shape != frequencias.shape:
            raise ValueError("Cada frequência deve ter exatamente um ponto de S11 e um de S21.")
        if (
            not np.all(np.isfinite(frequencias))
            or np.any(frequencias <= 0)
            or np.any(frequencias[1:] <= frequencias[:-1])
        ):
            raise ValueError("As frequências devem ser positivas, finitas e estritamente crescentes.")
        if any(not np.all(np.isfinite(_magnitude(fasores))) for fasores in (s11, s21)):
            raise ValueError("S11 e S21 devem conter apenas pontos finitos.")

        for nome, valores in (("frequencias_hz", frequencias), ("s11", s11), ("s21", s21)):
            valores.setflags(write=False)
            object.__setattr__(self, nome, valores)

    def para_dataframe(self):
        """Devolve a frequência em Hz, a magnitude em dB e a fase em graus."""
        colunas = {"freq_Hz": self.frequencias_hz}
        for nome, fasores in (("S11", self.s11), ("S21", self.s21)):
            magnitude = _magnitude(fasores)
            colunas[f"{nome}_dB"] = 20 * np.log10(np.maximum(magnitude, _MAGNITUDE_MINIMA))
            colunas[f"{nome}_ang_deg"] = np.where(magnitude == 0, 0.0, np.angle(fasores, deg=True))
        return pd.DataFrame(colunas)

    def salvar_csv(self, caminho):
        """Exporta as colunas do plotter em CSV com ponto decimal."""
        destino = Path(caminho)
        if destino.suffix.lower() != ".csv":
            raise ValueError("Selecione um arquivo com a extensão .csv.")
        with _escrita_atomica(destino, encoding="utf-8") as arquivo:
            self.para_dataframe().to_csv(arquivo, index=False, float_format="%.17g", lineterminator="\n")

    def salvar_touchstone(self, caminho):
        """Exporta em dB e graus, com S12/S22 ausentes indicados no .s2p."""
        destino = Path(caminho)
        extensao = destino.suffix.lower()
        if extensao not in (".s1p", ".s2p"):
            raise ValueError("Selecione um arquivo com a extensão .s1p ou .s2p.")

        origem = " ".join(str(self.origem).split()).encode("ascii", errors="replace").decode("ascii")
        dados = self.para_dataframe()
        with _escrita_atomica(destino, encoding="ascii") as arquivo:
            arquivo.write(f"! SAGA | {origem}\n")
            if extensao == ".s1p":
                arquivo.write("! Frequency Hz: S11 (dB, degrees)\n")
                dados = dados.iloc[:, :3]
            else:
                arquivo.write(
                    "! Frequency Hz: S11 S21 S12 S22 (dB, degrees)\n"
                    f"! Unmeasured parameters: S12 and S22. Placeholder: {_DB_ZERO:g} dB, 0 deg.\n"
                )
                dados = dados.assign(S12_dB=_DB_ZERO, S12_ang_deg=0.0, S22_dB=_DB_ZERO, S22_ang_deg=0.0)
            arquivo.write("# Hz S DB R 50\n")
            for linha in dados.itertuples(index=False, name=None):
                arquivo.write(" ".join(f"{valor:.17g}" for valor in linha) + "\n")
