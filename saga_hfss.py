"""Intercâmbio do editor planar do SAGA. Todas as dimensões são em mm."""

from dataclasses import asdict, dataclass
import json
from math import isfinite
from pathlib import Path
import re
from unicodedata import normalize

from saga_medicao import _escrita_atomica


@dataclass(frozen=True)
class Camada:
    nome: str
    material: str
    z: float
    espessura: float
    formas: tuple = ()


def retangulo(a, b):
    x, y = a
    u, v = b
    return ((x, y), (u, y), (u, v), (x, v))


def exemplo_patch():
    """Exemplo geométrico de microfita com alimentação contínua no mesmo contorno."""
    placa = retangulo((-30., -25.), (30., 25.))
    topo = ((-1.5, -25.), (1.5, -25.), (1.5, -11.), (18., -11.),
            (18., 17.), (-18., 17.), (-18., -11.), (-1.5, -11.))
    return (Camada("Plano de terra", "copper", -.035, .035, (placa,)),
            Camada("Substrato", "FR4_epoxy", 0., 1.6, (placa,)),
            Camada("Patch", "copper", 1.6, .035, (topo,)))


def numero(valor):
    if isinstance(valor, bool):
        raise ValueError("Use um valor numérico.")
    try:
        x = float(str(valor).strip().replace(",", "."))
    except (ValueError, TypeError, OverflowError):
        raise ValueError("Use números em mm com ponto ou vírgula decimal.") from None
    if not isfinite(x) or abs(x) > 1e6:
        raise ValueError("Confira a dimensão em mm. O limite do editor é de 10⁶ mm.")
    return x


def _lado(a, b, p):
    x = (b[0]-a[0])*(p[1]-a[1]) - (b[1]-a[1])*(p[0]-a[0])
    return 1 if x > 1e-12 else (-1 if x < -1e-12 else 0)


def _cruza(a, b, c, d):
    for i in (0, 1):
        if max(a[i], b[i]) < min(c[i], d[i]) or max(c[i], d[i]) < min(a[i], b[i]):
            return False
    return (_lado(a, b, c)*_lado(a, b, d) <= 0 and _lado(c, d, a)*_lado(c, d, b) <= 0)


def contorno(pontos):
    if not isinstance(pontos, (list, tuple)) or not 3 <= len(pontos) <= 501:
        raise ValueError("Marque entre 3 e 500 vértices por contorno.")
    if any(not isinstance(p, (list, tuple)) or len(p) != 2 for p in pontos):
        raise ValueError("Cada vértice precisa de X e Y em mm.")
    pts = tuple((numero(x), numero(y)) for x, y in pontos)
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    n = len(pts)
    if not 3 <= n <= 500 or len(set(pts)) != n:
        raise ValueError("Use de 3 a 500 vértices diferentes.")
    area2 = 0.
    for i, a in enumerate(pts):
        b, anterior = pts[(i+1) % n], pts[i-1]
        area2 += a[0]*b[1] - b[0]*a[1]
        if not _lado(anterior, a, b) and sum((anterior[k]-a[k])*(b[k]-a[k]) for k in (0,1)) > 0:
            raise ValueError("O contorno volta sobre a mesma aresta.")
        for j in range(i+2, n):
            if (i or j+1 < n) and _cruza(a, b, pts[j], pts[(j+1) % n]):
                raise ValueError("O contorno se cruza. Reposicione os vértices.")
    if abs(area2) < 1e-10:
        raise ValueError("Desenhe um contorno com área positiva.")
    return pts


