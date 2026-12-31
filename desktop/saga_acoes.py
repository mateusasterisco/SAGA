"""Busca de comandos locais e roteiro por aba. Nenhum atalho liga ou move hardware."""
import tkinter as tk
from tkinter import ttk, messagebox
import unicodedata

from saga_ciclo_tk import observar_escrita
from saga_visual import FUNDO, TEXTO, APOIO, VERDE, CARTAO, BORDA

NOMES = ("Plotter", "LiteVNA", "Torres", "Duas antenas", "Três antenas", "Friis",
         "Polar e 3D", "Sobre e roteiro", "Desenho vetorial", "Enlaces")
GUIAS = (
    "Abra um arquivo S1P, S2P, CSV, XLSX, NPZ ou registro.json. Escolha as colunas em Editar séries. Passe o mouse pelo gráfico para ler as curvas.",
    "Para analisar sem instrumento, use Abrir arquivo. Em bancada, confira a grade antes de calibrar. Use uma leitura independente para verificar o resultado.",
    "Abra ESP32 e firmware para treinar sem placa e, depois, verificar o diagnóstico USB. Entre em Varredura automática para configurar os dois azimutes. Confira os limites e a elevação manual antes de autorizar movimento. Os atalhos só abrem painéis.",
    "Abra REF e AUT em separado. Escolha a coluna S21 e informe o ganho da referência. Confira que os dois enlaces têm a mesma geometria e o mesmo processamento.",
    "Associe cada S21 ao par AB, AC ou BC. Informe a distância em metros. Confira as frequências comuns e a polarização antes de comparar os três ganhos.",
    "Abra o enlace com S21, informe a distância entre os centros e o ganho da referência. Verifique campo distante, alinhamento e perdas.",
    "Abra os cortes, escolha série, frequência e ângulo fixo. Selecione o eixo que varia e use Traçar seleção. Para 3D, reúna vários cortes da mesma antena.",
    "Use o roteiro para preparar a montagem ou pule para uma seção. Passe o mouse sobre as equações para consultar as unidades.",
    "Use Vetorizar para converter imagens, Fractais para criar antenas ou Malha e operações para combinar formas. Abra SVG simples ou SAGAVEC. Use Nós para alterar as curvas e Medidas para conferir dimensões. Salve em SAGAVEC para manter a edição paramétrica.",
    "Carregue R1–R2, R1–AUT e R2–AUT. Informe a distância e, se desejar, a faixa. Compare os resultados e exporte a tabela sem modificar os originais.",
)

