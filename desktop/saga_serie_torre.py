"""Consolida ensaios de duas torres para o Plot Polar 3D do SAGA."""

import csv
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from saga_touchstone import ler_touchstone


def _numero(valor, limite):
    if type(valor) not in (int, float) or not -limite <= valor <= limite:
        raise ValueError(f"Ângulo inválido ou fora da faixa de ±{limite}°.")
    return float(valor)


def _posicao(reg, torre, simulado=False):
    """Exige ambos os azimutes e duas leituras de elevação em cada torre."""
    if reg.get("conferencia") != "Dentro da tolerância" or reg.get("observacao"):
        return None
    inicio, final = reg["inicio"], reg["final"]
    for etapa in (inicio, final):
        if (etapa.get("fonte") == "SIMULACAO") != simulado:
            return None
        for k in "AB":
            if (etapa["ajustes"][k].get("az_manual_deg") is None
                    or etapa[k].get("elevacao_deg") is None or etapa[k].get("estavel") is False):
                return None
    tol = _numero(inicio["tolerancia_deg"], 90)
    if (tol <= 0 or final["tolerancia_deg"] != tol or inicio["ajustes"] != final["ajustes"]
            or inicio.get("fonte") != final.get("fonte")):
        raise ValueError("Confira a tolerância, os ajustes e a origem dos sensores no início e no fim.")

    fixa = "A" if torre == "B" else "B"
    az = {k: _numero(inicio["ajustes"][k]["az_manual_deg"], 360) for k in "AB"}
    el = {}
    for k in "AB":
        el[k] = tuple(_numero(etapa[k]["elevacao_deg"], 90) for etapa in (inicio, final))
        if abs(el[k][0] - el[k][1]) > tol:
            raise ValueError(f"Elevação da torre {k} mudou durante a medição.")
    # O pino é só referência. O ângulo da amostra é a média das leituras reais.
    return az[torre], sum(el[torre])/2, az[fixa], el[fixa], tol


def _curva(pasta, gate):
    with (pasta / "original.csv").open(encoding="utf-8-sig", newline="") as arquivo:
        dados = csv.DictReader(arquivo)
        if not {"freq_Hz", "S21_dB"}.issubset(dados.fieldnames or []):
            raise ValueError("O CSV original precisa de freq_Hz e S21_dB.")
        frequencias, valores = [], []
        for linha in dados:
            f, db = float(linha["freq_Hz"]), float(linha["S21_dB"])
            if (not math.isfinite(f) or not math.isfinite(db)
                    or f <= (frequencias[-1] if frequencias else 0) or linha.get("gate_saga")):
                raise ValueError("Revise a grade de frequências e o S21 sem filtro em original.csv.")
            frequencias.append(f)
            valores.append(db)
    if not frequencias:
        raise ValueError("O CSV original não tem dados.")
    if gate:
        filtrada = ler_touchstone(pasta / "com_gate.s2p")
        rotulo = " ".join(gate.split()).encode("ascii", "replace").decode("ascii")
        if filtrada.attrs.get("gate_saga") != rotulo:
            raise ValueError("A janela de com_gate.s2p difere da informada em ensaio.json.")
        if filtrada["freq_Hz"].tolist() != frequencias:
            raise ValueError("A grade de com_gate.s2p difere da medição original.")
        valores = filtrada["S21_dB"].tolist()
        if not all(map(math.isfinite, valores)):
            raise ValueError("Há valores de S21 filtrado inválidos.")
    return frequencias, valores


def _publicar(temporario, nome):
    """Cada tentativa publica o arquivo completo ou falha sem alterar o anterior."""
    indice = 1
    while True:
        sufixo = "" if indice == 1 else f"_{indice}"
        destino = temporario.with_name(f"{nome}{sufixo}.csv")
        try:
            if os.name == "nt":
                # No Windows, rename falha se o destino já existe.
                os.rename(temporario, destino)
            else:
                os.link(temporario, destino)
            return destino
        except FileExistsError:
            indice += 1


