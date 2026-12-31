"""Geometria planar do editor. Unidades internas em mm, +Y para baixo.
A triangulação de cobre é restrita à fronteira. O mosaico de foto é ilustrativo.
"""
from dataclasses import dataclass
from math import cos, sin, pi, sqrt, fsum, isfinite, isclose
from pathlib import Path
import csv
import re
import numpy as np
from PIL import Image, ImageOps
import shapely as geo
from shapely import affinity
from saga_vetorial_svg import _path, _xml
from saga_medicao import _escrita_atomica

COBRE = "#e7a75c"
MAX_FACES = 100_000
MAX_RES = 1536
MAX_PIXELS = 40_000_000


def controlar(n):
    if n > MAX_FACES:
        raise ValueError(f"A prévia teria {n:,} faces. Reduza o nível ou simplifique o desenho. Máximo de 100 mil.")
    if n < 1:
        raise ValueError("Sem área útil. Ajuste o limiar, a inversão ou o nível de detalhe.")


def grau(v, fim):
    if type(v) is not int or not 0 <= v <= fim:
        raise ValueError(f"Escolha um nível inteiro de 0 a {fim}.")
    return v


def positivo(v, maximo=1e5):
    if not isfinite(v) or not 0 < v <= maximo:
        raise ValueError(f"Use uma medida positiva de até {maximo:g} mm.")
    return v


def _poligonos(g):
    if g.is_empty:
        return
    if g.geom_type == "Polygon":
        if g.area > 0:
            yield g
    elif hasattr(g, "geoms"):
        for parte in g.geoms:
            yield from _poligonos(parte)


def _regiao(g):
    if not g.is_valid:
        g = geo.make_valid(g)
    if g.geom_type not in ("Polygon", "MultiPolygon"):
        g = geo.union_all(list(_poligonos(g)))
    if g.is_empty or g.area <= 0 or not isfinite(g.area):
        raise ValueError("Não sobrou superfície. Confira os contornos, a operação e as dimensões.")
    return g


def carregar(path):
    """Lê somente o primeiro quadro e conserva transparência e proporções."""
    try:
        with Image.open(path, formats=("PNG","JPEG","BMP","TIFF","WEBP")) as im:
            if im.width*im.height > MAX_PIXELS:
                raise ValueError("A imagem excede 40 megapixels. Reduza a resolução do arquivo.")
            im.thumbnail((MAX_RES, MAX_RES), Image.Resampling.LANCZOS)
            return ImageOps.exif_transpose(im).convert("RGBA")
    except Image.DecompressionBombError as exc:
        raise ValueError("Imagem muito grande para o editor.") from exc


def vetorizar(imagem, limiar=128, inverter=False, ruido=2, simplificar=0.8):
    """VTracer recebe uma máscara RGBA. Cada subcaminho mantém sua topologia."""
    import vtracer
    grau(limiar,255)
    grau(ruido,100)
    if not 0 <= simplificar <= 32:
        raise ValueError("A simplificação deve estar entre 0 e 32 pixels.")
    if max(imagem.size) > MAX_RES:
        raise ValueError("Reduza a imagem antes de vetorizar.")
    im = imagem.convert("RGBA")
    lum = np.asarray(im.convert("L"))
    alfa = np.asarray(im.getchannel("A"))
    mascara = ((lum >= limiar) if inverter else (lum < limiar)) & (alfa >= 128)
    if not mascara.any():
        raise ValueError("Nenhum pixel selecionado. Ajuste o limiar ou inverta as cores.")
    if np.count_nonzero(np.diff(mascara,axis=0))+np.count_nonzero(np.diff(mascara,axis=1)) > 320000:
        raise ValueError("Excesso de ruído. Prefira um desenho de alto contraste ou o mosaico colorido.")
    rgba = np.full((*lum.shape,4),255,dtype=np.uint8)
    rgba[mascara,:3] = 0
    cfg = vtracer.Config(clustering="bw", mode="pixel", filter_speckle=ruido, optimize=0)
    try:
        svg = cfg.convert_pixels(rgba.tobytes(), im.width, im.height)
    except BaseException as e:
        if not isinstance(e, Exception) and type(e).__name__!="PanicException":
            raise
        raise ValueError("Falha ao traçar o desenho. Tente reduzir a resolução.") from e
    regioes = []
    for path in _xml(svg):
        if not path.tag.endswith("}path") or "transform" in path.attrib:
            raise ValueError("Formato de caminho do VTracer incompatível.")
        grupos = []
        for bloco in re.split(r"(?=M)", path.attrib["d"]):
            if not bloco.strip():
                continue
            nos, fechado = _path(bloco)
            if not fechado or len(nos)<3:
                continue
            grupos.append(geo.LineString([n[:2] for n in nos]+[nos[0][:2]]))
        if grupos:
            area = geo.build_area(geo.node(geo.MultiLineString(grupos)))
            regioes.extend(_poligonos(area))
        if len(regioes)>10000:
            raise ValueError("Mais de 10 mil ilhas. Aumente o filtro de ruído.")
    if not regioes:
        raise ValueError("O filtro removeu o desenho. Diminua o ruído ou altere o limiar.")
    regiao = _regiao(geo.union_all(regioes))
    if simplificar:
        regiao = regiao.simplify(simplificar, preserve_topology=True)
    return _regiao(regiao)


