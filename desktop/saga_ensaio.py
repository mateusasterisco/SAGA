"""Conferência manual das duas torres, telemetria e registro do ensaio."""
from datetime import datetime
from dataclasses import asdict
from pathlib import Path
import csv
import json
import math
import tempfile
import tkinter as tk
import saga_saidas as saidas

from saga_sons import avisar
from tkinter import filedialog, ttk

from saga_aquisicao import listar_portas
from saga_ciclo_tk import AgendaTk
from saga_exportar_vna import exportar_dados
from saga_enlace import Enlace
from saga_conferencia import conferir
from saga_programacao import PainelVarredura
from saga_cortes import abrir_pares
from saga_polarizacao import Polarizacao, numero
from saga_sensores import LeitorSensores


def agora():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def contato(valor):
    return "—" if valor is None else "ativo" if valor else "livre"


class Torre(ttk.LabelFrame):
    def __init__(self, pai, chave, dono):
        super().__init__(pai, text=f"  {chave}   /   " + ("Transmissora  ·  TX  " if chave=="A" else "Receptora  ·  RX  "), padding=10,style="Card.TLabelframe")
        self.dono, self.chave = dono, chave
        self.zero = None
        self.pino = tk.StringVar(self)
        self.nominal = tk.StringVar(self)
        self.azimute = tk.StringVar(self)
        self.inverter = tk.BooleanVar(self)
        self.cor = "#58D5AF" if chave=="A" else "#FFB963"
        self.painel = tk.Canvas(self,height=48,width=365,bg="#0D1418",highlightthickness=0)
        self.painel.pack(fill="x",pady=(0,7))
        linha = ttk.Frame(self)
        linha.pack(fill="x")
        for i,(rot,var,n) in enumerate((("Pino",self.pino,7),("Elevação do pino (°)",self.nominal,8),("Az. manual (°)",self.azimute,8))):
            linha.columnconfigure(i,weight=1)
            ttk.Label(linha,text=rot).grid(column=i,row=0,sticky="w")
            ttk.Entry(linha,textvariable=var,width=n,style="White.TEntry").grid(column=i,row=1,sticky="ew",padx=(0,7))
        ajuste = ttk.Frame(self)
        ajuste.pack(fill="x",pady=6)
        zerar=ttk.Button(ajuste, text="Zerar em nível",command=self.zerar)
        zerar.pack(side="left")
        dono._fisicos.append(zerar)
        ttk.Checkbutton(ajuste,text="Inverter",variable=self.inverter,command=self.aplicar).pack(side="left",padx=7)
        self.referencia=ttk.Label(ajuste,text="Sem zero")
        self.referencia.pack(side="left")
        self.sinais=ttk.Label(self)
        self.sinais.pack(anchor="w")
        self._desenho=None
        self.painel.bind("<Configure>",lambda _:self.exibir(getattr(self.dono.leitor.estado(),self.chave.lower())))

    @property
    def sinal(self):
        return -1 if self.inverter.get() else 1

    def aplicar(self):
        self.dono.leitor.configurar(self.chave,self.zero or 0.,self.sinal)
        self.referencia.config(text="Sem zero" if self.zero is None else f"Zero {self.zero:+.2f}°")

    def zerar(self):
        estado=self.dono.leitor.estado()
        leitura=estado.a if self.chave=="A" else estado.b
        if not leitura.estavel or not (estado.conectado or estado.simulado):
            self.dono.mensagem.set("Aguarde uma leitura estável antes de zerar.")
            return
        self.zero=leitura.bruta_deg
        self.aplicar()
        self.dono.mensagem.set(f"Referência da torre {self.chave} atualizada para esta conexão.")

    def ajustes(self):
        if not self.nominal.get().strip():
            raise ValueError(f"Informe a elevação do pino da torre {self.chave}.")
        el=numero(self.nominal.get())
        az=numero(self.azimute.get()) if self.azimute.get().strip() else None
        if abs(el)>90 or (az is not None and abs(az)>360):
            raise ValueError("Elevação entre −90 e 90°. Azimute manual entre −360 e 360°.")
        return dict(pino=self.pino.get().strip(),nominal_deg=el,az_manual_deg=az,zero_deg=self.zero,sinal=self.sinal)

    def exibir(self,leitura):
        el=leitura.elevacao_deg
        try:
            alvo=numero(self.nominal.get())
            tol=numero(self.dono.tol.get())
            if abs(alvo)>90 or not 0<tol<=90:
                raise ValueError
        except ValueError:
            alvo=tol=None
        c=self.painel
        novo=(leitura,alvo,tol,c.winfo_width(),self.zero)
        if novo==self._desenho:
            return
        self._desenho=novo
        c.delete("all")
        def txt(x,y,t,cor="#adbfce",n=10):
            c.create_text(x,y,text=t,fill=cor,anchor="w",font=("Segoe UI",n,"bold"))
        txt(10,24,"—" if el is None else f"{el:+.2f}°",self.cor,17)
        ok=False
        if el is None:
            aviso="Aguardando estabilidade"
        elif alvo is None:
            aviso="Confira o alvo e a tolerância"
        elif self.zero is None:
            aviso="Zere a régua em nível"
        else:
            ok=abs(el-alvo)<=tol
            aviso=f"Desvio {el-alvo:+.2f}°  ·  "+("Dentro da faixa" if ok else "Fora da faixa")
            aviso=aviso.replace("-0.00°","+0.00°")
        txt(120,14,aviso,"#71dfb9" if ok else "#ffbc6a")
        txt(120,34,"Acelerômetro   ·   "+(f"{leitura.norma_g:.3f} g" if leitura.norma_g is not None else "Sem leitura"),n=9)
        p=leitura.pulsos
        dado = f"{p} pulsos" if p is not None else "Sensor sem valor"
        if leitura.valor is not None:
            dado = f"Bruto {leitura.bruto}   ·   Valor {leitura.valor:.5g}"
        self.sinais.config(text=f"{dado}     ·     Mín. {contato(leitura.fim_min)}     ·     Máx. {contato(leitura.fim_max)}")


