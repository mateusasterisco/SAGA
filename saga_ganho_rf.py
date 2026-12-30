"""Leitura, cruzamento e filtros usados pelas três páginas de ganho do SAGA."""
from decimal import Decimal
from pathlib import Path
import re

import numpy as np
import pandas as pd

from saga_alinhamento import alinhar_por_frequencia
from saga_reabrir import abrir_medicao


AVISO = "Apenas frequências comuns. Use Hz, kHz, MHz ou GHz nos títulos. Sem unidade, o SAGA usa Hz."
_FREQ = re.compile(r"(?:freq(?:u[eê]ncia|uency)?|f)[\s_.()\[\]/-]*(?:[kmg]?hz[\s.)\]]*)?", re.I)


def numero(texto, nome):
    try:
        x = float(str(texto).strip().replace(",", "."))
    except (ValueError, TypeError, OverflowError):
        x = np.nan
    if not np.isfinite(x):
        raise ValueError(f"Informe um valor finito para {nome}.")
    return x


def _inteiro(texto, nome):
    n = numero(texto, nome)
    if n < 1 or not n.is_integer():
        raise ValueError(f"Informe um inteiro positivo para {nome}.")
    return int(n)


def abrir(caminho, leitor):
    ext = Path(caminho).suffix.lower()
    if ext in (".s1p", ".s2p"):
        return abrir_medicao(caminho)
    if ext in (".npz", ".json"):
        from saga_lote_vna import abrir_serie
        return abrir_serie(caminho)
    if ext == ".csv":
        # Mantenha todas as colunas adicionais das planilhas livres. Reconheça
        # também arquivos de medição em pares MA/RI ou do NanoVNA-App.
        try:
            original = leitor(caminho)
        except (ValueError, UnicodeError):
            return abrir_medicao(caminho)
        nomes = {str(c).lower() for c in original.columns}
        if any(c.endswith(("_real", "_mag")) for c in nomes) or any(";" in c for c in nomes):
            try:
                convertido = abrir_medicao(caminho)
            except ValueError:
                return original
            if "freq_hz" not in nomes:
                return convertido
            # Uma tabela com colunas próprias de ganho pode ter também RI/MA.
            # Associe pelo eixo numérico em vez de pressupor a ordem do CSV.
            eixo = next(c for c in original if str(c).lower() == "freq_hz")
            if len(original) == len(convertido) and convertido["freq_Hz"].is_unique:
                for coluna in convertido:
                    if coluna != "freq_Hz" and coluna not in original:
                        original[coluna] = original[eixo].map(convertido.set_index("freq_Hz")[coluna])
                original.attrs.update(convertido.attrs)
                return original
            return convertido
        return original
    return leitor(caminho)


def preencher(combo, opcoes, coluna=None):
    combo["values"] = opcoes
    if combo.get() not in opcoes:
        combo.set("")
    if coluna and not combo.get():
        candidatos = [v for v in opcoes if v.endswith("] " + coluna)]
        if len(candidatos) == 1:
            combo.set(candidatos[0])


def _selecao(texto):
    achou = re.fullmatch(r"\[(\d+)\] (.+)", texto or "")
    return (int(achou[1])-1, achou[2]) if achou else (None, None)


def _coluna(df, nome):
    op = [c for c in df if str(c).strip() == nome.strip()]
    if len(op) != 1:
        raise ValueError(f"Coluna ausente ou duplicada na planilha ({nome}).")
    return op[0]


def _hertz(s, nome):
    unidade = re.search(r"(?i)([kmg]?)hz\b", str(nome))
    mult = {"k": 10**3, "m": 10**6, "g": 10**9, "": 1}[unidade[1].lower() if unidade else ""]
    valores = pd.to_numeric(s, errors="coerce")
    if mult == 1:
        return valores
    # Evite perder pontos exatos por representação binária de GHz/MHz/kHz.
    return valores.map(lambda v: float(Decimal(str(v))*mult) if pd.notna(v) else np.nan)


