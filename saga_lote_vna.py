"""Controle transacional da média no PC. Sem dependência de Tk ou comandos USB."""
from collections import deque
from hashlib import sha256
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import mkdtemp
from threading import Lock

import numpy as np

from saga_litevna import CapturaCancelada
from saga_medicao import MedicaoVNA, _escrita_atomica


class ControleAVG:
    def __init__(self, alvo):
        if type(alvo) is not int or not 1 <= alvo <= 256:
            raise ValueError("A média exige de 1 a 256 varreduras.")
        self.alvo = alvo
        self.registro = None
        self.assinatura_registro = None
        self.usb_modo = None
        self.dispersao = {}
        self.instrumento = self.media_usb = None
        self._iniciado = False
        self._n = self._epoca = 0
        self._fim = False
        self._lock = Lock()

    def estado(self):
        with self._lock:
            return self._epoca, self._n, self._fim

    def iniciar(self):
        # A interface pode receber Reset entre submit() e a primeira instrução do worker.
        with self._lock:
            if self._iniciado or self._n or self._fim:
                raise ValueError("Use um controle novo por lote.")
            self._iniciado = True

    def reiniciar(self):
        with self._lock:
            if self._fim:
                return False
            self._epoca += 1
            self._n = 0
            return True

    def aceitar(self, epoca):
        with self._lock:
            if epoca != self._epoca or self._fim:
                return False
            self._n += 1
            self._fim = self._n == self.alvo
            return True

    def encerrar(self):
        with self._lock:
            self._fim = True


class _MediaVetorial:
    """Mesmas operações para aquisição e reconstrução em disco. Memória O(pontos)."""
    def __init__(self):
        self.n = 0

    def incluir(self, m):
        if self.n == 0:
            self.f = m.frequencias_hz
            self.soma = [m.s11.copy(), m.s21.copy()]
            self.residuos = [np.zeros_like(self.f, dtype=float) for _ in self.soma]
        else:
            if not np.array_equal(m.frequencias_hz, self.f):
                raise ValueError("A frequência mudou dentro do AVG.")
            for j, v in enumerate((m.s11, m.s21)):
                # Welford para fasores. Guardar o módulo ao quadrado do resíduo.
                with np.errstate(over="ignore", invalid="ignore"):
                    self.residuos[j] += (self.n/(self.n+1)) * np.abs(v-self.soma[j]/self.n)**2
                    self.soma[j] += v
        self.n += 1

    def resultado(self, descricao):
        return MedicaoVNA(self.f, self.soma[0]/self.n, self.soma[1]/self.n, descricao)

    def estatisticas(self):
        resultado = {}
        if self.n < 2:
            return resultado
        for canal, soma in zip(("S11", "S21"), self.residuos):
            desvio = np.sqrt(soma/(self.n-1))
            if np.isfinite(desvio).all():
                j = int(np.argmax(desvio))
                resultado[canal] = {"sigma_max":float(desvio[j]), "f_Hz":int(self.f[j]),
                                    "sigma_mediana":float(np.median(desvio))}
        return resultado


def conferir_espaco(pasta, pontos, media, posicoes=1):
    """Piso dos vetores binários, sem reservar, criar ou apagar arquivos."""
    import shutil
    minimo = 40 * int(pontos) * int(media) * int(posicoes)
    livre = shutil.disk_usage(pasta).free
    if livre < minimo:
        raise OSError(f"Espaço insuficiente para os vetores USB. "
                      f"Mínimo {minimo/1048576:.2f} MiB, disponível {livre/1048576:.2f} MiB.")
    return minimo


