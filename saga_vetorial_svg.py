"""Subconjunto SVG do SAGA. Geometria em mm, eixo Y para baixo.

A leitura não consulta arquivos nem links. Regiões compostas, texto, imagens,
máscaras e estilos arbitrários exigem conversão prévia em caminhos simples.
"""
from io import StringIO
from math import atan2, ceil, cos, hypot, isfinite, pi, radians, sin, sqrt, tan
import re
import xml.etree.ElementTree as ET

SVG = "http://www.w3.org/2000/svg"
INK = "http://www.inkscape.org/namespaces/inkscape"
INK_LAYER = "{" + INK + "}groupmode"
INK_LABEL = "{" + INK + "}label"
MAX_CHARS = 8 * 1024 * 1024
MAX_ITEMS = 10_000
MAX_NODES = 50_000
MAX_MM = 1_000_000
ID = (1, 0, 0, 1, 0, 0)
PX = 25.4 / 96
UNITS = {"": PX, "px": PX, "mm": 1, "cm": 10, "in": 25.4,
         "pt": 25.4 / 72, "pc": 25.4 / 6, "q": 0.25}
COLORS = {"black": "#000000", "white": "#ffffff", "red": "#ff0000",
          "green": "#008000", "blue": "#0000ff", "yellow": "#ffff00"}
NUM = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
TOKEN = re.compile(NUM + r"|[a-zA-Z]")
HEX = re.compile(r"#[A-Fa-f0-9]{3}(?:[A-Fa-f0-9]{3})?")


def _ok(test, msg):
    if not test:
        raise ValueError(msg)


def _num(v, cap=MAX_MM):
    _ok(type(v) in (int, float) and -cap <= v <= cap and isfinite(v),
        "Número inválido ou fora do limite.")
    return v


def _name(v):
    _ok(isinstance(v, str) and 0 < len(v) <= 128 and v.strip()
        and all(c.isprintable() and c not in '\ufffe\uffff' for c in v),
        "Identificador ou nome de camada inválido.")
    return v


def _color(v):
    _ok(isinstance(v, str) and (v == "none" or HEX.fullmatch(v)),
        "Cor não suportada. Use none ou cor hexadecimal.")
    return v


def validar(doc):
    """Valida sem modificar. Um documento sem traços pode ter uma camada vazia."""
    _ok(isinstance(doc, dict) and _num(doc.get("w")) > 0 and _num(doc.get("h")) > 0,
        "Prancheta inválida.")
    layers, items = doc.get("layers"), doc.get("items")
    _ok(isinstance(layers, list) and 1 <= len(layers) <= 256,
        "Use de 1 a 256 camadas.")
    _ok(isinstance(items, list) and len(items) <= MAX_ITEMS,
        "Limite de 10 mil objetos.")
    ids, seen = set(), set()
    for layer in layers:
        _ok(isinstance(layer, dict) and _name(layer.get("id")) not in ids
            and _name(layer.get("name")) and type(layer.get("visible")) is bool
            and type(layer.get("locked")) is bool, "Camada inválida ou duplicada.")
        ids.add(layer["id"])
    total = 0
    for obj in items:
        _ok(isinstance(obj, dict) and _name(obj.get("id")) not in seen
            and _name(obj.get("layer")) in ids and type(obj.get("closed")) is bool,
            "Caminho duplicado, inválido ou sem camada.")
        seen.add(obj["id"])
        _color(obj.get("stroke"))
        _color(obj.get("fill"))
        _ok(_num(obj.get("width")) >= 0, "Largura negativa.")
        nodes = obj.get("nodes")
        _ok(isinstance(nodes, list) and len(nodes) >= 2, "Use pelo menos dois nós.")
        total += len(nodes)
        _ok(total <= MAX_NODES, "Limite de 50 mil nós.")
        for node in nodes:
            _ok(isinstance(node, (list, tuple)) and len(node) == 6, "Nó inválido.")
            for v in node:
                _num(v)


def _mul(m, n):
    a, b, c, d, e, f = m
    g, h, i, j, k, l = n
    out = (a*g + c*h, b*g + d*h, a*i + c*j, b*i + d*j,
           a*k + c*l + e, b*k + d*l + f)
    return tuple(_num(x, 1e15) for x in out)


