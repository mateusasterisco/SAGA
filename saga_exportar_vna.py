"""Reexportação de traços complexos do SAGA, preservando canais e impedâncias."""

from pathlib import Path

import numpy as np

from saga_analise_rf import CANAIS, fasor
from saga_medicao import _DB_ZERO, _escrita_atomica
from saga_normalizacao import salvar_normalizacao_csv
from saga_touchstone import MARCA_GATE, MARCA_AJUSTES, MARCA_AVG
from saga_medicao import contagem_avg


def _referencias(dados):
    try:
        valores = tuple(float(z) for z in dados.attrs.get("impedancias_ohm", (50.0,)))
    except (ValueError, TypeError, OverflowError):
        raise ValueError("Confira as impedâncias de referência da medição.") from None
    if len(valores) not in (1, 2) or not np.isfinite(valores).all() or min(valores) <= 0:
        raise ValueError("Use uma ou duas impedâncias de referência finitas e positivas.")
    return valores


def _selecionar(dados, extensao):
    if dados is None or dados.empty or "freq_Hz" not in dados or not dados.columns.is_unique:
        raise ValueError("Abra uma medição com frequência e parâmetros S antes de salvar.")
    ausentes = dados.attrs.get("parametros_nao_medidos", ())
    canais = []
    colunas = ["freq_Hz"]
    for canal in ("S11",) if extensao == ".s1p" else CANAIS:
        if canal in ausentes:
            continue
        db, fase = canal + "_dB", canal + "_ang_deg"
        if (db in dados) != (fase in dados):
            raise ValueError(f"{canal} precisa de magnitude e fase para exportação.")
        if db in dados:
            canais.append(canal)
            colunas.extend((db, fase))
    if extensao == ".s1p" and "S11" not in canais:
        raise ValueError("O formato S1P exige uma medição de S11.")
    if extensao == ".s2p":
        if "S11" not in canais or "S21" not in canais:
            raise ValueError("O S2P exige S11 e S21. Salve o canal disponível em CSV.")
        if ("S12" in canais) != ("S22" in canais):
            raise ValueError("O S2P precisa do par reverso completo. O CSV preserva os canais disponíveis.")
    if not canais:
        raise ValueError("A medição precisa de pelo menos um parâmetro S.")
    tabela = dados[colunas].astype(float).sort_values("freq_Hz", kind="stable")
    if not np.isfinite(tabela.to_numpy()).all():
        raise ValueError("A exportação exige valores de frequência, magnitude e fase finitos.")
    if (tabela["freq_Hz"] < 0).any() or tabela["freq_Hz"].duplicated().any():
        raise ValueError("As frequências devem ser não negativas e sem repetição.")
    return tabela, canais


def _pares(tabela, canal, formato):
    if formato == "DB":
        return tabela[canal + "_dB"], tabela[canal + "_ang_deg"]
    s = fasor(tabela, canal)
    if not np.isfinite(s).all():
        raise ValueError(f"A magnitude de {canal} excede a faixa do formato {formato}.")
    if formato == "RI":
        return s.real, s.imag
    return np.abs(s), tabela[canal + "_ang_deg"]


def _salvar_csv(dados, caminho, tabela, canais, formato, impedancias):
    saida = tabela[["freq_Hz"]].copy()
    nomes = {"DB": ("dB", "ang_deg"), "MA": ("mag", "ang_deg"), "RI": ("real", "imag")}
    for canal in canais:
        for sufixo, valores in zip(nomes[formato], _pares(tabela, canal, formato)):
            saida[f"{canal}_{sufixo}"] = valores
    if "impedancias_ohm" in dados.attrs:
        for numero, valor in enumerate(impedancias, start=1):
            saida[f"Z0_{numero}_ohm"] = valor
    perfil = str(dados.attrs.get("perfil_saga") or "")
    if dados.attrs.get("simulacao_saga") and not perfil.upper().startswith(("SIMULAÇÃO", "SIMULACAO")):
        perfil = ("SIMULAÇÃO " + perfil).strip()
    if perfil:
        saida["perfil_saga"] = "Perfil: " + perfil
    if dados.attrs.get("gate_saga"):
        saida["gate_saga"] = "Filtro: " + str(dados.attrs["gate_saga"])
    n = contagem_avg(dados.attrs.get("media_lote", 1))
    if n > 1:
        saida["avg_saga"] = n
    if dados.attrs.get("ajustes_saga"):
        saida["ajustes_saga"] = "Ajustes: " + str(dados.attrs["ajustes_saga"])
    with _escrita_atomica(caminho, encoding="utf-8-sig") as arquivo:
        saida.to_csv(arquivo, index=False, float_format="%.17g", lineterminator="\n")


