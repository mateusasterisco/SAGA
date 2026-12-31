"""Importação de medições para a aba LiteVNA."""

import csv
from itertools import chain
from pathlib import Path
import re

import numpy as np
import pandas as pd

from saga_touchstone import ler_touchstone


_PARAMETROS = ("S11", "S21", "S12", "S22")
_PISO_DB = -6000.0
_CIENTIFICO = re.compile(r"[+-]?(?:\d+[.,]?\d*|[.,]\d+)[eE][+-]?\d+")


def _linhas_csv(leitor, offset):
    for linha in leitor:
        if linha and any(campo.strip() for campo in linha):
            yield offset + leitor.line_num, [campo.strip() for campo in linha]


def _numeros(linha, campos, separador):
    try:
        valores = [float(campo.replace(",", ".") if separador == ";" else campo) for campo in campos]
    except ValueError:
        raise ValueError(f"Linha {linha}: a medição contém um campo não numérico.") from None
    if not np.isfinite(valores).all():
        raise ValueError(f"Linha {linha}: a medição contém um valor não finito.")
    return valores


def _dados_csv(linhas, largura, indices, separador, metadados=()):
    pontos = []
    atributos = {}
    for numero, campos in linhas:
        if len(campos) != largura:
            raise ValueError(f"Linha {numero}: eram esperadas {largura} colunas, mas há {len(campos)}.")
        for indice, nome, prefixo, descricao in metadados:
            atual = campos[indice].removeprefix(prefixo).strip()
            if not atual or (nome in atributos and atual != atributos[nome]):
                raise ValueError(f"Linha {numero}: o {descricao} está ausente ou mudou.")
            atributos[nome] = atual
        pontos.append(_numeros(numero, [campos[i] for i in indices], separador))
    if not pontos:
        raise ValueError("O CSV não contém pontos de medição.")
    return np.array(pontos, dtype=float), atributos


def _csv_saga(cabecalho, linhas, separador):
    rotulos = [coluna.casefold() for coluna in cabecalho]
    if len(set(rotulos)) != len(rotulos):
        raise ValueError("O CSV contém nomes de coluna repetidos.")
    if "s11_relativo_db" in rotulos:
        raise ValueError("Abra o CSV de S11 relativo pela opção Reabrir da aba LiteVNA.")
    pares = {"DB": ("db", "ang_deg"), "MA": ("mag", "ang_deg"), "RI": ("real", "imag")}
    sufixos = {nome for par in pares.values() for nome in par}
    indices = [rotulos.index("freq_hz")]
    canais = {}
    for parametro in _PARAMETROS:
        prefixo = parametro.casefold() + "_"
        presentes = {sufixo for sufixo in sufixos if prefixo + sufixo in rotulos}
        if not presentes:
            continue
        formato = next((nome for nome, par in pares.items() if set(par) == presentes), None)
        if formato is None:
            raise ValueError(f"Use um par DB, MA ou RI completo para {parametro}.")
        canais[parametro] = formato
        indices.extend(rotulos.index(prefixo + sufixo) for sufixo in pares[formato])
    if not canais:
        raise ValueError("O CSV não contém parâmetros S completos.")
    referencias = [rotulo for rotulo in ("z0_1_ohm", "z0_2_ohm") if rotulo in rotulos]
    if referencias == ["z0_2_ohm"]:
        raise ValueError("Falta a impedância da primeira porta.")
    indices.extend(rotulos.index(rotulo) for rotulo in referencias)
    metadados = []
    if "perfil_saga" in rotulos:
        metadados.append((rotulos.index("perfil_saga"), "perfil_saga", "Perfil: ", "perfil de calibração"))
    if "avg_saga" in rotulos:
        metadados.append((rotulos.index("avg_saga"), "media_lote", "", "número de leituras"))
    if "ajustes_saga" in rotulos:
        metadados.append((rotulos.index("ajustes_saga"),"ajustes_saga","Ajustes: ","ajustes do traço"))
    if "gate_saga" in rotulos:
        metadados.append((rotulos.index("gate_saga"), "gate_saga", "Filtro: ", "filtro temporal"))
    dados, atributos = _dados_csv(linhas, len(rotulos), indices, separador, metadados)
    colunas = {"freq_Hz": dados[:, 0]}
    for i, (parametro, formato) in enumerate(canais.items()):
        valor, fase = dados[:, 1 + 2 * i:3 + 2 * i].T
        if formato == "RI":
            with np.errstate(over="ignore"):
                valor, fase = np.hypot(valor, fase), np.degrees(np.arctan2(fase, valor))
        if formato != "DB":
            if np.any(valor < 0) or not np.isfinite(valor).all():
                raise ValueError(f"Magnitude inválida para {parametro}.")
            valor = 20 * np.log10(np.maximum(valor, 1e-300))
        colunas[parametro + "_dB"] = valor
        colunas[parametro + "_ang_deg"] = fase
    resultado = pd.DataFrame(colunas)
    if referencias:
        impedancias = dados[:, -len(referencias):]
        if np.any(impedancias <= 0) or np.any(impedancias != impedancias[0]):
            raise ValueError("As impedâncias de referência devem ser positivas e constantes.")
        resultado.attrs["impedancias_ohm"] = tuple(map(float, impedancias[0]))
    if "media_lote" in atributos:
        from saga_medicao import contagem_avg
        atributos["media_lote"] = contagem_avg(atributos["media_lote"])
    resultado.attrs.update(atributos)
    formatos = "/".join(dict.fromkeys(canais.values()))
    resultado.attrs["formato_arquivo"] = "CSV · " + ("mag. (dB) e fase (°)" if formatos == "DB" else formatos)
    return resultado