def _point(m, x, y):
    a, b, c, d, e, f = m
    return [_num(a*x + c*y + e), _num(b*x + d*y + f)]


def _values(raw, path=False):
    out, pos = [], 0
    arco = None
    for tok in TOKEN.finditer(raw):
        gap = raw[pos:tok.start()].strip()
        s = tok.group()
        cmd = s.isalpha()
        if gap:
            _ok(gap == "," and out and not isinstance(out[-1], str) and not cmd,
                "Separador SVG inválido.")
        if out and pos == tok.start() and not isinstance(out[-1], str) and not cmd:
            _ok(s[0] in "+-.", "Separe os números do SVG.")
        if cmd:
            _ok(path and s.upper() in "MLHVQCSTAZ", f"Comando SVG não aceito ({s}).")
            out.append(s)
            arco = 0 if s.upper() == "A" else None
        else:
            if arco is not None:
                if arco in (3, 4):
                    _ok(s in ("0", "1"), "Separe os indicadores do arco. Use 0 ou 1.")
                arco = (arco+1) % 7
            out.append(_num(float(s), 1e12))
        pos = tok.end()
        _ok(len(out) <= 8 * MAX_NODES + 4, "Excesso de parâmetros.")
    _ok(out and not raw[pos:].strip(), "Lista de números SVG inválida.")
    return out


def _length(raw, root=False):
    m = re.fullmatch("(" + NUM + ")([A-Za-z]*)", raw.strip())
    _ok(m and m[2].lower() in UNITS, "Use mm, cm, in, px, pt, pc ou Q.")
    unit = UNITS[m[2].lower()]
    return _num(float(m[1]) * (unit if root else unit / PX), 1e12)


def _transform(raw):
    _ok(len(raw) <= 2048, "Lista de transformações extensa demais.")
    m = ID
    pos = 0
    for fn in re.finditer(r"([A-Za-z]+)\s*\(([^()]*)\)", raw):
        _ok(raw[pos:fn.start()].strip() in (("", ",") if pos else ("",)),
            "Transformação SVG inválida.")
        pos = fn.end()
        a = _values(fn[2])
        if fn[1] == "translate" and len(a) in (1, 2):
            n = (1, 0, 0, 1, a[0], a[1] if len(a) == 2 else 0)
        elif fn[1] == "scale" and len(a) in (1, 2):
            n = (a[0], 0, 0, a[-1], 0, 0)
        elif fn[1] == "matrix" and len(a) == 6:
            n = a
        elif fn[1] == "rotate" and len(a) in (1, 3):
            x, y = a[1:] if len(a) == 3 else (0, 0)
            c, s = cos(radians(a[0])), sin(radians(a[0]))
            n = (c, s, -s, c, x-c*x+s*y, y-s*x-c*y)
        else:
            raise ValueError("Transformação fora do subconjunto aceito.")
        _ok(n[0]*n[3] != n[1]*n[2], "Transformação singular.")
        m = _mul(m, n)
    _ok(pos and not raw[pos:].strip(), "Transformação incompleta.")
    return m


def _canvas(tag):
    view = _values(tag.get("viewBox")) if "viewBox" in tag.attrib else None
    if view is not None:
        _ok(len(view) == 4 and min(view[2:]) > 0, "viewBox inválido.")
    if "width" in tag.attrib and "height" in tag.attrib:
        w, h = (_length(tag.get(k), True) for k in ("width", "height"))
    else:
        _ok(view and "width" not in tag.attrib and "height" not in tag.attrib,
            "Informe largura e altura ou somente viewBox.")
        w, h = view[2]*PX, view[3]*PX
    _ok(_num(w) > 0 and _num(h) > 0, "Dimensões inválidas.")
    if view is None:
        return w, h, (PX, 0, 0, PX, 0, 0)
    x, y, cw, ch = view
    sx, sy = _num(w/cw, 1e12), _num(h/ch, 1e12)
    aspect = " ".join(tag.get("preserveAspectRatio", "xMidYMid meet").split())
    if aspect in ("xMidYMid", "xMidYMid meet"):
        sx = sy = min(sx, sy)
    elif aspect != "none":
        raise ValueError("Use xMidYMid meet ou none.")
    return w, h, (sx, 0, 0, sy, (w - cw*sx)/2 - x*sx, (h - ch*sy)/2 - y*sy)