# aba, nome, termos adicionais, destino. Um número abre somente uma subaba.
COMANDOS = (
    (0, "Abrir medições e planilhas…", "arquivo csv touchstone s1p s2p avg npz xlsx", "abrir_medicoes"),
    (0, "Salvar sessão portátil…", "navegador sagaview compartilhar curvas", "salvar_curvas_portateis"),
    (0, "Traçar as séries", "plotar grafico", "tracar_series"),
    (0, "Exportar imagem PNG…", "salvar grafico", "exportar_png"),
    (1, "Identificar ensaio e antenas…", "nome arquivo tx rx p1 p2", "identificar_ensaio"),
    (1, "Abrir medição ou lote salvo…", "arquivo csv touchstone npz registro json", "_reabrir_arquivo"),
    (1, "Conexão e varredura", "usb com serial sweep frequencia", 0),
    (1, "Análise e Time Gate", "janela filtro smith cursor marcadores tdr", 1),
    (1, "Calibração e comparação de referência", "sol thru padroes perfil controle", 2),
    (1, "Normalização de S11", "cabo relativo", 3),
    (1, "Limites e ondulação por faixa…", "mascara teste ripple pass fail", "limites_faixa"),
    (1, "Exportar dispersão AVG…", "media desvio sigma repetibilidade", "_exportar_dispersao"),
    (1, "Relatório de medições…", "banda csv varios arquivos", "relatorio_lote"),
    (2, "Sensores e pinos do ESP32", "sensor inclinacao elevacao", 0),
    (2, "Programar varredura automática", "automatico simulacao giro motor posicoes azimute", 1),
    (2, "Polarização e alinhamento", "polarizacao", 2),
    (2, "Medições, pares e diagrama 3D", "conferir sessao avg cortes csv", 3),
    (2, "ESP32 e firmware", "arduino gravar simulador usb motor micropassos treino", 4),
    (3, "Abrir arquivos de referência…", "ref", "importar_ganho"),
    (3, "Abrir antena em teste…", "aut", "importar_aut"),
    (4, "Adicionar medições dos pares…", "ab ac bc", "importar_ganho"),
    (5, "Abrir enlace…", "s21", "importar_ganho"),
    (6, "Abrir cortes angulares…", "arquivo csv xlsx radiacao", "abrir_cortes"),
    (6, "Traçar seleção", "plotar diagrama 2d", "tracar_cortes"),
    (6, "Abrir diagrama 3D…", "superficie radiacao", "abrir_3d"),
    (6, "Exportar cortes originais…", "csv", "exportar_cortes"),
    (7, "Animações dos enlaces e Time Gate", "gif sinais s11 s21 reflexao ondas", "mostrar_aula"),
    (7, "Sons da bancada…", "audio volume silenciar wav beep erro giro", "configurar_sons"),
    (7, "Procedimento de medição", "tutorial passo a passo ajuda", "ir_ao_roteiro"),
    (8, "Vetorizar imagem e gerar triângulos", "foto png bmp jpg vtracer mosaico raster", "vetorizar"),
    (8, "Antenas fractais", "sierpinski koch gravata tapete triangulo fractal", "fractais"),
    (8, "Malha e operações na seleção", "unir diferenca intersecao furos triangulacao delaunay obj", "malha"),
    (8, "Editar cópia no Inkscape", "externo svg", "inkscape"),
    (8, "Abrir desenho…", "importar svg sagavec", "abrir"),
    (8, "Criar antena paramétrica…", "patch dipolo modelo", "antena"),
    (8, "Medir caminhos e exportar CSV…", "area dimensoes comprimento", "relatorio_cotas"),
    (8, "Enquadrar página", "zoom reguas", "enquadrar"),
    (8, "Matriz circular de antenas", "arranjo polar layout elementos", "ver_polar"),
    (8, "Exportar SVG…", "vetor", "exportar"),
    (9, "Abrir o próximo par…", "medicao r1 r2 aut", "abrir_proximo"),
    (9, "Enviar ganhos ao Plotter", "grafico comparar", "_plotar"),
    (9, "Exportar tabela de enlaces…", "csv", "_salvar"),
) + tuple((i, nome, termos, destino) for i in (3,4,5) for nome, termos, destino in (
    ("Processar ganho", "calcular", "calcular_ganho"),
    ("Exportar resultado CSV…", "salvar tabela", "exportar_ganho")))


def _chave(txt):
    return "".join(c for c in unicodedata.normalize("NFKD", txt.casefold())
                   if not unicodedata.combining(c))


def buscar(texto, aba):
    termos = _chave(texto).split()
    itens = [c for c in COMANDOS if all(t in _chave(" ".join((NOMES[c[0]],c[1],c[2])))
                                       for t in termos)]
    return sorted(itens, key=lambda c: c[0] != aba)


def acionar(app, item):
    i, _, _, destino = item
    pagina = app.paginas[i]
    app.caderno.select(i)
    if isinstance(destino, int):
        (pagina._abas if i == 1 else pagina.abas).select(destino)
        pagina.voltar_topo()
        return
    if i == 1 and not pagina.livre():
        pagina._status.set("Aguarde o fim da operação atual para executar esta ação.")
        return
    if i == 9 and (pagina.pendente or (destino != "abrir_proximo" and pagina.tabela is None)):
        messagebox.showinfo("Enlaces", "Aguarde a leitura e confira os três pares e a distância.",
                            parent=app.raiz)
        return
    getattr(pagina, destino)()


