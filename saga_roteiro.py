"""Roteiro de bancada e ficha de registro do SAGA."""
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from saga_ciclo_tk import AgendaTk

PASSOS = (
    ("Definir o que será medido", 0,
     "Escolha a grandeza, a frequência, as antenas e o critério de aceitação. S11 descreve a reflexão na entrada. "
     "S21 mede a transmissão de todo o enlace. Para obter ganho absoluto, defina um método de referência, as perdas e os planos de calibração.",
     "Registre os identificadores das antenas, cabos e instrumento, a frequência inicial e final, pontos, médias, passo angular, tolerância e número de repetições. "
     "Anote a versão do SAGA, a data, o operador e o objetivo. A tolerância de 1° da tela é um ponto de partida ajustável."),
    ("Preparar uma referência numérica", 0,
     "Reúna os dados de referência da antena. Registre a origem, as unidades, a impedância, a orientação e a faixa em que os valores se aplicam.",
     "No Plotter, abra os arquivos de referência e selecione as curvas que deseja comparar. Documente as diferenças de montagem e calibração."),
    ("Medir o salão e marcar as posições", 2,
     "Anote as dimensões internas em metros e as coordenadas dos centros das antenas usando a mesma origem. "
     "Registre superfícies próximas, altura, orientação dos eixos e a distância R. Imobilize os rodízios e marque no piso a posição de cada torre.",
     "Para planejar o campo distante, estime λ = c/f e R ≥ 2D²/λ para a maior dimensão D de cada antena. "
     "Com D = 0,20 m a 6 GHz, o valor é cerca de 1,60 m. Confira também R grande frente a D e λ na faixa inteira. "
     "A regra é uma estimativa. Repita em outra distância e avalie a influência das paredes."),
    ("Conferir os sensores e a régua", 2,
     "Use um ESP32 com o firmware correspondente ao modo da torre e uma porta própria. Teste primeiro sem motores. Fixe o ADXL345 na parte que inclina com a antena, com X alinhado ao eixo de apontamento. "
     "Nivele os dois suportes com referência independente. Em Sensores e pinos, conecte e toque em Zerar em nível para cada um.",
     "Confira o sinal com uma inclinação conhecida e inverta se necessário. Confira vários pinos subindo e descendo. Registre a diferença para o ângulo de referência. "
     "O acelerômetro mede a inclinação em repouso. O F249 conta pulsos e os dois contatos por torre indicam extremos. No modo automático, calibre o giro e valide os dois azimutes de forma independente. Defina 0° para cada antena apontada para a outra."),
    ("Calibrar e verificar o LiteVNA", 1,
     "Escolha a faixa e a grade uniforme de frequências no LiteVNA. No SAGA, use SOL para S11 e inclua THRU para S21 nos planos onde ficarão as antenas. "
     "Use padrões adequados à faixa, identifique a correção ativa e salve o perfil. Evite mudar a posição dos cabos.",
     "Teste com padrão independente quando disponível. Compare a carga de 50 Ω, o aberto, o curto e a transmissão direta com os valores esperados. "
     "Vales fortes no aberto exigem investigar conexões, cabos e calibração. Não trate a subtração do cabo aberto em dB como calibração de S11."),
    ("Isolar o percurso direto", 1,
     "Faça uma captura complexa de banda larga. Salve o original. Em Análise → Time Gate, compare o pico direto de S21 com R/c. "
     "Informe a distância e as alturas para estimar a reflexão no piso. Confira os demais ecos na resposta medida. Registre a largura escolhida. Considere o restante do atraso dos cabos e das antenas. Em S11 a distância ao refletor inclui ida e volta.",
     "A resolução temporal é da ordem de 1/largura de banda e depende da janela. O período ambíguo é 1/passo em frequência. "
     "Se dois ecos se sobrepõem, o gate pode recortar o sinal útil. Compare com e sem filtro, varie as bordas e registre a janela adotada. "
     "Mantenha as mesmas condições na série e confira se o pico direto permanece dentro da janela."),
    ("Medir a polarização", 2,
     "Use uma referência de polarização linear conhecida, apontada para a antena em teste. Mantenha distância, altura, centro, azimute e elevação. "
     "Gire só a referência ao redor da linha que liga as antenas. Marque vertical como 0° e horizontal como 90°. Registre o sentido e o lado de observação.",
     "Em Torre → Polarização, escolha a frequência e faça uma aquisição por posição de 0° a 180° em passos de até 15°. Refine perto dos extremos. "
     "Compare 0° e 180°. Uma queda acentuada a 90° do máximo sugere polarização linear. Variação pequena pode vir de polarização quase circular ou de reflexões. "
     "A magnitude sozinha não informa o sentido de rotação. Registre também o piso de ruído."),
    ("Capturar por posição", 2,
     "Em Torre → Varredura automática, programe os azimutes e as elevações de A e B. Escolha Em pares ou Todas as combinações. Para fixar um eixo, use início e fim iguais. Confira a grade, a janela, o tempo de espera e a pasta da série. Com o firmware de movimento configurado, referencie os azimutes no zero físico. Para a placa somente de leitura, escolha o modo guiado.",
     "Em cada elevação, espere a parada, ajuste a régua, identifique o pino, afaste-se e confirme. Registre os quatro ângulos e as identificações dos dois pinos. Confira original.csv, ensaio.json e, se habilitado, o S2P. Use o índice original e o filtrado para comparar os diagramas. "
     "Repita pontos marcados REVISAR. Se as duas antenas mudarem de orientação, interprete S21 como resposta do par. Para analisar um corte, abra o CSV de pares e selecione uma orientação fixa da outra torre."),
    ("Calcular o ganho", 3,
     "Com uma referência calibrada, use Duas antenas para comparar a antena em teste com a referência na mesma geometria. "
     "Com três antenas recíprocas, meça AB, AC e BC sob condições equivalentes e use Três antenas. Em Friis, declare a hipótese sobre os ganhos e a distância.",
     "Mantenha polarizações alinhadas, confira se os cabos já foram compensados e explicite a correção de descasamento. "
     "Guarde o ganho conhecido da referência com sua incerteza. Uma única medição de transmissão de duas antenas desconhecidas não determina seus dois ganhos individuais."),
    ("Reconstruir e avaliar a repetição", 6,
     "Em Torre → Medições e diagrama 3D, selecione a pasta da série. No Plot Polar, escolha a mesma frequência e convenção de ângulos em todos os arquivos. Organize os pontos da torre em teste por azimute e elevação. "
     "Inspecione os cortes antes de interpolar. Diferencie amostras medidas e regiões interpoladas. Um corte isolado não define o padrão 3D.",
     "Retorne à posição inicial e compare com a primeira leitura. Faça repetições independentes, por exemplo três remontagens. Anote média, dispersão, deriva e desvios. "
     "No LiteVNA, use Análise → Repetibilidade para avaliar as coletas na mesma grade. Inclua efeitos de distância, alinhamento, referência, cabo, resolução angular, ruído e reflexões no orçamento de incerteza."),
    ("Arquivar e documentar", 0,
     "Guarde as medições complexas originais, arquivos processados, perfil de calibração, janela, dimensões da montagem, fotografias, ângulos, anotações e versão do software. "
     "Informe unidades e a convenção angular nos gráficos. Explique qualquer ponto excluído com seu motivo.",
     "Exporte esta ficha, reabra um arquivo em outra sessão e reproduza um ponto do cálculo. Diferencie as limitações da sala, as hipóteses de cálculo e os resultados verificados. "
     "Guarde as referências externas separadas das medições experimentais."),
)