def _node(x, y):
    return [x, y, x, y, x, y]


def _arco(nodes, rx, ry, graus, longo, horario, X, Y):
    """Conversão SVG 2 B.2.4. Aproxima a elipse por cúbicas de até 45 graus."""
    _ok(longo in (0, 1) and horario in (0, 1), "Use 0 ou 1 nos indicadores de arco.")
    x, y = nodes[-1][:2]
    if x == X and y == Y:
        return
    rx, ry = abs(rx), abs(ry)
    if not rx or not ry:
        nodes.append(_node(X, Y))
        return
    _ok(min(rx, ry) >= 1e-12, "Raio SVG abaixo da precisão aceita.")
    ang = radians(graus % 360)
    c, s = cos(ang), sin(ang)
    # Meia corda em coordenadas normalizadas da elipse.
    u = ((x-X)*c + (y-Y)*s)/(2*rx)
    v = ((y-Y)*c - (x-X)*s)/(2*ry)
    d = hypot(u, v)
    _ok(isfinite(d) and d > 1e-14, "Arco fora da precisão numérica.")
    if d > 1:
        rx, ry, u, v, d = rx*d, ry*d, u/d, v/d, 1.
    k = (-1 if longo == horario else 1)*sqrt(max(0., 1-d*d))/d
    a, b = k*v, -k*u
    cx = (x+X)/2 + c*rx*a - s*ry*b
    cy = (y+Y)/2 + s*rx*a + c*ry*b
    ini = atan2(v-b, u-a)
    delta = atan2(-v-b, -u-a) - ini
    if horario and delta < 0:
        delta += 2*pi
    if not horario and delta > 0:
        delta -= 2*pi
    n = max(1, ceil(abs(delta)/(pi/4)))
    _ok(len(nodes)+n <= MAX_NODES+1, "Excesso de nós após converter arcos.")
    passo = delta/n
    alca = 4*tan(passo/4)/3

    def pos(t):
        p, q = cos(t), sin(t)
        return (cx+c*rx*p-s*ry*q, cy+s*rx*p+c*ry*q,
                -c*rx*q-s*ry*p, -s*rx*q+c*ry*p)

    _, _, dx, dy = pos(ini)
    for i in range(1, n+1):
        anterior = nodes[-1]
        anterior[4:] = [anterior[0]+alca*dx, anterior[1]+alca*dy]
        x, y, dx, dy = pos(ini+i*passo)
        if i == n:
            x, y = X, Y
        nodes.append([x, y, x-alca*dx, y-alca*dy, x, y])


def _retangulo(x, y, w, h, rx, ry):
    _ok(rx >= 0 and ry >= 0, "Raio de canto negativo.")
    rx, ry = min(rx, w/2), min(ry, h/2)
    if not rx or not ry:
        return [_node(x, y), _node(x+w, y), _node(x+w, y+h), _node(x, y+h)]
    nos = [_node(x+rx, y)]
    for a, b, X, Y in ((x+w-rx, y, x+w, y+ry),
                        (x+w, y+h-ry, x+w-rx, y+h),
                        (x+rx, y+h, x, y+h-ry),
                        (x, y+ry, x+rx, y)):
        if nos[-1][:2] != [a, b]:
            nos.append(_node(a, b))
        _arco(nos, rx, ry, 0, 0, 1, X, Y)
    nos[0][2:4] = nos.pop()[2:4]
    return nos


