"""Modelos de antena em mm, exceto a distância entre os eixos, dada em m."""
from dataclasses import asdict, dataclass, fields, replace
from math import cos, sin, radians, pi, sqrt

from saga_hfss import Camada, contorno, numero, retangulo, validar


def _normalizar(modelo):
    for item in fields(modelo):
        v = getattr(modelo, item.name)
        if item.type is float:
            v = numero(v)
            if v <= 0:
                raise ValueError("As dimensões devem ser maiores que zero.")
        elif isinstance(v, str):
            v = v.strip()
            if not v or len(v) > 80 or not v.isprintable():
                raise ValueError("Indique um material com até 80 caracteres visíveis.")
        else:
            raise ValueError("O material precisa de um nome.")
        object.__setattr__(modelo, item.name, v)


@dataclass(frozen=True)
class Patch:
    placa_x: float = 60.
    placa_y: float = 50.
    largura: float = 36.
    altura: float = 28.
    trilha: float = 3.
    alimentacao: float = 14.
    esp_substrato: float = 1.6
    esp_metal: float = .035
    substrato: str = "FR4_epoxy"
    metal: str = "copper"
    epsilon_r: float = 4.4
    alvo_mhz: float = 2450.

    def __post_init__(self):
        _normalizar(self)
        if self.epsilon_r < 1:
            raise ValueError("Use εr maior ou igual a 1 para o modelo de microfita.")
        if self.largura > self.placa_x or self.altura+self.alimentacao > self.placa_y:
            raise ValueError("A placa deve acomodar o patch e a linha de alimentação.")
        if self.trilha >= self.largura:
            raise ValueError("Use uma linha de alimentação mais estreita que o patch.")

    def camadas(self):
        x, y = self.placa_x/2, self.placa_y/2
        w, t = self.largura/2, self.trilha/2
        base, topo = self.alimentacao-y, self.alimentacao-y+self.altura
        placa = retangulo((-x,-y), (x,y))
        perfil = ((-t,-y),(t,-y),(t,base),(w,base),(w,topo),(-w,topo),(-w,base),(-t,base))
        return validar((Camada("Plano de terra",self.metal,-self.esp_metal,self.esp_metal,(placa,)),
                        Camada("Substrato",self.substrato,0.,self.esp_substrato,(placa,)),
                        Camada("Patch",self.metal,self.esp_substrato,self.esp_metal,(perfil,))))


# Modelo de linha de transmissão, unidades de projeto em mm e MHz.
_C_MM_MHZ = 299_792.458


@dataclass(frozen=True)
class EstimativaPatch:
    largura: float
    altura: float
    h: float
    epsilon_r: float
    epsilon_ef: float
    franja_l: float
    franja_w: float
    frequencia_mhz: float

    @property
    def l_ef(self):
        return self.altura+2*self.franja_l

    @property
    def w_ef(self):
        return self.largura+2*self.franja_w

    def aplicar(self,patch,manter_margens=True):
        """Preserva a linha de alimentação. O plano de terra acompanha a placa."""
        x,y=patch.placa_x,patch.placa_y
        if manter_margens:
            x=self.largura+(x-patch.largura)
            y=self.altura+(y-patch.altura)
        return replace(patch,placa_x=x,placa_y=y,largura=self.largura,altura=self.altura,
                       esp_substrato=self.h,epsilon_r=self.epsilon_r,alvo_mhz=self.frequencia_mhz)


def _franja(v,h,er):
    if min(h,v) <= 0 or er < 1:
        raise ValueError("Use dimensões positivas e εr maior ou igual a 1.")
    if v < h:
        raise ValueError("Modelo de substrato fino. W e L devem ser pelo menos iguais a h.")
    if h < 1e-6:
        raise ValueError("Confira a espessura do substrato em milímetros.")
    ef=(er+1)/2+(er-1)/(2*sqrt(1+12*h/v))
    delta=.412*h*((ef+.3)*(v/h+.264))/((ef-.258)*(v/h+.8))
    return ef,delta