FONTES = (
    ("Método dos momentos para fios acoplados, Craeye", "https://onlinelibrary.wiley.com/doi/10.1155/2010/137903"),
    ("Materiais e reflexões em edifícios, UIT-R P.2040", "https://www.itu.int/rec/R-REC-P.2040-4-202509-I/en"),
    ("Inclinação com acelerômetros, Analog Devices AN-1057", "https://www.analog.com/en/resources/app-notes/an-1057.html"),
    ("Medição de polarização, Antenna Theory", "https://www.antenna-theory.com/measurements/polarization.php"),
    ("Medição de ganho por VNA, Keysight", "https://www.keysight.com/used/be/en/knowledge/guides/network-analyzer-buying-guide/how-to-measure-antenna-gain-using-a-network-analyzer"),
    ("Modelagem de contornos no PyAEDT", "https://aedt.docs.pyansys.com/version/stable/API/_autosummary/ansys.aedt.core.modeler.modeler_3d.Modeler3D.create_polyline.html"),
)


def documento(ensaio="", operador="", marcados=None, notas=None):
    linhas=["SAGA  |  Roteiro científico de bancada", "", "Ensaio   "+ensaio, "Operador   "+operador]
    if marcados is not None:
        linhas.append("Ficha exportada em "+datetime.now().astimezone().isoformat(timespec="seconds"))
    for i,(titulo,_,a,b) in enumerate(PASSOS):
        marca="x" if marcados and marcados[i] else " "
        linhas.extend(("",f"[{marca}] {i+1}. {titulo}",a,b,"Anotações   "+(notas[i] if notas else "")))
    linhas.extend(("","Leituras de apoio"))
    linhas.extend(nome+"\n"+link for nome,link in FONTES)
    return "\n".join(linhas)+"\n"