def _path(raw):
    args = _values(raw, path=True)
    _ok(args[0] in ("M", "m"), "O caminho deve começar com M.")
    nodes = []
    i, x, y = 0, 0, 0
    previous, control = None, None
    while i < len(args):
        if isinstance(args[i], str):
            cmd = args[i]
            i += 1
        op = cmd.upper()
        if op == "Z":
            _ok(i == len(args), "Separe os subcaminhos antes de importar.")
            if len(nodes) > 1 and nodes[-1][:2] == nodes[0][:2]:
                nodes[0][2:4] = nodes.pop()[2:4]
            return nodes, True
        _ok(op != "M" or not nodes, "Use um subcaminho por objeto.")
        n = {"M": 2, "L": 2, "H": 1, "V": 1, "Q": 4, "C": 6, "S": 4, "T": 2, "A": 7}[op]
        a = args[i:i+n]
        _ok(len(a) == n and all(not isinstance(u, str) for u in a),
            "Faltam coordenadas no caminho.")
        i += n
        if op == "A":
            if cmd.islower():
                a[5] += x
                a[6] += y
            _arco(nodes, *a)
            _ok(len(nodes) <= MAX_NODES + 1, "Caminho extenso demais.")
            x, y = a[5:]
            previous, control = op, None
            continue
        if cmd.islower():
            a = [v + (y if j % 2 or op == "V" else x) for j, v in enumerate(a)]
        if op in ("S", "T"):
            op = "C" if op == "S" else "Q"
            u, v = control if previous == op else (x, y)
            a = [2*x-u, 2*y-v, *a]
        if op == "H":
            a.append(y)
        if op == "V":
            a.insert(0, x)
        nx, ny = a[-2:]
        node = _node(nx, ny)
        if op == "C":
            nodes[-1][4:] = a[:2]
            node[2:4] = a[2:4]
        if op == "Q":
            u, v = a[:2]
            nodes[-1][4:] = [(x+2*u)/3, (y+2*v)/3]
            node[2:4] = [(nx+2*u)/3, (ny+2*v)/3]
        previous = op
        control = a[-4:-2] if op in ("Q", "C") else None
        if op == "M":
            cmd = "l" if cmd.islower() else "L"
        nodes.append(node)
        _ok(len(nodes) <= MAX_NODES + 1, "Caminho extenso demais.")
        x, y = nx, ny
    return nodes, False


def _shape(tag, kind):
    def value(key):
        return _length(tag.get(key, "0"))
    if kind == "path":
        return _path(tag.get("d", ""))
    if kind in ("polygon", "polyline"):
        a = _values(tag.get("points", ""))
        _ok(len(a) % 2 == 0 and 4 <= len(a) <= 2*MAX_NODES, "Pontos inválidos.")
        return [_node(a[i], a[i+1]) for i in range(0, len(a), 2)], kind == "polygon"
    if kind == "line":
        return [_node(value("x"+i), value("y"+i)) for i in ("1", "2")], False
    if kind == "rect":
        x, y, w, h = map(value, ("x", "y", "width", "height"))
        _ok(w > 0 and h > 0, "Retângulo sem área.")
        rx = value("rx") if tag.get("rx", "auto") != "auto" else None
        ry = value("ry") if tag.get("ry", "auto") != "auto" else None
        if rx is None:
            rx = ry if ry is not None else 0
        if ry is None:
            ry = rx
        return _retangulo(x, y, w, h, rx, ry), True
    cx, cy = value("cx"), value("cy")
    rx, ry = (value("r"),)*2 if kind == "circle" else (value("rx"), value("ry"))
    _ok(rx > 0 and ry > 0, "Raio inválido.")
    k = 4*(sqrt(2)-1)/3
    out = []
    for u, v in [(1, 0), (0, 1), (-1, 0), (0, -1)]:
        x, y, dx, dy = cx+rx*u, cy+ry*v, -rx*v*k, ry*u*k
        out.append([x, y, x-dx, y-dy, x+dx, y+dy])
    return out, True

_ATTRS = {
    "svg": "version viewBox width height preserveAspectRatio",
    "g": "data-saga-layer data-saga-locked display",
    "path": "d data-saga-id data-saga-rank data-saga-ends",
    "polygon": "points", "polyline": "points",
    "rect": "x y width height rx ry", "line": "x1 y1 x2 y2",
    "circle": "cx cy r", "ellipse": "cx cy rx ry",
}
_PAINT = {"fill", "stroke", "stroke-width"}


def _style(elem, previous):
    paint = previous.copy()
    for k in _PAINT:
        if k in elem.attrib:
            paint[k] = elem.get(k).strip()
    for part in elem.get("style", "").split(";"):
        if part.strip():
            k, sep, v = part.partition(":")
            _ok(sep and k.strip() in _PAINT, "Estilo SVG não aceito.")
            paint[k.strip()] = v.strip()
    for k in ("stroke", "fill"):
        paint[k] = _color(COLORS.get(paint[k].lower(), paint[k]))
    _ok(_length(paint["stroke-width"]) >= 0, "Largura negativa.")
    return paint