def estimar_patch(largura,altura,h,epsilon_r):
    """Frequência ideal na direção da linha (Y). Wef é só referência transversal."""
    w,l,h,er=map(numero,(largura,altura,h,epsilon_r))
    ef,dl=_franja(w,h,er)
    _,dw=_franja(l,h,er)
    f=_C_MM_MHZ/(2*(l+2*dl)*sqrt(ef))
    return EstimativaPatch(w,l,h,er,ef,dl,dw,f)


def sintetizar_patch(alvo_mhz,h,epsilon_r):
    f,h,er=map(numero,(alvo_mhz,h,epsilon_r))
    if f <= 0 or er < 1:
        raise ValueError("Use frequência positiva em MHz e εr maior ou igual a 1.")
    w=numero((_C_MM_MHZ/2)/f*sqrt(2/(er+1)))
    ef,dl=_franja(w,h,er)
    l=numero((_C_MM_MHZ/2)/f/sqrt(ef)-2*dl)
    if l <= 0:
        raise ValueError("A franja excede o comprimento disponível. Reveja h e a frequência.")
    return estimar_patch(w,l,h,er)


@dataclass(frozen=True)
class Dipolos:
    comprimento_a_mm: float = 60.
    raio_a_mm: float = .5
    comprimento_b_mm: float = 60.
    raio_b_mm: float = .5
    distancia_m: float = 1.
    vao_mm: float = 1.
    material_a: str = "copper"
    material_b: str = "copper"

    def __post_init__(self):
        _normalizar(self)
        menor = min(self.comprimento_a_mm,self.comprimento_b_mm)
        if self.vao_mm >= menor:
            raise ValueError("O vão central precisa ser menor que o comprimento de cada dipolo.")
        if self.distancia_m*1000 <= self.raio_a_mm+self.raio_b_mm:
            raise ValueError("Os dois cilindros se interceptam. Aumente a distância entre os eixos.")
        if self.distancia_m*500 + max(self.raio_a_mm,self.raio_b_mm) > 1e6:
            raise ValueError("Os eixos dos dipolos excedem o limite do editor.")

    def para_simulador(self):
        return (self.comprimento_a_mm,self.raio_a_mm,self.comprimento_b_mm,
                self.raio_b_mm,self.distancia_m)

    def hastes(self):
        """Cada elemento descreve um cilindro maciço de eixo +Y."""
        d = 500.*self.distancia_m
        for i,(x,l,r,m) in enumerate(((-d,self.comprimento_a_mm,self.raio_a_mm,self.material_a),
                                      (d,self.comprimento_b_mm,self.raio_b_mm,self.material_b))):
            for j,y in enumerate((-l/2.,self.vao_mm/2.)):
                yield Haste(i,j,x,y,r,(l-self.vao_mm)/2.,m)

    def camadas(self):
        dados = []
        for i in (0,1):
            p,q = (h for h in self.hastes() if h.torre == i)
            dados.append(Camada("Dipolo "+"AB"[i],p.material,-p.r,2*p.r,(p.projecao(),q.projecao())))
        return validar(dados)


@dataclass(frozen=True)
class Haste:
    torre: int
    indice: int
    x: float
    y: float
    r: float
    altura: float
    material: str

    def projecao(self):
        return retangulo((self.x-self.r, self.y), (self.x+self.r, self.y+self.altura))

    def hfss(self):
        return dict(nome=f"Dipolo_{'AB'[self.torre]}_{self.indice+1}",
                    material=self.material, origem=[self.x,self.y,0.], raio=self.r, altura=self.altura)

    def faces(self, segmentos=24):
        a, b = [tuple((self.x+self.r*cos(2*pi*i/segmentos), y,
                       self.r*sin(2*pi*i/segmentos)) for i in range(segmentos))
                for y in (self.y, self.y+self.altura)]
        yield a
        yield b[::-1]
        for i in range(segmentos):
            yield a[i-1], b[i-1], b[i], a[i]


