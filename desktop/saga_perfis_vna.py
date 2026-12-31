"""Perfis locais, calibração por arquivos e conferência de padrões do LiteVNA."""

from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import numpy as np

from saga_calibracao import CalibracaoSAGA
from saga_litevna import Varredura
from saga_medicao import MedicaoVNA, _escrita_atomica
from saga_reabrir import abrir_medicao
from saga_lote_vna import abrir_serie


_COLUNAS_CAL = (
    "Hz ShortR ShortI OpenR OpenI LoadR LoadI IsolationR IsolationI ThroughR ThroughI ThroughRefR ThroughRefI"
)
_TIPOS = [("Calibração SAGA", "*.sagacal"), ("NanoVNA-App", "*.cal")]
_SOL = ("OPEN", "SHORT", "LOAD")
_CANAIS = {**dict.fromkeys(_SOL, "S11"), "THRU": "S21", "ISOLN": "S21"}


def _validar_grade(frequencias, grade):
    if grade is None:
        return
    esperadas = int(grade.inicio_hz) + np.arange(grade.pontos, dtype=np.int64) * grade.passo_hz
    if grade.calibracao_aparelho or not np.array_equal(frequencias, esperadas):
        raise ValueError("A grade de aquisição bruta difere da calibração salva.")


def _grade_usb(frequencias, media):
    """Grades externas irregulares ficam disponíveis para pós-processamento."""
    try:
        grade = Varredura(int(frequencias[0]), int(frequencias[-1]), len(frequencias), media=media)
        _validar_grade(frequencias, grade)
    except ValueError:
        return None
    return grade


def _montar_perfil(frequencias, respostas, origem):
    chaves = set(respostas)
    if not set(_SOL).issubset(chaves) or chaves.difference(_CANAIS, {"THRU_REF"}):
        raise ValueError("Os padrões do perfil de calibração estão incompletos ou são desconhecidos.")
    if "THRU" not in chaves and chaves.intersection({"THRU_REF", "ISOLN"}):
        raise ValueError("Falta a transmissão do THRU.")
    zeros = np.zeros_like(frequencias, dtype=complex)
    capturas = []
    for nome in _SOL:
        capturas.append(MedicaoVNA(frequencias, respostas[nome], zeros, origem))
    if "THRU" in chaves:
        capturas.append(MedicaoVNA(frequencias, respostas.get("THRU_REF", zeros), respostas["THRU"], origem))
    isolacao = MedicaoVNA(frequencias, zeros, respostas["ISOLN"], origem) if "ISOLN" in chaves else None
    return CalibracaoSAGA(*capturas, isolacao=isolacao, reflexao_thru_medida="THRU_REF" in chaves)


def _salvar_cal(caminho, perfil):
    if not perfil.tem_thru:
        raise ValueError("Para perfis só de reflexão, escolha o formato .sagacal.")
    padroes = perfil.padroes
    if "THRU_REF" not in padroes:
        raise ValueError("O .cal precisa do S11 medido no THRU. Salve este perfil em .sagacal.")
    isolacao = padroes.get("ISOLN", np.zeros_like(perfil.frequencias_hz))
    resposta = (
        padroes["SHORT"],
        padroes["OPEN"],
        padroes["LOAD"],
        isolacao,
        padroes["THRU"],
        padroes["THRU_REF"],
    )
    componentes = [coluna for vetor in resposta for coluna in (vetor.real, vetor.imag)]
    if not np.all(perfil.frequencias_hz == np.floor(perfil.frequencias_hz)):
        raise ValueError("O formato .cal requer frequências inteiras em Hz.")
    with _escrita_atomica(caminho, encoding="ascii") as arquivo:
        arquivo.write(
            f"# Calibration data for SAGA\n# Points: {len(perfil.frequencias_hz)}\n# {_COLUNAS_CAL}\n"
        )
        tabela = np.column_stack([perfil.frequencias_hz, *componentes])
        np.savetxt(arquivo, tabela, fmt=["%.0f"] + ["%.17e"] * len(componentes))


def _sem_repeticao(pares):
    obj = {}
    for nome, valor in pares:
        if nome in obj:
            raise ValueError(f"Chave duplicada no perfil: {nome}")
        obj[nome] = valor
    return obj


def _texto(valor, nome, limite=160):
    if (not isinstance(valor, str) or not valor.strip() or len(valor) > limite
            or not valor.isprintable()):
        raise ValueError(f"Preencha {nome} em uma linha com até {limite} caracteres.")
    return valor.strip()


def _data_utc(valor):
    valor = _texto(valor, "data UTC", 48)
    data = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    if "T" not in valor or data.utcoffset() != timezone.utc.utcoffset(None):
        raise ValueError("A data da calibração deve ter fuso UTC.")
    return valor


