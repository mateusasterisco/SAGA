"""Controles de varredura angular para a aba Torre."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Empty
from time import monotonic
import tkinter as tk
import saga_saidas as saidas

from saga_sons import avisar, evento_serie
from tkinter import ttk, filedialog, messagebox

from saga_coleta import AUTO, GUIADO, SIM, Coleta, Configuracao, validar_motor
from saga_plano import PlanoAngular, PlanoDuplo, PARES, COMBINACOES, _miligraus
from saga_cortes import Cortes
from saga_ciclo_tk import AgendaTk
from saga_dipolos_torres import JanelaDipolos
from saga_polarizacao import numero
from saga_enlace import Enlace
from saga_dados_polares import ler_dados_polares
from saga_polar3d import abrir_diagrama_3d


def estado(w,livre):
    w.state(["!disabled" if livre else "disabled"])


class PainelVarredura(ttk.Frame):
    def __init__(self, pai, dono, tema):
        super().__init__(pai,padding=(10,6))
        self.dono,self.tema,self.vna=dono,tema,dono.vna
        self._agenda=AgendaTk(self)
        self.ativa=False
        self.reservado=False
        self.job=self.ultima=None
        self.tarefa=None
        self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix="SAGA-coleta")
        self.aguardando=self.em_pausa=False
        self.zero_pendente=None
        self.info=tk.StringVar(self)
        self.previa=tk.StringVar(self)
        self.leituras=tk.StringVar(self)
        self.arquivos=tk.StringVar(self,"Nenhuma varredura nesta sessão.")
        self.status=tk.StringVar(self,self.vna.aviso_serial or "Configure a grade e escolha a pasta de saída. Para testar offline, selecione Simulação sem hardware.")
        self.contagem=tk.StringVar(self,"—")
        self.modo=tk.StringVar(self,AUTO)
        self.ordem=tk.StringVar(self,PARES)
        self.espera=tk.StringVar(self)
        self.pasta=tk.StringVar(self)
        self.filtrar=tk.BooleanVar(self)
        self.s2p=tk.BooleanVar(self)
        self.modelo_mom=None
        self.usar_mom=tk.BooleanVar(self,False)
        self.pinos={k:tk.StringVar(self) for k in "AB"}
        self.destinos={k:tk.StringVar(self) for k in "AB"}
        self.descricoes={k:tk.StringVar(self) for k in "AB"}
        campos = ("az_inicio", "az_fim", "passo_az", "el_inicio", "el_fim", "passo_el")
        self.planos = {k: {campo: tk.StringVar(self) for campo in campos} for k in "AB"}
        self.editores=[]
        self.botoes_giro={}
        self.giro=None
        self.sim_az={}
        self._el_anterior=None
        self._layout()
        for k in "AB":
            for campo in self.planos[k].values():
                campo.trace_add("write",lambda *_,eixo=k:self._prever(eixo))
        for campo in (self.dono.tol,self.espera,self.modo,self.ordem,self.filtrar,self.usar_mom):
            campo.trace_add("write",lambda *_:self._prever())
        self._prever()
        self._bloquear(False)

    def _entrada(self,pai,var,largura=7):
        w=ttk.Entry(pai,width=largura,textvariable=var,style="White.TEntry")
        self.editores.append(w)
        return w

    def _cartao(self,pai,k):
        cor="#58D5AF" if k=="A" else "#FFB963"
        painel=ttk.Frame(pai,padding=(6,1))
        painel.grid(row=0,column=0 if k=="A" else 1,sticky="nsew")
        tk.Frame(painel,height=2,bg=cor).pack(fill="x",pady=(0,3))
        topo=ttk.Frame(painel)
        topo.pack(fill="x")
        nome="Torre A   ·   TX" if k=="A" else "Torre B   ·   RX"
        ttk.Label(topo,text=nome,foreground=cor,font=("Segoe UI",11,"bold")).pack(side="left")
        ttk.Label(topo,textvariable=self.descricoes[k],foreground="#abc5da").pack(side="left",padx=10)
        w=ttk.Entry(topo,textvariable=self.pinos[k],style="White.TEntry",width=7)
        w.pack(side="right")
        ttk.Label(topo,text="Pino "+k).pack(side="right",padx=5)
        grade=ttk.Frame(painel)
        grade.pack(fill="x",pady=3)
        for i,t in enumerate(("Eixo","Inicial (°)","Final (°)","Passo (°)")):
            ttk.Label(grade,text=t,foreground="#97bdd5").grid(row=0,column=i,sticky="w",padx=(0,6))
            if i:grade.columnconfigure(i,weight=1)
        for i,(nome,eixo) in enumerate((("Azimute","az"),("Elevação","el")),1):
            ttk.Label(grade,text=nome).grid(row=i,column=0,sticky="w",padx=(0,16))
            for j,campo in enumerate((eixo+"_inicio",eixo+"_fim","passo_"+eixo),1):
                w=self._entrada(grade,self.planos[k][campo])
                w.grid(row=i,column=j,sticky="ew",padx=(0,5) if j!=3 else 0,pady=2)
        giro=ttk.Frame(painel)
        giro.pack(fill="x")
        ttk.Label(giro,text="Ir para (°)").pack(side="left",padx=(0,6))
        self._entrada(giro,self.destinos[k]).pack(side="left",fill="x",expand=True)
        for passo,txt in ((0,"Mover "+k),(-1,"− passo"),(1,"+ passo")):
            botao=ttk.Button(giro,text=txt,command=lambda eixo=k,s=passo:self.mover(eixo,s))
            botao.pack(side="left",padx=(4,0))
            self.editores.append(botao)
            self.botoes_giro[k,passo]=botao

    def _layout(self):
        barra=ttk.Frame(self)
        barra.pack(fill="x",pady=(0,6))
        ttk.Label(barra,text="Varredura angular",font=("Segoe UI",12,"bold")).pack(side="left",padx=(0,10))
        for var,opcoes,largura in ((self.modo,(AUTO,GUIADO,SIM),23),(self.ordem,(PARES,COMBINACOES),22)):
            w=ttk.Combobox(barra,state="readonly",values=opcoes,textvariable=var,width=largura)
            w.pack(side="left",padx=(0,5))
            self.editores.append(w)
        ttk.Button(barra,text="LiteVNA",command=lambda:self.dono.master.select(1)).pack(side="right")
        ttk.Button(barra,text="Sensores",command=lambda:self.dono.abas.select(0)).pack(side="right",padx=5)
        self.zerar=ttk.Button(barra,text="Definir zero de A e B",command=self._zero)
        self.zerar.pack(side="right")
        fonte=self.selecao_sim=ttk.Frame(self)
        fonte.columnconfigure(4,weight=1)
        ttk.Label(fonte,text="Fonte simulada").grid(row=0,column=0,padx=(3,8))
        for i,nome in enumerate(("Perfil rápido","Dipolos (MoM)")):
            w=ttk.Radiobutton(fonte,text=nome,variable=self.usar_mom,value=bool(i))
            w.grid(row=0,column=i+1,padx=(0,10))
            self.editores.append(w)
        self.btn_mom=ttk.Button(fonte,text="Configurar dipolos…",command=self._configurar_mom)
        self.btn_mom.grid(row=0,column=3,padx=(0,8))
        self.editores.append(self.btn_mom)
        self.detalhes_mom=tk.StringVar(self)
        ttk.Label(fonte,textvariable=self.detalhes_mom,foreground="#A7B4B8",
                  wraplength=460,justify="left").grid(row=0,column=4,sticky="w",padx=3)
        centro=self.centro=ttk.Frame(self)
        centro.pack(fill="x")
        centro.columnconfigure((0,1),weight=1,uniform="torre")
        for k in "AB":
            self._cartao(centro,k)
        meio=ttk.Frame(self)
        meio.pack(fill="x",pady=(7,4))
        self.desenho=Enlace(meio,self.tema,compacto=True)
        self.desenho.configure(height=124,width=400)
        self.desenho.pack(side="left",fill="both",expand=True,padx=(6,12))
        config=ttk.Frame(meio)
        config.pack(side="left",fill="both",expand=True)
        linha=ttk.Frame(config)
        linha.pack(fill="x")
        for nome,var in (("Espera (s)",self.espera),("Tolerância (±°)",self.dono.tol)):
            ttk.Label(linha,text=nome).pack(side="left",padx=(0,5))
            self._entrada(linha,var).pack(side="left",padx=(0,9))
        ttk.Label(config,textvariable=self.previa,foreground="#58D5AF",wraplength=439,justify="left").pack(anchor="w",pady=(5,2))
        ttk.Label(config,textvariable=self.leituras,foreground="#A7B4B8",wraplength=444).pack(anchor="w",pady=1)
        linha=ttk.Frame(config)
        linha.pack(fill="x",pady=(3,0))
        ttk.Label(linha,text="CSV",foreground="#74daba").pack(side="left",padx=(0,12))
        for texto,var in (("Salvar S2P original",self.s2p),("Time Gate de S21",self.filtrar)):
            w=ttk.Checkbutton(linha,text=texto,variable=var)
            w.pack(side="left",padx=(0,10))
            self.editores.append(w)
        linha=ttk.Frame(self)
        linha.pack(fill="x",pady=(0,2))
        ttk.Label(linha,text="Pasta de saída").pack(side="left",padx=(5,8))
        destino=self._entrada(linha,self.pasta)
        destino.pack(side="left",fill="x",expand=True)
        escolher=ttk.Button(linha,text="Escolher…",command=self._pasta)
        escolher.pack(side="left",padx=(5,0))
        self.editores.append(escolher)
        ident=ttk.Button(linha,text="Ensaio e antenas…",command=lambda:saidas.identificar(self))
        ident.pack(side="left",padx=(6,0))
        self.editores.append(ident)
        ttk.Label(self,textvariable=self.info,foreground="#A7B4B8",wraplength=900).pack(anchor="w",padx=4,pady=2)
        controles=ttk.Frame(self)
        controles.pack(fill="x",pady=(1,4))
        def botao(texto,f,destaque=False):
            w=ttk.Button(controles,text=texto,command=f,style="BotaoAcento.TButton" if destaque else "TButton")
            w.pack(side="left",padx=(0,6))
            return w
        self.iniciar=botao("Iniciar varredura",self._iniciar,True)
        self.confirmar=botao("Confirmar posição",self._confirmar)
        self.pausar=botao("Pausar",self._pausar)
        self.parar=botao("Parar",self._parar)
        ttk.Label(controles,textvariable=self.contagem,foreground="#79dcff").pack(side="right",padx=6)
        self.barra=ttk.Progressbar(controles,maximum=1)
        self.barra.pack(side="right",fill="x",expand=True,padx=6)
        ttk.Label(self,textvariable=self.status,wraplength=900,foreground="#FFB963",justify="left").pack(anchor="w")
        linha=ttk.Frame(self)
        linha.pack(fill="x",pady=4)
        self.ver=ttk.Button(linha,text="Abrir última varredura em 3D…",command=lambda:self._abrir(False))
        self.ver.pack(side="left")
        self.ver_filtro=ttk.Button(linha,text="3D com gate…",command=lambda:self._abrir(True))
        self.ver_filtro.pack(side="left",padx=6)
        ttk.Label(linha,textvariable=self.arquivos,wraplength=510).pack(side="left",padx=4)

    def _configurar_mom(self):
        if not self.ativa and not self.giro and self.modo.get()==SIM and self.usar_mom.get():
            JanelaDipolos(self)

    def _cfg(self):
        percursos=[]
        for k in "AB":
            if any(not v.get().strip() for v in self.planos[k].values()):
                raise ValueError(f"Preencha início, fim e passo dos dois eixos da torre {k}.")
            try:
                percursos.append(PlanoAngular(**{nome:v.get() for nome,v in self.planos[k].items()}))
            except ValueError as exc:
                raise ValueError(f"Torre {k}. {exc}") from exc
        if not self.espera.get().strip():
            raise ValueError("Informe a espera em segundos entre o giro e a captura.")
        duplo=PlanoDuplo(*percursos,self.ordem.get())
        teste="A" if duplo.b.total==1 and duplo.a.total>1 else "B"
        outra="A" if teste=="B" else "B"
        return Configuracao(duplo.plano(teste),teste,duplo.plano(outra).az_inicio,numero(self.espera.get()),
                            numero(self.dono.tol.get()),self.modo.get(),self.s2p.get(),self.filtrar.get(),duplo)

    def _prever(self,k=None):
        if self.ativa or self.giro:
            return
        if k:
            self.sim_az.pop(k,None)
        if self.modo.get()==SIM:
            if not self.selecao_sim.winfo_manager():
                self.selecao_sim.pack(before=self.centro,fill="x",pady=(0,5))
        else:
            self.selecao_sim.pack_forget()
        if self.modo.get()==SIM and self.usar_mom.get():
            self.btn_mom.grid()
        else:
            self.btn_mom.grid_remove()
        self.candidata=None
        try:
            c=self.candidata=self._cfg()
            for eixo in "AB":
                n=c.duplo.plano(eixo).total
                self.descricoes[eixo].set(f"{n} posições" if n>1 else "1 posição")
            seg=c.espera*c.total
            duracao=f"{seg/60:.1f} min" if seg>=60 else f"{seg:g} s"
            if c.duplo.ordem==COMBINACOES and c.ambas:
                ajuda=f"{c.duplo.a.total} posições de A × {c.duplo.b.total} de B."
            elif c.ambas:
                ajuda="Cada torre segue sua sequência e aguarda ao terminar."
            else:
                ajuda="Para variar as duas, defina o início e o fim de cada uma."
            tempo="Simulação acelerada" if c.modo==SIM else f"Espera total de {duracao}"
            if c.modo==SIM and self.usar_mom.get():
                tempo="MoM em espaço livre"
            self.previa.set(f"{c.total} medições   ·   {tempo}\n{ajuda}")
            self.contagem.set(f"0 / {c.total}")
            self.barra.configure(value=0)
        except ValueError as exc:
            self.previa.set(str(exc))
            self.contagem.set("—")
            for v in self.descricoes.values():
                v.set("")
        self._autorizar_giro()

    def _autorizar_giro(self):
        livre=(not getattr(self.vna,"_firmware_ocupado",False) and not self.ativa and not self.giro and not self.zero_pendente
               and (not self.vna.aviso_serial or self.modo.get()==SIM))
        falta_modelo=self.modo.get()==SIM and self.usar_mom.get() and self.modelo_mom is None
        estado(self.iniciar,livre and self.candidata is not None and not falta_modelo)
        estado(self.zerar,livre and self.modo.get()==AUTO)
        for botao in self.botoes_giro.values():
            estado(botao,livre and self.modo.get()!=GUIADO)

    def mover(self,k,passo=0):
        """O giro avulso nunca usa MOVE com uma estimativa da posição da outra torre."""
        if getattr(self.vna,"_firmware_ocupado",False):
            self.status.set("Aguarde a operação do Arduino CLI.")
            return
        if self.vna.aviso_serial and self.modo.get()!=SIM:
            self.status.set(self.vna.aviso_serial)
            return
        if self.ativa or self.giro or self.zero_pendente or self.modo.get()==GUIADO:
            return
        try:
            sim=self.modo.get()==SIM
            if not sim:
                if not self.vna.livre() or self.dono.inicio:
                    raise ValueError("Espere a captura do LiteVNA terminar antes de girar.")
                m=validar_motor(self.dono.leitor.estado())
                if not m.independente:
                    raise ValueError("O giro individual exige o novo firmware SAGA_Torre_ESP32. Nenhum comando enviado.")
                if m.movendo:
                    raise ValueError("Aguarde o término do movimento em curso.")
            if passo:
                delta=_miligraus(self.planos[k]["passo_az"].get())
                if delta<=0:
                    raise ValueError("Use um passo de azimute positivo.")
                if sim:
                    inicio=self.sim_az[k] if k in self.sim_az else _miligraus(self.planos[k]["az_inicio"].get())
                else:
                    inicio=getattr(m,k.lower())
                alvo=inicio+passo*delta
            else:
                alvo=_miligraus(self.destinos[k].get())
            if abs(alvo)>360000:
                raise ValueError("O giro solicitado excede o intervalo de −360° a 360°.")
            if sim:
                self.sim_az[k]=alvo
                self.destinos[k].set(f"{alvo/1000:g}")
                self.status.set(f"Simulação   ·   Apenas a torre {k} girou para {alvo/1000:g}°.")
                return
            outra="b" if k=="A" else "a"
            tol=numero(self.dono.tol.get())
            if not 0<tol<=90:
                raise ValueError("A tolerância deve ser positiva e de até 90°.")
            self._antes_giro=getattr(m,k.lower())
            id_giro=self.dono.leitor.mover_eixo(k,alvo)
            self.giro=(k,id_giro,alvo,getattr(m,outra),monotonic(),tol)
            self._bloquear_giro(True)
            self.status.set(f"Movendo somente a torre {k} para {alvo/1000:g}°. Aguarde a confirmação.")
        except (ValueError,OSError) as erro:
            self.status.set(str(erro))

    def _bloquear_giro(self,bloqueado):
        self.dono.travar_sensores(bloqueado)
        for w in self.editores+[self.iniciar]:
            estado(w,not bloqueado)
        estado(self.parar,bloqueado)
        self._autorizar_giro()

    def _fim_giro(self,texto,abortar=False):
        if abortar:
            try:
                self.dono.leitor.parar()
            except (ValueError,OSError):
                texto+=" Sem confirmação da parada. Confira fisicamente a bancada."
        self.giro=None
        self._bloquear_giro(False)
        self.status.set(texto)

    def _vigiar_giro(self,e):
        k,ident,alvo,fixa,t,tol=self.giro
        outra="b" if k=="A" else "a"
        try:
            m=validar_motor(e)
            if getattr(m,outra)!=fixa:
                raise ValueError("O azimute da outra torre mudou. Confira o posicionamento.")
            if monotonic()-t>(180 if m.id==ident else 2.5):
                raise ValueError("Tempo de confirmação do giro excedido.")
            if m.id==ident and not m.movendo:
                z=getattr(m,k.lower())
                if abs(z-alvo)>tol*1000:
                    raise ValueError(f"Torre {k} fora da tolerância do alvo. Confira os passos.")
                self.destinos[k].set(f"{z/1000:g}")
                self.dono.paineis[k].azimute.set(f"{z/1000:g}")
                if getattr(self,"_antes_giro",z)!=z:
                    avisar(self,"giro")
                self._fim_giro(f"Torre {k} em {z/1000:g}° por passos. Torre {outra.upper()} mantida em {fixa/1000:g}°.")
        except ValueError as erro:
            avisar(self,"erro")
            self._fim_giro(str(erro),True)

    def _pasta(self):
        path=filedialog.askdirectory(parent=self,title="Pasta de saída da varredura")
        if path:
            self.pasta.set(path)
        return path

    def _zero(self):
        if getattr(self.vna,"_firmware_ocupado",False):
            self.status.set("Aguarde a operação do Arduino CLI.")
            return
        if self.vna.aviso_serial or self.ativa or self.modo.get()!=AUTO:
            return
        try:
            m=validar_motor(self.dono.leitor.estado(),False)
            if m.movendo:
                raise ValueError("Espere os azimutes pararem.")
            if not messagebox.askyesno("Zero físico dos azimutes",
                    "As duas antenas estão nos zeros físicos marcados, frente a frente e paradas?\n"
                    "O ESP32 vai adotar a posição atual como 0° para os dois eixos sem movê-los.",
                    default="no",parent=self):
                return
            self.zero_pendente=(self.dono.leitor.zerar_azimutes(),monotonic())
            self.status.set("Aguardando a confirmação dos zeros do ESP32…")
            estado(self.zerar,False)
        except ValueError as exc:
            self.status.set(str(exc))

    def _bloquear(self,ativo):
        self.ativa=ativo
        for w in self.editores+[self.iniciar]:
            estado(w,not ativo)
        self._autorizar_giro()
        estado(self.pausar,ativo)
        estado(self.parar,ativo)
        estado(self.confirmar,False)
        self.pausar.configure(text="Pausar")
        estado(self.ver,not ativo and self.ultima is not None and self.ultima.original is not None)
        estado(self.ver_filtro,not ativo and self.ultima is not None and self.ultima.filtrado is not None)
        self.em_pausa=self.aguardando=False

    def _iniciar(self):
        if getattr(self.vna,"_firmware_ocupado",False):
            self.status.set("Aguarde a operação do Arduino CLI.")
            return
        if self.vna.aviso_serial and self.modo.get()!=SIM:
            self.status.set(self.vna.aviso_serial)
            return
        if self.ativa or self.giro:
            return
        try:
            cfg=self._cfg()
            sim=cfg.modo==SIM
            if self.zero_pendente:
                raise ValueError("Aguarde o zero dos dois azimutes.")
            modelo=self.modelo_mom if sim and self.usar_mom.get() else None
            if sim and self.usar_mom.get() and modelo is None:
                raise ValueError("Configure os dipolos antes de iniciar.")
            if not sim:
                self.dono._disponivel()
            if not self.pasta.get().strip() and not self._pasta():
                return
            if not sim:
                self.dono._disponivel()
                fonte,grade=self.vna.reservar_para_torre()
                self.reservado=True
                base=self.dono._registro(self.dono.leitor.estado())
            else:
                base=fonte=grade=None
            gate=self.vna.gate
            job=Coleta(cfg,self.pasta.get().strip(),leitor=None if sim else self.dono.leitor,
                       base=base,fonte=fonte,grade=grade,gate=gate.para_canal("S21") if gate else None,
                       modelo_mom=modelo,ids=saidas.rotulos(self))
            if not sim:
                for k in "AB":
                    if not self.pinos[k].get().strip():
                        self.pinos[k].set(base["ajustes"][k]["pino"])
            self._el_anterior=None
            self.sim_az.clear()
            self.job=job
            self._bloquear(True)
            self.dono.travar_sensores(True)
            self.contagem.set(f"0 / {cfg.total}")
            self.arquivos.set("Preparando pasta da série…")
            self.barra.configure(value=0)
            self.status.set("Preparando a varredura…")
            self.tarefa=self.executor.submit(job.executar)
            self._agenda.agendar("coleta",self._consultar,70)
        except Exception as exc:
            self._liberar()
            self.status.set(str(exc))

    def _liberar(self):
        if self.reservado:
            self.reservado=False
            self.vna.liberar_da_torre()
        if self.ativa:
            self.dono.travar_sensores(False)
        self._bloquear(False)

    def _confirmar(self):
        if self.ativa and self.aguardando:
            for k in "AB":
                if not self.pinos[k].get().strip():
                    self.status.set(f"Informe o pino da torre {k} para {self.job.alvos[k][1]:g}° antes de confirmar.")
                    return
            self.aguardando=False
            estado(self.confirmar,False)
            self.status.set("Conferindo as leituras das duas torres…")
            self.job.respostas.put({k:self.pinos[k].get() for k in "AB"})

    def _pausar(self):
        if not self.ativa:
            return
        if self.em_pausa:
            self.em_pausa=False
            self.pausar.configure(text="Pausar")
            self.job.retomar.set()
        else:
            self.job.pausa.set()
            estado(self.pausar,False)
            self.pausar.configure(text="Pausa pendente")

    def _parar(self):
        if self.giro:
            self._fim_giro("Parada solicitada. Confira a bancada e refaça o zero de A e B.",True)
        elif self.ativa:
            self.job.cancelar()
            self.status.set("Interrompendo. As posições já salvas serão preservadas.")
            for w in (self.confirmar,self.pausar,self.parar):
                estado(w,False)

    def _consultar(self):
        j=self.job
        final=self.tarefa.done()
        while True:
            try:
                acao,msg,az,el,n=j.eventos.get_nowait()
            except Empty:
                break
            if j.sessao:
                self.arquivos.set(j.sessao.name)
            self.contagem.set(f"{n} / {j.cfg.total}")
            self.barra.configure(value=n/j.cfg.total)
            if not j.pare.is_set():
                self.status.set(msg)
            avisar(self,evento_serie(acao,j.cfg.modo==SIM,j.pare.is_set()))
            if acao=="confirmar" and not j.pare.is_set():
                self.aguardando=True
                agora={k:j.alvos[k][1] for k in "AB"}
                if self._el_anterior:
                    for k in "AB":
                        if self._el_anterior[k]!=agora[k]:
                            self.pinos[k].set("")
                self._el_anterior=agora
                estado(self.confirmar,True)
                estado(self.pausar,False)
                self.confirmar.configure(style="BotaoAcento.TButton")
            elif acao=="pausada" and not j.pare.is_set():
                self.em_pausa=True
                estado(self.pausar,True)
                self.pausar.configure(text="Retomar")
            elif acao=="indice":
                estado(self.pausar,False)
                estado(self.parar,False)
            elif not j.pausa.is_set() and not j.pare.is_set():
                estado(self.pausar,True)
                self.confirmar.configure(style="TButton")
        if not final:
            self._agenda.agendar("coleta",self._consultar,70)
            return
        try:
            self.status.set(self.tarefa.result())
            if j.cfg.modo!=SIM and not j.pare.is_set():
                avisar(self,"fim" if getattr(j,"serie_confirmada",False) else "erro")
        except Exception as exc:
            if j.cfg.modo!=SIM and not j.pare.is_set():
                avisar(self,"erro")
            self.status.set(f"Falha na varredura. {exc}")
        self.ultima=j
        self.tarefa=None
        self._liberar()
        self.confirmar.configure(style="TButton")
        if j.ultimos and j.cfg.modo!=SIM:
            self.vna._medicao_concluida(j.ultimos[0],j.fonte._modo,"torre",j.gate,
                                        controle=j.ultimo_avg_confirmado)
            self.vna._atualizar_botoes()
        if j.sessao:
            aviso=getattr(j,"aviso_indice","")
            self.arquivos.set(f"{j.concluidos} posições salvas  ·  {j.sessao.name}  ·  "+(aviso or saidas.INDICE))

    def _abrir(self,filtrado):
        if not self.ultima or self.ativa:
            return
        path=self.ultima.filtrado if filtrado else self.ultima.original
        if path is None:
            return
        if self.ultima.cfg.ambas:
            Cortes(self,self.tema,path)
            return
        self.status.set("Lendo as posições do diagrama…")
        estado(self.iniciar,False)
        estado(self.ver,False)
        estado(self.ver_filtro,False)
        tarefa=self.executor.submit(ler_dados_polares,path)
        def exibir():
            if not tarefa.done():
                self._agenda.agendar("diagrama",exibir,100)
                return
            try:
                nome="S21 da torre "+self.ultima.cfg.torre+(" · Time Gate" if filtrado else " · original")
                if self.ultima.cfg.modo==SIM:
                    nome=("SIMULAÇÃO MoM · " if self.ultima.modelo_mom else "SIMULAÇÃO · ")+nome
                abrir_diagrama_3d(self,[(nome,tarefa.result())],self.tema)
                self.status.set("Diagrama carregado de "+path.name)
            except Exception as exc:
                self.status.set(str(exc))
            finally:
                if not self.ativa:
                    self._bloquear(False)
        self._agenda.agendar("diagrama",exibir,90)

    def posicoes(self,e):
        """Devolve o par de azimutes e elevações sem atribuir uma prévia aos sensores."""
        cfg=self.job.cfg if self.ativa else self.candidata
        if cfg is None:
            if self.modo.get()==SIM and self.sim_az:
                def az(k):
                    return self.sim_az[k]/1000 if k in self.sim_az else None
                return az("A"),None,az("B"),None,"Simulação"
            if self.modo.get()==AUTO and e.motor and e.motor.ref:
                return (e.motor.a/1000,e.a.elevacao_deg,e.motor.b/1000,e.b.elevacao_deg,"Por passos")
            return None
        (a,ea),(b,eb)=next(cfg.duplo.posicoes())
        if self.ativa and self.job.alvos:
            alvos=self.job.alvos
            (a,ea),(b,eb)=alvos["A"],alvos["B"]
        titulo="Prévia"
        if cfg.modo==SIM:
            if not self.ativa:
                a=self.sim_az.get("A",a*1000)/1000
                b=self.sim_az.get("B",b*1000)/1000
            titulo="Simulação"
        elif self.ativa or (cfg.modo==AUTO and e.motor and e.motor.ref):
            ea,eb=e.a.elevacao_deg,e.b.elevacao_deg
            if cfg.modo==AUTO:
                m=e.motor
                a,b=(m.a/1000,m.b/1000) if m and m.ref else (None,None)
                titulo="Por passos" if a is not None else "Sem leitura"
            else:
                titulo="Alvo manual"
        return a,ea,b,eb,titulo

    def atualizar(self,e):
        if self.giro:
            self._vigiar_giro(e)
        if self.zero_pendente:
            codigo,t=self.zero_pendente
            m=e.motor
            if m and m.id==codigo:
                self.status.set("Azimutes A e B referenciados." if m.ref and not m.erro else f"Zero recusado pelo ESP32. Erro {m.erro}.")
                self.zero_pendente=None
            elif monotonic()-t>2.5:
                self.zero_pendente=None
                self.status.set("Sem confirmação do zero. Confira a placa.")
            if not self.zero_pendente:
                self._autorizar_giro()
        if not self.winfo_ismapped():
            return
        if self.ativa:
            cfg=self.job.cfg
            txt=f"{self.job.perfil}   ·   {len(self.job.freq)} pontos"
        else:
            cfg=self.candidata
            txt=("S11 e S21 sintéticos  ·  Sem comunicação com os aparelhos" if self.modo.get()==SIM else self.vna.resumo_para_torre())
        if self.modo.get()==SIM:
            if self.usar_mom.get():
                m=self.job.modelo_mom if self.ativa else self.modelo_mom
                resumo="Configure os dipolos para liberar a varredura."
                if m:
                    resumo=m.descrever(cfg.total) if cfg else f"A {m.a[0]:g} mm   ·   B {m.b[0]:g} mm   ·   {len(m.freq_hz)} pontos"
                self.detalhes_mom.set(resumo)
                txt="Espaço livre   ·   Eixos em 0°   A → +X   ·   B → −X   ·   Elevação a partir do plano XY."
            else:
                self.detalhes_mom.set("Sinal sintético para conferir o percurso e a gravação.")
        if self.filtrar.get():
            gate=self.job.gate if self.ativa else self.vna.gate
            txt+="  ·  "+("Gate S21" if gate and gate.para_canal("S21") else "Defina a janela S21 no LiteVNA.")
        self.info.set(txt)
        pos=self.posicoes(e)
        a,ea,b,eb,titulo=pos or (None,None,None,None,"Sem percurso")
        self.desenho.atualizar(b,eb,rotulo=titulo,az_tx=a,el_tx=ea)
        if not cfg:
            self.leituras.set("")
            return
        def graus(v):
            return "—" if v is None else f"{v:+.2f}°"
        if cfg.modo==SIM:
            leitura=("Os ângulos de A e B orientam os fios. S21 do enlace em 50 Ω."
                     if self.usar_mom.get() else "Simulação  ·  Mover A e Mover B testam giros isolados.")
        elif self.ativa:
            leitura=f"Elevações medidas   A {graus(e.a.elevacao_deg)}    B {graus(e.b.elevacao_deg)}"
        elif not e.conectado or e.obsoleto:
            leitura="Conecte o ESP32 em Sensores ou selecione Simulação."
        elif cfg.modo==GUIADO:
            leitura="Posicionamento manual  ·  Confirme cada par."
        elif not e.motor or not e.motor.habilitado:
            leitura="ESP32 sem acionamento. Use o modo guiado."
        elif not e.motor.independente:
            leitura="Firmware anterior. O giro avulso requer a nova versão."
        else:
            leitura="Azimutes por passos" if e.motor.ref else "Alinhe os dois azimutes antes de definir o zero."
        self.leituras.set(leitura)

    def fechar(self):
        self._agenda.fechar()
        if self.giro:
            self._parar()
        if self.ativa:
            self.job.cancelar()
        self.executor.shutdown(wait=False,cancel_futures=True)