def gerar_indice(pasta, torre="B", com_gate=False, *, simulado=False):
    """Lê as subpastas imediatas e devolve (caminho, posições, ignorados).

    Apenas S21 relativo. Para a série sem filtro, a eventual janela opcional
    de cada ensaio não altera os dados de original.csv.
    """
    if torre not in ("A", "B") or not isinstance(com_gate, bool):
        raise ValueError("Escolha a torre A ou B e indique se deseja o Time Gate.")
    pasta = Path(pasta)
    fixa = "A" if torre == "B" else "B"
    grade = perfil = janela = None
    posicoes = {}
    ignorados = 0
    temporario = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=pasta,
                                prefix=".saga-3d-", suffix=".tmp", delete=False) as arquivo:
            temporario = Path(arquivo.name)
            saida = csv.writer(arquivo, lineterminator="\n")
            saida.writerow(("freq_Hz", "azimuth_deg", "elevation_deg", "ganho_dB", "grandeza"))
            for registro in sorted(pasta.glob("*/ensaio.json")):
                sub = registro.parent
                try:
                    reg = json.loads(registro.read_text(encoding="utf-8-sig"))
                    ponto = _posicao(reg, torre, simulado)
                    if ponto is None:
                        ignorados += 1
                        continue
                    az, el, az_fixo, els_fixos, tol = ponto
                    if not posicoes:
                        origem_az = az_fixo
                        az_min = az_max = 0.
                        el_min, el_max = els_fixos
                        limite = tol
                    # Desembrulhar em torno do primeiro azimute aceita 359,9° e 0,1°.
                    desvio = (az_fixo - origem_az + 180) % 360 - 180
                    az_min, az_max = min(az_min, desvio), max(az_max, desvio)
                    el_min, el_max = min(el_min, *els_fixos), max(el_max, *els_fixos)
                    limite = min(limite, tol)
                    if max(az_max - az_min, el_max - el_min) > limite + 1e-9:
                        raise ValueError(f"A torre fixa {fixa} variou mais de {limite:g}°. Separe as séries.")

                    # No polo todos os azimutes apontam na mesma direção.
                    chave = (0 if abs(el) == 90 else round(az % 360, 8) % 360, round(el, 8))
                    if chave in posicoes:
                        raise ValueError(f"Direção duplicada ({az:g}°, {el:g}°) com {posicoes[chave]}. "
                                         "Mantenha uma medição por direção. 0° e 360° coincidem.")
                    atual = reg["perfil"], reg.get("origem")
                    if not atual[0] or (perfil is not None and perfil != atual):
                        raise ValueError("Separe as medições por perfil de calibração e origem do VNA.")
                    perfil = atual
                    gate = reg.get("gate") if com_gate else ""
                    if com_gate and (not isinstance(gate, str) or not any(
                            item.startswith("Time Gate S21 ") for item in gate.split(" / "))):
                        raise ValueError("Esta medição não tem Time Gate de S21. Use os originais ou separe a série.")
                    if janela is not None and janela != gate:
                        raise ValueError("Separe as medições com janelas de Time Gate diferentes.")
                    janela = gate
                    frequencias, valores = _curva(sub, gate)
                    if grade is not None and grade != frequencias:
                        raise ValueError("A grade de frequências difere das outras posições.")
                    grade = frequencias
                    saida.writerows((f, az, el, db, "S21_dB_relativo") for f, db in zip(grade, valores))
                    posicoes[chave] = sub.name
                except (KeyError, TypeError, AttributeError, csv.Error, OverflowError, ValueError) as exc:
                    raise ValueError(f"Confira {sub.name}. {exc}") from exc
            if not posicoes:
                raise ValueError("Nenhuma posição válida. Selecione a pasta pai dos ensaios conferidos "
                                 "com azimute manual e elevação das duas torres.")
        nome = ("SIMULACAO_" if simulado else "") + f"amostras_3d_torre_{torre}" + ("_gate" if com_gate else "")
        return _publicar(temporario, nome), len(posicoes), ignorados
    finally:
        if temporario is not None:
            temporario.unlink(missing_ok=True)