def dimensionar(g,largura,centro):
    x,y,X,Y = g.bounds
    escala = positivo(largura)/(X-x)
    if (Y-y)*escala > 1e5:
        raise ValueError("Altura maior que 100 mil mm. Reduza a largura.")
    return affinity.affine_transform(g,[escala,0,0,escala,
        centro[0]-escala*(x+X)/2,centro[1]-escala*(y+Y)/2])


def selecao(itens,operacao="União",tolerancia=.05,distancia=0.):
    from saga_editor import segmentos, _pontos
    positivo(tolerancia,100)
    if not itens:
        raise ValueError("Selecione formas no editor antes de abrir esta ferramenta.")
    formas=[]
    n=0
    for obj in itens:
        pts = [obj["nodes"][0][:2]]
        for seg in segmentos(obj):
            pts.extend(_pontos(seg,tolerancia))
            n += 1
            if len(pts)>100_000 or n>50_000:
                raise ValueError("Contorno extenso. Selecione menos formas ou aumente a tolerância.")
        if operacao=="Traço em área":
            if obj["stroke"]=="none" or not obj["width"]:
                raise ValueError("Selecione caminhos com traço e largura positiva.")
            g=geo.LineString(pts).buffer(obj["width"]/2,cap_style="round",join_style="round")
        else:
            if not obj["closed"] or len(pts)<4:
                raise ValueError("Feche as curvas ou use Traço em área para linhas abertas.")
            g=geo.Polygon(pts)
            if not g.is_valid:
                raise ValueError("Há um caminho que cruza a si mesmo. Corrija os nós antes de continuar.")
        formas.append(_regiao(g))
    if operacao in ("Diferença","Interseção","Exclusão") and len(formas)<2:
        raise ValueError("Selecione duas formas ou mais para essa operação.")
    if operacao in ("União","Traço em área"):
        base=geo.union_all(formas)
    elif operacao=="Diferença":
        base=formas[0].difference(geo.union_all(formas[1:]))
    elif operacao=="Interseção":
        base=geo.intersection_all(formas)
    elif operacao=="Exclusão":
        # Árvore equilibrada em lugar de uma longa sequência de operações.
        while len(formas)>1:
            formas=[formas[i].symmetric_difference(formas[i+1]) for i in range(0,len(formas)-1,2)]+(
                [formas[-1]] if len(formas)%2 else [])
        base=formas[0]
    else:
        raise ValueError("Operação desconhecida.")
    if not -10000 <= distancia <= 10000:
        raise ValueError("A expansão deve ficar entre −10000 e 10000 mm.")
    if distancia:
        base=base.buffer(distancia,join_style="mitre")
    return _regiao(base)


