"""Relatório tabular de várias medições, sem mesclar curvas ou comandar o instrumento."""
from pathlib import Path
from csv import DictWriter
import numpy as np

from saga_lote_vna import abrir_serie
from saga_medicao import _escrita_atomica


COLUNAS = ("arquivo", "estado", "pontos", "de_Hz", "ate_Hz",
           "S11_min_dB", "f_S11_min_Hz", "S21_max_dB", "f_S21_max_Hz",
           "limiar_S11_dB", "inicio_amostrado_Hz", "fim_amostrado_Hz",
           "largura_amostrada_Hz", "limite_na_borda", "tipo", "origem", "perfil", "gate", "AVG",
           "S11_sigma_max", "S11_sigma_f_Hz", "S21_sigma_max", "S21_sigma_f_Hz", "observacao",
           "bandas_S11", "banda", "pontos_banda", "S11_min_banda_dB", "f_min_banda_Hz",
           "contem_minimo_global", "lote", "reinicios_AVG")


def _texto(v):
    nome = str(v).replace("\r", " ").replace("\n", " ")
    return "'" + nome if nome.lstrip().startswith(("=", "+", "-", "@")) else nome


def _bandas(f, y, limiar, j):
    """Componentes contíguas na ordem da amostragem, inclusive pontos isolados."""
    ok = y <= limiar
    bordas = np.flatnonzero(np.diff(np.r_[False, ok, False])).reshape(-1, 2)
    for indice, (a, fim) in enumerate(bordas, 1):
        k = a + int(np.argmin(y[a:fim]))
        b = fim - 1
        trecho = dict(banda=indice, pontos_banda=int(fim-a),
                      inicio_amostrado_Hz=f[a], fim_amostrado_Hz=f[b],
                      S11_min_banda_dB=y[k], f_min_banda_Hz=f[k],
                      contem_minimo_global="sim" if a <= j <= b else "não",
                      limite_na_borda="sim" if a == 0 or b == len(f)-1 else "não")
        if a == b:
            trecho["observacao"] = "Um único ponto abaixo ou no limiar. Largura indeterminada."
        else:
            trecho["largura_amostrada_Hz"] = f[b]-f[a]
        yield trecho


def _analisar(dados, limiar):
    bandas = []
    if dados.empty or not dados.columns.is_unique or "freq_Hz" not in dados:
        raise ValueError("Medição sem eixo de frequência válido.")
    meta = dados.attrs
    if meta.get("normalizacao_s11"):
        raise ValueError("S11 relativo não representa uma medida absoluta.")
    f = dados["freq_Hz"].to_numpy(dtype=float)
    if not np.isfinite(f).all() or f[0] <= 0 or np.any(np.diff(f) <= 0):
        raise ValueError("A frequência precisa ser positiva, única e crescente.")
    r = dict(estado="OK", pontos=len(f), de_Hz=f[0], ate_Hz=f[-1],
             tipo="simulação" if meta.get("simulacao_saga") else "sem indicação de simulação",
             origem=_texto(meta.get("descricao_origem", "")), perfil=_texto(meta.get("perfil_saga", "")),
             gate=_texto(meta.get("gate_saga", "")))
    if meta.get("lote_saga") and not meta.get("gate_saga"):
        r["AVG"] = meta.get("media_lote", "")
        r["lote"] = _texto(meta["lote_saga"])
        r["reinicios_AVG"] = meta.get("reinicios_lote", "")
        for canal in ("S11", "S21"):
            resumo = meta.get("dispersao_lote", {}).get(canal)
            if resumo:
                r[canal + "_sigma_max"] = resumo["sigma_max"]
                r[canal + "_sigma_f_Hz"] = resumo["f_Hz"]
    if limiar is not None:
        if not np.isfinite(limiar) or limiar > 0:
            raise ValueError("Use um limiar finito de S11 em dB, menor ou igual a zero.")
        r["limiar_S11_dB"] = limiar
    for canal in ("S11", "S21"):
        chave = canal + "_dB"
        if chave not in dados or canal in meta.get("parametros_nao_medidos", ()):
            continue
        if np.iscomplexobj(dados[chave].to_numpy()):
            raise ValueError(f"Esperada magnitude em dB para {canal}.")
        y = dados[chave].to_numpy(dtype=float)
        if not np.isfinite(y).all() or (y <= -6000).any():
            raise ValueError(f"{canal} contém magnitude nula, ausente ou fora do intervalo numérico.")
        if canal == "S21":
            j = int(y.argmax())
            r.update(S21_max_dB=y[j], f_S21_max_Hz=f[j])
            continue
        j = int(y.argmin())
        r.update(S11_min_dB=y[j], f_S11_min_Hz=f[j])
        if limiar is None:
            continue
        bandas = list(_bandas(f, y, limiar, j))
        r["bandas_S11"] = len(bandas)
        if not bandas:
            r["observacao"] = "S11 não alcança o limiar."
    if "S11_min_dB" not in r:
        if "S21_max_dB" not in r:
            raise ValueError("Sem S11 ou S21 medido.")
        if limiar is not None:
            r["observacao"] = "Sem S11 medido."
    return r, bandas