def exportar_dados(dados, caminho, formato="DB"):
    """Salva CSV ou Touchstone 1.x em DB, MA ou RI com troca atômica."""
    from saga_medicao import proteger_fontes
    caminho = Path(caminho)
    proteger_fontes(dados,caminho)
    extensao = caminho.suffix.lower()
    formato = str(formato).strip().upper()
    if extensao not in (".csv", ".s1p", ".s2p") or formato not in ("DB", "MA", "RI"):
        raise ValueError("Escolha CSV ou Touchstone S1P/S2P em DB, MA ou RI.")
    if dados is not None and dados.attrs.get("normalizacao_s11"):
        if extensao != ".csv":
            raise ValueError("O S11 relativo deve ser salvo em CSV com a referência de cabo aberto.")
        salvar_normalizacao_csv(dados, caminho)
        return
    tabela, canais = _selecionar(dados, extensao)
    impedancias = _referencias(dados)
    if extensao == ".csv":
        _salvar_csv(dados, caminho, tabela, canais, formato, impedancias)
        return

    colunas = [tabela["freq_Hz"]]
    for canal in canais:
        colunas.extend(_pares(tabela, canal, formato))
    sem_reverso = extensao == ".s2p" and "S12" not in canais
    if sem_reverso:
        zero = _DB_ZERO if formato == "DB" else 0.0
        colunas.extend((np.full(len(tabela), zero), np.zeros(len(tabela))) * 2)
    if extensao == ".s1p" or len(set(impedancias)) == 1:
        impedancias = impedancias[:1]
    referencia = " ".join(f"{z:.17g}" for z in impedancias)
    origem = dados.attrs.get("descricao_origem") or dados.attrs.get("nome_arquivo") or "SAGA"
    if dados.attrs.get("simulacao_saga") or str(dados.attrs.get("perfil_saga","")).upper().startswith(("SIMULAÇÃO", "SIMULACAO")):
        origem = f"SIMULACAO | {dados.attrs.get('perfil_saga','')} | {origem}"
    elif dados.attrs.get("perfil_saga"):
        origem = f"Calibrated SAGA | {dados.attrs['perfil_saga']} | {origem}"
    origem = " ".join(str(origem).split()).encode("ascii", "replace").decode("ascii")
    with _escrita_atomica(caminho, encoding="ascii") as arquivo:
        arquivo.write(f"! SAGA | {origem}\n")
        n = contagem_avg(dados.attrs.get("media_lote", 1))
        if n > 1:
            arquivo.write(MARCA_AVG + str(n) + "\n")
        ajustes = " ".join(str(dados.attrs.get("ajustes_saga") or "").split())
        if ajustes:
            arquivo.write(MARCA_AJUSTES + ajustes.encode("ascii","replace").decode("ascii") + "\n")
        gate = " ".join(str(dados.attrs.get("gate_saga") or "").split())
        # Um S1P contém só S11, que continua original se o filtro foi aplicado em S21.
        if extensao == ".s1p":
            gate = " / ".join(item for item in gate.split(" / ") if not item.startswith("Time Gate S21 "))
        if gate:
            arquivo.write(MARCA_GATE + gate.encode("ascii", "replace").decode("ascii") + "\n")
        if sem_reverso:
            arquivo.write("! Unmeasured parameters: S12 and S22. Placeholder: zero magnitude.\n")
        arquivo.write(f"# Hz S {formato} R {referencia}\n")
        np.savetxt(arquivo, np.column_stack(colunas), fmt="%.17g")
