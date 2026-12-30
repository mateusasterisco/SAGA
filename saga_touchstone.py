"""Leitura de parâmetros S de uma e duas portas em Touchstone 1.x."""

from decimal import Decimal
from math import isfinite
from pathlib import Path

import numpy as np
import pandas as pd


_MULTIPLICADORES = {"hz": 1, "khz": 1_000, "mhz": 1_000_000, "ghz": 1_000_000_000}
_PARAMETROS = {".s1p": ("S11",), ".s2p": ("S11", "S21", "S12", "S22")}
_FORMATOS = {"ri", "ma", "db"}
MARCA_GATE = "! SAGA gate_saga = "
MARCA_AVG = "! SAGA avg_saga = "
MARCA_AJUSTES = "! SAGA ajustes_saga = "


def _numero(token):
    # O NanoVNA-App também grava com a vírgula decimal do Windows.
    valor = float(token.replace(",", "."))
    if not isfinite(valor):
        raise ValueError(f"Valor numérico não finito ({token}).")
    return valor


def _ler_opcoes(linha, portas):
    tokens = linha[1:].lower().split()
    unidade, parametro, formato = "ghz", "s", "ma"
    impedancias = (50.0,) * portas
    vistos = set()

    while tokens:
        token = tokens.pop(0)
        if token in _MULTIPLICADORES and "unidade" not in vistos:
            unidade = token
            vistos.add("unidade")
        elif token in _FORMATOS and "formato" not in vistos:
            formato = token
            vistos.add("formato")
        elif token in {"s", "y", "z", "h", "g"} and "parâmetro" not in vistos:
            parametro = token
            vistos.add("parâmetro")
        elif token == "r" and "referência" not in vistos:
            try:
                impedancias = (_numero(tokens.pop(0)),) * portas
                if portas == 2 and len(tokens) == 1 and tokens[0] not in (
                    _MULTIPLICADORES.keys() | _FORMATOS | {"s", "y", "z", "h", "g"}
                ):
                    impedancias = (impedancias[0], _numero(tokens.pop(0)))
                if any(valor <= 0 for valor in impedancias):
                    raise ValueError
            except (IndexError, ValueError):
                raise ValueError("Resistência de referência ausente ou inválida.") from None
            vistos.add("referência")
        else:
            raise ValueError(f"Opção Touchstone desconhecida ou repetida ({token}).")

    if parametro != "s":
        raise ValueError(f"O SAGA lê parâmetros S. O arquivo contém parâmetros {parametro.upper()}.")
    return _MULTIPLICADORES[unidade], formato, impedancias


def ler_touchstone(caminho):
    """Retorna frequências em Hz e pares de magnitude em dB e fase em graus."""
    caminho = Path(caminho)
    parametros = _PARAMETROS.get(caminho.suffix.lower())
    if parametros is None:
        raise ValueError("Selecione um arquivo Touchstone .s1p ou .s2p.")

    portas = 1 if len(parametros) == 1 else 2
    largura = 1 + 2 * len(parametros)
    opcoes = None
    pontos = []
    registro = []
    inicio = 0
    sem_reverso = False
    gate = ajustes = avg = None

    # As seções úteis usam ASCII. Aceite também BOM UTF-8 e comentários locais.
    with caminho.open(encoding="utf-8-sig", errors="replace") as arquivo:
        for numero_linha, texto in enumerate(arquivo, 1):
            if portas == 2 and texto.strip().startswith("! Unmeasured parameters: S12 and S22."):
                sem_reverso = True
            if texto.lstrip().startswith(MARCA_AVG):
                from saga_medicao import contagem_avg
                n = contagem_avg(texto.lstrip()[len(MARCA_AVG):])
                if avg is not None and avg != n:
                    raise ValueError("Contagem AVG divergente no Touchstone.")
                avg = n
            if texto.lstrip().startswith(MARCA_AJUSTES):
                item = texto.lstrip()[len(MARCA_AJUSTES):].strip()
                if not item or (ajustes and ajustes != item):
                    raise ValueError("Metadados de processamento ausentes ou inconsistentes.")
                ajustes = item
            if texto.lstrip().startswith(MARCA_GATE):
                rotulo = texto.lstrip()[len(MARCA_GATE):].strip()
                if not rotulo or (gate and rotulo != gate):
                    raise ValueError(f"Linha {numero_linha}: identificação do Time Gate vazia ou divergente.")
                gate = rotulo
            linha = texto.partition("!")[0].strip()
            if not linha:
                continue
            try:
                if linha.startswith("["):
                    raise ValueError("Este leitor aceita Touchstone 1.x, sem seções entre colchetes.")
                if linha.startswith("#"):
                    if opcoes is None:
                        opcoes = _ler_opcoes(linha, portas)
                    continue
                if opcoes is None:
                    raise ValueError("O cabeçalho de opções (#) deve preceder os dados.")

                tokens = linha.split()
                valores = [_numero(token) for token in tokens]
                if not registro:
                    inicio = numero_linha
                    # Converta a unidade antes de arredondar para ponto flutuante.
                    valores[0] = float(Decimal(tokens[0].replace(",", ".")) * opcoes[0])
                    if not isfinite(valores[0]) or valores[0] < 0:
                        raise ValueError("Frequência inválida.")
                    if portas == 2 and len(valores) == 5 and pontos and valores[0] <= pontos[-1][0]:
                        raise ValueError("Dados de ruído no final do arquivo ainda não são suportados.")
                registro.extend(valores)
                if len(registro) > largura:
                    raise ValueError(f"Registro iniciado na linha {inicio} tem campos a mais.")
                if len(registro) == largura:
                    pontos.append(registro)
                    registro = []
            except ValueError as erro:
                raise ValueError(f"Linha {numero_linha}: {erro}") from erro

    if registro:
        raise ValueError(f"Linha {inicio}: registro Touchstone incompleto.")
    if not pontos:
        raise ValueError("Nenhum ponto Touchstone encontrado.")

    dados = np.asarray(pontos, dtype=float)
    primeiro, segundo = dados[:, 1::2], dados[:, 2::2]
    _, formato, impedancias = opcoes
    if formato == "ri":
        with np.errstate(over="ignore"):
            magnitude = np.hypot(primeiro, segundo)
        if not np.isfinite(magnitude).all():
            raise ValueError("Magnitude RI fora do intervalo numérico.")
        fase = np.degrees(np.arctan2(segundo, primeiro))
    else:
        magnitude = primeiro
        fase = segundo

    if formato == "db":
        magnitude_db = magnitude
    else:
        if (magnitude < 0).any():
            raise ValueError("Magnitude MA negativa.")
        # O piso finito conserva a convenção usada pelo plotter para amplitude zero.
        magnitude_db = 20 * np.log10(np.maximum(magnitude, 1e-300))

    colunas = {"freq_Hz": dados[:, 0]}
    for indice, parametro in enumerate(parametros):
        if sem_reverso and parametro in {"S12", "S22"}:
            continue
        colunas[f"{parametro}_dB"] = magnitude_db[:, indice]
        colunas[f"{parametro}_ang_deg"] = fase[:, indice]
    resultado = pd.DataFrame(colunas)
    resultado.attrs["formato_touchstone"] = formato.upper()
    resultado.attrs["impedancias_ohm"] = impedancias
    if gate:
        resultado.attrs["gate_saga"] = gate
    if avg is not None:
        resultado.attrs["media_lote"] = avg
    if ajustes:
        resultado.attrs["ajustes_saga"] = ajustes
    if sem_reverso:
        resultado.attrs["parametros_nao_medidos"] = ("S12", "S22")
    return resultado
