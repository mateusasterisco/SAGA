"""Comparação vetorial de controle no plano da medição. Não gera coeficientes."""
from pathlib import Path

import numpy as np
import pandas as pd

from saga_medicao import _escrita_atomica
from saga_perfis_vna import _simulada, _validar_curva, _fasores
from saga_reabrir import abrir_medicao


def _vetor(dados, canal, nome):
    if dados is None or _simulada(dados):
        raise ValueError(f"{nome} exige uma medição independente, sem simulação.")
    if dados.attrs.get("ajustes_saga"):
        raise ValueError("Não use dados com ajustes de amplitude, atraso ou suavização para conferir a calibração.")
    if dados.attrs.get("gate_saga") or dados.attrs.get("normalizacao_s11"):
        raise ValueError(f"{nome} deve estar antes do gate e da normalização.")
    impedancias = dados.attrs.get("impedancias_ohm", ())
    portas = 2 if canal == "S21" else 1
    if not isinstance(impedancias, (list, tuple)) or len(impedancias) < portas:
        raise ValueError(f"{nome} precisa indicar a impedância de referência de cada porta usada.")
    f, db = _validar_curva(dados, canal)
    z = _fasores(dados, canal)
    return f, db, z


def _texto(valor):
    t = str(valor or "").replace("\r", " ").replace("\n", " ")[:240]
    return "'" + t if t.lstrip().startswith(("=", "@", "+", "-")) else t


def _mesmo(a, b):
    if not a or not b:
        return False
    a, b = Path(a), Path(b)
    return a.resolve() == b.resolve() or (a.exists() and b.exists() and a.samefile(b))


def comparar(dados, referencia, canal, limite=None):
    """Erro absoluto de fasores na grade exata. Não presume independência física."""
    if canal not in ("S11", "S21"):
        raise ValueError("Escolha S11 ou S21.")
    if limite is not None and (type(limite) not in (int, float)
                               or not np.isfinite(limite) or limite < 0):
        raise ValueError("O limite de erro linear deve ser finito e não negativo.")
    f, db, med = _vetor(dados, canal, "A curva exibida")
    g, alvo, ref = _vetor(referencia, canal, "A referência")
    if _mesmo(dados.attrs.get("caminho_local"), referencia.attrs.get("caminho_local")):
        raise ValueError("O mesmo arquivo não pode servir de leitura e referência.")
    if not np.array_equal(f, g):
        raise ValueError("As grades de frequência diferem. Repita a leitura na mesma grade.")
    with np.errstate(invalid="ignore", over="ignore"):
        erro = np.abs(med-ref)
    if not np.isfinite(erro).all():
        raise ValueError("Erro vetorial fora da faixa numérica.")
    definidos = (np.abs(med) > 0) & (np.abs(ref) > 0)
    delta_db = np.where(definidos, db-alvo, np.nan)
    fase = np.angle(med, deg=True) - np.angle(ref, deg=True)
    delta_fase = np.where(definidos, (fase+180.) % 360.-180., np.nan)
    tabela = pd.DataFrame(dict(freq_Hz=f, canal=canal, medido_real=med.real,
        medido_imag=med.imag, referencia_real=ref.real, referencia_imag=ref.imag,
        erro_linear=erro, delta_dB=delta_db, delta_fase_deg=delta_fase,
        leitura=_texto(dados.attrs.get("nome_arquivo") or dados.attrs.get("descricao_origem")),
        referencia=_texto(referencia.attrs.get("nome_arquivo")),
        perfil_leitura=_texto(dados.attrs.get("perfil_saga"))))
    j = int(np.argmax(erro))
    resumo = (f"{canal} · {len(f)} pontos · erro vetorial linear máximo "
              f"{erro[j]:.6g} em {f[j]/1e6:.9g} MHz · P95 {np.percentile(erro,95):.6g}.")
    if limite is not None:
        tabela["limite_linear"] = limite
        tabela["acima"] = erro > limite
        resumo += f" {int(tabela['acima'].sum())} pontos acima de {limite:g}."
    if np.array_equal(med, ref):
        resumo += " Dados idênticos. Confira se são leituras independentes."
    if not definidos.all():
        resumo += " Com módulo zero, as diferenças de fase e dB ficam vazias."
    return tabela, resumo


def exportar(dados, arquivo, destino, canal, limite=None):
    arquivo, destino = Path(arquivo), Path(destino)
    if arquivo.suffix.lower() not in (".s1p", ".s2p") or destino.suffix.lower() != ".csv":
        raise ValueError("Use referência Touchstone e saída CSV.")
    if _mesmo(dados.attrs.get("caminho_local"), destino) or _mesmo(arquivo, destino):
        raise ValueError("Escolha uma saída diferente dos arquivos de entrada.")
    tabela, resumo = comparar(dados, abrir_medicao(arquivo), canal, limite)
    with _escrita_atomica(destino, encoding="utf-8-sig") as saida:
        with np.errstate(invalid="ignore"):
            tabela.to_csv(saida, index=False, na_rep="")
    return resumo