def _csv_nanovna_app(linhas):
    dados, _ = _dados_csv(linhas, 9, range(9), ";")
    real, imag = dados[:, 1::2], dados[:, 2::2]
    with np.errstate(over="ignore"):
        magnitude = np.hypot(real, imag)
    if not np.isfinite(magnitude).all():
        raise ValueError("A magnitude de um parâmetro S está fora do intervalo numérico.")
    colunas = {"freq_Hz": dados[:, 0]}
    for indice, parametro in enumerate(_PARAMETROS):
        colunas[f"{parametro}_dB"] = 20 * np.log10(np.maximum(magnitude[:, indice], 1e-300))
        colunas[f"{parametro}_ang_deg"] = np.degrees(np.arctan2(imag[:, indice], real[:, indice]))
    resultado = pd.DataFrame(colunas)
    resultado.attrs["formato_arquivo"] = "CSV do NanoVNA-App · RI"
    return resultado


def _abrir_csv(caminho):
    try:
        with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
            for inicio, primeira in enumerate(arquivo):
                if primeira.strip():
                    break
            else:
                raise ValueError("O CSV está vazio.")
            separador = ";" if ";" in primeira else ","
            leitor = csv.reader(chain((primeira,), arquivo), delimiter=separador, skipinitialspace=True, strict=True)
            linhas = _linhas_csv(leitor, inicio)
            primeira_linha = next(linhas, None)
            if primeira_linha is None:
                raise ValueError("O CSV não contém pontos de medição.")
            numero, campos = primeira_linha
            if "freq_hz" in (campo.casefold() for campo in campos):
                return _csv_saga(campos, linhas, separador), False
            # Assinatura do exportador legado: Hz integral e quatro pares em notação científica.
            if (
                separador == ";" and len(campos) == 9 and re.fullmatch(r"[+-]?\d+", campos[0])
                and all(_CIENTIFICO.fullmatch(campo) for campo in campos[1:])
            ):
                return _csv_nanovna_app(chain(((numero, campos),), linhas)), True
    except (csv.Error, UnicodeError) as erro:
        raise ValueError(f"Não foi possível ler o CSV: {erro}.") from erro
    raise ValueError("Formato CSV desconhecido. Abra um CSV exportado pelo SAGA ou pelo NanoVNA-App.")


def _descricao_touchstone(caminho):
    with caminho.open(encoding="utf-8-sig", errors="replace") as arquivo:
        for linha in arquivo:
            linha = linha.strip()
            if not linha:
                continue
            if linha.startswith("!"):
                return linha[1:].strip()
            break
    return ""


def _remover_reversos_vazios(dados):
    ausentes = []
    for parametro in ("S12", "S22"):
        db, fase = f"{parametro}_dB", f"{parametro}_ang_deg"
        if db in dados and (dados[db] == _PISO_DB).all() and (dados[fase] == 0).all():
            dados.drop(columns=[db, fase], inplace=True)
            ausentes.append(parametro)
    if ausentes:
        dados.attrs["parametros_nao_medidos"] = tuple(ausentes)


def abrir_medicao(caminho):
    """Retorna frequência em Hz e parâmetros S em dB e graus para prévia."""
    caminho = Path(caminho)
    extensao = caminho.suffix.lower()
    descricao = ""
    if extensao == ".csv":
        dados, legado = _abrir_csv(caminho)
    elif extensao in {".s1p", ".s2p"}:
        dados = ler_touchstone(caminho)
        formato = dados.attrs["formato_touchstone"]
        descricao = _descricao_touchstone(caminho)
        if "calibrated saga |" in descricao.casefold() or "saga: sol" in descricao.casefold() or "usb 3" in descricao.casefold():
            dados.attrs["perfil_saga"] = descricao
        legado = descricao.casefold().startswith("nanovna-app") and formato in {"RI", "MA"}
        dados.attrs["formato_arquivo"] = f"Touchstone {extensao[1:].upper()} · {formato}"
    else:
        raise ValueError("Selecione um arquivo CSV, S1P ou S2P.")

    if descricao.upper().startswith("SAGA | SIMULACAO") or str(dados.attrs.get("perfil_saga","")).upper().startswith(("SIMULAÇÃO","SIMULACAO")):
        dados.attrs["simulacao_saga"] = True
        dados.attrs.setdefault("perfil_saga","SIMULAÇÃO")
    if (dados["freq_Hz"] < 0).any():
        raise ValueError("O arquivo contém frequências negativas.")
    positivos = dados["freq_Hz"] > 0
    descartados = int((~positivos).sum())
    dados = dados.loc[positivos].sort_values("freq_Hz", kind="stable", ignore_index=True)
    if dados.empty:
        raise ValueError("O arquivo não contém pontos com frequência positiva.")
    if legado:
        _remover_reversos_vazios(dados)
    dados.attrs.update(nome_arquivo=caminho.name, caminho_local=str(caminho.resolve()), descricao_origem=descricao,
                       pontos_zero_descartados=descartados)
    return dados