def _xml(raw):
    _ok(isinstance(raw, str) and len(raw) <= MAX_CHARS, "SVG inválido ou extenso demais.")
    _ok(raw.count("<") <= 50_000, "Excesso de elementos SVG.")
    raw = raw.removeprefix("\ufeff")
    _ok(not re.search(r"<!(?!--)|<\?(?!xml\s)|\x00", raw, re.I),
        "DTD, entidades declaradas e instruções externas são proibidas.")
    try:
        tree = ET.iterparse(StringIO(raw), events=("start", "end"))
        depth, count = 0, 0
        for evt, elem in tree:
            if evt == "start":
                depth += 1
                count += 1
                _ok(depth <= 40 and count <= 25_000 and len(elem.attrib) <= 48,
                    "Árvore SVG extensa ou profunda demais.")
            else:
                depth -= 1
        return tree.root
    except (ET.ParseError, UnicodeError, LookupError) as exc:
        raise ValueError("XML inválido.") from exc


def ler_svg(text):
    """Interpreta um documento em memória. Nunca modifica o modelo aberto."""
    root = _xml(text)
    ns = "{" + SVG + "}" if root.tag == "{" + SVG + "}svg" else ""
    _ok(root.tag == ns + "svg", "Esperado um documento SVG.")
    w, h, base = _canvas(root)
    layers, items, ranks = [], [], []
    total, default_id = 0, None
    reservados = {elem.get(k) for elem in root.iter() for k in ("data-saga-id", "data-saga-layer")}
    contadores = {"S":0, "L":0}

    def livre(prefixo):
        while True:
            contadores[prefixo] += 1
            novo = prefixo + str(contadores[prefixo])
            if novo not in reservados:
                return novo

    def visit(elem, m, parent_style, layer_id=None):
        nonlocal total, default_id
        _ok(ns or not elem.tag.startswith("{"), "Namespace fora de SVG.")
        _ok(elem.tag.startswith(ns), "Namespace externo não aceito.")
        kind = elem.tag[len(ns):]
        _ok(kind in _ATTRS and (kind != "svg" or elem is root),
            "Objeto SVG não aceito. Converta em caminho simples.")
        _ok(not (elem.text or "").strip() and not (elem.tail or "").strip(),
            "Texto não é geometria. Converta em caminhos.")
        allowed = set(_ATTRS[kind].split()) | _PAINT | {"id", "style", "transform"}
        if kind == "g":
            allowed.update((INK_LAYER, INK_LABEL))
        _ok(all(len(v) <= (MAX_CHARS if k in ("d", "points") else 4096)
                for k, v in elem.attrib.items()), "Atributo SVG extenso demais.")
        _ok(not set(elem.attrib).difference(allowed),
            "Atributo SVG não aceito. Exporte como SVG simples.")
        if "transform" in elem.attrib:
            _ok(kind != "svg", "Aplique a transformação da raiz ao grupo.")
            m = _mul(m, _transform(elem.get("transform")))
        style = _style(elem, parent_style)
        if kind in ("g", "svg"):
            if kind == "g" and (elem.get(INK_LAYER) == "layer" or "data-saga-layer" in elem.attrib):
                _ok(layer_id is None, "Achate as subcamadas antes da importação.")
                _ok(len(layers) < 256 and elem.get("display", "inline") in ("inline", "none")
                    and elem.get("data-saga-locked", "0") in ("0", "1"), "Camada inválida.")
                layer_id = elem.attrib["data-saga-layer"] if "data-saga-layer" in elem.attrib else livre("L")
                layers.append(dict(id=layer_id,
                                   name=elem.get(INK_LABEL, elem.get("id", layer_id)),
                                   visible=elem.get("display") != "none",
                                   locked=elem.get("data-saga-locked") == "1"))
            else:
                _ok("display" not in elem.attrib and "data-saga-locked" not in elem.attrib,
                    "Use visibilidade e bloqueio somente em camadas.")
            for child in elem:
                visit(child, m, style, layer_id)
            return
        _ok(not len(elem), "Uma forma não pode conter outras formas.")
        if layer_id is None:
            if default_id is None:
                default_id = livre("L")
                layers.append(dict(id=default_id, name="Importado", visible=True, locked=False))
            layer_id = default_id
        nodes, closed = _shape(elem, kind)
        _ok(len(nodes) >= 2, "Caminho sem segmentos.")
        total += len(nodes)
        _ok(total <= MAX_NODES and len(items) < MAX_ITEMS, "Excesso de nós ou objetos.")
        if "data-saga-ends" in elem.attrib:
            ends = _values(elem.get("data-saga-ends"))
            _ok(len(ends) == 4 and not closed, "Alças externas inválidas.")
            nodes[0][2:4], nodes[-1][4:] = ends[:2], ends[2:]
        converted = []
        for node in nodes:
            converted.append(_point(m, *node[:2]) + _point(m, *node[2:4])
                             + _point(m, *node[4:]))
        a, b, c, d, _, _ = m
        u, v = hypot(a, b), hypot(c, d)
        _ok(min(u,v)>1e-12 and abs(a*d-b*c)>1e-12*u*v, "Escala degenerada.")
        width = _length(style["stroke-width"])
        if style["stroke"] != "none" and width > 0:
            _ok(abs(u-v) <= 1e-9*max(u, v) and abs(a*c+b*d) <= 1e-9*u*v,
                "Traço com escala desigual. Converta o contorno em caminho preenchido.")
        items.append(dict(id=elem.attrib["data-saga-id"] if "data-saga-id" in elem.attrib else livre("S"),
                          layer=layer_id, nodes=converted, closed=closed, width=width*u,
                          stroke=style["stroke"], fill=style["fill"]))
        rank = elem.get("data-saga-rank")
        if rank is not None:
            _ok(re.fullmatch(r"[0-9]{1,5}", rank), "Ordem inválida.")
            ranks.append(int(rank))

    visit(root, base, {"stroke": "none", "fill": "#000000", "stroke-width": "1"})
    if not layers:
        layers.append(dict(id="L1", name="Importado", visible=True, locked=False))
    if ranks:
        _ok(len(ranks) == len(items) == len(set(ranks)), "Ordem de objetos inconsistente.")
        items = [obj for _, obj in sorted(zip(ranks, items))]
    result = dict(w=w, h=h, layers=layers, items=items)
    validar(result)
    return result