class AbaEnsaio(ttk.Frame):
    def __init__(self,container,tema,vna,rolagem):
        super().__init__(container)
        self.vna=vna
        self._agenda=AgendaTk(self)
        self._fisicos=[]
        self.leitor=LeitorSensores()
        self.demo=False
        self.porta=None
        self.ms=0
        self.inicio=None
        self.falha=""
        self.tol=tk.StringVar(self,"1,0")
        self.mensagem=tk.StringVar(self,vna.aviso_serial or "Use Demonstração para testar sem conectar equipamentos.")
        self.estado=tk.StringVar(self)
        cv=tk.Canvas(self,highlightthickness=0,bg=tema["fundo"])
        sy=ttk.Scrollbar(self,orient="vertical",command=cv.yview)
        sx=ttk.Scrollbar(self,orient="horizontal",command=cv.xview)
        cv.config(xscrollcommand=sx.set,yscrollcommand=sy.set)
        sy.pack(side="right",fill="y")
        cv.pack(expand=True,fill="both")
        corpo=ttk.Frame(cv,padding=(14,8))
        win=cv.create_window((0,0),anchor="nw",window=corpo)
        def ajustar(_):
            minimo=max(corpo.winfo_reqwidth(),935)
            if cv.winfo_width()<minimo and not sx.winfo_manager():
                sx.pack(side="bottom",fill="x",before=cv)
            elif cv.winfo_width()>=minimo and sx.winfo_manager():
                sx.pack_forget()
            cv.itemconfigure(win,width=max(cv.winfo_width(),minimo))
            cv.config(scrollregion=cv.bbox("all"))
        cv.bind("<Configure>",ajustar)
        corpo.bind("<Configure>",ajustar)
        rolagem(container,self,cv)
        topo=ttk.Frame(corpo)
        topo.pack(fill="x",pady=(0,6))
        ttk.Label(topo,text="Posicionadores de antenas",font=("Segoe UI",14,"bold")).pack(side="left")
        def abrir_roteiro():
            container.select(7)
            container.nametowidget(container.select()).ir_ao_roteiro()
        ttk.Button(topo,text="Roteiro científico",command=abrir_roteiro).pack(side="right")
        self.stop=ttk.Button(topo,text="Parar e liberar eixos",style="Parar.TButton",command=self._stop)
        self.stop.pack(side="right")
        self.stop.state(["disabled"])
        self.voltar_topo = lambda: (cv.xview_moveto(0), cv.yview_moveto(0))
        ttk.Button(topo, text="Programar varredura", style="BotaoAcento.TButton",
                   command=lambda: (self.abas.select(self.varredura), self.voltar_topo())).pack(side="right", padx=6)
        self.abas=ttk.Notebook(corpo)
        self.abas.pack(fill="x")
        pg=ttk.Frame(self.abas,padding=9)
        self.abas.add(pg,text="Sensores e pinos")
        self.abas.bind("<<NotebookTabChanged>>",lambda _:cv.yview_moveto(0))
        self.sensores=pg
        self.varredura=PainelVarredura(self.abas,self,tema)
        self.abas.add(self.varredura,text="Varredura automática")
        self.abas.select(self.varredura)
        self.pol=Polarizacao(self.abas,vna,self.polarizar)
        self.abas.add(self.pol,text="Polarização")
        self._serie(tema)
        from saga_painel_firmware import PainelFirmware
        self.firmware=PainelFirmware(self.abas,self)
        self.abas.add(self.firmware,text="ESP32 e firmware")
        ttk.Button(topo,text="Configurar bancada",command=self.firmware.abrir_bancada).pack(side="right",padx=4)
        barra=ttk.Frame(pg)
        barra.pack(fill="x")
        ttk.Label(barra,text="ESP32  /  USB").pack(side="left",padx=(0,6))
        self.combo=ttk.Combobox(barra,state="readonly",width=29)
        self.combo.pack(side="left",padx=(0,6))
        for t,f in (("Atualizar",self.atualizar),("Conectar",self.conectar),("Desconectar",self.desligar),("Demonstração",self.simular)):
            botao=ttk.Button(barra,text=t,command=f)
            botao.pack(side="left",padx=2)
            self._fisicos.append(botao)
        self._fisicos.extend((self.combo,self.pol.botao_medir))
        self.atualizar()
        ttk.Label(pg,textvariable=self.estado,foreground="#58D5AF").pack(anchor="w",pady=(6,1))
        ttk.Label(pg,text="Nivele e zere cada suporte. Escolha o pino, informe o ângulo nominal e espere a leitura estabilizar. Na captura avulsa, informe o azimute.",wraplength=895).pack(anchor="w",pady=(0,6))
        self.enlace=Enlace(pg,tema,compacto=False)
        self.enlace.configure(height=144)
        self.enlace.pack(fill="x",pady=(0,4))
        cards=ttk.Frame(pg)
        cards.pack(fill="x")
        cards.columnconfigure((0,1),weight=1,uniform="torres")
        self.paineis={}
        for i,k in enumerate("AB"):
            self.paineis[k]=Torre(cards,k,self)
            self.paineis[k].grid(row=0,column=i,padx=(0,5) if not i else (5,0),sticky="nsew")
        op=ttk.Frame(pg)
        op.pack(fill="x",pady=(8,4))
        ttk.Label(op,text="Tolerância (±°)").pack(side="left")
        ttk.Entry(op,textvariable=self.tol,width=7,style="White.TEntry").pack(side="left",padx=6)
        salvar=ttk.Button(op,text="Salvar leitura CSV…",command=self.salvar)
        salvar.pack(side="left",padx=4)
        medir=ttk.Button(op,text="Medir e salvar com os pinos conferidos…",style="BotaoAcento.TButton",command=self.medir)
        medir.pack(side="left",padx=4)
        self._fisicos.extend((salvar,medir))
        self._respeitar_offline()
        ttk.Label(pg,textvariable=self.mensagem,foreground="#ffbf6e",wraplength=875).pack(anchor="w")
        ttk.Label(pg,text="O F249 conta pulsos. Para programar o giro, use Varredura automática. Mantenha a parada física independente.",wraplength=885).pack(anchor="w",pady=(4,0))
        self._tick()

    def _respeitar_offline(self):
        if self.vna.aviso_serial:
            for controle in self._fisicos:
                controle.state(["disabled"])

    def _stop(self):
        painel = getattr(getattr(self, "firmware", None), "bancada", None)
        if painel and painel.sessao and not painel.sessao.simulada:
            painel.parar()
            return
        if self.varredura.giro:
            self.varredura._parar()
            return
        if self.varredura.ativa:
            self.varredura._parar()
            if self.varredura.job.stop_enviado:
                return
        # O botão geral também libera um motor em retenção antes do primeiro
        # MOVE, inclusive se o operador mudou para a simulação ou o modo guiado.
        try:
            self.leitor.parar()
            self.varredura.status.set("Parada solicitada ao ESP32. Verifique os dois eixos e refaça o zero.")
        except (ValueError,OSError) as exc:
            self.varredura.status.set(f"Não foi possível solicitar a parada. Confira os dois eixos. {exc}")

    def travar_sensores(self,travar):
        def aplicar(pai):
            for w in pai.winfo_children():
                if isinstance(w,(ttk.Button,ttk.Entry,ttk.Combobox,ttk.Checkbutton)):
                    w.state(["disabled" if travar else "!disabled"])
                aplicar(w)
        aplicar(self.sensores)
        aplicar(self.pol)
        self._respeitar_offline()
        self._travado=travar
        self._estado_serie()

    def _estado_serie(self):
        ocupado=self._travado or self._tarefa is not None or self._auditando
        for botao in (self.gerar,self.auditar):
            botao.state(["disabled" if ocupado else "!disabled"])

    def _serie(self,tema):
        pg=ttk.Frame(self.abas,padding=14)
        self.abas.add(pg,text="Medições e diagrama 3D")
        ttk.Label(pg,text="Varreduras com as duas torres",font=("Segoe UI",14,"bold")).pack(anchor="w")
        ttk.Label(pg,text="Reabra pares_S21.csv ou o índice com gate. Escolha uma torre em teste e a orientação da outra para ver um corte.",wraplength=850).pack(anchor="w",pady=4)
        ttk.Button(pg,text="Abrir CSV de pares…",style="BotaoAcento.TButton",command=lambda:abrir_pares(self,tema)).pack(anchor="w",pady=(0,12))
        ttk.Label(pg,text="Série avulsa com uma referência fixa",font=("Segoe UI",14,"bold")).pack(anchor="w")
        for linha in (
            "1. Mantenha uma referência fixa e identifique a torre em teste. Use o zero de azimute de cada suporte com as duas antenas frente a frente.",
            "2. Em Sensores e pinos, registre os dois azimutes a cada posição e use Medir e salvar com os pinos conferidos. Escolha sempre a mesma pasta para uma série.",
            "3. Varie a posição da torre em teste. Mantenha o mesmo perfil, as frequências e a janela. Para reconstruir em 3D, faça cortes em várias elevações.",
            "4. Selecione abaixo a pasta da série. O SAGA confere os dados, reúne as amostras em CSV e usa a elevação medida. Confira os registros ignorados antes de interpretar o diagrama.",
        ):
            ttk.Label(pg,text=linha,wraplength=865).pack(anchor="w",pady=7)
        barra=ttk.Frame(pg)
        barra.pack(fill="x",pady=12)
        self.teste=tk.StringVar(pg,"B")
        self.filtrada=tk.BooleanVar(pg)
        self.indice=tk.StringVar(pg)
        ttk.Label(barra,text="Torre em teste").pack(side="left")
        ttk.Combobox(barra,values=("A","B"),textvariable=self.teste,state="readonly",width=5).pack(side="left",padx=(6,15))
        ttk.Checkbutton(barra,text="Usar S21 com Time Gate",variable=self.filtrada).pack(side="left")
        self.gerar=ttk.Button(barra,text="Gerar CSV e abrir em 3D…",command=self._consolidar,style="BotaoAcento.TButton")
        self.gerar.pack(side="left",padx=14)
        opcoes=ttk.Frame(pg)
        opcoes.pack(fill="x",pady=(2,8))
        self.auditar=ttk.Button(opcoes,text="Conferir sessão AVG…",command=self._auditar)
        self.auditar.pack(side="left", padx=(0,10))
        ttk.Label(opcoes,text="CSV por posição antes do gate. Identifica lotes ausentes ou rejeitados.",
                  wraplength=590).pack(side="left")
        ttk.Label(pg,textvariable=self.indice,wraplength=855,foreground="#ffbf6e").pack(anchor="w")
        ttk.Label(pg,text="O gráfico mostra S21 relativo do enlace. Para comparar antenas, mantenha a referência, os cabos e a polarização nas mesmas condições.",wraplength=865).pack(anchor="w",pady=10)
        self._tarefa=None
        self._travado=self._auditando=False
        self._tema=tema

    def _auditar(self):
        from saga_relatorio import conferir_sessao
        def livre():
            return (not self._auditando and not self._travado and self.vna.livre()
                    and not self.varredura.ativa and not self.varredura.giro
                    and self._tarefa is None and not self.inicio)
        if not livre():
            self.indice.set("Aguarde a liberação das torres e da bancada.")
            return
        base=filedialog.askdirectory(parent=self,title="Pasta da varredura angular do SAGA")
        if not base:
            return
        destino=filedialog.askdirectory(parent=self,title="Onde criar a pasta do relatório CSV")
        if not destino or not livre():
            return
        def pronto(resultado):
            caminho,ok,falhas=resultado
            self.indice.set(f"{ok} posições conferidas · {falhas} para revisar · {caminho}")
            self._auditando=False
            self._estado_serie()
        def falhou(erro):
            self.indice.set(f"Não foi possível conferir a série. {erro}")
            self._auditando=False
            self._estado_serie()
        self._auditando=True
        self._estado_serie()
        self.indice.set("Conferindo lotes USB, posições e dispersão antes do gate…")
        self.vna._enviar(lambda:conferir_sessao(base,destino),pronto,falhou)

    def _consolidar(self):
        from concurrent.futures import ThreadPoolExecutor
        from saga_serie_torre import gerar_indice
        from saga_dados_polares import ler_dados_polares
        from saga_polar3d import abrir_diagrama_3d
        pasta=filedialog.askdirectory(parent=self,title="Pasta que contém as subpastas de medição")
        if not pasta or self._tarefa is not None or self._auditando or self._travado:
            return
        torre=self.teste.get()
        gate=self.filtrada.get()
        self.gerar.state(["disabled"])
        self.auditar.state(["disabled"])
        self.indice.set("Conferindo as medições…")
        def ler():
            arquivo,n,ign=gerar_indice(pasta,torre,gate)
            return arquivo,n,ign,ler_dados_polares(arquivo)
        pool=ThreadPoolExecutor(max_workers=1)
        self._tarefa=pool.submit(ler)
        pool.shutdown(wait=False)
        def consultar():
            if not self._tarefa.done():
                self._agenda.agendar("serie", consultar, 90)
                return
            try:
                arquivo,n,ign,dados=self._tarefa.result()
                self.indice.set(f"{n} posições   ·   {ign} ignoradas   ·   {arquivo}")
                nome="S21 da torre "+torre+(" · Time Gate" if gate else " · original")
                abrir_diagrama_3d(self,[(nome,dados)],self._tema)
            except Exception as exc:
                self.indice.set(str(exc))
            finally:
                self._tarefa=None
                self._estado_serie()
        self._agenda.agendar("serie", consultar, 90)

    def atualizar(self):
        antiga=self.combo.get()
        self.portas={}
        if not self.vna.aviso_serial:
            try:
                self.portas=listar_portas()
            except (ImportError,OSError) as exc:
                self.mensagem.set(f"Não foi possível listar as portas ESP32. {exc}")
        self.combo.config(values=tuple(self.portas))
        self.combo.set(antiga if antiga in self.portas else next(iter(self.portas),""))

    def desligar(self):
        if self.inicio:
            self.falha="A sessão de sensores foi interrompida."
        self.leitor.fechar()
        self.leitor=LeitorSensores()
        self.vna._porta_sensores=self.porta=None
        self.demo=False
        for p in self.paineis.values():
            p.zero=None
            p.aplicar()
        self.mensagem.set("Sessão encerrada. Refaça o zero ao reconectar.")

    def conectar(self):
        if self.vna._firmware_ocupado:
            self.mensagem.set("Desconecte o configurador de bancada antes de usar a porta.")
            return
        if self.vna.aviso_serial:
            self.mensagem.set(self.vna.aviso_serial)
            return
        porta=self.portas.get(self.combo.get())
        if not porta:
            self.mensagem.set("Escolha a porta USB de telemetria do ESP32 e atualize a lista.")
            return
        v=self.vna
        if not v.livre() or (v._esta_conectado() and v._vna.porta==porta):
            self.mensagem.set("Aguarde as tarefas e selecione uma porta exclusiva para o ESP32.")
            return
        self.desligar()
        v._porta_sensores=self.porta=porta
        self.leitor=LeitorSensores(perfil_esperado=self.firmware.perfil_validado)
        self.leitor.conectar(porta)
        self.mensagem.set("Aguarde as amostras. Zere somente com os dois suportes em nível.")

    def simular(self):
        if self.vna.aviso_serial:
            return
        self.desligar()
        self.demo=True
        self.mensagem.set("SIMULAÇÃO   ·   Digite o ângulo do pino para variar cada leitura. Nenhuma medição será disparada.")

    def _tick(self):
        if self.demo:
            self.ms=(self.ms+125)%2**32
            quadro=dict(saga=1,ms=self.ms)
            for k,p in self.paineis.items():
                try:
                    a=numero(p.nominal.get())
                    if abs(a)>90:
                        raise ValueError
                    ang=math.radians(a)
                    vetor=[math.sin(ang),0.,math.cos(ang)]
                except ValueError:
                    vetor=None
                quadro[k]=dict(g=vetor,p=0,min=False,max=False)
            self.leitor.alimentar(json.dumps(quadro))
        e=self.leitor.estado()
        if self.inicio and not self.falha:
            try:
                self._verificar(e)
            except ValueError as exc:
                self.falha=str(exc)
        self.estado.set(("DEMONSTRAÇÃO   ·   " if self.demo else (self.porta or "USB")+"   ·   ")+e.mensagem+
                        ("" if e.idade_s is None else f"   ·   {e.idade_s:.2f} s desde a leitura"))
        self.paineis["A"].exibir(e.a)
        self.paineis["B"].exibir(e.b)
        if self.winfo_ismapped() and self.abas.index("current")==0:
            r=self.resumo_visual()
            self.enlace.atualizar(r["az_b"],r["el_b"],rotulo=r["rotulo"],az_tx=r["az_a"],el_tx=r["el_a"])
        pode_parar=bool(e.motor and e.motor.habilitado and (e.motor.ref or e.motor.movendo))
        painel = self.firmware.bancada
        if painel and painel.sessao and not painel.sessao.simulada:
            pode_parar = painel._perfil["motores"]
        self.stop.state(["!disabled" if pode_parar or self.varredura.giro else "disabled"])
        self.varredura.atualizar(e)
        self.timer=self._agenda.agendar("telemetria", self._tick, 125)

    def resumo_visual(self):
        e=self.leitor.estado()
        def angulos(k,l):
            try:
                p=self.paineis[k].ajustes()
            except ValueError:
                return None,None
            return p["az_manual_deg"],l.elevacao_deg if self.porta or self.demo else p["nominal_deg"]
        az_a,el_a=angulos("A",e.a)
        az_b,el_b=angulos("B",e.b)
        ativo=e.conectado and not e.obsoleto
        rotulo=("Simulação" if self.demo else "ESP32" if ativo else "Sem leitura" if self.porta else "Prévia")
        def fmt(n):
            return "—" if n is None else f"{n:+.1f}°"
        texto=f"{rotulo}  ·  El. A {fmt(el_a)}   B {fmt(el_b)}"
        pagina=self.abas.index("current")
        painel=self.varredura
        if painel.ativa or painel.giro or pagina==1:
            pos=painel.posicoes(e)
            if pos:
                az_a,el_a,az_b,el_b,rotulo=pos
            texto=("Varredura angular  ·  "+painel.contagem.get()
                   if painel.contagem.get() != "—" else "Configure o percurso das torres")
            if painel.ativa:
                return dict(texto=texto,ativo=True,conectado=ativo,rotulo=rotulo,az_a=az_a,az_b=az_b,
                            el_a=el_a,el_b=el_b,em_varredura=True,
                            progresso=float(painel.barra["value"]),status=painel.status.get())
        elif pagina==2:
            texto=f"Polarização  ·  {len(self.pol.amostras)} posições"
        elif pagina==3:
            texto="Série angular  ·  S21 do enlace"
        elif pagina==4:
            texto="ESP32   ·   " + ("Arduino CLI em uso" if self.firmware.programando else "Configuração, simulação e USB")
        return dict(texto=texto,ativo=ativo,conectado=ativo,rotulo=rotulo,az_a=az_a,az_b=az_b,
                    el_a=el_a,el_b=el_b,em_varredura=self.inicio is not None,
                    progresso=sum(l.estavel for l in (e.a,e.b))/2,status=self.mensagem.get())

    def _registro(self,e):
        ajustes={k:p.ajustes() for k,p in self.paineis.items()}
        tol=numero(self.tol.get())
        if not 0<tol<=90:
            raise ValueError("Revise a tolerância angular.")
        return dict(instante=agora(),ms_esp=e.ms,idade_s=e.idade_s,perfil_esp32=e.perfil,fonte="SIMULACAO" if e.simulado else self.porta,
                    tolerancia_deg=tol,ajustes=ajustes,A=asdict(e.a),B=asdict(e.b))

    def salvar(self):
        try:
            e=self.leitor.estado()
            if e.obsoleto or not (e.conectado or e.simulado):
                raise ValueError("Aguarde a telemetria ou use a demonstração.")
            dados=self._registro(e)
            linhas=[]
            for k in "AB":
                linha={n:x for n,x in dados.items() if n not in ("ajustes","A","B")}
                linha.update(torre=k,**dados["ajustes"][k],**dados[k])
                linhas.append(linha)
            arquivo=filedialog.asksaveasfilename(parent=self,defaultextension=".csv",filetypes=[("Leituras","*.csv")])
            if not arquivo:
                return
            with open(arquivo,"w",newline="",encoding="utf-8-sig") as saida:
                writer=csv.DictWriter(saida,fieldnames=list(linhas[0]))
                writer.writeheader()
                writer.writerows(linhas)
            self.mensagem.set("Leituras A e B registradas. Verifique os campos de estabilidade e de zero.")
        except (ValueError,OSError) as exc:
            self.mensagem.set(str(exc))

    def _verificar(self,estado):
        r=self._registro(estado)
        if self.inicio and any(self.inicio[k]!=r[k] for k in ("ajustes","tolerancia_deg","fonte")):
            raise ValueError("As referências ou os ajustes mudaram durante a medição.")
        conferir(estado,r["ajustes"],r["tolerancia_deg"],self.inicio)
        return r

    def _disponivel(self):
        v=self.vna
        if v.aviso_serial:
            raise ValueError(v.aviso_serial)
        if self.varredura.ativa or self.varredura.giro or self.inicio:
            raise ValueError("Aguarde o término da coleta da torre.")
        if self.demo:
            raise ValueError("Desconecte a demonstração para medir com o VNA.")
        if not v._esta_conectado() or not v.livre() or v._continua.get():
            raise ValueError("Conecte e configure o LiteVNA, interrompa a repetição contínua e aguarde a liberação.")

    def polarizar(self,pol):
        try:
            self._disponivel()
            ang,freq=numero(pol.giro.get()),numero(pol.mhz.get())
            if not 0<=ang<=180 or freq<=0 or any(a.giro_deg==ang for a in pol.amostras):
                raise ValueError("Escolha um giro novo de 0 a 180° e frequência positiva.")
            v=self.vna
            pol.mensagem.set("Medindo S21. Não gire a referência até a conclusão.")
            def incluir(_):
                pol.incluir(v._dados_exibidos,v._nome_exibido,pol.chave_vna(),ang,freq)
            v._medir_vna(ao_medir=incluir,ao_falhar=lambda exc:pol.mensagem.set(str(exc)))
        except ValueError as exc:
            pol.mensagem.set(str(exc))

    def medir(self):
        def falha(exc):
            self.inicio=None
            self.mensagem.set(f"Não foi possível concluir o registro. {exc}")
        try:
            self._disponivel()
            self._verificar(self.leitor.estado())
            destino=filedialog.askdirectory(parent=self,title="Pasta para os registros do ensaio")
            if not destino:
                return
            self._disponivel()
            self.inicio=self._verificar(self.leitor.estado())
            self._ids_ensaio=saidas.rotulos(self)
            self.falha=""
            self.mensagem.set("Aquisição em curso. Mantenha os suportes imóveis.")
            self.vna._medir_vna(ao_medir=lambda m:self._concluir(m,destino),ao_falhar=falha)
        except (ValueError,OSError) as exc:
            falha(exc)

    def _concluir(self,medicao,destino):
        inicio=self.inicio
        e=self.leitor.estado()
        try:
            final=self._verificar(e)
            if e.ms==inicio["ms_esp"]:
                self.falha=self.falha or "Sem amostra nova do ESP32 entre o início e o fim da captura."
        except ValueError as erro:
            self.falha=self.falha or str(erro)
            final=dict(instante=agora(),estado=asdict(e))
        self.inicio=None
        v=self.vna
        ids=getattr(self,"_ids_ensaio",("","",""))
        caminho=Path(tempfile.mkdtemp(prefix=saidas.nome("Torres",ids)+"_",dir=destino))
        try:
            medicao.salvar_touchstone(caminho/"original.s2p")
            medicao.salvar_csv(caminho/"original.csv")
            gate=v._dados_exibidos.attrs.get("gate_saga","")
            if gate:
                exportar_dados(v._dados_exibidos,caminho/"com_gate.s2p")
            reg=dict(inicio=inicio,final=final,conferencia="REVISAR" if self.falha else "Dentro da tolerância",
                     observacao=self.falha,perfil=v._modo_captura,gate=str(gate),origem=medicao.origem)
            metadados=v._dados_capturados.attrs
            if metadados.get("lote_saga"):
                reg.update(id_lote_usb=metadados["lote_saga"], media_lote=metadados["media_lote"],
                           reinicios_avg=metadados["reinicios_lote"])
            (caminho/"ensaio.json").write_text(json.dumps(reg,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
            if inicio.get("fonte")!="SIMULACAO" and getattr(v,"_captura_completa",False):
                avisar(self,"erro" if self.falha else "ponto")
            alerta=saidas.catalogar(caminho,"Torres avulso",ids,medicao.frequencias_hz,v._modo_captura,
                situacao=reg["conferencia"],avg=metadados.get("media_lote",""),
                arquivos={"csv":caminho/"original.csv","s2p":caminho/"original.s2p",
                    "s2p_gate":caminho/"com_gate.s2p","ficha":caminho/"ensaio.json","usb":v._ultimo_lote})
            self.mensagem.set(("REVISAR   ·   "+self.falha if self.falha else "Conferência concluída.")+f"   ·   {caminho}  {alerta}")
        except (OSError,ValueError,TypeError) as exc:
            avisar(self,"erro")
            self.mensagem.set(f"Registro incompleto em {caminho}. {exc} A curva está na aba LiteVNA.")

    def fechar(self):
        self._agenda.fechar()
        self.firmware.fechar()
        self.varredura.fechar()
        self.desligar()
