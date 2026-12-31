"""Sequenciador independente de Tk. O operador confirma cada patamar de elevação."""
from dataclasses import asdict, dataclass
from datetime import datetime
import json
import math
from pathlib import Path
from queue import Empty, Queue
import tempfile
from threading import Event, Lock
from time import monotonic, sleep

import numpy as np
from saga_conferencia import conferir
from saga_exportar_vna import exportar_dados
from saga_gate import salvar_janela
from saga_medicao import MedicaoVNA, _escrita_atomica
from saga_plano import PlanoAngular, PlanoDuplo
from saga_torre_mom import ModeloTorre, duracao, marcar_indice
from saga_indices_duplos import gerar_pares
from saga_serie_torre import gerar_indice

AUTO = "Automático · ESP32"
GUIADO = "Azimute manual guiado"
SIM = "Simulação sem hardware"


def agora():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def gravar(path, valor):
    with _escrita_atomica(path, "utf-8") as f:
        json.dump(valor, f, ensure_ascii=False, allow_nan=False, indent=2)


def validar_motor(e, exigir_zero=True):
    m=e.motor
    if not e.conectado or e.simulado or e.obsoleto or e.idade_s is None or e.idade_s>.35:
        raise ValueError("Aguarde dados atuais do ESP32 em Sensores e pinos.")
    if m is None:
        raise ValueError("O firmware atual só envia leituras. Use o modo guiado ou o firmware SAGA_Torre_ESP32.")
    if not m.habilitado:
        raise ValueError("Acionamento bloqueado pelo firmware. Confira o guia de montagem do ESP32.")
    if any(x is not False for t in (e.a,e.b) for x in (t.fim_min,t.fim_max)):
        raise ValueError("Os quatro fins de curso devem estar presentes e livres.")
    if exigir_zero and (not m.ref or m.erro):
        raise ValueError(f"Sem referência de azimute ou falha {m.erro}. Confira os dois eixos e refaça o zero.")
    return m


@dataclass(frozen=True)
class Configuracao:
    plano: PlanoAngular
    torre: str
    referencia: float
    espera: float
    tolerancia: float
    modo: str
    s2p: bool
    filtrar: bool
    duplo: PlanoDuplo | None = None

    @property
    def total(self):
        return self.duplo.total if self.duplo else self.plano.total

    @property
    def ambas(self):
        return bool(self.duplo and self.duplo.ambas)

    @property
    def fixa(self):
        return "B" if self.torre=="A" else "A"

    def __post_init__(self):
        if self.torre not in ("A","B") or self.modo not in (AUTO,GUIADO,SIM):
            raise ValueError("Escolha a torre em teste e o modo de varredura.")
        if not -360<=self.referencia<=360 or abs(self.referencia*1000-round(self.referencia*1000))>1e-6:
            raise ValueError("Confira o azimute da referência. Use até três casas decimais.")
        if not 0<=self.espera<=3600:
            raise ValueError("Informe a espera de 0 a 3600 segundos.")
        if not 0<self.tolerancia<=90:
            raise ValueError("A tolerância deve ser positiva e de até 90°.")

    def limites(self,m):
        if self.duplo:
            self.duplo.validar_limites(m)
            return
        for k in "ab":
            lo,hi=getattr(m,"min_"+k)/1000,getattr(m,"max_"+k)/1000
            if self.torre.lower()==k:
                self.plano.validar_limites(lo,hi)
            elif not lo<=self.referencia<=hi:
                raise ValueError(f"O azimute da referência deve estar entre {lo:g}° e {hi:g}°.")


class Interrompida(Exception):
    pass


import saga_saidas as saidas


