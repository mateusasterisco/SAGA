"""Comparação de S11 com uma varredura de referência do cabo aberto."""

import csv
from pathlib import Path

import numpy as np
import pandas as pd

from saga_alinhamento import alinhar_por_frequencia
from saga_medicao import _escrita_atomica


_FREQ = "freq_Hz"
_DB = "S11_dB"
_FASE = "S11_ang_deg"
_DB_MED = "S11_medicao_dB"
_DB_REF = "S11_referencia_dB"
_FASE_MED = "S11_medicao_ang_deg"
_FASE_REF = "S11_referencia_ang_deg"
_FASE_REL = "S11_relativo_ang_deg"
_DB_REL = "S11_relativo_dB"
# Os exportadores legado e atual usam -1000 dB e -6000 dB para módulo nulo.
_LIMIAR_ZERO_DB = -1000.0
_PISO_ZERO_DB = -6000.0


def _numeros(dados, coluna, papel):
    valores = dados[coluna]
    valores = pd.to_numeric(valores, errors="coerce")
    if np.iscomplexobj(valores) or pd.api.types.is_bool_dtype(valores):
        raise ValueError(f"{papel}: a coluna {coluna} deve conter valores reais.")
    numeros = valores.to_numpy(dtype=float, na_value=np.nan)
    if not np.isfinite(numeros).all():
        raise ValueError(f"{papel}: a coluna {coluna} deve conter apenas valores numéricos e finitos.")
    return pd.Series(numeros, index=valores.index)


def _validar_entrada(dados, papel):
    if not isinstance(dados, pd.DataFrame) or dados.empty or not {_FREQ, _DB}.issubset(dados):
        raise ValueError(f"{papel}: abra uma medição com frequência em Hz e S11 em dB.")
    if not dados.columns.is_unique:
        raise ValueError(f"{papel}: há nomes de coluna repetidos.")
    if dados.attrs.get("normalizacao_s11") or _DB_REL in dados:
        raise ValueError(f"{papel}: use uma medição original de S11.")


def normalizar_s11(medicao, referencia, *, nome_medicao="", nome_referencia=""):
    """Divide S11 pela referência na mesma frequência, sem interpolação."""
    _validar_entrada(medicao, "Medição")
    _validar_entrada(referencia, "Referência")
    z_med = medicao.attrs.get("impedancias_ohm")
    z_ref = referencia.attrs.get("impedancias_ohm")
    if z_med and z_ref and z_med[0] != z_ref[0]:
        raise ValueError("A medição e a referência têm impedâncias de referência diferentes.")

    freq_med = _numeros(medicao, _FREQ, "Medição")
    freq_ref = _numeros(referencia, _FREQ, "Referência")
    curvas = {
        _DB_MED: (freq_med, _numeros(medicao, _DB, "Medição")),
        _DB_REF: (freq_ref, _numeros(referencia, _DB, "Referência")),
    }
    tem_fase = _FASE in medicao and _FASE in referencia
    if tem_fase:
        curvas[_FASE_MED] = (freq_med, _numeros(medicao, _FASE, "Medição"))
        curvas[_FASE_REF] = (freq_ref, _numeros(referencia, _FASE, "Referência"))
    alinhados = alinhar_por_frequencia(curvas)

    if alinhados[_DB_REF].le(_LIMIAR_ZERO_DB).any():
        raise ValueError("A referência tem S11 nulo na faixa em comum. Meça o cabo com a ponta em aberto.")
    medicao_nula = alinhados[_DB_MED].le(_LIMIAR_ZERO_DB)
    with np.errstate(over="ignore", invalid="ignore"):
        magnitude = (alinhados[_DB_MED] - alinhados[_DB_REF]).mask(medicao_nula, _PISO_ZERO_DB)
    if not np.isfinite(magnitude).all():
        raise ValueError("A normalização produziu um valor de magnitude fora do limite numérico.")
    resultado = alinhados[[_FREQ]].assign(S11_dB=magnitude)
    if tem_fase:
        fase_med = alinhados[_FASE_MED] % 360
        fase_ref = alinhados[_FASE_REF] % 360
        resultado[_FASE] = ((fase_med - fase_ref + 180) % 360 - 180).mask(medicao_nula)
    for coluna in curvas:
        resultado[coluna] = alinhados[coluna]
    resultado.attrs.update(
        normalizacao_s11=True,
        arquivos_origem=tuple(str(d.attrs["caminho_local"]) for d in (medicao,referencia) if d.attrs.get("caminho_local")),
        formato_arquivo="CSV · S11 relativo",
        nome_medicao=str(nome_medicao),
        nome_referencia=str(nome_referencia),
        pontos_medicao=len(medicao),
        pontos_referencia=len(referencia),
        pontos_comuns=len(resultado),
    )
    return resultado