class Registro:
    """Um diretório por tentativa. Só lotes concluídos têm uma faixa válida."""
    def __init__(self, raiz, grade, modo, instrumento, controle, correcao):
        raiz = Path(raiz)
        raiz.mkdir(parents=True, exist_ok=True)
        conferir_espaco(raiz, grade.pontos, controle.alvo)
        self.pasta = Path(mkdtemp(prefix=datetime.now().strftime("%Y%m%d_%H%M%S_"), dir=raiz))
        self.controle = controle
        self.numero = 0
        self.hashes = deque(maxlen=controle.alvo)
        self.meta = {
            "formato": "SAGA-AVG-2", "sha256_perfil": None, "inicio_utc": self._agora(),
            "instrumento": str(instrumento), "modo": str(modo),
            "grade": asdict(grade), "passo_hz": int(grade.passo_hz),
            "usb": 3 if grade.calibracao_aparelho else 0,
            "dados": ("Razões fornecidas pelo aparelho com correção solicitada, não verificada"
                      if grade.calibracao_aparelho else "Razões USB antes da correção local"),
            "avg_alvo": controle.alvo,
        }
        if correcao is not None:
            from saga_perfis_vna import salvar_perfil
            salvar_perfil(self.pasta / "perfil.sagacal", correcao, grade)
            self.meta["sha256_perfil"] = sha256((self.pasta / "perfil.sagacal").read_bytes()).hexdigest()
        self.anotar("em curso")

    @staticmethod
    def _agora():
        return datetime.now(timezone.utc).isoformat()

    def guardar(self, m, epoca):
        numero = self.numero + 1
        destino = self.pasta / f"usb_{numero:06d}.npz"
        tmp = destino.with_suffix(".tmp")
        with tmp.open("xb") as arquivo:
            np.savez(arquivo, freq_Hz=m.frequencias_hz, s11=m.s11, s21=m.s21,
                     epoca=epoca, utc=self._agora(), usb=self.meta["usb"],
                     instrumento=self.meta["instrumento"], modo=self.meta["modo"])
        tmp.replace(destino)
        self.numero = numero
        self.hashes.append(sha256(destino.read_bytes()).hexdigest())

    def anotar(self, estado):
        epoca, n, _ = self.controle.estado()
        info = dict(self.meta, estado=estado, atualizado_utc=self._agora(),
                    varreduras=self.numero, reinicios=epoca, aceitas=n)
        if estado == "concluído":
            info["intervalo_inclusivo"] = [self.numero - n + 1, self.numero]
            info["sha256_npz"] = list(self.hashes)
        with _escrita_atomica(self.pasta / "registro.json", encoding="utf-8") as saida:
            json.dump(info, saida, ensure_ascii=False, indent=2, allow_nan=False)


def _ler_npz(caminho, esperado=None):
    from io import BytesIO
    from zipfile import ZipFile, BadZipFile
    from saga_litevna import PONTOS_MAX

    nomes = {"freq_Hz", "s11", "s21", "epoca", "utc", "usb", "instrumento"}
    try:
        with Path(caminho).open("rb") as fd:
            bruto = fd.read(4_100_001)
        if len(bruto) > 4_100_000:
            raise ValueError("Arquivo de leitura USB grande demais.")
        if esperado is not None and sha256(bruto).hexdigest() != esperado:
            raise ValueError(f"Leitura alterada ou incompleta em {Path(caminho).name}.")
        with ZipFile(BytesIO(bruto)) as z:
            infos = z.infolist()
            if "modo.npy" in z.namelist():
                nomes.add("modo")
            if (len(infos) != len(nomes) or set(z.namelist()) != {k + ".npy" for k in nomes}
                    or sum(x.file_size for x in infos) > 4_000_000):
                raise ValueError("Estrutura de arquivo USB desconhecida.")
        with np.load(BytesIO(bruto), allow_pickle=False) as z:
            meta = {k:z[k].item() for k in ("usb", "epoca", "utc", "instrumento")}
            from saga_perfis_vna import _texto, _data_utc
            _data_utc(meta["utc"])
            if "modo" in nomes:
                meta["modo"] = _texto(z["modo"].item(), "modo USB")
            modo = meta["usb"]
            if type(modo) is not int or modo not in (0,3):
                raise ValueError("Modo USB inválido.")
            if (type(meta["epoca"]) is not int or meta["epoca"] < 0
                    or not isinstance(meta["instrumento"], str) or not meta["instrumento"]
                    or not isinstance(meta["utc"], str)):
                raise ValueError("Identificação de leitura USB inválida.")
            if not 1 <= z["freq_Hz"].size <= PONTOS_MAX:
                raise ValueError("Número de pontos USB inválido.")
            if any(z[k].dtype.kind != "c" for k in ("s11", "s21")):
                raise ValueError("Faltam as componentes complexas.")
            descricao = "USB 3 solicitado · correção não verificada" if modo else "USB 0 · sem calibração local"
            return MedicaoVNA(z["freq_Hz"], z["s11"], z["s21"], descricao), meta
    except (BadZipFile, KeyError, TypeError, AttributeError, EOFError) as erro:
        raise ValueError("Arquivo USB inválido ou incompleto.") from erro