def _coords(values):
    return " ".join(str(v) for v in values)


def _d(obj):
    nodes = obj["nodes"]
    parts = ["M" + _coords(nodes[0][:2])]
    for i in range(1, len(nodes) + int(obj["closed"])):
        p, q = nodes[i-1], nodes[i % len(nodes)]
        if list(p[:2]) == list(p[4:]) and list(q[:2]) == list(q[2:4]):
            parts.append("L" + _coords(q[:2]))
        else:
            parts.append("C" + _coords([*p[4:], *q[2:4], *q[:2]]))
    if obj["closed"]:
        parts.append("Z")
    return " ".join(parts)


def gerar_svg(doc):
    """Produz SVG textual, mm explícitos e ordem de camadas preservada."""
    validar(doc)
    w, h = doc["w"], doc["h"]
    root = ET.Element("svg", {"xmlns": SVG, "xmlns:inkscape": INK,
                             "width": f"{w}mm", "height": f"{h}mm",
                             "viewBox": f"0 0 {w} {h}"})
    groups = {}
    for layer in doc["layers"]:
        attrs = {"inkscape:groupmode": "layer", "inkscape:label": layer["name"],
                 "data-saga-layer": layer["id"],
                 "data-saga-locked": str(int(layer["locked"]))}
        if not layer["visible"]:
            attrs["display"] = "none"
        groups[layer["id"]] = ET.SubElement(root, "g", attrs)
    for rank, obj in enumerate(doc["items"]):
        attrs = {"data-saga-id": obj["id"], "data-saga-rank": str(rank),
                 "stroke": obj["stroke"], "fill": obj["fill"],
                 "stroke-width": str(obj["width"]), "d": _d(obj)}
        if not obj["closed"]:
            a, b = obj["nodes"][0], obj["nodes"][-1]
            attrs["data-saga-ends"] = _coords([*a[2:4], *b[4:]])
        ET.SubElement(groups[obj["layer"]], "path", attrs)
    svg = ET.tostring(root, encoding="unicode")
    _ok(len(svg) <= MAX_CHARS, "Reduza a quantidade de formas antes da exportação.")
    return svg