def salvar_normalizacao_csv(dados, caminho):
    """Grava o resultado relativo e as duas curvas de origem em CSV."""
    if not dados.attrs.get("normalizacao_s11"):
        raise ValueError("Calcule uma normalização de S11 antes de salvar.")
    from saga_medicao import proteger_fontes
    destino = Path(caminho)
    proteger_fontes(dados, destino)
    if destino.suffix.lower() != ".csv":
        raise ValueError("Selecione um arquivo com a extensão .csv.")

    colunas = [_FREQ, _DB, _DB_MED, _DB_REF]
    if _FASE in dados:
        colunas.extend([_FASE, _FASE_MED, _FASE_REF])
    exportado = dados[colunas].rename(columns={_DB: _DB_REL, _FASE: _FASE_REL})
    # Os rótulos fixos também evitam que nomes de arquivo sejam lidos como fórmulas.
    exportado["origem_medicao"] = "Medição: " + dados.attrs.get("nome_medicao", "")
    exportado["origem_referencia"] = "Referência: " + dados.attrs.get("nome_referencia", "")
    exportado["pontos_medicao"] = dados.attrs.get("pontos_medicao", len(dados))
    exportado["pontos_referencia"] = dados.attrs.get("pontos_referencia", len(dados))
    with _escrita_atomica(destino, encoding="utf-8-sig") as arquivo:
        exportado.to_csv(arquivo, index=False, float_format="%.17g", lineterminator="\n")


def _metadado_unico(dados, coluna, padrao):
    if coluna not in dados:
        return padrao
    valores = dados[coluna].unique()
    if len(valores) != 1 or pd.isna(valores[0]):
        raise ValueError(f"O CSV relativo tem metadados inconsistentes em {coluna}.")
    return valores[0]


def reabrir_normalizacao_csv(caminho):
    """Reabre um CSV relativo do SAGA ou retorna None para outro formato."""
    caminho = Path(caminho)
    if caminho.suffix.lower() != ".csv":
        return None
    with caminho.open(encoding="utf-8-sig", errors="replace", newline="") as arquivo:
        cabecalho = next(csv.reader(arquivo), ())
    if _DB_REL not in cabecalho:
        return None

    obrigatorias = {_FREQ, _DB_REL, _DB_MED, _DB_REF}
    colunas_fase = {_FASE_REL, _FASE_MED, _FASE_REF}
    tem_fase = colunas_fase.issubset(cabecalho)
    if (not obrigatorias.issubset(cabecalho) or len(set(cabecalho)) != len(cabecalho)
            or (colunas_fase.intersection(cabecalho) and not tem_fase)):
        raise ValueError("O cabeçalho do CSV relativo está incompleto ou tem colunas repetidas.")
    dados = pd.read_csv(caminho, encoding="utf-8-sig", float_precision="round_trip")
    if dados.empty:
        raise ValueError("O CSV relativo está vazio.")

    medicao = dados[[_FREQ, _DB_MED]].rename(columns={_DB_MED: _DB})
    referencia = dados[[_FREQ, _DB_REF]].rename(columns={_DB_REF: _DB})
    if tem_fase:
        medicao[_FASE] = dados[_FASE_MED]
        referencia[_FASE] = dados[_FASE_REF]
    nome_med = str(_metadado_unico(dados, "origem_medicao", "")).removeprefix("Medição: ")
    nome_ref = str(_metadado_unico(dados, "origem_referencia", "")).removeprefix("Referência: ")
    resultado = normalizar_s11(medicao, referencia, nome_medicao=nome_med, nome_referencia=nome_ref)
    dados = dados.sort_values(_FREQ)
    relativas = {_DB_REL: _DB, _FASE_REL: _FASE} if tem_fase else {_DB_REL: _DB}
    for coluna, canonica in relativas.items():
        valores = pd.to_numeric(dados[coluna], errors="coerce")
        if ((dados[coluna].notna() & valores.isna()).any()
                or not np.allclose(valores, resultado[canonica], rtol=0, atol=1e-9, equal_nan=True)):
            raise ValueError(f"O CSV relativo contém valores inconsistentes em {coluna}.")
    for campo in ("pontos_medicao", "pontos_referencia"):
        valor = pd.to_numeric(_metadado_unico(dados, campo, len(resultado)), errors="coerce")
        if not np.isfinite(valor) or valor < len(resultado) or valor != int(valor):
            raise ValueError(f"O CSV relativo tem uma contagem inválida em {campo}.")
        resultado.attrs[campo] = int(valor)
    resultado.attrs["caminho_local"] = str(Path(caminho).resolve())
    return resultado