def reabrir_usb(caminho):
    """Leitura individual antes da correção local, inclusive se descartada no AVG."""
    m, meta = _ler_npz(caminho)
    dados = m.para_dataframe()
    dados.attrs.update(formato_arquivo="NPZ · " + m.origem,
                       descricao_origem=f"{meta['instrumento']} | {m.origem}",
                       utc=meta["utc"], epoca=meta["epoca"], origem_lote=meta.get("modo"),
                       instrumento_lote=meta["instrumento"], usb_modo=meta["usb"],
                       caminho_local=str(Path(caminho).resolve()),
                       impedancias_ohm=(50, 50), parametros_nao_medidos=("S12", "S22"))
    return dados


def reabrir_lote(caminho, *, detalhar=False, perfil_externo=None, assinatura=None):
    """Reconstrói só a última época de um lote concluído. Nenhum acesso à serial."""
    from saga_litevna import Varredura
    from saga_perfis_vna import carregar_perfil, _sem_repeticao, _data_utc, _texto, conferir_instrumento

    caminho = Path(caminho)
    pasta = caminho.parent
    if caminho.name.lower() != "registro.json" or caminho.stat().st_size > 2_000_000:
        raise ValueError("Escolha o registro.json de um lote.")
    try:
        conteudo = caminho.read_bytes()
        chave_registro = sha256(conteudo).hexdigest()
        if assinatura is not None and assinatura != chave_registro:
            raise ValueError("O registro do AVG mudou. Reabra o lote original antes de corrigir.")
        doc = json.loads(conteudo.decode("utf-8-sig"), object_pairs_hook=_sem_repeticao)
        if doc["formato"] != "SAGA-AVG-2" or doc["estado"] != "concluído":
            raise ValueError("Sem lote íntegro v2 concluído. Abra as leituras NPZ individualmente.")
        _texto(doc["modo"], "modo")
        _texto(doc["instrumento"], "instrumento")
        _data_utc(doc["inicio_utc"])
        _data_utc(doc["atualizado_utc"])
        grade = Varredura(**doc["grade"])
        n, total, epoca = doc["avg_alvo"], doc["varreduras"], doc["reinicios"]
        if (any(type(v) is not int for v in (n, total, epoca, doc["aceitas"], doc["usb"]))
                or not 1 <= n <= 256 or n != doc["aceitas"] or total < n or epoca < 0
                or doc["intervalo_inclusivo"] != [total-n+1, total]
                or doc["usb"] != (3 if grade.calibracao_aparelho else 0)
                or doc["passo_hz"] != grade.passo_hz):
            raise ValueError("Grade, modo ou contagem do lote incompatíveis.")
        hashes = doc["sha256_npz"]
        if not isinstance(hashes, list) or len(hashes) != n:
            raise ValueError("Faltam identificadores das leituras da média.")
        perfil = None
        arquivo = pasta / "perfil.sagacal"
        if doc["sha256_perfil"] is not None:
            if (doc["usb"] or arquivo.stat().st_size > 64_000_000
                    or sha256(arquivo.read_bytes()).hexdigest() != doc["sha256_perfil"]):
                raise ValueError("O perfil não corresponde a este lote.")
            perfil, gp = carregar_perfil(arquivo)
            if gp != grade:
                raise ValueError("O perfil está em outra grade.")
        elif arquivo.exists():
            raise ValueError("Perfil extra na pasta de um lote sem correção local.")
        if perfil_externo is not None:
            if doc["usb"] != 0 or perfil is not None:
                raise ValueError("Use um lote USB 0 sem calibração prévia.")
            perfil = perfil_externo
        if perfil is not None:
            conferir_instrumento(perfil, doc["instrumento"])
        f = grade.inicio_hz + np.arange(grade.pontos, dtype=np.int64) * grade.passo_hz
        acumulador = _MediaVetorial()
        for i, chave in enumerate(hashes, total-n+1):
            if not isinstance(chave, str) or len(chave) != 64:
                raise ValueError("Identificador de leitura inválido.")
            m, meta = _ler_npz(pasta / f"usb_{i:06d}.npz", chave)
            if (meta["usb"] != doc["usb"] or meta["instrumento"] != doc["instrumento"]
                    or ("modo" in meta and meta["modo"] != doc["modo"])
                    or meta["epoca"] != epoca or not np.array_equal(f, m.frequencias_hz)):
                raise ValueError(f"Leitura incompatível com o lote na posição {i}.")
            if perfil is not None:
                m = perfil.aplicar(m)
            acumulador.incluir(m)
        descricao = (perfil.descricao if perfil is not None else m.origem)
        original = f"{doc['instrumento']} | {descricao} | AVG {n} reconstruída"
        media = acumulador.resultado(original)
        resultado = media.para_dataframe()
        if detalhar:
            if n < 2:
                raise ValueError("O desvio amostral exige pelo menos duas leituras aceitas no AVG.")
            resultado["AVG_n"] = n
            resultado["AVG_reinicios"] = epoca
            resultado["USB_modo"] = doc["usb"]
            resultado["USB_media_configurada"] = grade.media
            resultado["perfil_local"] = perfil is not None
            for j, (canal, valores) in enumerate((("S11", media.s11), ("S21", media.s21))):
                sigma = np.sqrt(acumulador.residuos[j]/(n-1))
                if not np.isfinite(sigma).all():
                    raise ValueError(f"Dispersão de {canal} fora da faixa numérica.")
                resultado[canal+"_real"] = valores.real
                resultado[canal+"_imag"] = valores.imag
                resultado[canal+"_sigma_linear"] = sigma
        resultado.attrs.update(formato_arquivo=f"Lote AVG {n} · antes do gate",
                               descricao_origem=original, impedancias_ohm=(50,50),
                               parametros_nao_medidos=("S12","S22"), lote_saga=pasta.name,
                               origem_lote=doc["modo"], instrumento_lote=doc["instrumento"],
                               registro_avg=str(caminho.resolve()), assinatura_registro=chave_registro,
                               caminho_local=str(caminho.resolve()), usb_modo=doc["usb"],
                               media_usb_lote=grade.media, media_lote=n, reinicios_lote=epoca)
        if n > 1:
            resultado.attrs["dispersao_lote"] = acumulador.estatisticas()
        if perfil is not None:
            resultado.attrs["perfil_saga"] = perfil.descricao
        return resultado
    except (KeyError, AttributeError, TypeError, RecursionError, OverflowError) as exc:
        raise ValueError("Registro de lote inválido ou incompleto.") from exc