def serie(arquivos, selecao, freq_manual="", papel="série"):
    """Cada valor usa exclusivamente a frequência de sua própria linha e arquivo."""
    i, rotulo = _selecao(selecao)
    if i is None or not 0 <= i < len(arquivos):
        raise ValueError(f"Selecione a coluna de {papel}.")
    arquivo = arquivos[i]
    df = arquivo["df"]
    if df.attrs.get("normalizacao_s11") or "S11_relativo_dB" in df:
        raise ValueError("O ganho exige parâmetros absolutos. Use a medição original de S11.")
    coluna = _coluna(df, rotulo)
    if re.fullmatch(r"S[12][12]_(?:ang_deg|real|imag|mag)", str(coluna), re.I):
        raise ValueError(f"{papel} exige magnitude em dB. Selecione a coluna convertida para dB.")
    j, nome = _selecao(freq_manual)
    if Path(arquivo.get("path", "")).suffix.lower() in (".s1p", ".s2p", ".json", ".npz"):
        eixo = "freq_Hz"
    elif j == i:
        eixo = _coluna(df, nome)
    else:
        candidatas = [c for c in df if _FREQ.fullmatch(str(c).strip())]
        if len(candidatas) != 1:
            raise ValueError(f"{arquivo['name']} precisa de uma coluna de frequência. "
                             "Selecione-a manualmente ou use um único título como freq_Hz.")
        eixo = candidatas[0]
    if coluna == eixo or _FREQ.fullmatch(str(coluna).strip()):
        raise ValueError(f"Selecione a medida de {papel}, além da frequência.")
    return _hertz(df[eixo], eixo), pd.to_numeric(df[coluna], errors="coerce")


def filtrar(series, *, faixa=None, limiar=None, limite=None):
    """Interseção exata em Hz, filtros inclusivos e redução final de pontos."""
    dados = alinhar_por_frequencia(series)
    comuns = len(dados)
    if faixa is not None:
        lo, hi = (numero(x, "a faixa de frequência em MHz")*1e6 for x in faixa)
        if not 0 <= lo <= hi or not np.isfinite(hi):
            raise ValueError("A faixa em MHz deve ser crescente e não negativa.")
        dados = dados.loc[dados["freq_Hz"].between(lo, hi)]
    if limiar is not None:
        maximo = numero(limiar, "o limite de S11 em dB")
        colunas = [c for c in series if c.startswith("S11")]
        if not colunas:
            raise ValueError("Selecione pelo menos uma curva S11 para aplicar o filtro.")
        dados = dados.loc[dados[colunas].le(maximo).all(axis=1)]
    if dados.empty:
        raise ValueError("Nenhum ponto permaneceu após os filtros.")
    for c in series:
        if not np.isfinite(dados[c].to_numpy(float)).all():
            raise ValueError(f"Há dados ausentes ou inválidos em {c} nas frequências comuns.")
    if limite is not None:
        n = _inteiro(limite, "o número de pontos")
        if n < len(dados):
            dados = dados.iloc[np.rint(np.linspace(0, len(dados)-1, n)).astype(int)]
    return dados.reset_index(drop=True), comuns


def suavizar(y, janela, mediana=False):
    s = pd.Series(y, dtype=float).reset_index(drop=True)
    n = min(_inteiro(janela, "a janela de suavização"), max(1, len(s)))
    grupos = s.rolling(n, center=True, min_periods=1)
    return grupos.median() if mediana else grupos.mean()


def transmissao_db(serie, coluna, modo, ptx):
    """Converte potência recebida ou razão linear com unidades inequívocas."""
    coluna = coluna.casefold()
    if coluna.endswith("_db") or modo == "dB":
        return serie
    if modo == "auto":
        if "dbm" in coluna:
            modo = "dBm (Rx)"
        elif "db" in coluna or np.any(serie < 0):
            return serie
        elif "pot" in coluna or "power" in coluna:
            modo = "Linear (potência)"
        elif "mag" in coluna or "amp" in coluna:
            modo = "Linear (magnitude)"
        else:
            raise ValueError("Confira a origem de S21. Selecione magnitude, potência, dB ou dBm.")
    if modo == "dBm (Rx)":
        return serie - numero(ptx, "a potência de transmissão em dBm")
    if modo not in ("Linear (magnitude)", "Linear (potência)") or (serie <= 0).any():
        raise ValueError("Para converter S21 linear em dB, use valores positivos.")
    return (20 if modo == "Linear (magnitude)" else 10)*np.log10(serie)
