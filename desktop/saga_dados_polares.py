"""Importação de amostras angulares para os diagramas 2D e 3D."""

from decimal import Decimal
from pathlib import Path
import re
import unicodedata

import numpy as np
import pandas as pd


COLUNAS = ["freq", "fase", "angulo", "ganho"]
UNIDADES_HZ = {"hz": 1.0, "khz": 1e3, "mhz": 1e6, "ghz": 1e9}


def _chave(rotulo):
    texto = unicodedata.normalize("NFKD", str(rotulo).lower().replace("φ", "phi").replace("θ", "theta"))
    return re.sub(r"[^a-z0-9]", "", texto)


def _colunas_angulares(colunas):
    nomes = [_chave(c) for c in colunas]
    sem_graus = [nome.removesuffix("deg").removesuffix("graus").removesuffix("degrees") for nome in nomes]
    grupos = {
        "freq": [i for i, nome in enumerate(nomes) if re.fullmatch(r"(?:f|freq|frequency|frequencia)(?:[kmg]?hz)?", nome)],
        "fase": [i for i, nome in enumerate(sem_graus) if nome in {"phi", "fase", "phase", "az", "azimute", "azimuth", "azimut"}],
        "angulo": [i for i, nome in enumerate(sem_graus) if nome in {"theta", "angulo", "angle", "el", "elevacao", "elevation"}],
        "ganho": [i for i, nome in enumerate(nomes) if nome in {"db", "gaindb", "ganhodb", "gain", "ganho", "valordb"}
                  or re.fullmatch(r"g(?:aut|[abc])(?:filtrado|suav|med)?db", nome)
                  or nome.startswith(("dbgaintotal", "dbrealizedgain", "dbgain"))],
    }
    if any(len(papeis) > 1 for papeis in grupos.values()):
        raise ValueError("Há mais de uma coluna para o mesmo dado. Deixe uma coluna de frequência, dois ângulos e um ganho.")
    if all(grupos.values()):
        indices = [grupos[papel][0] for papel in COLUNAS]
    elif len(colunas) >= 4 and not any(grupos[papel] for papel in ("fase", "angulo")):
        # Compatibilidade com tabelas antigas que usam nomes genéricos.
        indices = [0, 1, 2, 3]
    else:
        raise ValueError("Informe frequência, φ e θ (ou azimute e elevação) e ganho em dB.")

    phi, theta = sem_graus[indices[1]], sem_graus[indices[2]]
    if phi.startswith("az") and theta in {"el", "elevacao", "elevation"}:
        modo = "az_elev"
    elif phi == "phi" and theta == "theta":
        modo = "theta_phi"
    elif phi.startswith("az") or theta in {"el", "elevacao", "elevation"}:
        raise ValueError("Use a dupla azimute/elevação ou a dupla φ/θ na mesma tabela.")
    else:
        modo = None
    return indices, modo


def _numeros(coluna):
    if pd.api.types.is_numeric_dtype(coluna) and not pd.api.types.is_bool_dtype(coluna):
        return coluna
    return pd.to_numeric(coluna.astype(str).str.strip().str.replace(",", ".", regex=False), errors="coerce")


def _frequencias(coluna):
    cabecalho = _chave(coluna.name)
    unidade = re.search(r"([kmg]?hz)$", cabecalho)
    fator = UNIDADES_HZ[unidade[1]] if unidade else 1.0
    frequencias = _numeros(coluna).astype(float)
    if fator != 1.0:
        # Multiplica antes do arredondamento binário, para casar MHz e GHz equivalentes.
        frequencias = frequencias.map(lambda valor: float(Decimal(str(valor)) * int(fator)))
    for indice in frequencias[frequencias.isna()].index:
        valor = str(coluna.loc[indice]).strip().lower().replace(",", ".")
        partes = re.fullmatch(r"([+]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)\s*([kmg]?hz)", valor)
        if partes:
            frequencias.loc[indice] = float(Decimal(partes[1]) * int(UNIDADES_HZ[partes[2]]))
    return frequencias