def _linhas(dados, limiar, todas):
    geral, bandas = _analisar(dados, limiar)
    if not bandas:
        yield geral
        return
    for banda in bandas:
        if todas or banda["contem_minimo_global"] == "sim":
            yield {**geral, **banda}


def resumir(dados, limiar=None):
    """Mantém a banda do primeiro mínimo global na API de uma linha."""
    return next(_linhas(dados, limiar, False))


def relatorio(caminhos, destino, limiar=None, *, todas_bandas=False):
    destino = Path(destino)
    arquivos = [Path(p) for p in caminhos]
    if not arquivos or destino.suffix.lower() != ".csv":
        raise ValueError("Escolha medições e uma saída CSV.")
    if limiar is not None and (not np.isfinite(limiar) or limiar > 0):
        raise ValueError("O limiar de S11 em dB deve ser finito e não positivo.")
    if any(p.resolve() == destino.resolve() or
           (destino.exists() and p.exists() and destino.samefile(p)) for p in arquivos):
        raise ValueError("O relatório não pode substituir uma das medições.")
    ok = 0
    with _escrita_atomica(destino, encoding="utf-8-sig") as fp:
        tabela = DictWriter(fp, fieldnames=COLUNAS)
        tabela.writeheader()
        for p in arquivos:
            try:
                dados = abrir_serie(p)
                linhas = list(_linhas(dados, limiar, todas_bandas))
            except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
                linhas = [dict(estado="REVISAR", observacao=_texto(exc))]
            else:
                ok += 1
            for linha in linhas:
                tabela.writerow(dict(linha, arquivo=_texto(p.parent.name + "/" + p.name)))
    return ok, len(arquivos)-ok


def _conferir_posicao(raiz, posicao):
    import json
    from saga_coleta import AUTO, GUIADO
    from saga_perfis_vna import _sem_repeticao, _simulada

    ficha = posicao / "ensaio.json"
    if ficha.resolve(strict=True) != ficha or ficha.stat().st_size > 2_000_000:
        raise ValueError("Ficha externa ou grande demais.")
    meta = json.loads(ficha.read_text(encoding="utf-8-sig"), object_pairs_hook=_sem_repeticao)
    if meta["modo"] not in (AUTO, GUIADO) or meta.get("simulacao"):
        raise ValueError("Apenas posições de aquisição física podem entrar neste relatório.")
    if meta["conferencia"] != "Dentro da tolerância" or meta.get("observacao"):
        raise ValueError(meta.get("observacao") or "Posição marcada para revisão.")
    if not isinstance(meta.get("lote_usb"), str):
        raise ValueError("Posição sem referência a um lote USB.")
    numero = posicao.name.split("_", 1)[0]
    caminho = Path(meta["lote_usb"])
    if (caminho.is_absolute() or caminho.drive or len(caminho.parts) != 4
            or caminho.parts[:2] != ("usb", numero) or caminho.name != "registro.json"
            or ".." in caminho.parts):
        raise ValueError("O registro USB não pertence a esta posição.")
    registro = raiz / caminho
    if registro.resolve(strict=True) != registro:
        raise ValueError("O lote USB deve estar na própria sessão.")
    for p in registro.parent.iterdir():
        if p.resolve(strict=True) != p:
            raise ValueError("O lote contém um vínculo externo.")
    dados = abrir_serie(registro)
    if _simulada(dados):
        raise ValueError("Origem sintética declarada no lote.")
    r = resumir(dados)
    r["gate_na_coleta"] = _texto(meta.get("gate", ""))
    for torre in ("A", "B"):
        for eixo in ("az", "el"):
            valor = meta["alvos"][torre][eixo]
            if type(valor) not in (float, int) or not np.isfinite(float(valor)):
                raise ValueError("Alvo angular inválido.")
            r[f"alvo_{eixo}_{torre}_deg"] = valor
    return r


def conferir_sessao(sessao, destino):
    """Relatório offline da série automática. Nenhum comando USB ou alteração dos originais."""
    from tempfile import mkdtemp
    raiz = Path(sessao).resolve(strict=True)
    pastas = sorted(p for p in raiz.iterdir() if p.is_dir() and "_" in p.name
                    and p.name.split("_",1)[0].isdigit() and len(p.name.split("_",1)[0]) >= 6)
    if not pastas:
        raise ValueError("Escolha a pasta da varredura com as subpastas de cada posição.")
    saida = Path(mkdtemp(prefix="Conferencia_SAGA_", dir=destino)) / "posicoes_antes_gate.csv"
    colunas = ("alvo_az_A_deg","alvo_el_A_deg","alvo_az_B_deg","alvo_el_B_deg","gate_na_coleta")
    aceitas = 0
    with _escrita_atomica(saida, "utf-8-sig") as fp:
        tabela = DictWriter(fp, fieldnames=COLUNAS+colunas)
        tabela.writeheader()
        for p in pastas:
            try:
                linha = _conferir_posicao(raiz,p)
            except (ValueError, TypeError, OSError, RuntimeError, OverflowError, KeyError, AttributeError) as exc:
                linha = dict(estado="REVISAR", observacao=_texto(exc))
            else:
                aceitas += 1
            tabela.writerow(dict(linha, arquivo=_texto(p.name)))
    return saida, aceitas, len(pastas)-aceitas
