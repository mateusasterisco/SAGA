"""Guia de uso e índice de equações do SAGA."""

import tkinter as tk
from tkinter import ttk
from saga_roteiro import roteiro
from saga_animacoes import Aula


_SECOES = (
    (
        "inicio",
        "Plotter",
        "Ctrl+K localiza uma ação em qualquer aba. F1 abre o guia da aba atual. Ctrl+O abre arquivos conforme a ferramenta selecionada.",
        "Abra um registro.json para reconstruir um AVG concluído ou NPZ para a leitura USB individual. Preserve os arquivos da mesma pasta.",
        "Salvar sessão reúne as curvas de RF ativas em um .sagaview. No SAGA portátil, use Abrir medições para comparar as curvas. O Plotter do Windows reabre as curvas da sessão em Abrir arquivos. Marcadores, zoom e opções de ganho ficam na edição portátil.",
        "O Plotter inicia vazio. Para adicionar suas medições, clique em Abrir arquivos ou pressione Ctrl+O. Selecione vários arquivos para comparar. Ctrl+B recolhe a navegação.",
        "Ctrl+1 até Ctrl+8 abrem as oito abas originais. Ctrl+9 abre Desenho e Ctrl+0 abre Enlaces. As abas de ganho enviam os resultados ao Plotter sem alterar os arquivos.",
        "Abra CSV, XLSX, S1P ou S2P. Em cada arquivo, escolha a coluna de X e as curvas de Y. "
        "Depois clique em Plotar gráfico. Em Estilo e eixos, personalize a escala, a legenda e as cores, use zoom "
        "ou arraste o gráfico, e salve a figura em PNG.",
        "Passe o mouse sobre uma curva para ler a amostra mais próxima. Os conversores podem "
        "salvar dados de CSV ou Touchstone em XLSX.",
    ),
    (
        "litevna",
        "LiteVNA",
        "Ensaio e antenas identifica as próximas aquisições. Abra 01 - Medicoes.csv na pasta dos resultados automáticos para localizar P1, P2, horário, perfil e arquivos de cada leitura.",
        "Para corrigir uma média USB 0, abra o registro.json original e aplique o perfil. O SAGA confere as leituras, corrige cada fasor antes da média e calcula de novo a dispersão. O botão Dispersão AVG usa essa correção enquanto a curva corrigida estiver selecionada e o registro for o mesmo.",
        "Limites testa mínimo, máximo e ondulação em dB numa cópia do traço. Informe a faixa em MHz. A avaliação considera somente amostras existentes. Se mudar a aquisição, abra Limites novamente.",
        "Em Calibração, compare uma leitura de controle com um Touchstone independente na mesma grade e plano de 50 Ω. Dispersão AVG exporta o desvio dos fasores por frequência em escala linear antes do gate.",
        "Conecte o LiteVNA por USB ou por uma ponte serial TCP/IP. Escolha a faixa de frequências, "
        "o centro e a largura, ou uma frequência fixa (CW). A média USB atua no aparelho. A média "
        "vetorial do SAGA combina as amostras complexas de várias varreduras na mesma grade.",
        "Confira o destino em Pasta USB e o espaço livre. Use Abrir arquivo para inspecionar um NPZ. Reiniciar AVG zera o lote e exclui do cálculo a varredura em trânsito. O arquivo NPZ guarda os valores USB anteriores ao processamento local. No USB 3, o aparelho pode já ter aplicado uma correção.",
        "O Relatório CSV do Plotter e de Análise resume vários arquivos. Informe o limiar de S11 ou deixe vazio. Escolha a banda do primeiro mínimo ou uma linha por faixa. Cada faixa usa pontos contíguos sem interpolação. Para AVG com duas ou mais leituras, σ é a dispersão complexa amostral em escala linear, antes do gate. Não expressa incerteza de calibração.",
        "Reabrir último AVG recalcula a última medição da bancada antes do gate. Abrir arquivo também aceita o registro.json da sessão. O SAGA confere os arquivos e o perfil e usa somente a última época completa. Leituras da revisão anterior podem ser abertas individualmente.",
        "No assistente, identifique o kit e o plano. Use Voltar para repetir o último padrão. O modelo ideal não compensa parasitas do kit. SOL atua em S11. THRU corrige a resposta de S21. Não há SOLT completo de duas portas. Verifique com padrão independente.",
        "Inicie em Varredura · S11 e S21. Marque Contínua para repetir. Traçar ao vivo mostra os blocos válidos em magnitude antes do gate. Foco (F8) amplia o gráfico e mantém os controles da aquisição. Em Análise, Repetibilidade compara várias capturas nas mesmas condições.",
        "Em Instrumento e USB, consulte o aparelho, ajuste a potência, capture o visor ou confira o "
        "monitor serial. A guia Manutenção abre o utilitário NanoVNA-App selecionado com o SAGA desconectado.",
        "Visor ao vivo (Ctrl+Shift+V) mantém uma janela do aparelho ao trocar de aba. Escolha o intervalo "
        "entre pedidos, amplie com a roda e arraste para deslocar. A captura depende do firmware. "
        "No modo contínuo, o visor pode atualizar entre varreduras. Durante a calibração e o uso "
        "da torre, o último quadro fica em espera. Visão geral (Ctrl+M) acompanha o enlace, as "
        "curvas do LiteVNA e os resultados das outras abas.",
        "Em Análise, abra CSV, S1P ou S2P do computador, inclusive do cartão montado. Salve em DB "
        "(dB e fase), MA (amplitude e fase) ou RI (real e imaginário). S12 e S22 aparecem quando "
        "o arquivo contém esses canais. Na aquisição direta o S2P identifica os dois como ausentes.",
        "Escolha de um a quatro gráficos. A roda amplia em torno do ponteiro. Um duplo clique fixa "
        "o marcador e o botão direito o remove. A tabela mostra as diferenças em relação a M1. "
        "Os botões de início, centro e fim aplicam o marcador à próxima varredura.",
        "Em Memórias e histórico, guarde referências M1 a M4, sobreponha arquivos e compare diferenças "
        "nas frequências em comum. A sessão conserva as últimas 32 capturas. Ative a gravação automática "
        "para salvar cada resultado em uma pasta própria. O processamento da tela usa filtros vetoriais, "
        "atraso total do traço e offset de S21. Marque Incluir filtros e ajustes para exportá-los.",
        "Em Calibração, escolha SOL para corrigir S11. Acrescente THRU para S21 e, se desejar medir "
        "isolação, conecte cargas de 50 Ω às duas portas na etapa LOAD. Verifique os padrões, salve e "
        "restaure perfis ou corrija arquivos brutos. O modo USB 3 solicita a calibração do LiteVNA.",
        "Em Normalização S11, use o cabo aberto como referência relativa. Os vales da referência "
        "podem produzir picos positivos na razão. Em Banda e casamento, confira a largura, as redes "
        "LC ideais e a periodicidade dos vales. A perda do cabo por reflexão pressupõe OPEN ou SHORT "
        "na ponta e calibração antes do trecho medido.",
        "Em Análise → Time Gate, selecione S21, informe a distância direta e as alturas das antenas e "
        "clique em Calcular janela. A linha verde marca o percurso direto e a coral estima o eco do piso. "
        "Arraste sobre o impulso para alterar os limites. Confira a curva com gate em frequência antes "
        "de aplicar. Em S11 o cálculo considera ida e volta até o alvo.",
        "Ver original alterna a comparação. Repetir nas medições aplica a mesma janela às próximas "
        "capturas na mesma grade. Com gravação automática, o SAGA acrescenta um S2P filtrado ao original. "
        "Use + Janela e arraste para adicionar um trecho. Os trechos mantidos se unem e as rejeições "
        "têm prioridade. Salve o perfil em JSON. Somar perfil acrescenta janelas, inclusive de outro "
        "canal. Use a mesma grade e o mesmo plano de referência.",
        "TDR / distância usa fase e magnitude na grade uniforme. Confira o fator de velocidade e a "
        "janela. O gráfico de distância de S11 considera ida e volta. A opção de gate permite manter "
        "ou rejeitar uma região temporal e exportar a resposta filtrada.",
    ),
    (
        "torre",
        "Torre · posicionadores de antenas",
        "Na aba Sobre, use Sons da bancada para escolher quais eventos ouvir. O clique indica um comando de giro concluído com mudança de posição estimada por passos. Não substitui um encoder. Em simulação não há sinal de posicionamento real.",
        "Em Varredura automática, programe A e B separadamente. Para um giro avulso, digite o azimute em Ir para (°) e use Mover A ou Mover B. Os botões − passo e + passo usam o passo da própria torre. Aguarde o fim de cada giro antes de comandar outro.",
        "Nas coletas reais, a pasta usb da sessão conserva os lotes numerados por posição. Só associe um lote ao diagrama se o ponto foi aceito na tabela final.",
        "Na varredura, informe início, fim e passo para o azimute e a elevação de cada torre. Se início e fim coincidem, o eixo permanece no valor programado após o posicionamento inicial. Preencha o tempo de espera e confira a tolerância antes de iniciar.",
        "Em pares percorre as duas listas juntas. Quem termina antes mantém a última posição. Todas as combinações mede cada posição de A com cada posição de B. Para testar sem aparelhos, use Simulação sem hardware, A de 0° a 90° com passo de 30° e B de 120° a 0° com passo de 15°. Com ambas as elevações em 0°, serão 9 pares ou 36 combinações.",
        "Em Simulação sem hardware, use Perfil rápido para testar o percurso. Para calcular o enlace, escolha Dipolos (MoM) e Configurar dipolos. Informe comprimento total e raio de cada fio, distância entre centros, segmentos por fio e faixa de frequências com pontos. Também é possível abrir o Dipolos.json de 50 Ω da versão 15. A opção Copiar faixa usa a grade efetiva digitada no LiteVNA.",
        "O Método dos Momentos calcula as correntes nos dois fios e os parâmetros S a cada posição. O modelo usa fios finos perfeitamente condutores em espaço livre, com referência de 50 Ω. A orientação vem das duas torres. A sala, os cabos e os desenhos CAD ficam fora do cálculo.",
        "Em bancada, configure o LiteVNA, conecte o ESP32 em Sensores e pinos e zere a elevação dos dois suportes em nível. Pino A e Pino B identificam as travas das réguas de elevação. Em Azimute manual guiado, ajuste e confirme cada posição. Esse modo aceita o firmware de telemetria original.",
        "Automático · ESP32 requer o firmware SAGA_Torre_ESP32 configurado e validado, com limites independentes e quatro fins de curso livres. Com as antenas alinhadas no zero físico, use Definir zero de A e B. O giro avulso e o movimento simultâneo exigem a edição do firmware com GIRO. O azimute é estimado por passos. Use parada física independente.",
        "Inicie a varredura. Na primeira posição e a cada mudança de elevação, encaixe o pino com a torre parada, identifique-o, afaste-se e clique em Confirmar posição. Pausar atua entre posições. Parar preserva as capturas completas. Parar atua nas duas torres. Após STOP confira a montagem e refaça o zero.",
        "Cada pasta guarda o CSV original e os dados de posição. Marque S2P se necessário. Para filtrar a série, defina o Time Gate de S21 na mesma grade do LiteVNA e marque a opção na varredura. Abra o índice original ou filtrado em 3D. Confira os registros REVISAR.",
        "Para testar somente os sensores, selecione Demonstração em Sensores e pinos, deixe os ângulos em 0°, aguarde a estabilidade e zere os dois suportes. "
        "Altere o ângulo nominal de cada pino e salve uma leitura simulada. Desconecte para sair da demonstração.",
        "Em uma captura avulsa, informe os dois azimutes manualmente. O ADXL345 confere a inclinação em repouso.",
        "Em Polarização, importe uma curva S21 por ângulo ou meça diretamente. Mantenha a mesma grade, calibração e janela. "
        "A tabela associa a amostra de frequência mais próxima a cada giro da referência linear. Exporte a série em CSV.",
        "Em Medições e diagrama 3D, Conferir sessão AVG cria um relatório offline antes do gate. Selecione a pasta de uma varredura e a pasta de saída. Cada posição com falha ou sem lote compatível recebe REVISAR. Os ângulos são alvos programados. Confira as leituras do ESP32 nas fichas.",
        "Em Medições e diagrama 3D, use Abrir CSV de pares para escolher a torre em teste e a orientação da outra. Cada corte mostra o S21 relativo do enlace. Para uma série avulsa, mantenha a referência fixa, informe ambos os azimutes e selecione a pasta das medições.",
    ),
    (
        "duas",
        "Ganho (Duas Antenas)",
        "Compare duas medições de S21 no mesmo arranjo. Importe REF e AUT, indique o ganho conhecido "
        "da referência como valor fixo ou coluna e mantenha as duas séries na mesma grade de "
        "frequências. Se selecionar a correção de descasamento, indique também os dois S11.",
        "Use os filtros, a suavização, o offset e a prévia para conferir a curva de ganho. A "
        "exportação em XLSX pode levar a tabela completa ou o resumo.",
    ),
    (
        "tres",
        "Ganho (Três Antenas)",
        "Associe as medidas de S21 aos pares A–B, A–C e B–C e informe a distância R em metros. "
        "O SAGA cruza os pontos que têm a mesma frequência e estima o ganho das três antenas. "
        "Para corrigir o descasamento, informe um S11 medido para cada antena.",
        "Abra um S2P por par ou use as colunas de arquivos CSV e XLSX. A prévia e a exportação "
        "mostram os ganhos individuais, com os filtros e ajustes selecionados.",
    ),
    (
        "friis",
        "Ganho (Friis)",
        "Abra um XLSX, CSV ou Touchstone com o S21 de um enlace, selecione a frequência, informe a distância em "
        "metros e o ganho da antena de referência. A equação usa a perda de espaço livre nessa "
        "distância. Para ganhos intrínsecos, a correção opcional usa os S11 dos dois lados do enlace. "
        "A aba também oferece conversão para dB, filtros e exportação em XLSX.",
    ),
    (
        "polar",
        "Polar e 3D",
        "Abrir cortes aceita CSV do SAGA com um ou mais cortes. Escolha o eixo que varia. Uma volta da torre a elevação constante usa azimute. O gráfico distingue pontos medidos de interpolação. Em cobertura parcial, o cálculo circular de HPBW e o preenchimento ficam suspensos.",
        "Importe CSV ou XLSX com frequência, dois ângulos geométricos e ganho em dB. "
        "Organize os arquivos em séries, processe e selecione as combinações de frequência "
        "e fase. O gráfico permite comparar cortes, interpolar amostras e exportar em PNG. Cortes CSV guarda os pontos selecionados antes da interpolação, inclusive direções repetidas.",
        "Passe o mouse para ler ângulo e ganho. A largura de feixe de meia potência (HPBW) usa "
        "os cruzamentos mais próximos a −3 dB, um de cada lado do pico principal.",
        "Abra Diagrama 3D para reconstruir uma série em uma frequência. Junte os cortes "
        "da mesma antena ou adicione pontos de ganho informando os dois ângulos. O gráfico "
        "distingue os pontos fornecidos da superfície interpolada e preserva as lacunas grandes.",
    ),

    (
        "desenho",
        "Desenho vetorial",
        "Em Desenho, confira a unidade e a grade. Separe os condutores em camadas. Use um modelo paramétrico como ponto de partida, confira as cotas e guarde o documento em .sagavec. Confira a escala do SVG no programa de destino. Um desenho não determina sozinho a resposta de RF.",
        "No modo Selecionar, arraste a partir do fundo para cercar contornos. Shift soma à seleção. Use as setas para mover pelo passo da grade, 3 para ampliar a seleção, 5 para a página e Backspace para a vista anterior. Ctrl+A seleciona os objetos visíveis em camadas desbloqueadas.",
        "Em Antena, a gravata-borboleta usa dois trapézios com um vão central. O patch por medidas usa a largura e o comprimento do metal. A prévia mostra as dimensões locais em mm. O desenho não prevê S11 ou ganho.",
        "Em Desenho, clique em um braço ou no patch e use Editar modelo. O SAGA preserva posição, giro e espelhamento dos contornos originais. Para redesenhar depois de alterar nós, crie um novo modelo. O vínculo paramétrico só é salvo em SAGAVEC.",
        "Em Layout → Matriz circular, selecione o elemento inteiro, inclusive os dois braços. Informe o centro ou use o meio da página. A prévia numera os centros em sentido horário. A distância indicada é a corda entre centros. A folga depende dos contornos reais.",
        "Em Desenho → Layout, selecione com Shift, alinhe ou distribua três ou mais objetos. Informe colunas, linhas e passos entre centros para replicar toda a seleção. A matriz pode ultrapassar a página ou sobrepor metais. Confira antes de fabricar.",
        "Ctrl+C, Ctrl+X e Ctrl+V atuam nos objetos do desenho quando a área gráfica tem foco. Colar usa a camada ativa e um deslocamento pelo passo da grade. Colar no lugar mantém as coordenadas.",
        "Medidas calcula o comprimento por caminho e a área de contornos fechados. O CSV usa mm e mm². Arcos SVG entram como curvas cúbicas aproximadas.",
    ),
    (
        "enlaces",
        "Enlaces",
        "Em Enlaces, selecione registro.json para reconstruir um lote sem filtro. Use Curva para comparar resultados com o gate aplicado. A comparação exige a mesma grade e não corrige multipercurso por conta própria.",
        "Em Enlaces, meça R1–R2, R1–AUT e R2–AUT com distância, alinhamento, polarização e processamento consistentes. Compare o método de três antenas com a hipótese de referências iguais. Divergências exigem revisar a montagem.",
        "Use Ctrl+O para escolher o próximo par ainda vazio. Confira os nomes de cada linha e o intervalo antes de exportar. A simulação precisa permanecer identificada.",
    ),
)

