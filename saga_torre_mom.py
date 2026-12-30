"""Simulação angular sem hardware a partir da solução de dipolos do SAGA."""
import csv
import json
from pathlib import Path
from dataclasses import dataclass
import numpy as np
from saga_medicao import _escrita_atomica
from saga_mom import Dipolo, Resultado, simular, validar_configuracao


def duracao(segundos):
    segundos = max(1, round(segundos))
    if segundos < 60:
        return f"{segundos} s"
    if segundos < 3600:
        return f"{segundos//60} min {segundos%60:02d} s"
    return f"{segundos//3600} h {segundos%3600//60:02d} min"


def _az(az):
    return (float(az) + 180) % 360 - 180


@dataclass(frozen=True)
class ModeloTorre:
    """Copia apenas os parâmetros físicos e a grade. A orientação vem das torres."""
    a: tuple
    b: tuple
    distancia_m: float
    segmentos: int
    freq_hz: tuple

    @classmethod
    def congelar(cls, resultado):
        if not isinstance(resultado, Resultado):
            raise ValueError("Calcule os dois dipolos na aba Simulação antes de iniciar.")
        if resultado.z0 != 50.:
            raise ValueError("A torre usa 50 Ω. Recalcule os dipolos com Z₀ de 50 Ω em Simulação.")
        def fio(d):
            return d.comprimento_mm, d.raio_mm
        return cls(fio(resultado.a), fio(resultado.b), resultado.distancia_m,
                   resultado.segmentos, tuple(map(float, resultado.freq_hz)))

    @classmethod
    def configurar(cls, campos):
        """Cria uma fonte independente. Os ângulos são definidos pelo percurso."""
        def valor(k, nome):
            try:
                n = float(str(campos[k]).strip().replace(",", "."))
                if np.isfinite(n):
                    return n
            except (KeyError, TypeError, ValueError, OverflowError):
                pass
            raise ValueError(f"Informe {nome}.")
        def fio(k):
            return Dipolo(valor("l"+k, "o comprimento de "+k.upper()),
                          valor("r"+k, "o raio de "+k.upper()))
        a, b = fio("a"), fio("b")
        d = valor("d", "a distância entre centros em metros")
        n = valor("n", "o número de segmentos por fio")
        fi = valor("fi", "a frequência inicial em MHz") * 1e6
        ff = valor("ff", "a frequência final em MHz") * 1e6
        nf = valor("nf", "o total de pontos")
        if not (0 < fi < ff and np.isfinite(ff) and nf.is_integer() and 2 <= nf <= 2001):
            raise ValueError("Use uma faixa crescente e positiva com 2 a 2001 pontos.")
        grade = np.linspace(fi, ff, int(nf))
        f, d, n, _, avisos = validar_configuracao(grade, a, b, d, n, 50.)
        if d < (a.comprimento_m + b.comprimento_m + max(a.comprimento_m,b.comprimento_m)/n)/2:
            avisos.append("Nesta distância, posições quase alinhadas ao enlace podem ficar próximas demais.")
        modelo = cls((a.comprimento_mm,a.raio_mm), (b.comprimento_mm,b.raio_mm),
                     d, n, tuple(map(float, f)))
        return modelo, avisos

    def campos(self):
        return dict(la=self.a[0],ra=self.a[1],lb=self.b[0],rb=self.b[1],
                    d=self.distancia_m,n=self.segmentos,fi=self.freq_hz[0]/1e6,
                    ff=self.freq_hz[-1]/1e6,nf=len(self.freq_hz))

    @classmethod
    def abrir(cls, caminho):
        """Aceita Dipolos.json da edição 15 e o modelo isolado das torres."""
        p = Path(caminho)
        if p.stat().st_size > 1_000_000:
            raise ValueError("O arquivo de dipolos é muito grande.")
        try:
            obj = json.loads(p.read_text(encoding="utf-8-sig"))
            if obj.get("saga_mom") != 1 and obj.get("saga_dipolos_torres") != 1:
                raise ValueError
            campos = obj["campos"]
            z = float(str(campos["z"]).replace(",", "."))
        except (KeyError, TypeError, ValueError, AttributeError, RecursionError, OverflowError):
            raise ValueError("Escolha um modelo de dipolos das torres ou Dipolos.json do SAGA 15.") from None
        if z != 50:
            raise ValueError("O modelo das torres exige referência de 50 Ω.")
        return cls.configurar(campos)

    def documento(self):
        return {"saga_dipolos_torres":1, "campos":dict(self.campos(),z=50.)}

    def salvar(self, caminho):
        with _escrita_atomica(Path(caminho), "utf-8") as arquivo:
            json.dump(self.documento(), arquivo, indent=2, allow_nan=False)

    @property
    def perfil(self):
        return (f"SIMULACAO | MoM PEC | L/r mm A={self.a[0]:g}/{self.a[1]:g} "
                f"B={self.b[0]:g}/{self.b[1]:g} | d={self.distancia_m:g} m | "
                f"N={self.segmentos} | 50 ohm")

    def parametros(self):
        return dict(metodo="MoM PEC", z0_ohm=50., distancia_m=self.distancia_m,
                    segmentos=self.segmentos, convencao="Azimute global A=AzA e B=AzB+180 graus. Elevacoes desde XY.",
                    A=dict(comprimento_mm=self.a[0], raio_mm=self.a[1]),
                    B=dict(comprimento_mm=self.b[0], raio_mm=self.b[1]))

    def estimar(self, total):
        # Ordem de grandeza medida em bancada de software. O tempo corrente
        # passa a ser estimado pela série real assim que uma posição termina.
        return (.025 + .0007 * len(self.freq_hz)*(self.segmentos/24)**2) * total

    def descrever(self, total):
        return (f"A/B   {self.a[0]:g}/{self.b[0]:g} mm   ·   d {self.distancia_m:g} m   ·   "
                f"{self.freq_hz[0]/1e6:g}–{self.freq_hz[-1]/1e6:g} MHz   ·   "
                f"{len(self.freq_hz)} pontos   ·   {total*len(self.freq_hz):,} soluções   ·   "
                f"estimativa inicial ≈ {duracao(self.estimar(total))}")

    def resolver(self, alvos, cancelar, progresso):
        az_a, el_a = alvos["A"]
        az_b, el_b = alvos["B"]
        a = Dipolo(*self.a, _az(az_a), el_a)
        b = Dipolo(*self.b, _az(az_b+180), el_b)
        return simular(self.freq_hz, a, b, self.distancia_m, self.segmentos, 50.,
                       progresso=progresso, cancelar=cancelar)

    def tabela(self, medicao, resultado):
        dados = medicao.para_dataframe()
        for canal, z in (("S12", resultado.s12), ("S22", resultado.s22)):
            dados[canal + "_dB"] = 20*np.log10(np.maximum(abs(z), 1e-300))
            dados[canal + "_ang_deg"] = np.angle(z, deg=True)
        a, b = resultado.a, resultado.b
        angulos = (f" | az/el globais (graus) A={a.az_deg:g}/{a.el_deg:g} "
                   f"B={b.az_deg:g}/{b.el_deg:g}")
        dados.attrs.update(simulacao_saga=True, impedancias_ohm=(50., 50.),
                           perfil_saga=self.perfil+angulos)
        return dados


def marcar_indice(caminho, perfil, gate):
    """Preserva a proveniência de um índice mesmo após copiá-lo fora da série."""
    # A escrita externa só substitui o arquivo depois de fechar a leitura (Windows).
    with _escrita_atomica(caminho, "utf-8") as saida:
        with caminho.open(encoding="utf-8-sig", newline="") as f:
            linhas = csv.reader(f)
            cab = next(linhas)
            extra = [] if "origem" in cab else ["origem"]
            valores = ([perfil] if extra else []) + ["SIMULACAO", gate]
            writer = csv.writer(saida, lineterminator="\n")
            writer.writerow(cab + extra + ["simulacao_saga", "gate_saga"])
            writer.writerows(linha + valores for linha in linhas)
    return caminho