def _ler_tabela(caminho):
    """Lê XLSX, CSV de cortes do SAGA ou exportação angular nomeada do HFSS."""
    caminho = Path(caminho)
    if caminho.suffix.lower() == ".csv":
        try:
            with caminho.open(encoding="utf-8-sig") as arquivo:
                cabecalho = arquivo.readline().strip()
            if cabecalho.startswith("posicao,freq_Hz,az_A_deg,el_A_deg"):
                raise ValueError("Selecione um corte em Torre → Medições e diagrama 3D → Abrir CSV de pares.")
            if cabecalho.startswith("corte,nome,freq_Hz,fase_deg,angulo_deg,valor_dB,"):
                dados = pd.read_csv(caminho, encoding="utf-8-sig", float_precision="round_trip",
                                    keep_default_na=False, dtype={"nome": str})
            elif cabecalho == "freq_Hz,azimuth_deg,elevation_deg,ganho_dB,grandeza":
                dados = pd.read_csv(caminho, dtype={"grandeza": "category"}, float_precision="round_trip")
            else:
                dados = pd.read_csv(caminho, sep=None, engine="python", encoding="utf-8-sig")
        except UnicodeDecodeError:
            dados = pd.read_csv(caminho, sep=None, engine="python", encoding="cp1252")
    elif caminho.suffix.lower() == ".xlsx":
        dados = pd.read_excel(caminho)
    else:
        raise ValueError("Escolha um arquivo CSV ou XLSX de pontos angulares.")
    return dados


def _converter(dados):
    indices, modo = _colunas_angulares(dados.columns)
    if "coordenadas" in dados:
        tipos = {str(x).strip() for x in dados["coordenadas"].dropna() if str(x).strip()}
        if modo:
            tipos.add(modo)
        if len(tipos) > 1 or not tipos.issubset({"az_elev", "theta_phi"}):
            raise ValueError("O corte mistura sistemas de coordenadas ou usa um sistema desconhecido.")
        modo = next(iter(tipos), modo)
    resultado = pd.DataFrame({
        "freq": _frequencias(dados.iloc[:, indices[0]]),
        "fase": _numeros(dados.iloc[:, indices[1]]),
        "angulo": _numeros(dados.iloc[:, indices[2]]),
        "ganho": _numeros(dados.iloc[:, indices[3]]),
    })
    if resultado.empty:
        raise ValueError("O arquivo não contém amostras.")
    invalidos = ~np.isfinite(resultado.to_numpy(dtype=float)).all(axis=1) | (resultado["freq"] <= 0).to_numpy()
    if invalidos.any():
        primeira = np.flatnonzero(invalidos)[0] + 2
        raise ValueError(f"Linha {primeira}: a frequência deve ser positiva e os ângulos e o ganho devem ser numéricos.")
    if modo:
        resultado.attrs["coordenadas"] = modo
    if "grandeza" in dados:
        grandezas = set(dados["grandeza"].dropna().unique())
        if grandezas == {"S21_dB_relativo"}:
            resultado.attrs["grandeza"] = "S21_dB_relativo"
        elif "S21_dB_relativo" in grandezas:
            raise ValueError("Separe os pontos de S21 dos pontos de ganho.")
    return resultado


def ler_series_polares(caminho):
    """Um CSV do SAGA pode conter vários cortes com a mesma frequência e orientação."""
    dados = _ler_tabela(caminho)
    if not {"corte", "nome", "valor_dB"}.issubset(dados.columns):
        return [(None, _converter(dados))]
    partes = []
    if dados.empty or dados["corte"].isna().any():
        raise ValueError("CSV sem identificação dos cortes.")
    for numero, trecho in dados.groupby("corte", sort=False):
        nomes = trecho["nome"].unique()
        if len(nomes) != 1 or not str(numero).strip():
            raise ValueError("Identificação inconsistente de um corte.")
        partes.append((str(nomes[0]).strip() or f"Corte {numero}", _converter(trecho.reset_index(drop=True))))
    return partes


def ler_dados_polares(caminho):
    partes = ler_series_polares(caminho)
    if len(partes) != 1:
        raise ValueError("Abra este CSV em Polar e 3D para escolher entre os cortes.")
    return partes[0][1]


