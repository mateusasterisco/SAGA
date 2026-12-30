"""Alinhamento de curvas de medição por frequência em hertz."""

import numpy as np
import pandas as pd


def alinhar_por_frequencia(
    series: dict[str, tuple[pd.Series, pd.Series]],
) -> pd.DataFrame:
    """Retorna a interseção exata, em ordem crescente, sem interpolação.

    Cada curva tem sua própria coluna de frequência em Hz. Valores ausentes nas
    colunas medidas são preservados. Frequências devem ser positivas e únicas
    dentro de cada curva.
    """
    if not series:
        raise ValueError("Selecione ao menos uma série para alinhar por frequência.")

    curvas = []
    for nome, (frequencias, valores) in series.items():
        if frequencias.empty:
            raise ValueError(f"{nome}: coluna de frequência vazia.")
        if len(frequencias) != len(valores):
            raise ValueError(f"{nome}: frequência e valores têm tamanhos diferentes.")

        freq_hz = pd.to_numeric(frequencias, errors="coerce")
        freq_hz = freq_hz.to_numpy(dtype=float, na_value=np.nan)
        if not np.all(np.isfinite(freq_hz) & (freq_hz > 0)):
            raise ValueError(f"{nome}: a frequência deve conter somente valores positivos e finitos.")

        indice = pd.Index(freq_hz, name="freq_Hz")
        if indice.has_duplicates:
            raise ValueError(f"{nome}: há frequências duplicadas na curva.")

        # Associar cada valor à frequência da mesma linha do arquivo.
        dados = pd.to_numeric(valores, errors="coerce").to_numpy()
        curvas.append(pd.Series(dados, index=indice, name=nome))

    alinhadas = pd.concat(curvas, axis=1, join="inner")
    if alinhadas.empty:
        raise ValueError("As curvas selecionadas não têm frequências em comum.")
    return alinhadas.sort_index().reset_index()