def validar(camadas, *, exportar=False):
    if not 1 <= len(camadas) <= 64:
        raise ValueError("O desenho precisa ter entre 1 e 64 camadas.")
    nomes, total, normalizadas = set(), 0, []
    for c in camadas:
        if not isinstance(c.nome, str) or not isinstance(c.material, str):
            raise ValueError("Use texto para o nome e o material.")
        nome, material = c.nome.strip(), c.material.strip()
        if not nome or not material or max(len(nome), len(material)) > 80 or not (nome+material).isprintable():
            raise ValueError("Informe nome e material com 1 a 80 caracteres visíveis.")
        if nome.casefold() in nomes:
            raise ValueError("Cada camada deve ter nome próprio.")
        nomes.add(nome.casefold())
        z, esp = numero(c.z), numero(c.espessura)
        if esp <= 0:
            raise ValueError("A espessura do sólido deve ser positiva.")
        if not isinstance(c.formas, (list, tuple)):
            raise ValueError("A lista de formas da camada é inválida.")
        total += len(c.formas)
        if total > 1000:
            raise ValueError("O limite do editor é de 1.000 formas por desenho.")
        formas = tuple(contorno(p) for p in c.formas)
        normalizadas.append(Camada(nome, material, z, esp, formas))
    if exportar and not total:
        raise ValueError("Desenhe ao menos uma forma antes de exportar.")
    return tuple(normalizadas)


def escrever(caminho, texto, encoding="utf-8"):
    with _escrita_atomica(Path(caminho), encoding=encoding) as f:
        f.write(texto)


def salvar_projeto(caminho, camadas, modelo=None):
    dados = {"tipo": "SAGA-CAD-1", "unidade": "mm", "camadas": [asdict(c) for c in validar(camadas)]}
    if modelo is not None:
        from saga_parametrico import especificacao
        dados.update(tipo="SAGA-CAD-2", modelo=especificacao(modelo, camadas))
    texto = json.dumps(dados, ensure_ascii=False, allow_nan=False, indent=2)
    if len(texto.encode("utf-8")) > 16*1024*1024:
        raise ValueError("O desenho supera 16 MB. Reduza o número de contornos antes de salvar.")
    escrever(caminho, texto)


def abrir_projeto(caminho, *, com_modelo=False):
    caminho = Path(caminho)
    if caminho.stat().st_size > 16*1024*1024:
        raise ValueError("O arquivo supera o limite de 16 MB do editor.")
    try:
        obj = json.loads(caminho.read_text(encoding="utf-8-sig"))
        if obj["tipo"] not in ("SAGA-CAD-1","SAGA-CAD-2") or obj["unidade"] != "mm" or not isinstance(obj["camadas"], list):
            raise ValueError
        camadas = [Camada(**c) for c in obj["camadas"]]
    except (TypeError, KeyError, ValueError, RecursionError):
        raise ValueError("Selecione um projeto JSON do editor CAD do SAGA em mm.") from None
    camadas = validar(camadas)
    modelo = None
    if obj["tipo"] == "SAGA-CAD-2":
        from saga_parametrico import ler_modelo
        modelo = ler_modelo(obj.get("modelo"), camadas)
    return (camadas,modelo) if com_modelo else camadas


def _nomes(camadas):
    for i, camada in enumerate(validar(camadas, exportar=True), 1):
        ascii_nome = normalize("NFKD", camada.nome).encode("ascii", "ignore").decode()
        base = re.sub("[^A-Za-z0-9_]+", "_", ascii_nome).strip("_")[:48] or "Camada"
        yield f"L{i:02d}_{base}", camada