def roteiro(parent, abas, rotulos):
    caixa=ttk.LabelFrame(parent,text="Procedimento científico   /   Ficha de bancada",padding=10,style="Card.TLabelframe")
    agenda=AgendaTk(caixa)
    caixa.pack(fill="x",pady=(0,12))
    dados=ttk.Frame(caixa)
    dados.pack(fill="x")
    nome,operador=tk.StringVar(caixa),tk.StringVar(caixa)
    for rot,var in (("Ensaio",nome),("Operador",operador)):
        ttk.Label(dados,text=rot).pack(side="left")
        ttk.Entry(dados,textvariable=var,width=21,style="White.TEntry").pack(side="left",padx=(5,12),fill="x",expand=True)
    andamento=tk.StringVar(caixa)
    ttk.Label(dados,textvariable=andamento,foreground="#70d6ff").pack(side="left",padx=5)
    progresso=ttk.Progressbar(caixa,maximum=len(PASSOS))
    progresso.pack(fill="x",pady=7)
    guia=ttk.Frame(caixa)
    guia.pack(fill="x")
    lista=ttk.Combobox(guia,state="readonly",values=[f"{i+1:02}   {p[0]}" for i,p in enumerate(PASSOS)],width=40)
    lista.pack(side="left",fill="x",expand=True)
    feito=[tk.BooleanVar(caixa) for p in PASSOS]
    notas=[tk.StringVar(caixa) for p in PASSOS]
    def atualizar():
        n=sum(x.get() for x in feito)
        andamento.set(f"{n} de {len(PASSOS)} concluídas")
        progresso.configure(value=n)
    def ir(i):
        i=max(0,min(len(PASSOS)-1,i))
        lista.current(i)
        anterior.config(state="normal" if i else "disabled")
        proximo.config(state="normal" if i+1<len(PASSOS) else "disabled")
        for lbl,s in zip(texto,PASSOS[i][2:]):
            lbl.config(text=s)
        check.config(variable=feito[i])
        entrada.config(textvariable=notas[i])
        atualizar()
    def exportar():
        nome_arquivo=filedialog.asksaveasfilename(parent=caixa,initialfile="SAGA - Registro do ensaio.txt",defaultextension=".txt",filetypes=[("Ficha","*.txt")])
        if nome_arquivo:
            try:
                doc=documento(nome.get(),operador.get(),[x.get() for x in feito],[x.get() for x in notas])
                Path(nome_arquivo).write_text(doc,encoding="utf-8-sig")
                aviso.config(text="Ficha exportada. Exporte novamente após novas alterações.")
            except OSError as exc:
                messagebox.showerror("Salvar ficha",str(exc),parent=caixa)
    def registro():
        return dict(nome=nome.get(),operador=operador.get(),etapas=[x[0] for x in PASSOS],
                    feito=[x.get() for x in feito],notas=[x.get() for x in notas])
    anterior_ficha=registro()
    def carregar():
        nonlocal anterior_ficha
        from saga_arquivo import carregar_ficha
        arq=filedialog.askopenfilename(parent=caixa,title="Reabrir apenas a ficha",filetypes=[("Arquivo de ensaio","*.zip")])
        if not arq: return
        try:
            f=carregar_ficha(arq,[x[0] for x in PASSOS])
            if registro()!=anterior_ficha and not messagebox.askyesno("Substituir ficha","Substituir as notas e os campos ainda não arquivados?",default="no",parent=caixa):
                return
            nome.set(f["nome"])
            operador.set(f["operador"])
            for v,b,n,t in zip(feito,f["feito"],notas,f["notas"]):
                v.set(b)
                n.set(t)
            anterior_ficha=registro()
            ir(next((i for i,x in enumerate(f["feito"]) if not x),0))
            aviso.config(text="Ficha reaberta. As demais abas não mudaram.")
        except (ValueError,OSError) as exc:
            messagebox.showerror("Reabrir ficha",str(exc),parent=caixa)
    def arquivar():
        from saga_arquivo import instantaneo,salvar
        from concurrent.futures import ThreadPoolExecutor
        arq=filedialog.asksaveasfilename(parent=caixa,initialfile="SAGA - Ensaio.zip",defaultextension=".zip",
                                      title="Arquivar ficha, modelos e dados da bancada",filetypes=[("Arquivo de ensaio","*.zip")])
        if not arq: return
        try:
            estado=instantaneo(abas)
        except ValueError as exc:
            messagebox.showerror("Arquivar ensaio",str(exc),parent=caixa)
            return
        f=registro()
        doc=documento(f["nome"],f["operador"],f["feito"],f["notas"])
        pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="Arquivo do SAGA")
        job=pool.submit(salvar,arq,estado,f,doc)
        pool.shutdown(wait=False)
        arquivo.state(["disabled"])
        carregar_btn.state(["disabled"])
        aviso.config(text="Gravando e conferindo o ZIP…")
        def conferir():
            nonlocal anterior_ficha
            if not job.done():
                agenda.agendar("ficha",conferir,110)
                return
            arquivo.state(["!disabled"])
            carregar_btn.state(["!disabled"])
            try:
                job.result()
                anterior_ficha=f
                aviso.config(text="Arquivo completo salvo." if f==registro() else "Ensaio salvo. Há novas notas.")
            except Exception as exc:
                aviso.config(text="Falha ao salvar o ensaio.")
                messagebox.showerror("Arquivar ensaio",str(exc),parent=caixa)
        conferir()
    anterior=ttk.Button(guia,text="‹ Anterior",command=lambda:ir(lista.current()-1))
    anterior.pack(side="left",padx=4)
    proximo=ttk.Button(guia,text="Próxima ›",command=lambda:ir(lista.current()+1))
    proximo.pack(side="left")
    lista.bind("<<ComboboxSelected>>",lambda _:ir(lista.current()))
    texto=[]
    for _ in range(2):
        lbl=ttk.Label(caixa,style="Sobre.Card.TLabel",wraplength=850,justify="left")
        lbl.pack(fill="x",anchor="w",pady=(8,0))
        texto.append(lbl)
        rotulos.append(lbl)
    linha=ttk.Frame(caixa)
    linha.pack(fill="x",pady=9)
    ttk.Label(linha,text="Notas da etapa").pack(side="left")
    entrada=ttk.Entry(linha,style="White.TEntry")
    entrada.pack(side="left",fill="x",expand=True,padx=7)
    check=ttk.Checkbutton(linha,text="Concluída",command=atualizar)
    check.pack(side="left")
    acoes=ttk.Frame(caixa)
    acoes.pack(fill="x")
    ttk.Button(acoes,text="Abrir aba da etapa",command=lambda:abas.select(PASSOS[lista.current()][1])).pack(side="left")
    ttk.Button(acoes,text="Exportar ficha…",style="BotaoAcento.TButton",command=exportar).pack(side="left",padx=6)
    arquivo=ttk.Button(acoes,text="Arquivar ensaio…",command=arquivar)
    arquivo.pack(side="left")
    carregar_btn=ttk.Button(acoes,text="Reabrir ficha…",command=carregar)
    carregar_btn.pack(side="left",padx=5)
    aviso=ttk.Label(acoes,text="Salve as notas antes de sair.",wraplength=235)
    aviso.pack(side="left",padx=4)
    descricao=ttk.Label(caixa,text="O ZIP guarda a ficha, a última captura, os dados da Análise, calibração e janela disponíveis e o plano atual das torres. Guarde as séries angulares separadamente. Reabrir ficha restaura apenas as notas, o operador e as etapas. Extraia o ZIP para abrir os arquivos nas respectivas abas.",foreground="#A7B4B8",wraplength=860,justify="left")
    descricao.pack(fill="x",pady=(7,1))
    rotulos.append(descricao)
    ir(0)