def exportar_dispersao(registro, destino, *, perfil_externo=None, assinatura=None):
    """Reconstrói os fasores aceitos antes do gate. Não escreve nos NPZ originais."""
    destino = Path(destino)
    if destino.suffix.lower() != ".csv":
        raise ValueError("Escolha uma saída CSV para a dispersão.")
    dados = reabrir_lote(registro, detalhar=True, perfil_externo=perfil_externo, assinatura=assinatura)
    with _escrita_atomica(destino, encoding="utf-8-sig") as fp:
        dados.to_csv(fp, index=False, lineterminator="\n")
    return len(dados), dados.attrs["media_lote"]


def abrir_serie(caminho):
    from saga_reabrir import abrir_medicao
    ext = Path(caminho).suffix.lower()
    if ext == ".npz":
        return reabrir_usb(caminho)
    if ext == ".json":
        return reabrir_lote(caminho)
    return abrir_medicao(caminho)


def medir_media(vna, grade, modo, correcao, repeticoes, cancelado, progresso,
                parcial=None, *, controle=None, pasta=None, identificar_epoca=False):
    """Um único leitor. Reiniciar invalida também o quadro que ainda está em trânsito."""
    ctrl = controle if controle is not None else ControleAVG(repeticoes)
    if type(repeticoes) is not int or ctrl.alvo != repeticoes:
        raise ValueError("Use um controle novo por lote, com o mesmo alvo.")
    ctrl.iniciar()
    ctrl.instrumento = str(vna.identificacao)
    ctrl.usb_modo = 3 if getattr(grade, "calibracao_aparelho", False) else 0
    ctrl.media_usb = getattr(grade, "media", None)
    registro = None
    situacao = "falha"
    try:
        if pasta is not None:
            registro = Registro(pasta, grade, modo, vna.identificacao, ctrl, correcao)
        esperadas = None
        if hasattr(grade, "inicio_hz") and hasattr(grade, "passo_hz"):
            esperadas = int(grade.inicio_hz) + int(grade.passo_hz) * np.arange(grade.pontos, dtype=np.int64)
        while True:
            if cancelado():
                raise CapturaCancelada("Sequência cancelada.")
            epoca, i, _ = ctrl.estado()

            def atualizar(n, total, versao=epoca, indice=i):
                if ctrl.estado()[0] == versao:
                    ponto = (indice * total + n, repeticoes * total)
                    progresso((versao, ponto) if identificar_epoca else ponto)

            def quadro(indices, a, b, versao=epoca):
                if ctrl.estado()[0] == versao:
                    if identificar_epoca:
                        parcial((versao, (indices, a, b)))
                    else:
                        parcial(indices, a, b)

            kwargs = {} if parcial is None else {"parcial": quadro}
            valores = vna.medir(grade, cancelado=cancelado, progresso=atualizar, **kwargs)
            m = MedicaoVNA(*valores, origem=f"{vna.identificacao} | {modo}")
            if registro:
                registro.guardar(m, epoca)
            if cancelado():
                raise CapturaCancelada("Sequência cancelada.")
            if esperadas is None:
                esperadas = m.frequencias_hz
            if not np.array_equal(m.frequencias_hz, esperadas):
                raise ValueError("A grade recebida difere da esperada para a média.")
            if ctrl.estado()[0] != epoca:
                continue
            if correcao is not None:
                m = correcao.aplicar(m)
                if not np.array_equal(m.frequencias_hz, esperadas):
                    raise ValueError("A correção alterou a grade.")
            if i == 0:
                acumulador = _MediaVetorial()
            acumulador.incluir(m)
            if not ctrl.aceitar(epoca):
                continue
            if i + 1 == repeticoes:
                resultado = m if repeticoes == 1 else acumulador.resultado(
                    f"{m.origem} | Média de {repeticoes}")
                ctrl.dispersao = acumulador.estatisticas()
                situacao = "concluído"
                return resultado
    except CapturaCancelada:
        situacao = "cancelado"
        raise
    finally:
        ctrl.encerrar()
        if registro:
            registro.anotar(situacao)
            if situacao == "concluído":
                ctrl.registro = registro.pasta / "registro.json"
                ctrl.assinatura_registro = sha256(ctrl.registro.read_bytes()).hexdigest()