def conferir_metadados(dados, padroes):
    campos = {"kit", "plano", "instrumento", "utc", "modelo", "padroes", "avg"}
    if not isinstance(dados, dict) or set(dados) != campos:
        raise ValueError("Metadados de calibração incompletos ou desconhecidos.")
    resultado = dict(dados)
    for nome in ("kit", "plano", "instrumento"):
        resultado[nome] = _texto(dados[nome], nome)
    resultado["utc"] = _data_utc(dados["utc"])
    if (dados["modelo"] != "IDEAL-50" or dados["padroes"] != sorted(padroes)
            or type(dados["avg"]) is not int or not 1 <= dados["avg"] <= 256):
        raise ValueError("Modelo, padrões ou média inconsistentes com a calibração ideal.")
    return resultado


def dados_de_bancada(kit, plano, instrumento, media, padroes):
    return conferir_metadados(dict(
        kit=kit, plano=plano, instrumento=instrumento, avg=media,
        modelo="IDEAL-50", padroes=sorted(padroes),
        utc=datetime.now(timezone.utc).isoformat()), padroes)


def conferir_instrumento(perfil, identificacao):
    """A resposta USB distingue versões. Nem sempre identifica a unidade física."""
    origem = getattr(perfil, "instrumento_origem", None)
    if origem is not None and _texto(origem, "instrumento") != _texto(identificacao, "instrumento"):
        raise ValueError("Identificação do instrumento diferente dos padrões importados.")
    meta = getattr(perfil, "metadados", None)
    if meta is None:
        return False
    ficha = conferir_metadados(meta, perfil.padroes)
    if ficha["instrumento"] != _texto(identificacao, "instrumento"):
        raise ValueError("Identificação do instrumento diferente da ficha. Confira o aparelho, "
                         "o firmware e os cabos ou refaça a calibração no plano atual.")
    return True


def _vetor_real(valores):
    if not isinstance(valores, list) or any(type(v) not in (float, int) for v in valores):
        raise ValueError("Esperada uma lista de números JSON, sem texto ou booleanos.")
    return valores