def eixo_de_varredura(df, escolha="Automático"):
    """Indica a coluna que varia sem permutar a tabela usada pelo diagrama 3D."""
    if escolha == "Azimute / φ":
        return "fase"
    if escolha == "Elevação / θ":
        return "angulo"
    if escolha != "Automático":
        raise ValueError("Eixo de varredura desconhecido.")
    if df["angulo"].nunique() == 1 and df["fase"].nunique() > 1:
        return "fase"
    if df.attrs.get("coordenadas") == "az_elev" and df["fase"].nunique() > 1:
        return "fase"
    return "angulo"


def preparar_corte(df, eixo, passo=None):
    """Devolve pontos observados, traçado e cobertura. Lacunas recebem NaN."""
    if eixo not in ("fase", "angulo") or df.empty:
        raise ValueError("Selecione um corte com amostras.")
    if passo is not None and (not np.isfinite(passo) or not .1 <= passo <= 360):
        raise ValueError("A resolução deve estar entre 0,1 e 360 graus.")
    ang = df[eixo].to_numpy(dtype=float)
    r = df["ganho"].to_numpy(dtype=float)
    if not np.isfinite(ang).all() or not np.isfinite(r).all():
        raise ValueError("Existem valores angulares inválidos.")
    circular = eixo == "fase" or df.attrs.get("coordenadas") not in ("az_elev", "theta_phi")
    if circular:
        ang = (ang + 180.) % 360. - 180.
    pontos = pd.Series(r, index=ang).groupby(level=0).mean()
    a, g = pontos.index.to_numpy(dtype=float), pontos.to_numpy(dtype=float)
    if len(a) == 1:
        return a, g, a.copy(), g.copy(), False
    if not circular and a[-1]-a[0] > 360:
        raise ValueError("Confira os ângulos do corte de elevação.")
    gaps = np.diff(np.r_[a, a[0]+360.]) if circular else np.diff(a)
    # Sem evidência de amostragem regular, não feche lacunas pela interpolação.
    tipico = float(np.sort(gaps)[(len(gaps)-1)//2])
    limite = 1.5 * tipico + 1e-8
    completa = bool(circular and len(a) >= 4 and np.max(gaps) <= limite)
    if circular and not completa:
        inicio = (int(np.argmax(gaps))+1) % len(a)
        aa = np.r_[a[inicio:], a[:inicio]+360.]
        gg = np.r_[g[inicio:], g[:inicio]]
    elif completa:
        aa, gg = np.r_[a, a[0]+360.], np.r_[g, g[0]]
    else:
        aa, gg = a, g
    xx, yy = [aa[0]], [gg[0]]
    for j in range(1, len(aa)):
        gap = aa[j]-aa[j-1]
        if gap > limite:
            xx.append(np.nan)
            yy.append(np.nan)
        elif passo is not None and gap > passo:
            amostras = np.arange(aa[j-1]+passo, aa[j], passo)
            xx.extend(amostras)
            yy.extend(np.interp(amostras, aa[j-1:j+1], gg[j-1:j+1]))
        xx.append(aa[j])
        yy.append(gg[j])
    return a, g, np.asarray(xx), np.asarray(yy), completa


def combinar_dados_polares(tabelas):
    modos = {tabela.attrs["coordenadas"] for tabela in tabelas if tabela.attrs.get("coordenadas")}
    if len(modos) > 1:
        raise ValueError("Separe os arquivos φ/θ e azimute/elevação em séries diferentes.")
    grandezas = {tabela.attrs.get("grandeza", "ganho") for tabela in tabelas}
    if len(grandezas) > 1:
        raise ValueError("Separe os pontos de S21 dos pontos de ganho em séries diferentes.")
    dados = pd.concat(tabelas, ignore_index=True)
    if modos:
        dados.attrs["coordenadas"] = modos.pop()
    if grandezas == {"S21_dB_relativo"}:
        dados.attrs["grandeza"] = "S21_dB_relativo"
    return dados
