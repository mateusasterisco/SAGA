"""Identificação opcional da sessão. O catálogo é auxiliar e não altera medições."""
import csv
from datetime import datetime
from pathlib import Path
import re
import unicodedata

INDICE = "01 - Medicoes.csv"
GUIA = "00 - LEIA PRIMEIRO.txt"
CAMPOS = ("hora_local","tipo","ensaio","P1_TX","P2_RX","situacao","posicao","az_A_deg","el_A_deg",
          "az_B_deg","el_B_deg","inicio_Hz","fim_Hz","pontos","AVG","perfil",
          "original_CSV","original_S2P","gate_CSV","gate_S2P","ficha","registro_USB")


def limpar(txt):
    return " ".join(str(txt).split())[:48]


def curto(txt):
    s = unicodedata.normalize("NFKD", limpar(txt)).encode("ascii","ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+","-",s).strip("-")[:16].strip("-")


def rotulos(widget):
    if not hasattr(widget,"winfo_toplevel"):
        return ("","","")
    root = widget.winfo_toplevel()
    return getattr(root,"_rotulos_saga",("","",""))


def identificar(widget):
    import tkinter as tk
    from tkinter import ttk
    root = widget.winfo_toplevel()
    j=tk.Toplevel(root)
    j.title("Identificar próximas aquisições")
    j.transient(root)
    p=ttk.Frame(j,padding=18)
    p.pack(fill="both",expand=True)
    campos=[]
    for i,(nome,valor) in enumerate(zip(("Ensaio","Porta 1 · TX / A","Porta 2 · RX / B"),rotulos(widget))):
        ttk.Label(p,text=nome).grid(row=i,column=0,sticky="w",padx=(0,9))
        c=ttk.Entry(p,width=34)
        c.insert(0,valor)
        c.grid(row=i,column=1,pady=4)
        campos.append(c)
    ttk.Label(p,wraplength=428,justify="left",
              text="Opcional. Confira as antenas a cada troca. Os rótulos valem para novas aquisições "
                   "nesta sessão. Dados já salvos mantêm a identificação original.").grid(
                   row=3,columnspan=2,sticky="w",pady=10)
    def aplicar(*_):
        root._rotulos_saga=tuple(limpar(c.get()) for c in campos)
        j.destroy()
    ttk.Button(p,text="Limpar",command=lambda:[c.delete(0,"end") for c in campos]).grid(row=4,column=0,sticky="w")
    ttk.Button(p,text="Usar nas próximas",style="BotaoAcento.TButton",command=aplicar).grid(row=4,column=1,sticky="e")
    j.bind("<Escape>",lambda _:j.destroy())
    j.bind("<Return>",aplicar)
    campos[0].focus_set()
    j.grab_set()


def nome(tipo, ids=(), frequencias=(), avg=None, instante=None):
    t = instante or datetime.now()
    partes=[tipo,t.strftime("%Y-%m-%d_%Hh%Mm%Ss")]
    if ids:
        partes.extend(p+curto(x) for p,x in zip(("","TX-","RX-"),ids) if curto(x))
    if len(frequencias):
        a,b=float(frequencias[0])/1e6,float(frequencias[-1])/1e6
        partes.append((f"{a:.8g}" if a==b else f"{a:.8g}-{b:.8g}")+"MHz")
    if avg:
        partes.append(f"AVG{int(avg)}")
    return "_".join(partes)


def seguro(x):
    if isinstance(x,str):
        return "'"+x if x.lstrip().startswith(("=","+","-","@")) else x
    return x


def catalogar(pasta,tipo,ids,freq,perfil,*,arquivos,alvos=None,numero="",avg="",situacao="Registrado"):
    """Escrita incremental. Uma pasta por job, um só escritor. Erros de índice não apagam originais."""
    pasta=Path(pasta)
    try:
        guia=pasta/GUIA
        if not guia.exists():
            with guia.open("x",encoding="utf-8-sig") as arq:
                arq.write("SAGA   |   "+tipo+"\n\n"
                    "Comece por 01 - Medicoes.csv. Separe as colunas por ponto e vírgula.\n"
                    "Cada linha aponta para os arquivos salvos. Horários locais, frequência em Hz, ângulos em graus.\n"
                    "P1 é TX e P2 é RX. Os nomes foram informados pelo operador. Campos vazios não foram fornecidos.\n"
                    "Original indica o traço antes do gate. Pode incluir AVG e calibração. USB identifica o lote de aquisição.\n"
                    "Use S2P ou CSV para comparar curvas. O gate indica filtragem no tempo. Não misture modos ao comparar.\n"
                    "Em Torres, confira varredura.json, os índices de ângulos e a ficha ensaio.json de cada posição.\n"
                    "Os ângulos são alvos. REVISAR e SIMULAÇÃO não são medições físicas validadas.\n"
                    "Não renomeie subpastas nem separe registro.json dos arquivos USB. Preserve a árvore inteira.\n"
                    "Durante a coleta, abra uma cópia do índice para evitar bloqueio pelo Excel.\n")
        a=(alvos or {}).get("A",("",""))
        b=(alvos or {}).get("B",("",""))
        def link(k):
            p=arquivos.get(k)
            if not p:
                return ""
            p=Path(p)
            if not p.is_file():
                return ""
            try:
                return p.relative_to(pasta).as_posix()
            except ValueError:
                return str(p.absolute())
        linha=[datetime.now().isoformat(timespec="milliseconds"),tipo,*ids,situacao,numero,*a,*b,
               float(freq[0]),float(freq[-1]),len(freq),avg,perfil,
               *(link(k) for k in ("csv","s2p","csv_gate","s2p_gate","ficha","usb"))]
        alvo=pasta/INDICE
        vazio=not alvo.exists() or not alvo.stat().st_size
        with alvo.open("a",encoding="utf-8-sig" if vazio else "utf-8",newline="") as arq:
            w=csv.writer(arq,delimiter=";")
            if vazio:
                w.writerow(CAMPOS)
            w.writerow([seguro(x) for x in linha])
        return ""
    except (OSError,UnicodeError,csv.Error) as exc:
        return f"Índice incompleto. Preserve os arquivos da pasta. {exc}"
