"""Derivados das tabelas de cálculo e dos cortes, sem dependência de Tk."""
from pathlib import Path

import numpy as np
import pandas as pd

from saga_medicao import _escrita_atomica


def para_plotter(dados, colunas):
    if dados is None or dados.empty:
        raise ValueError("Processe as medições antes de traçar o ganho.")
    f = dados["freq"].to_numpy(dtype=float)
    if not np.isfinite(f).all() or np.any(f <= 0) or np.any(np.diff(f) <= 0):
        raise ValueError("O eixo de ganho precisa de frequências crescentes e únicas em Hz.")
    resultado = pd.DataFrame({"freq_Hz": f.copy()})
    for nome in colunas:
        valores = dados[nome].to_numpy(dtype=float)
        if not np.isfinite(valores).all():
            raise ValueError(f"Existem pontos inválidos em {nome}. Confira os filtros e a entrada.")
        resultado[nome.removesuffix("_dB") + "_dBi"] = valores.copy()
    return resultado


def dispersao(serie):
    valores = np.asarray(serie, dtype=float)
    if valores.size == 0 or not np.isfinite(valores).all():
        raise ValueError("A série de ganho contém pontos inválidos.")
    p10, p50, p90 = np.percentile(valores, [10, 50, 90])
    return f"Mediana {p50:.2f} dBi   ·   P10 a P90   {p10:.2f} a {p90:.2f} dBi"


def salvar_cortes(caminho, cortes):
    """Cortes observados, preservando as repetições da costura e a ordem de coleta."""
    tabelas = []
    for i, (rotulo, dados) in enumerate(cortes, 1):
        if dados.empty:
            continue
        trecho = dados.loc[:, ["freq", "fase", "angulo", "ganho"]].copy()
        if not np.isfinite(trecho.to_numpy(dtype=float)).all():
            raise ValueError(f"Corte {i} tem amostras inválidas.")
        trecho.columns = ["freq_Hz", "fase_deg", "angulo_deg", "valor_dB"]
        # Conserve o nome legível sem permitir fórmulas ao abrir em planilha.
        if rotulo.lstrip().startswith(("=", "+", "-", "@")):
            rotulo = "'" + rotulo
        trecho.insert(0, "nome", rotulo)
        trecho.insert(0, "corte", i)
        trecho["grandeza"] = dados.attrs.get("grandeza", "ganho_dB")
        trecho["coordenadas"] = dados.attrs.get("coordenadas", "")
        tabelas.append(trecho)
    if not tabelas:
        raise ValueError("Selecione pelo menos um corte processado.")
    with _escrita_atomica(Path(caminho), encoding="utf-8-sig") as arquivo:
        pd.concat(tabelas, ignore_index=True).to_csv(arquivo, index=False, float_format="%.17g")


def salvar_ganho_csv(caminho, tabela, origens=()):
    """Frequências em Hz e colunas do cálculo preservadas, sem substituir as fontes."""
    p = Path(caminho)
    if p.suffix.lower() != ".csv" or tabela is None or tabela.empty:
        raise ValueError("Selecione uma saída CSV para o cálculo concluído.")
    for nome in origens:
        origem = Path(nome)
        if origem.resolve() == p.resolve() or (origem.exists() and p.exists() and origem.samefile(p)):
            raise ValueError("A saída não pode substituir uma medição.")
    f = tabela["freq"].to_numpy(dtype=float)
    if not np.isfinite(f).all() or np.any(f <= 0) or np.any(np.diff(f) <= 0):
        raise ValueError("Confira o eixo de frequência do resultado.")
    with _escrita_atomica(p, encoding="utf-8-sig") as arquivo:
        tabela.rename(columns={"freq":"freq_Hz"}).to_csv(arquivo, index=False, float_format="%.17g")