class Coleta:
    """Execução em uma única thread. O leitor serial nunca depende do Tk."""
    def __init__(self,cfg,pasta,*,leitor=None,base=None,fonte=None,grade=None,gate=None,modelo_mom=None,ids=("","","")):
        self.ids=ids
        self.aviso_indice=""
        self.cfg=cfg
        self.pasta=Path(pasta)
        self.leitor,self.base,self.fonte=leitor,base,fonte
        self.grade=grade
        self.gate=gate if cfg.filtrar else None
        if cfg.filtrar and (self.gate is None or self.gate.canais!=("S21",)):
            raise ValueError("Aplique uma janela de S21 em LiteVNA → Time Gate antes de iniciar.")
        if not self.pasta.is_dir():
            raise ValueError("Escolha uma pasta de saída existente.")
        self.modelo_mom=modelo_mom
        self._mom=None
        self._tempo_mom=0.
        if modelo_mom is not None:
            if cfg.modo!=SIM or not isinstance(modelo_mom,ModeloTorre):
                raise ValueError("A solução MoM de dipolos exige o modo Simulação sem hardware.")
            self.freq=np.asarray(modelo_mom.freq_hz, dtype=float)
            self.freq.setflags(write=False)
            self.perfil=modelo_mom.perfil
        elif cfg.modo==SIM:
            if self.gate:
                g=self.gate.janelas[0]
                self.freq=np.linspace(g.f0_hz,g.f1_hz,g.pontos)
            else:
                self.freq=np.linspace(2.4e9,2.5e9,101)
            self.perfil="SIMULAÇÃO · dados sintéticos"
        else:
            if any(x is None for x in (leitor,base,fonte,grade)):
                raise ValueError("Confira as conexões da torre e do LiteVNA.")
            self.freq=grade.inicio_hz+grade.passo_hz*np.arange(grade.pontos,dtype=np.int64)
            self.perfil=fonte.identificacao
            e=leitor.estado()
            self._vivo(e)
            if cfg.modo==AUTO:
                m=validar_motor(e)
                if m.movendo:
                    raise ValueError("Aguarde a parada dos dois azimutes.")
                cfg.limites(m)
            for k in "AB":
                if base["ajustes"][k]["zero_deg"] is None:
                    raise ValueError(f"Zere a elevação {k} em nível em Sensores e pinos.")
            if not cfg.duplo and not base["ajustes"][cfg.fixa]["pino"]:
                raise ValueError(f"Informe o pino da referência {cfg.fixa} em Sensores e pinos.")
        if self.gate:
            self.gate.validar(self.freq)
        self.eventos=Queue()
        self.pare=Event()
        self.pausa=Event()
        self.retomar=Event()
        self.respostas=Queue()
        self.concluidos=0
        self.sessao=self.original=self.filtrado=None
        self.az=self.el=None
        self.alvos=None
        self.pinos={k:"" if base is None else base["ajustes"][k]["pino"] for k in "AB"}
        self.comando=None
        self.ultimos=None
        self.ultimo_avg_confirmado=None
        self._trava=Lock()
        self._em_movimento=False
        self._az_confirmados=set()
        self._stop_enviado=False

    def _vivo(self,e):
        if e.simulado or not e.conectado or e.obsoleto or e.idade_s is None or e.idade_s>.35:
            raise ValueError("Telemetria interrompida ou atrasada. Confira a conexão.")
        if self.cfg.modo==AUTO:
            validar_motor(e)
        elif e.motor and e.motor.movendo:
            raise ValueError("Há um giro em curso. O modo guiado requer os eixos parados.")

    @property
    def stop_enviado(self):
        with self._trava:
            return self._stop_enviado

    def cancelar(self):
        self.pare.set()
        self.retomar.set()
        self._frear(forcar=True)

    def _frear(self,forcar=False):
        with self._trava:
            if (self._em_movimento or (forcar and self.cfg.modo==AUTO and self.comando is not None)) and not self._stop_enviado:
                try:
                    self.leitor.parar()
                    self._stop_enviado=True
                except (ValueError,OSError):
                    pass
                self._em_movimento=False

    def _ver(self):
        if self.pare.is_set():
            raise Interrompida

    def _status(self,msg,acao="estado"):
        self.eventos.put((acao,msg,self.az,self.el,self.concluidos))

    def _percursos(self):
        if self.cfg.duplo:
            yield from self.cfg.duplo.posicoes()
            return
        fixa=self.cfg.fixa
        constante=(self.cfg.referencia,self.base["ajustes"][fixa]["nominal_deg"] if self.base else 0.)
        for teste in self.cfg.plano.posicoes():
            yield (teste,constante) if self.cfg.torre=="A" else (constante,teste)

    def _texto(self):
        return "   ·   ".join(f"{k}   Az {az:g}°  El {el:g}°" for k,(az,el) in self.alvos.items())

    def _aguardar_operador(self):
        guiado=self.cfg.modo==GUIADO
        pedido=("Posicione as duas torres. " if guiado else "Confira os pinos. ")+self._texto()+"   ·   Afaste-se e confirme."
        self._status(pedido,"confirmar")
        while True:
            self._ver()
            try:
                resposta=self.respostas.get(timeout=.1)
            except Empty:
                continue
            if isinstance(resposta,dict):
                self.pinos={k:str(resposta.get(k) or "").strip() for k in "AB"}
            elif not self.cfg.duplo:
                self.pinos[self.cfg.torre]=str(resposta).strip()
            else:
                self._status("Confira o pino de cada torre. "+pedido,"confirmar")
                continue
            if not all(self.pinos.values()):
                self._status("Informe os dois pinos. "+pedido,"confirmar")
                continue
            try:
                self._registro(self.leitor.estado(),antes=True)
            except ValueError as exc:
                self._status(str(exc)+" "+pedido,"confirmar")
                continue
            return

    def _alvos(self):
        return tuple(self.alvos[k][0] for k in "AB")

    def _posicao(self,e):
        m=validar_motor(e)
        if m.movendo or m.id!=self.comando:
            raise ValueError("O ESP32 não confirmou a parada na posição solicitada.")
        real=(m.a/1000,m.b/1000)
        for k,valor,alvo in zip("AB",real,self._alvos()):
            plano=self.cfg.duplo.plano(k) if self.cfg.duplo else self.cfg.plano
            tol=min(self.cfg.tolerancia,plano.passo_az/2) if plano.az_inicio!=plano.az_fim else self.cfg.tolerancia
            if abs(valor-alvo)>tol+1e-8:
                raise ValueError(f"Azimute da torre {k} fora da tolerância. Confira a resolução e o passo no firmware.")
        return real

    def _mover(self):
        self._ver()
        e=self.leitor.estado()
        self._vivo(e)
        self.cfg.limites(e.motor)
        if e.motor.movendo or (self.comando is not None and e.motor.id!=self.comando):
            raise ValueError("Estado dos motores alterado fora da varredura.")
        antes=(e.motor.a,e.motor.b)
        self._status("Posicionando  ·  "+self._texto())
        with self._trava:
            self._ver()
            self.comando=self.leitor.mover(*(round(x*1000) for x in self._alvos()))
            self._em_movimento=True
        t=monotonic()
        while True:
            self._ver()
            e=self.leitor.estado()
            self._vivo(e)
            m=e.motor
            if m.id==self.comando and not m.movendo:
                self._posicao(e)
                self._em_movimento=False
                if self.cfg.modo==AUTO and (m.a,m.b)!=antes:
                    self._status("Movimento confirmado por passos   ·   "+self._texto(),"giro_ok")
                return
            if monotonic()-t>(180 if m.id==self.comando else 2.5):
                raise ValueError("O ESP32 não confirmou o movimento a tempo.")
            self.pare.wait(.035)

    def _registro(self,e,inicio=None,antes=False):
        self._vivo(e)
        az=self._alvos()
        if self.cfg.modo==AUTO and not antes:
            az=self._posicao(e)
        ajustes={k:dict(self.base["ajustes"][k],az_manual_deg=z) for k,z in zip("AB",az)}
        for k in "AB":
            ajustes[k].update(nominal_deg=self.alvos[k][1],pino=self.pinos[k])
        conferir(e,ajustes,self.cfg.tolerancia,inicio)
        if inicio and self.cfg.modo==AUTO:
            if (e.motor.a,e.motor.b)!=(inicio["motor"]["a"],inicio["motor"]["b"]):
                raise ValueError("O azimute mudou durante a medição.")
        return dict(instante=agora(),ms_esp=e.ms,idade_s=e.idade_s,perfil_esp32=e.perfil,fonte=self.base["fonte"],
                    tolerancia_deg=self.cfg.tolerancia,ajustes=ajustes,A=asdict(e.a),B=asdict(e.b),
                    motor=asdict(e.motor) if e.motor else None,
                    origem_azimute="passos ESP32" if self.cfg.modo==AUTO else "manual")

    def _acomodar(self):
        self._status("Aguardando estabilidade   ·   "+self._texto())
        limite=monotonic()+self.cfg.espera+15
        desde=None
        anterior=None
        while True:
            self._ver()
            e=self.leitor.estado()
            self._vivo(e)
            if self.cfg.modo==AUTO:
                self._posicao(e)
            try:
                atual=self._registro(e,anterior)
                if desde is None:
                    desde=monotonic()
                    anterior=atual
                if monotonic()-desde>=self.cfg.espera:
                    return atual
            except ValueError:
                desde=anterior=None
            if monotonic()>limite:
                raise ValueError("Sem estabilidade dentro da tolerância. Confira os dois pinos.")
            self.pare.wait(.05)

    def _sintetico(self):
        a,b=self._alvos()
        self.pinos={k:f"SIM-{self.alvos[k][1]:g}" for k in "AB"}
        r=dict(ajustes={},instante=agora(),fonte="SIMULACAO",tolerancia_deg=self.cfg.tolerancia)
        for k,z in zip("AB",(a,b)):
            el=self.alvos[k][1]
            r[k]=dict(elevacao_deg=el,estavel=True)
            r["ajustes"][k]=dict(az_manual_deg=z,nominal_deg=el,pino=self.pinos[k])
        f=self.freq
        if self.modelo_mom:
            ultimo=monotonic()
            def progresso(i,total):
                nonlocal ultimo
                agora_t=monotonic()
                if agora_t-ultimo>.30:
                    self._status(f"MoM   ·   {i}/{total} frequências   ·   "+self._texto())
                    ultimo=agora_t
            self._mom=self.modelo_mom.resolver(self.alvos,self.pare.is_set,progresso)
            self._ver()
            r["orientacao_global"]={k:dict(az_deg=d.az_deg,el_deg=d.el_deg)
                                     for k,d in (("A",self._mom.a),("B",self._mom.b))}
            return r,MedicaoVNA(f,self._mom.s11,self._mom.s21,self.perfil)
        def fator(az,el):
            return .04+.96*((1+math.cos(math.radians(az))*math.cos(math.radians(el)))/2)**3
        amp=fator(*self.alvos["A"])*fator(*self.alvos["B"])
        s21=amp*.025*(np.exp(-2j*np.pi*f*6.7e-9)+.18*np.exp(-2j*np.pi*f*16e-9))
        s11=.15*np.exp(-2j*np.pi*f*1e-9)
        return r,MedicaoVNA(f,s11,s21,self.perfil)

    def _capturar(self):
        aviso=""
        if self.cfg.modo==SIM:
            inicio_calculo=monotonic()
            if not self.modelo_mom and self.pare.wait(.055):
                raise Interrompida
            inicio,medicao=self._sintetico()
            fim=dict(inicio,instante=agora())
        else:
            if self.cfg.modo==AUTO:
                self._registro(self.leitor.estado(),antes=True)
                self._mover()
            inicio=self._acomodar()
            if self.cfg.modo==AUTO:
                chave=tuple((round(inicio["ajustes"][k]["az_manual_deg"]*1000)%360000,self.alvos[k][1]) for k in "AB")
                if chave in self._az_confirmados:
                    raise ValueError("O firmware repetiu o par de direções. Aumente o passo ou confira a resolução mecânica.")
            self._status("Medindo S11 e S21   ·   "+self._texto())
            def cancelar_ou_verificar():
                nonlocal aviso
                if not aviso:
                    try:
                        self._registro(self.leitor.estado(),inicio)
                    except ValueError as exc:
                        aviso=str(exc)
                return self.pare.is_set()
            self._ver()
            if hasattr(self.fonte, "pasta_brutos"):
                self.fonte.pasta_brutos = self.sessao / "usb" / f"{self.concluidos + 1:06d}"
            medicao=self.fonte.medir(self.grade,cancelado=cancelar_ou_verificar)
            e=self.leitor.estado()
            prazo=monotonic()+.32
            while inicio["ms_esp"]==e.ms and monotonic()<prazo and not self.pare.is_set():
                sleep(.025)
                e=self.leitor.estado()
            try:
                fim=self._registro(e,inicio)
                if e.ms==inicio["ms_esp"]:
                    aviso=aviso or "Sem nova amostra de telemetria no fim da medição."
            except ValueError as exc:
                fim=dict(instante=agora(),estado=asdict(e))
                aviso=aviso or str(exc)
            if not np.array_equal(self.freq,medicao.frequencias_hz):
                aviso=aviso or "A grade recebida difere da configurada."
            if self.cfg.modo==AUTO:
                self._az_confirmados.add(chave)
        sufixo="_".join(f"{k}{az:g}_{el:g}" for k,(az,el) in self.alvos.items())
        pasta=self.sessao/f"{self.concluidos+1:06d}_{sufixo}"
        pasta.mkdir()
        if self.cfg.modo==SIM:
            if self.modelo_mom:
                dados=self.modelo_mom.tabela(medicao,self._mom)
            else:
                dados=medicao.para_dataframe()
                dados.attrs.update(simulacao_saga=True,perfil_saga=self.perfil)
            exportar_dados(dados,pasta/"original.csv")
            if self.cfg.s2p:
                exportar_dados(dados,pasta/"original.s2p")
        else:
            dados=medicao.para_dataframe()
            dados.attrs.update(descricao_origem=medicao.origem,
                media_lote=getattr(getattr(self.fonte,"ultimo_avg",None),"alvo",1))
            if getattr(self.fonte,"_correcao",None) is not None or getattr(self.grade,"calibracao_aparelho",False):
                dados.attrs["perfil_saga"]=self.perfil
            exportar_dados(dados,pasta/"original.csv")
            if self.cfg.s2p:
                exportar_dados(dados,pasta/"original.s2p")
        if self.gate:
            try:
                dados=self.gate.aplicar(dados)
                exportar_dados(dados,pasta/"com_gate.s2p")
                exportar_dados(dados,pasta/"com_gate.csv")
            except Exception as exc:
                aviso=aviso or f"Falha ao filtrar. {exc}"
        extra={}
        if self.cfg.modo != SIM and getattr(self.fonte, "ultimo_registro", None):
            extra["lote_usb"] = self.fonte.ultimo_registro.relative_to(self.sessao).as_posix()
        if self.modelo_mom:
            decorrido=monotonic()-inicio_calculo
            self._tempo_mom+=decorrido
            extra=dict(modelo_mom=self.modelo_mom.parametros(),simulacao=True,
                       avisos_mom=self._mom.avisos,tempo_posicao_s=decorrido)
        gravar(pasta/"ensaio.json",dict(inicio=inicio,final=fim,perfil=self.perfil,**extra,
               origem=medicao.origem,gate=dados.attrs.get("gate_saga",""),modo=self.cfg.modo,
               alvos={k:dict(az=az,el=el) for k,(az,el) in self.alvos.items()},
               alvo_az_deg=self.az,alvo_el_deg=self.el,torre="AB" if self.cfg.ambas else self.cfg.torre,observacao=aviso,
               conferencia="REVISAR" if aviso else "Dentro da tolerância"))
        controle=getattr(self.fonte,"ultimo_avg",None)
        arquivos={"csv":pasta/"original.csv","s2p":pasta/"original.s2p",
                  "csv_gate":pasta/"com_gate.csv","s2p_gate":pasta/"com_gate.s2p",
                  "ficha":pasta/"ensaio.json","usb":getattr(self.fonte,"ultimo_registro",None)}
        alerta=saidas.catalogar(self.sessao,"SIMULAÇÃO" if self.cfg.modo==SIM else "Torres",
            getattr(self,"ids",("","","")),self.freq,self.perfil,alvos=self.alvos,numero=self.concluidos+1,
            avg=getattr(controle,"alvo",""),arquivos=arquivos,
            situacao="REVISAR" if aviso else ("Simulado" if self.cfg.modo==SIM else "Registrado"))
        if alerta:
            self.aviso_indice=alerta
        if aviso:
            raise ValueError(f"REVISAR {pasta.name}. {aviso}")
        self.concluidos+=1
        self.ultimos=(medicao,dados)
        self.ultimo_avg_confirmado=(getattr(self.fonte,"ultimo_avg",None)
                                    if self.cfg.modo != SIM else None)
        if self.modelo_mom:
            restante=self._tempo_mom*(self.cfg.total-self.concluidos)/self.concluidos
            self._status(f"MoM   ·   {pasta.name}   ·   restante ≈ {duracao(restante)}","ponto")
        else:
            self._status(f"Salvo {pasta.name}","ponto")

    def _manifesto(self,estado):
        p=self.cfg.plano
        dados={k:getattr(p,k) for k in ("az_inicio","az_fim","passo_az","el_inicio","el_fim","passo_el")}
        dados.update(modo=self.cfg.modo,torre=self.cfg.torre,az_referencia_deg=self.cfg.referencia,
            espera_s=self.cfg.espera,tolerancia_deg=self.cfg.tolerancia,s2p=self.cfg.s2p,
            gate=self.gate.rotulo() if self.gate else "",perfil=self.perfil,
            frequencias_hz=[float(self.freq[0]),float(self.freq[-1])],pontos=len(self.freq),
            total=self.cfg.total,concluidos=self.concluidos,estado=estado,inicio=self.iniciada,atualizado=agora())
        if self.cfg.duplo:
            dados.update(percursos=self.cfg.duplo.dados(),ordem=self.cfg.duplo.ordem)
        if self.cfg.ambas:
            dados={k:dados[k] for k in dados if k not in ("az_referencia_deg","az_inicio","az_fim","passo_az","el_inicio","el_fim","passo_el")}
            dados["torre"]="AB"
        if self.modelo_mom:
            dados.update(simulacao=True,modelo_mom=self.modelo_mom.parametros(),
                         grade_hz=self.modelo_mom.freq_hz,tempo_posicoes_s=self._tempo_mom,
                         estimativa_inicial_s=self.modelo_mom.estimar(self.cfg.total))
        dados["identificacao"]=dict(zip(("ensaio","P1_TX","P2_RX"),self.ids))
        if self.aviso_indice:
            dados["aviso_indice"]=self.aviso_indice
        gravar(self.sessao/"varredura.json",dados)

    def executar(self):
        sim=self.cfg.modo==SIM
        self.iniciada=agora()
        prefixo="SIMULACAO_MoM" if self.modelo_mom else ("SIMULACAO" if sim else "SAGA")
        nome=prefixo+("_AB_" if self.cfg.ambas else f"_{self.cfg.torre}_")+datetime.now().strftime("%Y%m%d_%H%M%S_")
        if not sim and hasattr(self.fonte, "pasta_brutos"):
            from saga_lote_vna import conferir_espaco
            conferir_espaco(self.pasta, self.grade.pontos, self.fonte._repeticoes, self.cfg.total)
        etiqueta=saidas.curto(self.ids[0])
        if etiqueta:
            nome+=etiqueta+"_"
        self.sessao=Path(tempfile.mkdtemp(dir=self.pasta,prefix=nome))
        self._manifesto("Em curso")
        if self.gate:
            salvar_janela(self.sessao/"janela_s21.json",self.gate)
        resultado="Simulação concluída" if sim else "Varredura concluída"
        anterior=None
        try:
            for a,b in self._percursos():
                self._ver()
                if self.pausa.is_set():
                    self._status("Pausada entre posições. Confira a montagem antes de retomar.","pausada")
                    self.retomar.wait()
                    self.retomar.clear()
                    self.pausa.clear()
                    self._ver()
                self.alvos={"A":a,"B":b}
                self.az,self.el=self.alvos[self.cfg.torre]
                elevacoes=(a[1],b[1])
                if not sim and (anterior!=elevacoes or self.cfg.modo==GUIADO):
                    self._aguardar_operador()
                self._ver()
                if sim:
                    sufixo=""
                    if self.modelo_mom and self.concluidos:
                        restante=self._tempo_mom*(self.cfg.total-self.concluidos)/self.concluidos
                        sufixo=f"   ·   restante ≈ {duracao(restante)}"
                    self._status(("MoM   ·   " if self.modelo_mom else "Simulação   ·   ")+self._texto()+sufixo)
                self._capturar()
                anterior=elevacoes
                self._manifesto("Em curso")
        except Exception as erro:
            resultado="Interrompida pelo operador" if self.pare.is_set() else f"Interrompida. {erro}"
        finally:
            self._frear(forcar=self.concluidos!=self.cfg.total)
        if self.concluidos:
            self._status("Organizando amostras para o diagrama 3D…","indice")
            try:
                def indice(gate):
                    if self.cfg.ambas:
                        arq=gerar_pares(self.sessao,gate,simulado=sim)
                    else:
                        arq=gerar_indice(self.sessao,self.cfg.torre,gate,simulado=sim)[0]
                    if self.modelo_mom:
                        return marcar_indice(arq,self.perfil,self.gate.rotulo() if gate else "")
                    return arq
                self.original=indice(False)
                if self.gate:
                    self.filtrado=indice(True)
            except (OSError, ValueError) as exc:
                resultado+=f" · Confira o índice 3D. {exc}"
        self._manifesto(resultado)
        self.serie_confirmada = resultado == "Varredura concluída" and self.concluidos == self.cfg.total
        return resultado