def _sentido(faces):
    a,b,c = faces[:,0],faces[:,1],faces[:,2]
    return ((b[:,0]-a[:,0])*(c[:,1]-a[:,1])-(b[:,1]-a[:,1])*(c[:,0]-a[:,0]))/2


def _orientar(faces):
    faces=np.array(faces,dtype=float,copy=True)
    sinal=_sentido(faces)
    if not np.isfinite(faces).all() or np.any(sinal==0):
        raise ValueError("Face degenerada. Simplifique o contorno ou reduza a subdivisão.")
    faces[sinal<0]=faces[sinal<0,::-1]
    return faces


def triangular(g):
    g=_regiao(g)
    partes=geo.get_parts(geo.constrained_delaunay_triangles(g))
    controlar(len(partes))
    coords=geo.get_coordinates(partes).reshape((-1,4,2))[:,:3]
    faces=_orientar(coords)
    if not isclose(float(_sentido(faces).sum()),g.area,rel_tol=2e-8,abs_tol=1e-10):
        raise ValueError("As áreas da malha e do desenho divergem. Revise a geometria.")
    return faces


def subdividir(faces,nivel,fractal=False):
    grau(nivel,10)
    controlar(len(faces)*(3 if fractal else 4)**nivel)
    t=_orientar(faces)
    for _ in range(nivel):
        a,b,c=t[:,0],t[:,1],t[:,2]
        ab,bc,ca = (a+b)*.5,(b+c)*.5,(c+a)*.5
        lotes=[(a,ab,ca),(ab,b,bc),(ca,bc,c)]
        if not fractal:
            lotes.append((ab,bc,ca))
        t=np.concatenate([np.stack(l,axis=1) for l in lotes])
    return _orientar(t)


def koch(nivel):
    grau(nivel,6)
    p=np.array([0.-1j, sqrt(3)/2+.5j, -sqrt(3)/2+.5j])
    for _ in range(nivel):
        t=(np.roll(p,-1)-p)/3
        p=np.stack([p,p+t,p+1.5*t-1j*sqrt(3)/2*t,p+2*t],axis=1).ravel()
    return geo.Polygon(np.column_stack((p.real,p.imag)))


def tapete(nivel):
    grau(nivel,4)
    buracos=[]
    caixas=[(0.,0.,1.)]
    for _ in range(nivel):
        prox=[]
        for x,y,l in caixas:
            d=l/3
            buracos.append([(x+d,y+d),(x+2*d,y+d),(x+2*d,y+2*d),(x+d,y+2*d)])
            prox.extend((x+i*d,y+j*d,d) for i in range(3) for j in range(3) if (i,j)!=(1,1))
        caixas=prox
    return geo.Polygon([(0,0),(1,0),(1,1),(0,1)],buracos)


def sierpinski(largura,centro,nivel,ponte=0.,duplo=False,folga=2.):
    grau(nivel,9)
    positivo(largura)
    if not 0 <= ponte < largura:
        raise ValueError("Use recuo de zero até menos da metade da largura.")
    if duplo and not 0 < folga < largura:
        raise ValueError("A abertura central precisa ser positiva e menor que a largura.")
    h=sqrt(3)/2
    if duplo:
        d=(largura-folga)/2
        b=d/(2*h)
        faces=[[(folga/2,0),(largura/2,b),(largura/2,-b)],
               [(-folga/2,0),(-largura/2,-b),(-largura/2,b)]]
    else:
        b=largura*h/2
        faces=[[(0,-b),(largura/2,b),(-largura/2,b)]]
    t=np.array(faces)+np.asarray(centro)
    if not ponte:
        return subdividir(t,nivel,True)
    if nivel>6:
        raise ValueError("Para pontes, use até 6 níveis.")
    # Recuar cada abertura, mantendo o perímetro externo e a folga de alimentação.
    aberturas=[]
    orig=t
    for _ in range(nivel):
        a,b,c=t[:,0],t[:,1],t[:,2]
        meios=np.stack([(a+b)/2,(b+c)/2,(c+a)/2],axis=1)
        furos=geo.buffer(geo.polygons(meios),-ponte/2,join_style="mitre")
        if geo.is_empty(furos).any():
            raise ValueError("O recuo fecha a menor abertura. Diminua o recuo ou o nível.")
        aberturas.extend(furos)
        t=subdividir(t,1,True)
    return _regiao(geo.union_all(geo.polygons(orig)).difference(geo.union_all(aberturas)))


