"""Equações do SAGA e explicações para os balões de ajuda."""


EQUACOES = {
    "torre": (
        ("Inclinação em repouso",
         r"\theta=s\left[\mathrm{atan2}\left(a_x,\sqrt{a_y^2+a_z^2}\right)-\theta_0\right]",
         "O SAGA converte o ângulo para graus, subtrai o zero em nível e usa s = +1 ou −1 para o sentido. "
         "O eixo X acompanha a direção de apontamento. Vibração e aceleração externa podem alterar a leitura."),
        ("Razão axial aparente por sonda linear",
         r"AR_{\rm dB}\approx\max_\psi S_{21,\rm dB}(\psi)-\min_\psi S_{21,\rm dB}(\psi)",
         "ψ é o giro em torno da linha de visada. A aproximação exige sonda linear, um percurso dominante, "
         "frequência fixa e extremos medidos acima do ruído. Ela não distingue os sentidos da polarização circular."),
    ),
    "mom": (
        ("Solução por elementos de corrente", r"(\mathbf{Z}+Z_0\mathbf{P}\mathbf{P}^{T})\mathbf{I}=2\sqrt{Z_0}\,\mathbf{P}",
         "Z representa a interação dos elementos de corrente nos dois fios. P seleciona as duas alimentações centrais. Cada coluna de I contém a solução para 1 W de potência incidente na porta correspondente. A outra porta está casada."),
        ("Ondas nas portas", r"\mathbf{S}=\mathbf{1}-\sqrt{Z_0}\,\mathbf{P}^{T}\mathbf{I}",
         "A matriz identidade representa as duas excitações independentes. Cada termo Sij relaciona a onda que sai de i à onda incidente em j. Em um sistema passivo o maior valor singular de S deve ser no máximo 1."),
        ("Impedância com a outra porta casada", r"Z_{\mathrm{in},p}=Z_0\,\frac{1+S_{pp}}{1-S_{pp}}",
         "Z₀ é a referência real comum em ohms. A entrada é diferente da impedância com a outra porta em aberto. A avaliação perto de Spp = 1 é sensível a erro numérico."),
        ("Ganho realizado",r"G_{\rm r}=\frac{4\pi r^2 \left\Vert E_{\rm rms}\right\Vert^2}{\eta_0 P_{\rm inc}}",
         "Relação de campo distante. O mapa de campo próximo usa V/m e não permite substituir diretamente o campo distante. O diagrama inclui as correntes induzidas no segundo dipolo."),
    ),
    "ambiente": (
        ("Soma coerente dos percursos",r"S_{21}(f)=\sum_p A_p(f)\,\exp(-j2\pi f L_p/c)",
         "L é o comprimento do raio. O coeficiente complexo A incorpora espalhamento geométrico, polarização e reflexão. Os percursos bloqueados são excluídos. O modelo considera apenas a primeira reflexão de cada superfície."),

        ("Tempo de percurso no ar e atraso do eco",
         r"t_0=R/c,\qquad \Delta t=(L_{\rm eco}-R)/c",
         "Use comprimentos em metros e c ≈ 299 792 458 m/s. Multiplique por 10⁹ para ns. "
         "Em S21, R é a distância direta. O atraso excedente depende da diferença de percurso."),
        ("Critério inicial de campo distante",
         r"\lambda=c/f,\qquad R_{\rm F}=2D^2/\lambda",
         "D é a maior dimensão da antena em metros. Avalie as duas antenas e a faixa completa. "
         "Confira ainda se a separação é grande frente ao comprimento de onda e às dimensões físicas."),
    ),
    "cad": (
        ("Ressonância aproximada do patch",r"f_{10}\approx\frac{c}{2(L+2\Delta L)\sqrt{\varepsilon_{\rm eff}}}",
         "L é o comprimento físico em metros. ΔL representa a extensão efetiva em uma borda e εeff é a permissividade relativa efetiva. A frequência estimada não informa o casamento com a linha."),

        ("Extensão vertical de uma camada", r"z_{\rm topo}=z_{\rm base}+h",
         "Em milímetros, h é a espessura positiva. O script parte do contorno XY na base e extruda no sentido +Z. "
         "Revise as interfaces entre metais e dielétricos no HFSS."),
    ),
    "inicio": (
        (
            "Unidade de frequência",
            r"f_{\mathrm{MHz}}=\frac{f_{\mathrm{Hz}}}{10^6}",
            "O leitor Touchstone converte as frequências para Hz. A unidade escolhida no eixo do plotter "
            "muda a escala visual. O exemplo mostra a conversão para MHz.",
        ),
        (
            "Magnitude complexa e decibéis",
            r"|S_{ij}|=\sqrt{\mathrm{Re}(S_{ij})^2+\mathrm{Im}(S_{ij})^2},\quad "
            r"S_{ij,\mathrm{dB}}=20\log_{10}|S_{ij}|",
            "Sij é a razão complexa de ondas entre as portas j e i. O formato Touchstone RI traz partes "
            "real e imaginária. MA traz magnitude linear e fase. DB já traz magnitude em decibéis e fase.",
        ),
        (
            "Fase em graus",
            r"\varphi_{\mathrm{graus}}=\frac{180}{\pi}\,\mathrm{atan2}(\mathrm{Im}\,S_{ij},\mathrm{Re}\,S_{ij})",
            "atan2 usa as duas componentes para identificar o quadrante correto. A fase de amplitude "
            "nula é indeterminada.",
        ),
    ),
    "litevna": (
        ("Repetibilidade da média",r"u_A(\bar{x})=\frac{s(x)}{\sqrt{n}}",
        "Para n repetições independentes nas mesmas condições, s é o desvio padrão amostral da grandeza analisada. A contribuição de repetibilidade não representa a incerteza total do ensaio."),

        (
            "Time Gate · sinal direto e eco do piso em S21",
            r"t_d=t_0+\frac{d}{c},\quad t_p=t_0+\frac{\sqrt{d^2+4h_T h_R}}{c}",
            "Use a distância direta d entre os centros das antenas e as alturas hT e hR sobre o mesmo "
            "piso plano, em metros. O atraso extra t₀ inclui o que ficou fora da calibração. "
            "A linha do piso é uma previsão geométrica. Confira no gráfico se o pico existe.",
        ),
        (
            "Time Gate · separação e repetição dos ecos",
            r"B=f_{\max}-f_{\min},\qquad \delta t=\frac{1}{B},\qquad T=\frac{1}{\Delta f}",
            "B é a largura de banda e Δf o passo entre frequências em Hz. O tempo 1/B dá a escala "
            "nominal em segundos. A janela de visualização alarga o pulso. O SAGA alerta se o primeiro eco "
            "previsto estiver a menos de 2/B. Mais pontos na mesma banda aumentam o período T.",
        ),
        (
            "Time Gate · reconstrução em frequência",
            r"S_g(f)=\mathrm{FFT}\left\{w(t)\,\mathrm{IFFT}\{S(f)\}\right\}",
            "O SAGA aplica os pesos ao impulso complexo de S11 ou S21. Para rejeitar o trecho, "
            "troca w por 1 − w. As bordas em cosseno suavizam a transição. O gráfico usa Kaiser "
            "para localizar picos. A filtragem parte dos fasores originais, sem normalizar cada ângulo.",
        ),
        (
            "Comparação entre uma curva e a memória",
            r"\Delta_{\mathrm{dB}}=20\log_{10}\left|S_{\mathrm{atual}}/S_{\mathrm{mem}}\right|",
            "A comparação usa apenas frequências idênticas e respostas de magnitude diferente de zero. "
            "Na tabela de marcadores, as diferenças de frequência, fase e nível usam M1 como referência.",
        ),
        (
            "Média vetorial e ajuste de atraso",
            r"\bar S(f)=\frac{1}{N}\sum_{k=1}^N S_k(f),\qquad S'(f)=\bar S(f)e^{j2\pi f\tau}",
            "A média vetorial combina os fasores de N capturas na mesma frequência. A compensação "
            "usa o atraso total do traço, informado em ps. Em S11 inclua a ida e a volta.",
        ),
        (
            "Distância de uma reflexão",
            r"d=\frac{c\,v_f\,t}{2},\qquad \Delta f\approx\frac{1}{t}",
            "Em S11, t é o atraso de ida e volta em segundos, c a velocidade da luz e vf a razão v/c. "
            "O espaçamento entre vales periódicos fornece uma estimativa quando um eco é dominante.",
        ),
        (
            "Equivalente série e fator Q",
            r"Q=\frac{|X|}{R},\quad L=\frac{X}{2\pi f},\quad C=-\frac{1}{2\pi fX}",
            "Z = R + jX. Para R positivo, Q é o fator de qualidade série. X positivo fornece a "
            "indutância equivalente e X negativo a capacitância equivalente na frequência selecionada.",
        ),
        (
            "Largura da faixa",
            r"BW=f_{\mathrm{alto}}-f_{\mathrm{baixo}}",
            "O SAGA busca os dois cruzamentos mais próximos do extremo principal e interpola em dB. "
            "S11 usa o nível informado. S21 usa o máximo menos 3 dB. A faixa fica incompleta se falta um cruzamento.",
        ),
        (
            "Grade da varredura",
            r"f_i=f_{\mathrm{inicial}}+i\,\Delta f,\qquad i=0,\ldots,N-1",
            "N é o número de pontos. O SAGA calcula o passo a partir da faixa e o arredonda para Hz "
            "inteiros, respeitando o limite do aparelho. O último ponto exibido vem da grade efetiva.",
        ),
        (
            "Reflexão e transmissão",
            r"S_{11}=\frac{b_1}{a_1},\qquad S_{21}=\frac{b_2}{a_1}",
            "a₁ é a onda incidente de referência. b₁ e b₂ são as ondas recebidas nas portas 1 e 2. "
            "O LiteVNA mede reflexão e transmissão direta nessa varredura.",
        ),
        (
            "Normalização pelo cabo aberto",
            r"S_{11,\mathrm{rel}}=\frac{S_{11,\mathrm{med}}}{S_{11,\mathrm{ref}}}",
            "O SAGA compara apenas frequências coincidentes. A referência é a medição do cabo aberto. "
            "O resultado descreve uma resposta relativa. Para obter S11 absoluto no conector da antena, "
            "faça a calibração nesse plano de referência.",
        ),
        (
            "Magnitude relativa",
            r"S_{11,\mathrm{rel,dB}}=S_{11,\mathrm{med,dB}}-S_{11,\mathrm{ref,dB}}",
            "A divisão dos módulos vira subtração em dB. Por exemplo, antena em −15 dB com cabo aberto "
            "em −2 dB dá −13 dB relativos. Uma referência nula torna a divisão indefinida.",
        ),
        (
            "Fase relativa",
            r"\varphi_{\mathrm{rel}}=\left[(\varphi_{\mathrm{med}}-\varphi_{\mathrm{ref}}+180^\circ)"
            r"\,\mathrm{mod}\,360^\circ\right]-180^\circ",
            "A diferença só é calculada quando as duas medições têm fase. O resultado é ajustado ao "
            "intervalo de −180° a 180°, com 180° excluído.",
        ),
        (
            "Modelo de reflexão SOL",
            r"m=E_D+\frac{E_R\Gamma}{1-E_S\Gamma}",
            "m é o S11 medido e Γ é a reflexão corrigida. E_D representa a diretividade, E_R a "
            "resposta de reflexão e E_S o casamento da fonte. O assistente usa OPEN, SHORT e LOAD "
            "ideais, com reflexões +1, −1 e 0.",
        ),
        (
            "Termos dos padrões SOL",
            r"E_D=m_{\mathrm{LOAD}},\qquad O=m_{\mathrm{OPEN}}-E_D,\qquad C=m_{\mathrm{SHORT}}-E_D",
            "Os m são os valores complexos medidos com cada padrão. O e C são as respostas "
            "do aberto e do curto após retirar a diretividade medida com a carga.",
        ),
        (
            "Casamento e resposta de reflexão SOL",
            r"E_S=\frac{O+C}{O-C},\qquad E_R=-\frac{2OC}{O-C}",
            "O assistente estima os outros dois termos a cada frequência. Respostas de aberto e "
            "curto indistintas deixam o modelo sem uma solução válida.",
        ),
        (
            "Correção SOL de S11",
            r"\Gamma=\frac{m-E_D}{E_R+E_S(m-E_D)}",
            "A inversão do modelo corrige cada frequência na mesma grade dos padrões. A calibração "
            "trata S11 como medição de uma porta.",
        ),
        (
            "Resposta THRU de S21",
            r"S_{21,\mathrm{corr}}=\frac{S_{21,\mathrm{med}}}{S_{21,\mathrm{THRU}}}",
            "A transmissão complexa medida com o THRU serve de referência. Esse passo corrige a resposta "
            "direta de S21. Uma calibração completa de duas portas exige um modelo de erros mais amplo.",
        ),
        (
            "ROE ou VSWR",
            r"\mathrm{ROE}=\frac{1+|\Gamma|}{1-|\Gamma|},\qquad |\Gamma|<1",
            "Γ é o S11 complexo. O aplicativo deixa a ROE indefinida quando o módulo chega a 1 ou "
            "o ultrapassa. Essa visualização usa a curva absoluta de S11.",
        ),
        (
            "Impedância e carta de Smith",
            r"Z=Z_0\frac{1+\Gamma}{1-\Gamma}=R+jX",
            "Z₀ é a impedância de referência, normalmente 50 Ω. R e X são resistência e reatância. "
            "A carta de Smith desenha as partes real e imaginária de Γ em coordenadas cartesianas.",
        ),
        (
            "Atraso de grupo",
            r"\tau_{\mathrm{ns}}=-\frac{10^9}{2\pi}\,\frac{\mathrm{d}\varphi}{\mathrm{d}f}",
            "A fase φ é desenrolada em radianos e a frequência f está em Hz. O SAGA estima a "
            "derivada nos trechos válidos de frequência crescente e exibe o atraso em nanossegundos.",
        ),
    ),
    "duas": (
        (
            "Ganho por substituição",
            r"G_{\mathrm{AUT}}=G_{\mathrm{REF}}+(S_{21,\mathrm{AUT}}-S_{21,\mathrm{REF}})+\Delta_{\Gamma}",
            "AUT é a antena sob teste. REF é a antena de ganho conhecido. Mede-se S21 nas duas "
            "montagens mantendo distância, antena auxiliar, polarização e demais condições.",
        ),
        (
            "Eficiência de casamento",
            r"|\Gamma_i|=10^{S_{11,i,\mathrm{dB}}/20},\qquad \eta_i=1-|\Gamma_i|^2",
            "ηᵢ representa a fração de potência aceita no plano de medição. Se a correção de "
            "casamento estiver ligada, o SAGA precisa do S11 da referência e da antena sob teste.",
        ),
        (
            "Correção diferencial de descasamento",
            r"\Delta_{\Gamma}=10\log_{10}\left(\frac{\eta_{\mathrm{REF}}}{\eta_{\mathrm{AUT}}}\right)",
            "A correção de ganho por substituição ajusta a diferença de casamento entre as duas "
            "antenas. Com a opção desligada, o programa usa ΔΓ igual a zero.",
        ),
        (
            "Média móvel causal",
            r"y[n]=\frac{1}{N}\sum_{k=0}^{\min(n,N-1)}G[n-k]",
            "O filtro usa o ponto atual e os anteriores com pesos de 1/N. No início da série "
            "há menos pontos disponíveis e o denominador permanece N.",
        ),
        (
            "Offset e rampa",
            r"G_{\mathrm{filtrado}}[i]=G_{\mathrm{suave}}[i]+o[i],\quad o[i]=o_0+k\,\Delta o",
            "Depois da frequência inicial escolhida, k conta os pontos da rampa. O ajuste é "
            "limitado a 0 dB ao cruzar o sinal inicial. Sem rampa, o offset permanece constante.",
        ),
    ),
    "tres": (
        (
            "Grade comum dos pares",
            r"\mathcal{F}=\mathcal{F}_{AB}\cap\mathcal{F}_{AC}\cap\mathcal{F}_{BC}",
            "A, B e C são as antenas. O SAGA combina as curvas por frequência em Hz. Quando a "
            "correção de perdas ou o filtro de S11 usa outras curvas, elas também entram na interseção.",
        ),
        (
            "Magnitude linear ou razão de potências",
            r"S_{21,\mathrm{dB}}=20\log_{10}|S_{21}|,\quad A_{\mathrm{dB}}=10\log_{10}(P_r/P_t)",
            "Use 20 log para a razão de amplitudes e 10 log para a razão de potências. O valor em "
            "dB já calculado passa sem nova conversão.",
        ),
        (
            "Potências recebida e transmitida em dBm",
            r"A_{\mathrm{dB}}=P_{r,\mathrm{dBm}}-P_{t,\mathrm{dBm}}",
            "Quando a coluna é uma potência recebida em dBm, informe a potência transmitida na "
            "mesma unidade para obter a razão em dB.",
        ),
        (
            "Atenuação de espaço livre",
            r"L_{\mathrm{fs}}=20\log_{10}\left(\frac{4\pi Rf}{c}\right)",
            "R é a distância entre antenas em metros e f está em Hz. O método usa a mesma "
            "distância informada para os três pares.",
        ),
        (
            "Termo de casamento por antena",
            r"m_i=10\log_{10}(1-|\Gamma_i|^2),\qquad |\Gamma_i|=10^{S_{11,i,\mathrm{dB}}/20}",
            "mᵢ é zero ou negativo no modelo passivo. Para a correção de perdas, selecione um S11 "
            "para cada antena. Quando desligada, o código usa mᵢ igual a zero.",
        ),
        (
            "Soma dos ganhos do par",
            r"L_{ij}=S_{21,ij,\mathrm{dB}}+L_{\mathrm{fs}}-(m_i+m_j)",
            "Cada medida de transmissão produz uma soma de ganhos. Lᵢⱼ corresponde ao par "
            "AB, AC ou BC após a compensação de espaço livre e do casamento, se habilitado.",
        ),
        (
            "Ganho da antena A",
            r"G_A=\frac{L_{AB}+L_{AC}-L_{BC}}{2}",
            "Some os pares que incluem A e subtraia o par BC. A divisão por dois fornece o "
            "ganho individual da antena A em dB.",
        ),
        (
            "Ganho da antena B",
            r"G_B=\frac{L_{AB}+L_{BC}-L_{AC}}{2}",
            "Some os pares que incluem B e subtraia o par AC. A divisão por dois fornece o "
            "ganho individual da antena B em dB.",
        ),
        (
            "Ganho da antena C",
            r"G_C=\frac{L_{AC}+L_{BC}-L_{AB}}{2}",
            "Some os pares que incluem C e subtraia o par AB. A divisão por dois fornece o "
            "ganho individual da antena C em dB.",
        ),
        (
            "Mediana móvel centrada",
            r"y[n]=\mathrm{mediana}\{G[n-k],\ldots,G[n+k]\}",
            "A janela tem 2k+1 pontos, com reflexão das amostras disponíveis nas bordas. A aba "
            "também oferece média móvel causal e offset após a suavização.",
        ),
    ),
    "friis": (
        (
            "Equação de Friis",
            r"P_r=P_tG_tG_r\left(\frac{\lambda}{4\pi R}\right)^2",
            "Pₜ e Pᵣ são as potências transmitida e recebida. Gₜ e Gᵣ são ganhos lineares. "
            "O modelo pressupõe espaço livre, campo distante, alinhamento e polarização compatível.",
        ),
        (
            "Comprimento de onda e perda de espaço livre",
            r"\lambda=\frac{c}{f},\qquad L_{\mathrm{fs}}=20\log_{10}\left(\frac{4\pi R}{\lambda}\right)",
            "O SAGA usa frequência em Hz, distância R em metros e velocidade da luz "
            "c = 299.792.458 m/s. Lfs é a atenuação geométrica em dB.",
        ),
        (
            "Ganho com uma transmissão",
            r"G_{\mathrm{AUT}}=S_{21,\mathrm{dB}}+L_{\mathrm{fs}}-G_{\mathrm{REF}}+\Delta_{\Gamma}",
            "A aba usa um único S21, a distância e o ganho conhecido da referência. A opção de "
            "correção por casamento acrescenta ΔΓ. Sem a opção, ΔΓ é zero.",
        ),
        (
            "Correção de casamento em Friis",
            r"\Delta_{\Gamma}=-10\log_{10}\left((1-|\Gamma_{\mathrm{REF}}|^2)(1-|\Gamma_{\mathrm{AUT}}|^2)\right)",
            "Use a correção quando o ganho conhecido da referência excluir a perda por "
            "descasamento. Com os dois S11, o programa recupera os ganhos descontando "
            "as perdas de casamento de ambos os terminais da transmissão.",
        ),
        (
            "Média móvel centrada",
            r"y[n]=\frac{1}{2k+1}\sum_{i=-k}^{k}G[n+i]",
            "A aba usa uma janela ímpar com reflexão nas bordas. A média e a mediana são "
            "gravadas como séries adicionais, preservando o ganho base.",
        ),
    ),
    "polar": (
        (
            "Coordenadas esféricas no diagrama 3D",
            r"(x,y,z)=r(\sin\theta\cos\varphi,\ \sin\theta\sin\varphi,\ \cos\theta)",
            "θ é medido a partir de +Z e φ é o azimute no plano XY, partindo de +X. "
            "Na convenção azimute/elevação, θ é 90° menos a elevação. São ângulos geométricos.",
        ),
        (
            "Raio e cor no diagrama 3D",
            r"r=10^{(G-G_{\max})/20}",
            "O raio é uma amplitude relativa ao maior ganho da série na frequência exibida. "
            "A cor representa o ganho em dB. A superfície é interpolada entre pontos e omite "
            "regiões com lacunas angulares grandes.",
        ),
        (
            "Ângulo do corte",
            r"\theta_{\mathrm{plot}}=((\theta+180^\circ)\,\mathrm{mod}\,360^\circ)-180^\circ",
            "O gráfico organiza o corte de −180° a 180°, com 0° ao norte e ângulos positivos "
            "no sentido horário. O ângulo do corte descreve a posição geométrica da antena.",
        ),
        (
            "Pico amostrado e nível de meia potência",
            r"G_{\max}=\max_i G(\theta_i),\qquad G_{\mathrm{HP}}=G_{\max}-3\,\mathrm{dB}",
            "O pico é obtido nos pontos disponíveis ou na série interpolada, quando habilitada. "
            "O nível de meia potência é indicado pela referência de −3 dB em relação ao pico.",
        ),
        (
            "Interpolação do cruzamento de −3 dB",
            r"\theta_c=\theta_a+\frac{G_{\mathrm{HP}}-G_a}{G_b-G_a}(\theta_b-\theta_a)",
            "θa e θb são amostras adjacentes que enquadram o cruzamento. Ga e Gb são seus ganhos. "
            "A posição interpolada reduz a dependência do passo angular da medição.",
        ),
        (
            "Largura de feixe",
            r"\mathrm{HPBW}\approx|\theta_2-\theta_1|",
            "O SAGA procura os cruzamentos de −3 dB mais próximos de cada lado do pico "
            "principal e interpola cada intervalo linearmente. Se o corte não contiver "
            "os dois cruzamentos, a largura fica indefinida.",
        ),
    ),
}