_ABAS_GUIA = (0, 1, 2, 3, 4, 5, 6, 8, 9)


def aba_sobre(container, criar_painel_equacoes, vincular_rolagem):
    """Mostra os fluxos que o programa oferece e as fórmulas de cada aba."""
    raiz = ttk.Frame(container)
    estilo = ttk.Style(raiz)
    fundo = estilo.lookup("TFrame", "background")
    estilo.configure("Sobre.Card.TLabel", background=estilo.lookup("Card.TLabelframe", "background"))

    canvas = tk.Canvas(raiz, background=fundo, highlightthickness=0)
    barra = ttk.Scrollbar(raiz, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=barra.set)
    barra.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    conteudo = ttk.Frame(canvas, padding=(16, 14, 16, 16))
    janela = canvas.create_window((0, 0), window=conteudo, anchor="nw")

    titulo_saga = ttk.Label(conteudo, text="Sistema de Análise de Ganho de Antenas  ·  15.2   /   6.7",
                           font=("Segoe UI", 16, "bold"), justify="left")
    titulo_saga.pack(anchor="w")
    intro = ttk.Label(
        conteudo,
        text="Consulte os recursos e abra as equações da aba desejada. Passe o mouse sobre uma equação "
             "para ver as variáveis, unidades e condições de uso.",
        justify="left",
    )
    intro.pack(anchor="w", pady=(5, 12))
    rotulos = [titulo_saga, intro]
    cab = ttk.Frame(conteudo)
    cab.pack(fill="x",pady=(4,0))
    ttk.Label(cab,text="Como funciona o enlace",font=("Segoe UI",12,"bold")).pack(side="left")
    def configurar_sons():
        root=raiz.winfo_toplevel()
        if hasattr(root,"sons_saga"):
            root.sons_saga.configurar(root)
    raiz.configurar_sons = configurar_sons
    ttk.Button(cab,text="Sons da bancada…",command=configurar_sons).pack(side="right")
    aula=Aula(conteudo)
    aula.pack(fill="x",pady=(0,12))
    raiz.aula = aula
    def mostrar_aula():
        canvas.yview_moveto(0)
        if not aula.rodando:
            aula.alternar()
    raiz.mostrar_aula=mostrar_aula
    marco=ttk.Frame(conteudo,height=1)
    marco.pack(fill="x")
    roteiro(conteudo, container, rotulos)

    indice = ttk.Frame(conteudo)
    indice.pack(fill="x", pady=(0, 10))
    ttk.Label(indice, text="Ir para a seção").pack(side="left", padx=(0, 8))
    seletor = ttk.Combobox(indice, state="readonly", values=tuple(item[1] for item in _SECOES), width=25)
    seletor.pack(side="left")
    seletor.set("Escolha uma aba")

    secoes = []

    def ir_para_secao(_evento):
        selecionada = seletor.current()
        if selecionada >= 0:
            canvas.update_idletasks()
            area = canvas.bbox("all")
            if area:
                canvas.yview_moveto((secoes[selecionada].winfo_y() + conteudo.winfo_y()) / max(1, area[3]))

    seletor.bind("<<ComboboxSelected>>", ir_para_secao)

    for posicao, (chave, titulo, *descricoes) in enumerate(_SECOES):
        secoes.append(ttk.LabelFrame(conteudo, text=titulo, padding=10, style="Card.TLabelframe"))
        secao = secoes[-1]
        secao.pack(fill="x", pady=(0, 10))
        for descricao in descricoes:
            rotulo = ttk.Label(secao, text=descricao, justify="left", style="Sobre.Card.TLabel")
            rotulo.pack(anchor="w", fill="x", pady=(0, 5))
            rotulos.append(rotulo)
        ttk.Button(secao, text="Abrir aba", command=lambda idx=_ABAS_GUIA[posicao]: container.select(idx)).pack(anchor="w", pady=(3, 5))
        if chave != "desenho":
            criar_painel_equacoes(secao, "tres" if chave == "enlaces" else chave).pack(fill="x", pady=(3, 0))

    def ajustar_largura(evento):
        canvas.itemconfigure(janela, width=evento.width)
        largura = max(150, min(940, evento.width - 66))
        for rotulo in rotulos:
            rotulo.configure(wraplength=largura)

    conteudo.bind("<Configure>", lambda _evento: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>", ajustar_largura)
    vincular_rolagem(container, raiz, canvas)
    def guia_aba(i):
        aula.parar()
        if i not in _ABAS_GUIA:
            canvas.yview_moveto(0)
            return
        seletor.current(_ABAS_GUIA.index(i))
        ir_para_secao(None)

    raiz.guia_aba = guia_aba
    def ir_ao_roteiro():
        aula.parar()
        canvas.update_idletasks()
        area = canvas.bbox("all")
        if area:
            canvas.yview_moveto(marco.winfo_y()/max(1,area[3]))
    raiz.ir_ao_roteiro = ir_ao_roteiro
    return raiz