def especificacao(modelo, camadas):
    if not isinstance(modelo, (Patch,Dipolos)) or modelo.camadas() != tuple(camadas):
        raise ValueError("As cotas paramétricas e os contornos do desenho são incompatíveis.")
    return {"familia":"dipolos" if isinstance(modelo,Dipolos) else "patch","cotas":asdict(modelo)}


def ler_modelo(dados, camadas):
    try:
        cls = {"patch":Patch,"dipolos":Dipolos}[dados["familia"]]
        valores = dados["cotas"]
        if cls is Patch and isinstance(valores,dict):
            valores = {"epsilon_r":4.4, "alvo_mhz":2450., **valores}
        if set(valores) != {f.name for f in fields(cls)}:
            raise ValueError
        modelo = cls(**valores)
    except (TypeError,KeyError,ValueError):
        raise ValueError("Os parâmetros do modelo CAD são inválidos.") from None
    especificacao(modelo, camadas)
    return modelo


def _segmentos(n, minimo, maximo):
    n = numero(n)
    if not n.is_integer() or not minimo <= n <= maximo:
        raise ValueError(f"Use de {minimo} a {maximo} segmentos inteiros.")
    return int(n)


def circulo(x,y,raio,n=64):
    x,y,r = map(numero,(x,y,raio))
    n = _segmentos(n, 8, 500)
    if r <= 0:
        raise ValueError("O raio deve ser positivo.")
    return contorno([(x+r*cos(2*pi*i/n), y+r*sin(2*pi*i/n)) for i in range(n)])


def arco(x,y,raio,largura,inicio,abertura,n=48):
    """Faixa entre dois arcos concêntricos, incluindo as duas extremidades."""
    x,y,r,w,a,d = map(numero,(x,y,raio,largura,inicio,abertura))
    n = _segmentos(n, 2, 249)
    if not 0 < w < 2*r or not 0 < abs(d) < 360:
        raise ValueError("O raio deve exceder meia largura. Use abertura entre 0° e 360° em módulo, sem os extremos.")
    def lado(rd):
        return [(x+rd*cos(radians(a+d*i/n)),y+rd*sin(radians(a+d*i/n))) for i in range(n+1)]
    return contorno(lado(r+w/2) + lado(r-w/2)[::-1])


def transformar(forma, dx=0., dy=0., angulo=0., escala=1.):
    """Gira e redimensiona em torno do centro da caixa, depois translada."""
    dx,dy,angulo,escala = map(numero,(dx,dy,angulo,escala))
    if escala <= 0:
        raise ValueError("Use uma escala positiva.")
    cx,cy = ((min(e)+max(e))/2 for e in zip(*forma))
    c, s = cos(radians(angulo))*escala, sin(radians(angulo))*escala
    return contorno([(cx+dx+c*(x-cx)-s*(y-cy), cy+dy+s*(x-cx)+c*(y-cy)) for x,y in forma])


def faces_3d(camadas, modelo=None, separacao=0., indices=None):
    """Devolve pares de índice e face XYZ em mm, para projeção ortográfica."""
    if indices is None:
        indices = range(len(camadas))
    if isinstance(modelo,Dipolos):
        for haste in modelo.hastes():
            if haste.torre in indices:
                for face in haste.faces():
                    yield haste.torre, face
        return
    alturas = {z:k for k,z in enumerate(sorted({c.z for c in camadas}))}
    for i in indices:
        c = camadas[i]
        z = c.z+separacao*alturas[c.z]
        for perfil in c.formas:
            # As normais externas devem independer do sentido do desenho.
            area = sum(perfil[j-1][0]*y - perfil[j-1][1]*x for j,(x,y) in enumerate(perfil))
            if area < 0:
                perfil = tuple(reversed(perfil))
            a = tuple((x,y,z) for x,y in perfil)
            b = tuple((x,y,z+c.espessura) for x,y in perfil)
            yield i, a[::-1]
            yield i, b
            for j in range(len(a)):
                yield i, (a[j-1],a[j],b[j],b[j-1])