def salvar_perfil(caminho, perfil, grade):
    """Salva as leituras complexas originais para recalcular os termos ao reabrir."""
    caminho = Path(caminho)
    _validar_grade(perfil.frequencias_hz, grade)
    if caminho.suffix.lower() == ".cal":
        _salvar_cal(caminho, perfil)
        return
    if caminho.suffix.lower() != ".sagacal":
        raise ValueError("Escolha a extensão .sagacal ou .cal.")
    documento = {
        "formato": "SAGA-CAL-1",
        "salvo_utc": datetime.now(timezone.utc).isoformat(),
        "referencia_ohm": 50,
        "origem": perfil.origem,
        "grade": asdict(grade) if grade is not None else None,
        "freq_hz": perfil.frequencias_hz.tolist(),
        "padroes_ri": {
            nome: np.column_stack((vetor.real, vetor.imag)).tolist() for nome, vetor in perfil.padroes.items()
        },
    }
    if getattr(perfil, "instrumento_origem", None):
        documento["instrumento_origem"] = _texto(perfil.instrumento_origem, "instrumento")
    if getattr(perfil, "metadados", None) is not None:
        documento["metadados"] = conferir_metadados(perfil.metadados, perfil.padroes)
    with _escrita_atomica(caminho, encoding="utf-8") as arquivo:
        json.dump(documento, arquivo, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def exportar_padroes(pasta, perfil):
    """Gera um conjunto completo de arquivos reimportáveis, sem substituir medições."""
    pasta = Path(pasta)
    freq = perfil.frequencias_hz
    zeros = np.zeros_like(freq)
    respostas = perfil.padroes
    with TemporaryDirectory(prefix=".saga-padroes-", dir=pasta) as temp:
        temporaria = Path(temp)
        for nome in _SOL:
            leitura = MedicaoVNA(freq, respostas[nome], zeros, f"Padrão bruto {nome}")
            leitura.salvar_touchstone(temporaria / f"{nome}.s1p")
        for nome in ("THRU", "ISOLN"):
            if nome not in respostas:
                continue
            tem_reflexao = nome == "THRU" and "THRU_REF" in respostas
            s11 = respostas["THRU_REF"] if tem_reflexao else zeros
            leitura = MedicaoVNA(freq, s11, respostas[nome], f"Padrão bruto {nome}")
            if tem_reflexao:
                leitura.salvar_touchstone(temporaria / "THRU.s2p")
            else:
                colunas = ["freq_Hz", "S21_dB", "S21_ang_deg"]
                leitura.para_dataframe()[colunas].to_csv(
                    temporaria / f"{nome}.csv", index=False, float_format="%.17g"
                )
        destino = pasta / f"Padroes_{datetime.now():%Y%m%d_%H%M%S_%f}"
        temporaria.rename(destino)
    return destino


def _abrir_cal(caminho):
    linhas = []
    cabecalho = None
    quantidade = None
    with caminho.open(encoding="utf-8-sig", errors="replace") as arquivo:
        for numero, linha in enumerate(arquivo, 1):
            linha = linha.strip()
            if not linha:
                continue
            if linha.startswith(("#", "!")):
                comentario = " ".join(linha[1:].split()).lower()
                if comentario.startswith("hz "):
                    cabecalho = comentario
                elif comentario.startswith("points:"):
                    quantidade = int(comentario.split(":", 1)[1])
                continue
            campos = linha.replace(",", ".").split()
            if len(campos) != 13:
                raise ValueError(f"Linha {numero} do .cal com {len(campos)} campos. São esperados 13.")
            linhas.append([float(campo) for campo in campos])
    if not linhas or cabecalho != _COLUNAS_CAL.lower():
        raise ValueError("Use um .cal do NanoVNA-App com cabeçalho de 13 colunas e padrões em RI.")
    if quantidade is not None and quantidade != len(linhas):
        raise ValueError("A quantidade de pontos do .cal difere do cabeçalho.")
    tabela = np.asarray(linhas)
    if not np.isfinite(tabela).all():
        raise ValueError("O .cal contém valores infinitos ou ausentes.")
    tabela = tabela[np.argsort(tabela[:, 0])]
    freq = tabela[:, 0]
    respostas = {}
    for i, nome in enumerate(("SHORT", "OPEN", "LOAD", "ISOLN", "THRU", "THRU_REF")):
        respostas[nome] = tabela[:, 2 * i + 1] + 1j * tabela[:, 2 * i + 2]
    if not respostas["ISOLN"].any():
        del respostas["ISOLN"]
    return _montar_perfil(freq, respostas, caminho.name), _grade_usb(freq, None)


def carregar_perfil(caminho):
    caminho = Path(caminho)
    if caminho.suffix.lower() == ".cal":
        return _abrir_cal(caminho)
    try:
        with caminho.open(encoding="utf-8-sig") as arquivo:
            documento = json.load(arquivo, object_pairs_hook=_sem_repeticao)
        if "salvo_utc" in documento:
            _data_utc(documento["salvo_utc"])
        if documento["formato"] != "SAGA-CAL-1" or documento["referencia_ohm"] != 50:
            raise ValueError("A versão ou a impedância do perfil é incompatível com o SAGA.")
        grade = Varredura(**documento["grade"]) if documento["grade"] is not None else None
        frequencias = np.asarray(_vetor_real(documento["freq_hz"]), dtype=float)
        if frequencias.ndim != 1 or not frequencias.size:
            raise ValueError("A grade de frequências do perfil está vazia ou inválida.")
        _validar_grade(frequencias, grade)
        respostas = {}
        for nome, vetor in documento["padroes_ri"].items():
            if not isinstance(vetor, list):
                raise ValueError("Os padrões devem ter pares RI por frequência.")
            numeros = np.asarray([_vetor_real(par) for par in vetor], dtype=float)
            if numeros.shape != (len(frequencias), 2) or not np.isfinite(numeros).all():
                raise ValueError(f"O padrão {nome} tem dados ausentes ou inválidos.")
            respostas[nome] = numeros[:, 0] + 1j * numeros[:, 1]
        origem = documento["origem"]
        if not isinstance(origem, str):
            raise ValueError("Identificação de origem inválida.")
    except (KeyError, TypeError, AttributeError, OverflowError, RecursionError, json.JSONDecodeError) as erro:
        raise ValueError("O arquivo de calibração está incompleto ou corrompido.") from erro
    perfil = _montar_perfil(frequencias, respostas, origem)
    if "metadados" in documento:
        perfil.metadados = conferir_metadados(documento["metadados"], perfil.padroes)
    if "instrumento_origem" in documento:
        perfil.instrumento_origem = _texto(documento["instrumento_origem"],"instrumento")
        conferir_instrumento(perfil, perfil.instrumento_origem)
    return perfil, grade


def _validar_curva(dados, canal):
    if dados.attrs.get("normalizacao_s11"):
        raise ValueError("Use a curva original antes da normalização relativa.")
    impedancias = dados.attrs.get("impedancias_ohm", (50,))
    if any(z != 50 for z in impedancias):
        raise ValueError("A calibração requer medições de 50 Ω.")
    if canal in dados.attrs.get("parametros_nao_medidos", ()):
        raise ValueError(f"O arquivo identifica {canal} como ausente.")
    if dados.empty or "freq_Hz" not in dados or f"{canal}_dB" not in dados:
        raise ValueError(f"A captura precisa conter a frequência e a magnitude de {canal}.")
    f = dados["freq_Hz"].to_numpy(dtype=float)
    db = dados[f"{canal}_dB"].to_numpy(dtype=float)
    if not np.isfinite(f).all() or (f <= 0).any() or (np.diff(f) <= 0).any() or not np.isfinite(db).all():
        raise ValueError("Use pontos finitos em frequências positivas, únicas e crescentes.")
    return f, db


def _fasores(dados, canal):
    _, amplitude = _validar_curva(dados, canal)
    if f"{canal}_ang_deg" not in dados:
        raise ValueError(f"Falta a fase de {canal} para a correção complexa.")
    fase = dados[f"{canal}_ang_deg"].to_numpy(dtype=float)
    with np.errstate(over="ignore", invalid="ignore"):
        valores = np.power(10.0, amplitude / 20) * np.exp(1j * np.deg2rad(fase))
    if not np.isfinite(valores).all():
        raise ValueError(f"Valor complexo de {canal} inválido.")
    valores[amplitude <= -1000] = 0
    return valores


def _simulada(dados):
    origem = str(dados.attrs.get("descricao_origem", "")).casefold()
    return bool(dados.attrs.get("simulacao_saga")) or any(
        tag in origem for tag in ("simulação", "simulacao", "sintétic", "sintetic", "simula??o"))


def _exigir_bruta(dados):
    origem = str(dados.attrs.get("descricao_origem", "")).casefold()
    if _simulada(dados):
        raise ValueError("Simulação não pode ser usada como padrão ou aquisição bruta.")
    if dados.attrs.get("normalizacao_s11"):
        raise ValueError("Use a leitura original antes da normalização relativa.")
    if (
        dados.attrs.get("perfil_saga")
        or dados.attrs.get("gate_saga")
        or dados.attrs.get("ajustes_saga")
        or dados.attrs.get("usb_modo") == 3
        or "saga: sol" in origem
        or "sol em s11" in origem
        or "time gate" in origem
        or "normaliza" in origem
        or "calibração do aparelho" in origem
        or "usb 3" in origem
    ):
        raise ValueError("A curva selecionada já indica correção. Use uma captura bruta.")


def importar_padroes(arquivos, media=None):
    """Associa os padrões medidos em arquivos distintos à mesma grade de frequência."""
    freq = None
    respostas = {}
    condicao = None
    instrumento = None
    for nome, caminho in arquivos.items():
        if nome not in _CANAIS:
            raise ValueError(f"Padrão desconhecido: {nome}.")
        dados = abrir_serie(caminho)
        _exigir_bruta(dados)
        ident = dados.attrs.get("instrumento_lote")
        if ident:
            if instrumento is not None and ident != instrumento:
                raise ValueError("Os padrões pertencem a instrumentos diferentes.")
            instrumento = ident
        origem_padrao = dados.attrs.get("origem_lote")
        aceitos = {nome, "LOAD"} if nome == "ISOLN" else {nome}
        if origem_padrao in _CANAIS and origem_padrao not in aceitos:
            raise ValueError(f"O lote de {origem_padrao} foi atribuído a {nome}.")
        if dados.attrs.get("lote_saga"):
            atual = (dados.attrs["instrumento_lote"], dados.attrs["media_usb_lote"],
                     dados.attrs["media_lote"])
            if condicao is not None and condicao != atual:
                raise ValueError("Os padrões indicam instrumentos ou médias diferentes.")
            if media is not None and media != atual[1]:
                raise ValueError("Média USB incompatível com a dos padrões.")
            condicao = atual
            media = atual[1]
        canal = _CANAIS[nome]
        respostas[nome] = _fasores(dados, canal)
        frequencias = dados["freq_Hz"].to_numpy(dtype=float)
        if freq is not None and not np.array_equal(frequencias, freq):
            raise ValueError(f"A grade do padrão {nome} difere das demais.")
        freq = frequencias
        if (nome == "THRU" and "S11_dB" in dados
                and "S11" not in dados.attrs.get("parametros_nao_medidos", ())):
            respostas["THRU_REF"] = _fasores(dados, "S11")
    origem = " · ".join(f"{nome} {Path(caminho).name}" for nome, caminho in arquivos.items())
    perfil = _montar_perfil(freq, respostas, origem)
    if instrumento:
        perfil.instrumento_origem = instrumento
    return perfil, _grade_usb(freq, media)


def aplicar_perfil(dados, perfil):
    """Pós-processa somente os parâmetros presentes no arquivo bruto."""
    _exigir_bruta(dados)
    if dados.attrs.get("instrumento_lote"):
        conferir_instrumento(perfil, dados.attrs["instrumento_lote"])
    if dados.attrs.get("media_lote",1) > 1:
        from saga_lote_vna import reabrir_lote
        registro = dados.attrs.get("registro_avg")
        if not registro or not dados.attrs.get("assinatura_registro"):
            raise ValueError("Abra o registro.json original. A correção SOL precisa das leituras individuais.")
        reconstruida = reabrir_lote(registro, perfil_externo=perfil, assinatura=dados.attrs["assinatura_registro"])
        if (reconstruida.attrs["media_lote"] != dados.attrs["media_lote"]
                or not np.array_equal(reconstruida["freq_Hz"],dados["freq_Hz"])):
            raise ValueError("O lote não corresponde à curva atual.")
        reconstruida.attrs["reprocessado_por_leitura"] = True
        return reconstruida
    s11 = _fasores(dados, "S11")
    tem_s21 = "S21_dB" in dados
    s21 = _fasores(dados, "S21") if tem_s21 else np.zeros_like(s11)
    medicao = MedicaoVNA(dados["freq_Hz"], s11, s21, dados.attrs.get("nome_arquivo", "Medição"))
    corrigida = perfil.aplicar(medicao)
    corrigidos = corrigida.para_dataframe()
    resultado = dados.copy()
    canais = ["S11"]
    if tem_s21 and perfil.tem_thru:
        canais.append("S21")
    for canal in canais:
        for sufixo in ("_dB", "_ang_deg"):
            coluna = canal + sufixo
            resultado[coluna] = corrigidos[coluna].to_numpy()
    rotulo = perfil.descricao if tem_s21 else "SOL em S11"
    resultado.attrs.update(
        perfil_saga=rotulo,
        descricao_origem=f"{rotulo} · {perfil.origem}",
        formato_arquivo="Calibração SAGA aplicada ao arquivo",
    )
    return resultado


def verificar_padrao(dados, padrao):
    """Quantifica discrepâncias em uma nova leitura do padrão escolhido."""
    if isinstance(dados, MedicaoVNA):
        origem = dados.origem
        dados = dados.para_dataframe()
        dados.attrs["descricao_origem"] = origem
    if padrao not in _CANAIS:
        raise ValueError("Selecione OPEN, SHORT, LOAD, ISOLN ou THRU.")
    if dados is None:
        raise ValueError("Abra a leitura de um padrão de controle.")
    if dados.attrs.get("gate_saga") or dados.attrs.get("ajustes_saga") or _simulada(dados):
        raise ValueError("Use uma leitura de controle independente, sem simulação ou gate.")
    canal = _CANAIS[padrao]
    f, db = _validar_curva(dados, canal)
    if padrao in ("LOAD", "ISOLN"):
        pior = np.argmax(db)
        return (
            f"{padrao} · {canal} máximo {db[pior]:.2f} dB em {f[pior] / 1e6:.9g} MHz. "
            "Compare com a especificação da carga ou da isolação da montagem."
        )
    pior = np.argmax(np.abs(db))
    resumo = (
        f"{padrao} · {canal} de {db.min():.2f} a {db.max():.2f} dB. "
        f"Maior desvio de 0 dB em {f[pior] / 1e6:.9g} MHz ({db[pior]:+.2f} dB)."
    )
    coluna = f"{canal}_ang_deg"
    if coluna in dados:
        fase = dados[coluna].to_numpy(dtype=float)
        validos = np.isfinite(fase) & (db > -1000)
        if validos.any():
            alvo = 180 if padrao == "SHORT" else 0
            erro = np.abs((fase[validos] - alvo + 180) % 360 - 180)
            resumo += f" Desvio máximo de fase frente ao ideal de {alvo}°: {erro.max():.2f}°."
            if validos.all():
                alvo_complexo = -1 if padrao == "SHORT" else 1
                distancia = np.abs(_fasores(dados, canal) - alvo_complexo)
                j = int(distancia.argmax())
                resumo += (f" Erro vetorial absoluto frente ao ideal, P95 {np.percentile(distancia,95):.4g}"
                           f" e máximo {distancia[j]:.4g} em {f[j]/1e6:.6g} MHz.")
            else:
                resumo += " Há pontos sem fase confiável. Erro vetorial não calculado."
        else:
            resumo += " Sem fase confiável."
    else:
        resumo += " Sem fase. Verificação somente de magnitude."
    return resumo


class PainelPerfis(ttk.Frame):
    """Operações sobre perfis e medições, sem iniciar uma aquisição USB."""

    def __init__(self, parent, aquisicao):
        super().__init__(parent)
        self._aba = aquisicao
        self._arquivo = None
        self._perfil_nomeado = None
        self._anterior = None
        self._corrigida = None
        acoes = ttk.Frame(self)
        acoes.pack(fill="x")
        self._abrir = ttk.Button(acoes, text="Abrir perfil…", command=self._abrir_perfil)
        self._salvar = ttk.Button(acoes, text="Salvar perfil…", command=self._salvar_perfil)
        self._montar = ttk.Button(acoes, text="Importar padrões…", command=self._importar)
        self._aplicar = ttk.Button(acoes, text="Corrigir curva bruta", command=self._corrigir)
        self._limpar = ttk.Button(acoes, text="Limpar perfil", command=self._remover)
        for botao in (self._abrir, self._salvar, self._montar, self._aplicar, self._limpar):
            botao.pack(side="left", padx=(0, 6))
        self._curvas = ttk.Button(acoes, text="Gráfico dos padrões…", command=self._ver_padroes)
        self._curvas.pack(side="left")
        self._resumo = ttk.Label(self, wraplength=850)
        self._resumo.pack(anchor="w", pady=(4, 0))

        verificacao = ttk.Frame(self)
        verificacao.pack(fill="x", pady=(5, 0))
        ttk.Label(verificacao, text="Curva exibida").pack(side="left", padx=(0, 6))
        self._padrao = ttk.Combobox(verificacao, state="readonly", values=tuple(_CANAIS), width=8)
        self._padrao.current(0)
        self._padrao.pack(side="left", padx=(0, 6))
        self._verificar = ttk.Button(verificacao, text="Verificar padrão", command=self._conferir)
        self._verificar.pack(side="left")
        self._usar_faixa = ttk.Button(
            verificacao, text="Restaurar faixa do perfil", command=self._restaurar_grade
        )
        self._usar_faixa.pack(side="left", padx=6)
        self._exportar = ttk.Button(verificacao, text="Exportar padrões…", command=self._exportar_padroes)
        self._exportar.pack(side="left")
        controle = ttk.Frame(self)
        controle.pack(fill="x", pady=(6, 0))
        ttk.Label(controle, text="Referência medida").pack(side="left", padx=(0, 6))
        self._canal_ref = ttk.Combobox(controle, state="readonly", values=("S11", "S21"), width=6)
        self._canal_ref.current(0)
        self._canal_ref.pack(side="left")
        ttk.Label(controle, text="Limite de |ΔS| (linear, opcional)").pack(side="left", padx=6)
        self._limite_ref = ttk.Entry(controle, width=10)
        self._limite_ref.pack(side="left")
        self._comparar_ref = ttk.Button(controle, text="Comparar com Touchstone…",
                                        command=self._comparar_referencia)
        self._comparar_ref.pack(side="left", padx=6)
        ttk.Label(self, text="Use outra leitura do mesmo dispositivo de controle, na mesma grade e "
                  "no mesmo plano, sem gate. A comparação gera um CSV e mantém o perfil atual.",
                  wraplength=850).pack(anchor="w", pady=(4, 0))
        self._parecer = ttk.Label(self, wraplength=850)
        self._ultima_curva = None
        self._padrao.bind("<<ComboboxSelected>>", lambda _: self._parecer.pack_forget())
        self._canal_ref.bind("<<ComboboxSelected>>", lambda _: self._parecer.pack_forget())
        self._limite_ref.bind("<KeyRelease>", lambda _: self._parecer.pack_forget())

    def atualizar(self, ocupado):
        aba = self._aba
        dados = aba._dados_exibidos
        perfil = aba._calibracao_saga
        if dados is not self._ultima_curva:
            self._ultima_curva = dados
            self._parecer.pack_forget()
        voltar = self._corrigida is not None and self._corrigida is dados
        if not voltar:
            self._anterior = self._corrigida = None
        if perfil is None:
            resumo = "Perfil local disponível após calibrar ou importar padrões."
        else:
            rotulo = self._arquivo if self._perfil_nomeado is perfil else "Perfil local"
            freq = perfil.frequencias_hz
            resumo = (
                f"{rotulo} · {perfil.descricao} · {freq[0] / 1e6:.9g} a {freq[-1] / 1e6:.9g} MHz"
                f" · {len(freq)} pontos"
            )
            if aba._grade_calibrada is None:
                resumo += " · uso em arquivos"
            meta = getattr(perfil, "metadados", None)
            if meta:
                resumo += (f"\nKit {meta['kit']} · {meta['plano']} · {meta['instrumento']} · "
                           f"AVG {meta['avg']} · {meta['utc'][:19]} UTC · modelo ideal de 50 Ω")
            else:
                resumo += "\nSem identificação de kit e plano. Confira antes de aplicar."
            if perfil.avisos:
                resumo += "\n" + " ".join(perfil.avisos)
        self._resumo.configure(text=resumo)
        self._aplicar.configure(text="Voltar à curva bruta" if voltar else "Corrigir curva bruta")
        self._canal_ref.configure(state="disabled" if ocupado else "readonly")
        self._limite_ref.state(["disabled"] if ocupado else ["!disabled"])
        absoluta = dados is not None and not dados.attrs.get("normalizacao_s11")
        bruta = absoluta and "S11_dB" in dados
        if bruta:
            try:
                _exigir_bruta(dados)
            except ValueError:
                bruta = False
        if (
            dados is not None
            and dados is aba._dados_capturados
            and getattr(aba, "_modo_captura", "") != "Sem calibração do usuário"
        ):
            bruta = False
        for botao, permitir in (
            (self._abrir, True),
            (self._montar, True),
            (self._salvar, perfil is not None),
            (self._limpar, perfil is not None),
            (self._exportar, perfil is not None),
            (self._curvas, perfil is not None),
            (self._usar_faixa, aba._grade_calibrada is not None),
            (self._aplicar, voltar or (perfil is not None and bruta)),
            (self._verificar, absoluta and not dados.attrs.get("gate_saga") and not _simulada(dados)),
            (self._comparar_ref, absoluta and not dados.attrs.get("gate_saga") and not _simulada(dados)),
        ):
            botao.state(["!disabled"] if permitir and not ocupado else ["disabled"])

    def _restaurar_grade(self):
        aba = self._aba
        grade = aba._grade_calibrada
        if grade is not None:
            aba._inicio.set(f"{grade.inicio_hz / 1e6:.6f}")
            aba._fim.set(f"{grade.fim_hz / 1e6:.6f}")
            aba._pontos.set(str(grade.pontos))
            aba._media.set("" if grade.media is None else str(grade.media))
            aba._calibracao.current(2)
            aba._status.set("Perfil selecionado para a próxima medição. Confira a montagem e os padrões.")
        else:
            aba._calibracao.current(0)
            aba._status.set("Grade externa disponível para corrigir arquivos. Aquisição USB em modo bruto.")
        aba._atualizar_botoes()

    def _selecionar(self, resultado, nome):
        self._perfil_nomeado, grade = resultado
        self._arquivo = nome
        self._aba._calibracao_saga = self._perfil_nomeado
        self._aba._grade_calibrada = grade
        self._restaurar_grade()

    def _abrir_perfil(self):
        caminho = filedialog.askopenfilename(parent=self, title="Carregar calibração", filetypes=_TIPOS)
        if caminho:
            self._aba._enviar(
                lambda: carregar_perfil(caminho), lambda item: self._selecionar(item, Path(caminho).name)
            )

    def _salvar_perfil(self):
        perfil, grade = self._aba._calibracao_saga, self._aba._grade_calibrada
        tipos = _TIPOS if "THRU_REF" in perfil.padroes else _TIPOS[:1]
        caminho = filedialog.asksaveasfilename(
            parent=self, title="Salvar calibração", filetypes=tipos, defaultextension=".sagacal"
        )
        if caminho:

            def salvo(_):
                self._arquivo = Path(caminho).name
                self._perfil_nomeado = perfil
                self._aba._status.set(f"Perfil salvo em {caminho}")

            self._aba._enviar(lambda: salvar_perfil(caminho, perfil, grade), salvo)

    def _exportar_padroes(self):
        pasta = filedialog.askdirectory(parent=self, title="Salvar conjunto de padrões")
        if pasta:
            perfil = self._aba._calibracao_saga
            self._aba._enviar(
                lambda: exportar_padroes(pasta, perfil),
                lambda local: self._aba._status.set(f"Padrões exportados em {local}"),
            )

    def _remover(self):
        aba = self._aba
        if not messagebox.askyesno("Limpar perfil", "Retirar a calibração local desta sessão?", parent=self):
            return
        aba._calibracao_saga = self._perfil_nomeado = aba._grade_calibrada = None
        if aba._calibracao.current() == 2:
            aba._calibracao.current(0)
        aba._status.set("Perfil local removido da sessão.")
        aba._atualizar_botoes()

    def _ver_padroes(self):
        from saga_canvas import CanvasSaga as FigureCanvasTkAgg
        from matplotlib.backends.backend_tkagg import NavigationToolbar2Tk
        from matplotlib.figure import Figure
        from saga_cursor import CursorCurvas

        tema = self._aba._tema
        perfil = self._aba._calibracao_saga
        janela = tk.Toplevel(self)
        janela.title("Calibração · resposta medida dos padrões")
        figura = Figure(figsize=(9, 5.5), dpi=100, facecolor=tema["fig_fundo"], layout="constrained")
        ax = figura.add_subplot(facecolor=tema["eixos_fundo"])
        canvas = FigureCanvasTkAgg(figura, master=janela)
        from saga_visual import barra_grafico
        barra = barra_grafico(NavigationToolbar2Tk(canvas, janela, pack_toolbar=False))
        barra.pack(side="bottom", fill="x")
        canvas.get_tk_widget().pack(fill="both", expand=True)
        ax.tick_params(colors=tema["suave"])
        ax.set_xlabel("Frequência (MHz)", color=tema["texto"])
        ax.set_ylabel("Magnitude (dB)", color=tema["texto"])
        ax.grid(True, color=tema["acento_2"])
        for i, (nome, z) in enumerate(perfil.padroes.items()):
            nivel = 20 * np.log10(np.maximum(abs(z), 1e-300))
            ax.plot(
                perfil.frequencias_hz / 1e6,
                nivel,
                label=nome,
                color=tema["linhas"][i],
                marker="." if len(z) == 1 else None,
            )
        ax.legend(facecolor=tema["fig_fundo"], labelcolor=tema["texto"])
        janela.cursor = CursorCurvas(
            canvas, ax, formatar_x=lambda x: f"{x:.9g} MHz", formatar_y=lambda y: f"{y:.5g} dB", fixar=True
        )
        canvas.draw_idle()

    def _comparar_referencia(self):
        from saga_controle_rf import exportar
        aba = self._aba
        dados = aba._dados_exibidos
        if not aba.livre() or dados is None:
            return
        self._parecer.pack_forget()
        canal = self._canal_ref.get()
        texto = self._limite_ref.get().strip()
        try:
            limite = float(texto.replace(",", ".")) if texto else None
            if limite is not None and (not np.isfinite(limite) or limite < 0):
                raise ValueError
        except ValueError:
            messagebox.showwarning("Erro vetorial", "Use um limite linear não negativo ou deixe em branco.", parent=self)
            return
        tipos = "*.s1p *.s2p" if canal == "S11" else "*.s2p"
        ref = filedialog.askopenfilename(title=f"Referência de controle · {canal}",
                                          filetypes=[("Touchstone", tipos)], parent=self)
        if not ref:
            return
        nome = filedialog.asksaveasfilename(title="Salvar comparação de controle", parent=self,
            defaultextension=".csv", initialfile=f"controle_{canal}.csv", filetypes=[("CSV","*.csv")])
        if not nome or not aba.livre() or dados is not aba._dados_exibidos:
            return

        def pronto(resumo):
            aba._status.set(f"Comparação de controle salva em {nome}")
            if dados is aba._dados_exibidos:
                self._parecer.configure(text=f"{Path(ref).name} · {resumo} "
                    "Confirme o plano e a independência das leituras. O perfil foi mantido.")
                self._parecer.pack(anchor="w", pady=(4,0))
                aba._agenda.agendar("altura", aba._ajustar_altura)

        aba._status.set("Comparando os fasores com a referência medida…")
        aba._enviar(lambda: exportar(dados, ref, nome, canal, limite), pronto,
                    lambda e: messagebox.showerror("Comparação de controle", str(e), parent=self))

    def _conferir(self):
        try:
            texto = verificar_padrao(self._aba._dados_exibidos, self._padrao.get())
        except ValueError as erro:
            texto = str(erro)
        self._parecer.configure(text=texto)
        self._parecer.pack(anchor="w", pady=(4, 0))
        self._aba._agenda.agendar("altura", self._aba._ajustar_altura)

    def _corrigir(self):
        aba = self._aba
        if self._anterior is not None:
            aba._mostrar_dados(*self._anterior)
            aba._atualizar_botoes()
            return
        anterior = aba._dados_exibidos, aba._nome_exibido, aba._detalhe_exibido
        perfil = aba._calibracao_saga

        def exibir(dados):
            self._anterior, self._corrigida = anterior, dados
            self._perfil_aplicado = perfil
            nome = f"{anterior[1]} · SOL"
            aba._mostrar_dados(dados, nome, dados.attrs["descricao_origem"])
            if dados.attrs.get("reprocessado_por_leitura"):
                aba._status.set(f"SOL aplicado a cada leitura antes da média. AVG {dados.attrs['media_lote']} e dispersão recalculados.")
            else:
                aba._status.set("Correção aplicada à curva bruta. Use Voltar à curva bruta para comparar.")

        aba._enviar(lambda: aplicar_perfil(anterior[0], perfil), exibir)

    def _importar(self):
        janela = tk.Toplevel(self)
        janela.title("Calibração com padrões medidos")
        janela.transient(self.winfo_toplevel())
        janela.grab_set()
        quadro = ttk.Frame(janela, padding=14)
        quadro.pack(fill="both", expand=True)
        quadro.columnconfigure(1, weight=1)
        titulo = (
            "Selecione medições brutas de 50 Ω na mesma grade. OPEN, SHORT e LOAD usam S11. "
            "THRU e isolação usam S21. Para ISOLN, meça com as duas portas terminadas em 50 Ω."
        )
        ttk.Label(quadro, text=titulo, wraplength=550).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8)
        )
        campos = {}

        def procurar(nome):
            tipos = [("Medições do VNA", "*.csv *.s1p *.s2p *.npz registro.json")]
            caminho = filedialog.askopenfilename(parent=janela, title=f"Medição {nome}", filetypes=tipos)
            if caminho:
                campos[nome].set(caminho)

        for linha, nome in enumerate(_CANAIS, 1):
            campos[nome] = tk.StringVar()
            rotulo = nome if nome in _SOL else f"{nome} (opcional)"
            ttk.Label(quadro, text=rotulo).grid(row=linha, column=0, sticky="w")
            ttk.Entry(quadro, textvariable=campos[nome], width=44).grid(
                row=linha, column=1, sticky="ew", padx=6
            )
            ttk.Button(quadro, text="Escolher…", command=lambda p=nome: procurar(p)).grid(
                row=linha, column=2, pady=2
            )
        status = ttk.Label(quadro, wraplength=550)
        status.grid(row=6, column=0, columnspan=3, sticky="w", pady=6)

        def falhou(erro):
            status.configure(text=str(erro))
            montar.state(["!disabled"])

        def pronto(item):
            if item[0].avisos and not messagebox.askyesno(
                    "Conferir padrões", "\n".join(item[0].avisos) + "\nUsar mesmo assim?",
                    default="no", parent=janela):
                falhou("Perfil anterior preservado. Confira os arquivos.")
                return
            janela.destroy()
            self._selecionar(item, "Padrões importados")

        def montar_perfil():
            arquivos = {nome: var.get().strip() for nome, var in campos.items() if var.get().strip()}
            if not set(_SOL).issubset(arquivos):
                status.configure(text="Informe as três medições de reflexão.")
                return
            if "ISOLN" in arquivos and "THRU" not in arquivos:
                status.configure(text="Adicione o THRU para usar a isolação.")
                return
            montar.state(["disabled"])
            status.configure(text="Conferindo os padrões…")
            self._aba._enviar(lambda: importar_padroes(arquivos), pronto, falhou)

        montar = ttk.Button(quadro, text="Criar perfil", style="BotaoAcento.TButton", command=montar_perfil)
        montar.grid(row=7, column=0, columnspan=3, sticky="w")
        janela.protocol("WM_DELETE_WINDOW", lambda: janela.destroy() if self._aba._tarefa is None else None)