def dxf(camadas):
    """DXF ASCII em milímetros com contornos fechados e elevação por camada."""
    pares = []
    layers = list(_nomes(camadas))

    def grupo(*valores):
        pares.extend(str(v) for v in valores)

    grupo(0, "SECTION", 2, "HEADER", 9, "$ACADVER", 1, "AC1015",
          9, "$INSUNITS", 70, 4, 9, "$MEASUREMENT", 70, 1, 0, "ENDSEC")
    grupo(0, "SECTION", 2, "TABLES", 0, "TABLE", 2, "LTYPE", 70, 1,
          0, "LTYPE", 100, "AcDbSymbolTableRecord", 100, "AcDbLinetypeTableRecord",
          2, "CONTINUOUS", 70, 0, 3, "Continuous", 72, 65, 73, 0, 40, "0.0", 0, "ENDTAB")
    grupo(0, "TABLE", 2, "LAYER", 70, len(layers)+1)
    for i, nome in enumerate(["0"] + [n for n, _ in layers]):
        grupo(0, "LAYER", 100, "AcDbSymbolTableRecord", 100, "AcDbLayerTableRecord",
              2, nome, 70, 0, 62, (7, 4, 3, 2, 6, 5)[i % 6], 6, "CONTINUOUS")
    grupo(0, "ENDTAB", 0, "ENDSEC", 0, "SECTION", 2, "ENTITIES")
    for nome, c in layers:
        for forma in c.formas:
            grupo(0, "LWPOLYLINE", 100, "AcDbEntity", 8, nome, 100, "AcDbPolyline",
                  90, len(forma), 70, 1, 38, c.z, 39, c.espessura)
            for x, y in forma:
                grupo(10, x, 20, y)
    grupo(0, "ENDSEC", 0, "EOF")
    return "\n".join(pares)+"\n"


def script_hfss(camadas, modelo=None):
    if modelo is not None:
        from saga_parametrico import Dipolos, especificacao
        especificacao(modelo, camadas)
        if isinstance(modelo,Dipolos):
            objetos = [h.hfss() for h in modelo.hastes()]
            return _gerar_script(objetos)
    objetos = []
    for nome, c in _nomes(camadas):
        for i, pontos in enumerate(c.formas, 1):
            objetos.append(dict(nome=f"{nome}_{i:03d}", material=c.material, espessura=c.espessura,
                                pontos=[[x, y, c.z] for x, y in pontos]))
    return _gerar_script(objetos)


def _gerar_script(objetos):
    # A serialização restringe todos os textos fornecidos pelo usuário a dados.
    return _SCRIPT.replace("__GEOMETRIA__", repr(json.dumps(objetos, ensure_ascii=False, allow_nan=False)))


_SCRIPT = '''"""Gerado pelo SAGA. Use Python externo com PyAEDT e AEDT/HFSS licenciado.
Revise materiais, contatos e dimensões antes de configurar portas, região de
radiação, malha, frequências e solução no HFSS. Este script só cria a geometria.
"""
import json
from pathlib import Path
from ansys.aedt.core import Hfss

OBJETOS = json.loads(__GEOMETRIA__)


def criar():
    destino = Path(__file__).resolve().with_suffix(".aedt")
    if destino.exists():
        raise FileExistsError(f"Já existe {destino}. Escolha outro nome para o script.")
    hfss = Hfss(new_desktop=True, non_graphical=False, close_on_exit=False, design="Antena_SAGA")
    modelo = hfss.modeler
    modelo.model_units = "mm"
    for material in sorted({o["material"] for o in OBJETOS}):
        if not hfss.materials.exists_material(material):
            raise ValueError(f"Material ausente no catálogo do AEDT: {material}")
    for obj in OBJETOS:
        if "raio" in obj:
            corpo = modelo.create_cylinder(orientation="Y", origin=obj["origem"], radius=obj["raio"],
                                          height=obj["altura"], num_sides=0, name=obj["nome"],
                                          material=obj["material"])
            if not corpo:
                raise RuntimeError(f"Falha ao criar o cilindro {obj['nome']}.")
            continue
        folha = modelo.create_polyline(points=obj["pontos"], close_surface=True, cover_surface=True,
                                       name=obj["nome"], material=obj["material"])
        if not folha:
            raise RuntimeError(f"Falha ao criar {obj['nome']}.")
        corpo = modelo.sweep_along_vector(assignment=folha.name, sweep_vector=[0, 0, obj["espessura"]])
        if not corpo or not hfss.assign_material(assignment=folha.name, material=obj["material"]):
            raise RuntimeError(f"Confira o sólido e material de {obj['nome']}.")
    if not hfss.save_project(file_name=str(destino), overwrite=False):
        raise RuntimeError(f"Não foi possível salvar {destino}.")
    print("Geometria salva em", destino)


if __name__ == "__main__":
    criar()
'''