def mosaico(imagem,largura,centro,pontos):
    """Delaunay colorida de uma foto. Mais pontos nas transições de luminância."""
    positivo(largura)
    if type(pontos)!=int or not 10<=pontos<=5000:
        raise ValueError("Use de 10 a 5000 pontos.")
    w,h=imagem.size
    if min(w,h)<2 or max(w,h)>MAX_RES:
        raise ValueError("Use uma imagem com pelo menos dois pixels por lado.")
    fundo=Image.new("RGBA",imagem.size,"white")
    fundo.alpha_composite(imagem.convert("RGBA"))
    pixels=np.asarray(fundo.convert("RGB"))
    y,x=np.gradient(np.asarray(fundo.convert("L"),dtype=float))
    pesos=2+np.hypot(x,y)
    gerador=np.random.default_rng(67)
    n=min(pontos-4,w*h)
    ids=gerador.choice(w*h,n,replace=False,p=(pesos/pesos.sum()).ravel())
    pts=np.vstack([[(0,0),(w,0),(w,h),(0,h)],np.column_stack([ids%w+.5,ids//w+.5])])
    pecas=geo.get_parts(geo.delaunay_triangles(geo.MultiPoint(pts)))
    t=_orientar(geo.get_coordinates(pecas).reshape((-1,4,2))[:,:3])
    media=t.mean(axis=1)
    am=np.concatenate([media[:,None,:],.6*t+.4*media[:,None,:]],axis=1).astype(int)
    rgb=np.rint(pixels[am[:,:,1],am[:,:,0]].mean(axis=1)).astype(int)
    cores=["#%02x%02x%02x"%tuple(c) for c in rgb]
    return (t-[w/2,h/2])*(largura/w)+centro,cores


@dataclass
class Resultado:
    nome: str
    caminhos: list
    cores: list
    area: float
    faces: object=None
    aviso: str=""

    @property
    def nos(self):
        return sum(map(len,self.caminhos))

    @property
    def caixa(self):
        p=np.concatenate(self.caminhos)
        return (*p.min(axis=0),*p.max(axis=0))


def da_malha(nome,t,cores=None,aviso=""):
    controlar(len(t))
    t=_orientar(t)
    return Resultado(nome,list(t),cores or [COBRE]*len(t),float(_sentido(t).sum()),t,aviso)


def da_regiao(nome,g,saida="Malha",nivel=0):
    g=_regiao(g)
    if saida in ("Malha","Fractalizar"):
        fractal=saida=="Fractalizar"
        return da_malha(nome,subdividir(triangular(g),nivel,fractal),
            aviso="As faces podem se tocar só pelos vértices. Confira a continuidade do cobre." if fractal and nivel else "")
    if saida not in ("Contorno","Cobre"):
        raise ValueError("Escolha a saída do desenho.")
    caminhos=[]
    for p in _poligonos(g):
        if saida=="Cobre" and len(p.interiors):
            caminhos.extend(triangular(p))
        else:
            caminhos.append(np.asarray(p.exterior.coords[:-1]))
            caminhos.extend(np.asarray(r.coords[:-1]) for r in p.interiors)
    controlar(len(caminhos))
    cor="none" if saida=="Contorno" else COBRE
    return Resultado(nome,caminhos,[cor]*len(caminhos),g.area,aviso=(
        "Linhas de referência. Use Exclusão na seleção para recompor os furos." if cor=="none" else
        "Regiões com furos foram decompostas para manter os recortes." if any(p.interiors for p in _poligonos(g)) else ""))


def sao_faces(itens):
    return bool(itens) and all(s["closed"] and len(s["nodes"])==3 and s["fill"]!="none"
        and all(n[0]==n[2]==n[4] and n[1]==n[3]==n[5] for n in s["nodes"]) for s in itens)


def faces_atuais(itens):
    """Preserva exatamente as faces e as cores, inclusive após editar e reabrir."""
    if not sao_faces(itens):
        raise ValueError("Selecione apenas triângulos preenchidos de lados retos.")
    t=np.array([[n[:2] for n in s["nodes"]] for s in itens])
    return da_malha("Faces atuais",t,[s["fill"] for s in itens],
        "Exportação dos triângulos selecionados. A área soma as faces, incluindo sobreposições. Os traços são ignorados.")


def inserir_resultado(editor,r,substituir=False):
    from saga_editor import _item, _camada, _no, selecionaveis, MAX_INTERATIVO
    from copy import deepcopy
    ids=set(editor.sel) if substituir else set()
    if ids-selecionaveis(editor.doc):
        raise ValueError("A seleção contém objetos ocultos ou bloqueados.")
    if substituir and any(s.get("antena") for s in editor._selecionados()):
        raise ValueError("Preserve o modelo paramétrico. Desmarque a substituição.")
    manter=[s for s in editor.doc["items"] if s["id"] not in ids]
    if len(manter)+len(r.caminhos)>10000 or sum(len(s["nodes"]) for s in manter)+r.nos>MAX_INTERATIVO:
        raise ValueError("O editor aceita 10 mil objetos e 30 mil nós. Exporte a malha ou reduza a densidade.")
    doc=deepcopy(editor.doc)
    doc["items"]=[s for s in doc["items"] if s["id"] not in ids]
    camada=_camada(r.nome)
    doc["layers"].append(camada)
    itens=[]
    for pts,cor in zip(r.caminhos,r.cores,strict=True):
        obj=_item(camada["id"],[_no(float(x),float(y)) for x,y in pts],True)
        obj.update(fill=cor,stroke=COBRE if cor=="none" else "none",width=.1 if cor=="none" else 0.)
        itens.append(obj)
    doc["items"].extend(itens)
    if not editor._aplicar(doc,[s["id"] for s in itens]):
        return False
    editor.layer=camada["id"]
    editor.modo.set("Selecionar")
    editor._modo()
    editor._sync()
    editor.ver_selecao()
    editor.mensagem.set(f"{r.nome}  ·  {len(itens)} objetos em nova camada. Clique no fundo para ver sem seleção.")
    return True


def exportar(r,path,altura):
    """CSV em coordenadas da página. OBJ em Y para cima, Z=0, uma unidade por mm."""
    if r.faces is None:
        raise ValueError("Escolha a saída Malha ou Fractalizar antes de exportar.")
    path=Path(path)
    ext=path.suffix.lower()
    if ext not in (".obj",".csv"):
        raise ValueError("Escolha a extensão OBJ ou CSV.")
    with _escrita_atomica(path,"utf-8-sig" if ext==".csv" else "utf-8") as f:
        if ext==".csv":
            out=csv.writer(f)
            out.writerow(["face","x1_mm","y1_mm","x2_mm","y2_mm","x3_mm","y3_mm","area_mm2","cor"])
            for i,(pts,area,cor) in enumerate(zip(r.faces,_sentido(r.faces),r.cores),1):
                out.writerow([i,*pts.ravel().tolist(),float(area),cor])
        else:
            f.write("# SAGA 15.2 / 6.8   mm   +Y up   Z=0\n")
            indices={}
            faces=[]
            for tri in r.faces:
                face=[]
                for x,y in tri[::-1]:
                    p=(float(x),float(altura-y))
                    if p not in indices:
                        indices[p]=len(indices)+1
                        f.write(f"v {p[0]} {p[1]} 0\n")
                    face.append(indices[p])
                faces.append(face)
            for a,b,c in faces:
                f.write(f"f {a} {b} {c}\n")
