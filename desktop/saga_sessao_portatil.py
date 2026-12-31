"""Intercâmbio de curvas entre o Plotter Python e a análise local em HTML."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from saga_medicao import _escrita_atomica, proteger_fontes
from saga_exportar_vna import exportar_dados
from saga_reabrir import abrir_medicao


_MB = 1024 * 1024


def _nome_valido(nome):
    if (not isinstance(nome, str) or not 1 <= len(nome) <= 260 or
            not nome.isprintable() or any(c in nome for c in "\\/:") or
            not nome.lower().endswith((".s1p", ".s2p", ".csv"))):
        raise ValueError("Nome de medição inválido na sessão.")
    return nome


def _validar_curva(dados, total):
    if "freq_Hz" not in dados or not {"S11_dB", "S21_dB"}.intersection(dados):
        raise ValueError("A sessão portátil exige curvas de S11 ou S21.")
    f = dados["freq_Hz"]
    if (not len(f) or len(f) > 180000 or total + len(f) > 450000 or
            not f.is_monotonic_increasing or not f.is_unique or (f <= 0).any()):
        raise ValueError("Confira o tamanho e a ordem das frequências positivas.")
    if dados.attrs.get("normalizacao_s11"):
        raise ValueError("A análise portátil exige a curva anterior à normalização relativa.")
    return total + len(f)


def ler_sessao(caminho):
    caminho = Path(caminho)
    if caminho.stat().st_size > 48 * _MB:
        raise ValueError("Sessão acima de 48 MB.")
    doc = json.loads(caminho.read_text(encoding="utf-8-sig"))
    if not isinstance(doc, dict) or doc.get("format") != "SAGA-VIEW-1":
        raise ValueError("Formato de sessão desconhecido.")
    arquivos = doc.get("files")
    if not isinstance(arquivos, list) or not 1 <= len(arquivos) <= 16:
        raise ValueError("A sessão portátil deve ter de 1 a 16 curvas.")
    saidas, ids = [], set()
    total = 0
    with TemporaryDirectory(prefix="saga-leitura-") as tmp:
        for i, item in enumerate(arquivos):
            if not isinstance(item, dict):
                raise ValueError("Medição inválida.")
            nome = _nome_valido(item.get("name"))
            identificador = item.get("id")
            if type(identificador) is not int or not 0 < identificador < 1000000 or identificador in ids:
                raise ValueError("Identificador inválido ou repetido na sessão.")
            ids.add(identificador)
            texto = item.get("data")
            if not isinstance(texto, str) or len(texto.encode("utf-8")) > 16 * _MB:
                raise ValueError("Arquivo de medição inválido ou acima de 16 MB.")
            # Apenas a extensão validada é usada no disco. Nunca abra caminhos do JSON.
            p = Path(tmp) / (str(i) + Path(nome).suffix.lower())
            p.write_text(texto, encoding="utf-8")
            dados = abrir_medicao(p)
            total = _validar_curva(dados, total)
            dados.attrs.update(caminho_local=str(caminho.resolve()), nome_arquivo=nome,
                               sessao_portatil=True)
            saidas.append((nome, dados))
    return saidas


def salvar_sessao(caminho, curvas):
    caminho = Path(caminho)
    if caminho.suffix.lower() != ".sagaview":
        raise ValueError("Escolha a extensão .sagaview.")
    if not 1 <= len(curvas) <= 16:
        raise ValueError("Ative de 1 a 16 medições de RF no Plotter.")
    arquivos = []
    total = tamanho = 0
    with TemporaryDirectory(prefix="saga-exportacao-") as tmp:
        for i, (nome, dados) in enumerate(curvas, 1):
            proteger_fontes(dados, caminho)
            total = _validar_curva(dados, total)
            copia = dados.copy()
            p = Path(tmp) / f"curva{i}.csv"
            exportar_dados(copia, p, "DB")
            tamanho += p.stat().st_size
            if p.stat().st_size > 16 * _MB or tamanho > 30 * _MB:
                raise ValueError("Divida as curvas em sessões menores.")
            rotulo = str(nome).replace("/", "-").replace("\\", "-").replace(":", "-")
            rotulo = "".join(c for c in rotulo if c.isprintable())[:240]
            arquivos.append(dict(id=i, name=f"{i:02d} {rotulo}.csv", visible=True,
                                 data=p.read_text(encoding="utf-8-sig")))
    doc = dict(format="SAGA-VIEW-1", files=arquivos, mode="trace", a=True, b=True,
               values=dict(model="three", method="db", dist="", ref="", ax="", ab="", bx=""),
               pins=[], view=None, computed=False)
    texto = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
    if len(texto.encode("utf-8")) > 48 * _MB:
        raise ValueError("Divida as curvas em sessões menores.")
    with _escrita_atomica(caminho, encoding="utf-8") as f:
        f.write(texto)
