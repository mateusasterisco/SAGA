"""Índice de transmissão S21 para as duas torres em movimento.

Um corte reúne apenas as medições com a mesma orientação nominal da outra
torre. Na representação polar, os ângulos da torre de interesse são os
observados. A magnitude do enlace continua sendo S21 relativo.
"""

import csv
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd

from saga_serie_torre import _curva, _numero, _posicao, _publicar


_COLUNAS = (
    "posicao", "freq_Hz", "az_A_deg", "el_A_deg", "az_B_deg", "el_B_deg",
    "S21_dB", "origem", "az_A_alvo_deg", "el_A_alvo_deg", "az_B_alvo_deg", "el_B_alvo_deg",
)


def _alvos(reg):
    return tuple(_numero(reg["alvos"][k][eixo], limite)
                 for k in "AB" for eixo, limite in (("az", 360), ("el", 90)))


def gerar_pares(pasta, com_gate=False, *, simulado=False):
    """Consolida as posições válidas e devolve o caminho do novo CSV."""
    if not isinstance(com_gate, bool) or not isinstance(simulado, bool):
        raise ValueError("Indique se a série é simulada e se usa Time Gate.")
    pasta = Path(pasta)
    perfil = grade = janela = None
    temporario = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=pasta,
                                prefix=".saga-pares-", suffix=".tmp", delete=False) as arquivo:
            temporario = Path(arquivo.name)
            saida = csv.writer(arquivo, lineterminator="\n")
            saida.writerow(_COLUNAS)
            for registro in sorted(pasta.glob("*/ensaio.json")):
                sub = registro.parent
                try:
                    reg = json.loads(registro.read_text(encoding="utf-8-sig"))
                    ponto = _posicao(reg, "A", simulado)
                    if ponto is None:
                        continue
                    az_a, el_a, az_b, els_b, _ = ponto
                    el_b = sum(els_b)/2
                    alvos = _alvos(reg)
                    atual = reg["perfil"], reg.get("origem")
                    if not atual[0] or (perfil is not None and perfil != atual):
                        raise ValueError("Separe as medições por perfil de calibração e origem do VNA.")
                    perfil = atual
                    gate = reg.get("gate") if com_gate else ""
                    if com_gate and (not isinstance(gate, str) or not any(
                            item.startswith("Time Gate S21 ") for item in gate.split(" / "))):
                        raise ValueError("Esta posição não tem Time Gate de S21.")
                    if janela is not None and janela != gate:
                        raise ValueError("Separe as medições com janelas de Time Gate diferentes.")
                    janela = gate
                    freq, niveis = _curva(sub, gate)
                    if grade is not None and freq != grade:
                        raise ValueError("A grade de frequências difere das demais posições.")
                    grade = freq
                    origem = atual[1] or atual[0]
                    saida.writerows((sub.name, f, az_a, el_a, az_b, el_b, db, origem, *alvos)
                                    for f, db in zip(freq, niveis))
                except (KeyError, TypeError, AttributeError, ValueError, OverflowError, csv.Error) as exc:
                    raise ValueError(f"Confira {sub.name}. {exc}") from exc
            if grade is None:
                raise ValueError("Nenhuma posição válida para o índice das duas torres.")
        nome = ("SIMULACAO_" if simulado else "") + "pares_S21" + ("_gate" if com_gate else "")
        return _publicar(temporario, nome)
    finally:
        if temporario is not None:
            temporario.unlink(missing_ok=True)


def _chave_fixa(torre):
    if torre not in ("A", "B"):
        raise ValueError("Selecione a torre em teste A ou B.")
    fixa = "B" if torre == "A" else "A"
    return f"az_{fixa}_alvo_deg", f"el_{fixa}_alvo_deg"


def _blocos(caminho, colunas):
    # Uma posição pode conter milhares de frequências. Carregar somente as
    # colunas necessárias e manter em memória apenas o corte selecionado.
    tipos = {c: str if c == "posicao" else float for c in colunas}
    with pd.read_csv(caminho, usecols=colunas, dtype=tipos, encoding="utf-8-sig",
                     float_precision="round_trip", chunksize=50000, keep_default_na=False) as leitor:
        for bloco in leitor:
            for c in colunas:
                if c == "posicao":
                    if bloco[c].eq("").any():
                        raise ValueError("Posição vazia no arquivo de pares.")
                    continue
                vals = bloco[c].to_numpy()
                if not np.isfinite(vals).all() or (c == "freq_Hz" and (vals <= 0).any()):
                    raise ValueError(f"Existe um valor inválido em {c}.")
                if c.startswith(("az_", "el_")) and (abs(vals) > (360 if c.startswith("az_") else 90)).any():
                    raise ValueError(f"Ângulo fora da faixa em {c}.")
            yield bloco


def listar_cortes(caminho_csv_pares, torre="B"):
    """Mapeia (az, el) nominais da outra torre para o número de posições."""
    az, el = _chave_fixa(torre)
    posicoes = {}
    contagens = {}
    colunas = ["posicao", az, el]
    for bloco in _blocos(caminho_csv_pares, colunas):
        for pos, x, y in bloco[colunas].drop_duplicates().itertuples(index=False, name=None):
            chave = (x, y)
            if pos in posicoes:
                if posicoes[pos] != chave:
                    raise ValueError(f"Orientação inconsistente da torre fixa na posição {pos}.")
                continue
            posicoes[pos] = chave
            contagens[chave] = contagens.get(chave, 0) + 1
    if not contagens:
        raise ValueError("O arquivo de pares não contém posições.")
    return contagens


def ler_corte(caminho_csv_pares, torre, orientacao_fixa):
    """Devolve um corte em S21 relativo compatível com o diagrama 3D do SAGA."""
    az, el = _chave_fixa(torre)
    x, y = orientacao_fixa
    nomes = {"freq_Hz": "freq", f"az_{torre}_deg": "fase",
             f"el_{torre}_deg": "angulo", "S21_dB": "ganho"}
    partes = []
    for bloco in _blocos(caminho_csv_pares, [az, el, *nomes]):
        mascara = (bloco[az] == x) & (bloco[el] == y)
        if mascara.any():
            partes.append(bloco.loc[mascara, list(nomes)])
    if not partes:
        raise ValueError("Não há amostras para a orientação fixa selecionada.")
    dados = pd.concat(partes, ignore_index=True).rename(columns=nomes)
    dados.attrs.update(coordenadas="az_elev", grandeza="S21_dB_relativo")
    return dados