def abrir(app):
    existente = getattr(app, "busca", None)
    if existente is not None and existente.winfo_exists():
        existente.lift()
        existente.campo.focus_set()
        return "break"
    i = app.caderno.index("current")
    j = app.busca = tk.Toplevel(app.raiz)
    j.withdraw()
    j.transient(app.raiz)
    j.title("SAGA   ·   Localizar ação")
    j.configure(bg=FUNDO)
    w = max(340, min(640, j.winfo_screenwidth()-60))
    h = max(300, min(500, j.winfo_screenheight()-100))
    x = max(0, min(j.winfo_screenwidth()-w-16, app.raiz.winfo_rootx()+(app.raiz.winfo_width()-w)//2))
    y = max(0, min(j.winfo_screenheight()-h-80, app.raiz.winfo_rooty()+46))
    j.geometry(f"{w}x{h}+{x}+{y}")
    p = ttk.Frame(j, padding=15)
    p.pack(fill="both", expand=True)
    ttk.Label(p, text=NOMES[i], foreground=VERDE, font=("Segoe UI", 13, "bold")).pack(anchor="w")
    guia = ttk.Label(p, text=GUIAS[i], wraplength=w-50, justify="left")
    guia.pack(fill="x", pady=(5,12))
    termo = tk.StringVar(j)
    j.campo = ttk.Entry(p, textvariable=termo, font=("Segoe UI", 12))
    j.campo.pack(fill="x")
    rodape = ttk.Frame(p)
    rodape.pack(side="bottom", fill="x", pady=(8,0))
    ttk.Label(rodape, text="↑ ↓ escolher   ·   Enter abrir   ·   Esc fechar", foreground=APOIO).pack(side="left")
    lista = tk.Listbox(p, bg=CARTAO, fg=TEXTO, selectbackground="#175344", selectforeground="#E7FFF6",
                       relief="flat", highlightbackground=BORDA, borderwidth=0, font=("Segoe UI", 11),
                       activestyle="none", exportselection=False)
    barra = ttk.Scrollbar(p, command=lista.yview)
    lista.configure(yscrollcommand=barra.set)
    barra.pack(side="right", fill="y", pady=(6,0))
    lista.pack(fill="both", expand=True, pady=(6,0))
    opcoes = []

    def mover(delta):
        if opcoes:
            pos = max(0, min(len(opcoes)-1, (lista.curselection() or (0,))[0]+delta))
            lista.selection_clear(0, "end")
            lista.selection_set(pos)
            lista.activate(pos)
            lista.see(pos)
        return "break"

    def preencher(*_):
        opcoes[:] = buscar(termo.get(), i)
        lista.delete(0, "end")
        for aba, nome, _, _ in opcoes:
            lista.insert("end", "  " + NOMES[aba] + "    /    " + nome)
        if not opcoes:
            lista.insert("end", "  Nenhuma ação encontrada. Tente outra palavra.")
        mover(0)

    def confirmar(_=None):
        if opcoes and lista.curselection():
            escolha = opcoes[lista.curselection()[0]]
            j.destroy()
            acionar(app, escolha)
        return "break"

    observar_escrita(j.campo, termo, preencher)
    preencher()
    j.campo.bind("<Up>", lambda _: mover(-1))
    j.campo.bind("<Down>", lambda _: mover(1))
    lista.bind("<Double-Button-1>", confirmar)
    j.bind("<Return>", confirmar)
    j.bind("<Escape>", lambda _: j.destroy())
    ttk.Button(rodape, text="Abrir", command=confirmar, style="BotaoAcento.TButton").pack(side="right")
    j.deiconify()
    j.campo.focus_set()
    return "break"


def ajuda(app):
    i = app.caderno.index("current")
    app.caderno.select(7)
    app.paginas[7].guia_aba(i)
    return "break"
