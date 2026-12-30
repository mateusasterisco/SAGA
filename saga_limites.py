"""Teste por faixa sobre uma cópia da curva. Não envia comandos ao VNA."""
from pathlib import Path
import csv
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import numpy as np
from saga_medicao import _escrita_atomica
from saga_saidas import nome, seguro


def avaliar(dados,canal,inicio,fim,*,minimo=None,maximo=None,ondulacao=None):
    key=canal+"_dB"
    if (canal not in ("S11","S21") or key not in dados or "freq_Hz" not in dados
            or not dados.columns.is_unique or canal in dados.attrs.get("parametros_nao_medidos",())):
        raise ValueError("Canal ausente ou sem medição.")
    if dados.attrs.get("normalizacao_s11"):
        raise ValueError("Abra a curva em dB absolutos antes de testar.")
    limites=[x for x in (minimo,maximo,ondulacao) if x is not None]
    if not limites or not np.isfinite([inicio,fim,*limites]).all() or not 0<inicio<fim:
        raise ValueError("Confira a faixa e informe pelo menos um limite finito.")
    if minimo is not None and maximo is not None and minimo>maximo:
        raise ValueError("O mínimo não pode exceder o máximo.")
    if ondulacao is not None and ondulacao<0:
        raise ValueError("Use uma ondulação máxima não negativa.")
    if np.iscomplexobj(dados[key]) or np.iscomplexobj(dados["freq_Hz"]):
        raise ValueError("A frequência e a magnitude em dB devem ser reais.")
    f=dados["freq_Hz"].to_numpy(dtype=float)
    if not len(f) or not np.all(np.isfinite(f)) or f[0]<=0 or np.any(np.diff(f)<=0):
        raise ValueError("Confira a grade de frequências.")
    if inicio<f[0]-1e-5 or fim>f[-1]+1e-5:
        raise ValueError("A medição não cobre toda a faixa pedida.")
    ix=(f>=inicio-1e-5)&(f<=fim+1e-5)
    x=f[ix]
    y=dados[key].to_numpy(dtype=float)[ix]
    if len(x)<2 or not np.isfinite(y).all() or np.any(y<=-6000):
        raise ValueError("A faixa exige ao menos dois pontos e nenhuma magnitude inválida.")
    a,b=int(np.argmin(y)),int(np.argmax(y))
    pp=float(y[b]-y[a])
    fora=np.zeros(len(x),dtype=bool)
    if minimo is not None:
        fora|=y<minimo
    if maximo is not None:
        fora|=y>maximo
    viola=ondulacao is not None and pp>ondulacao
    attrs=dados.attrs
    return dict(resultado="FALHOU" if fora.any() or viola else "PASSOU",canal=canal,
        inicio_pedido_Hz=inicio,fim_pedido_Hz=fim,inicio_amostrado_Hz=x[0],fim_amostrado_Hz=x[-1],
        pontos=len(x),maior_passo_Hz=np.diff(x).max(),limite_inferior_dB=minimo,limite_superior_dB=maximo,
        limite_ondulacao_dB=ondulacao,min_dB=y[a],freq_min_Hz=x[a],max_dB=y[b],freq_max_Hz=x[b],
        ondulacao_dB=pp,excedeu_ondulacao=bool(viola),pontos_fora_min_max=int(fora.sum()),
        simulacao="SIM" if attrs.get("simulacao_saga") else "sem indicação",
        perfil=seguro(str(attrs.get("perfil_saga",""))),gate=seguro(str(attrs.get("gate_saga",""))))


def abrir(pai, tabela, origem):
    if tabela is None or tabela.empty:
        messagebox.showinfo("Limites","Abra uma medição ou termine uma varredura.",parent=pai)
        return
    dados=tabela.copy(deep=True)
    j=tk.Toplevel(pai)
    j.title("Limites por faixa   ·   "+origem)
    p=ttk.Frame(j,padding=16)
    p.pack(fill="both",expand=True)
    ttk.Label(p,text="Limites por faixa",font=("Segoe UI",14,"bold")).pack(anchor="w")
    marca="SIMULAÇÃO   ·   " if dados.attrs.get("simulacao_saga") else ""
    gate=dados.attrs.get("gate_saga") or "sem indicação de gate"
    ttk.Label(p,text=f"{marca}{origem}   ·   {gate}   ·   cópia fixa, sem ajustes visuais",
              wraplength=760).pack(anchor="w",pady=5)
    grupo=ttk.Frame(p)
    grupo.pack(fill="x",pady=6)
    canal=ttk.Combobox(grupo,values=["S11","S21"],state="readonly",width=6)
    canal.set("S11" if "S11_dB" in dados else "S21")
    canal.grid(row=1,column=0,padx=3)
    campos=[]
    for i,t in enumerate(("De (MHz)","Até (MHz)","Mín. (dB)","Máx. (dB)","Ondulação máx. (dB)"),1):
        ttk.Label(grupo,text=t).grid(row=0,column=i,padx=4,sticky="w")
        c=ttk.Entry(grupo,width=14)
        c.grid(row=1,column=i,padx=4,sticky="ew")
        campos.append(c)
    rotulos=("Resultado","Canal","Faixa medida (MHz)","Mín. (dB)","Máx. (dB)","Ond. (dB)","Fora mín/máx")
    lista=ttk.Treeview(p,columns=rotulos,show="headings",height=6,selectmode="browse")
    for k,w in zip(rotulos,(90,56,185,84,84,88,110)):
        lista.heading(k,text=k)
        lista.column(k,width=w,anchor="center")
    lista.tag_configure("PASSOU",foreground="#67DCB6")
    lista.tag_configure("FALHOU",foreground="#FFB270")
    lista.pack(fill="both",expand=True,pady=(6,4))
    descricao=tk.StringVar(j)
    ttk.Label(p,textvariable=descricao,wraplength=740).pack(anchor="w")
    linhas={}
    def detalhe(*_):
        if lista.selection():
            r=linhas[lista.selection()[0]]
            descricao.set((f"Mínimo em {r['freq_min_Hz']/1e6:.9g} MHz   ·   Máximo em {r['freq_max_Hz']/1e6:.9g} MHz"
                          f"   ·   {r['pontos']} pontos   ·   Maior passo {r['maior_passo_Hz']/1e6:.6g} MHz\n"
                          f"Limites em dB   ·   Mín. {r['limite_inferior_dB']}   ·   Máx. {r['limite_superior_dB']}"
                          f"   ·   Ondulação {r['limite_ondulacao_dB']}").replace("None","—"))
    lista.bind("<<TreeviewSelect>>",detalhe)
    def medir():
        try:
            a,b,lo,hi,pp=[float(c.get().strip().replace(",",".")) if c.get().strip() else None for c in campos]
            if a is None or b is None:
                raise ValueError("Informe os extremos em MHz.")
            r=avaliar(dados,canal.get(),a*1e6,b*1e6,minimo=lo,maximo=hi,ondulacao=pp)
        except (TypeError,ValueError) as exc:
            messagebox.showwarning("Faixa",str(exc),parent=j)
            return
        r["origem"]=seguro(origem)
        s=f"{r['inicio_amostrado_Hz']/1e6:.8g} a {r['fim_amostrado_Hz']/1e6:.8g}"
        chave=lista.insert("","end",tags=(r["resultado"],),values=(r["resultado"],r["canal"],s,
            *(f"{r[k]:.4f}" for k in ("min_dB","max_dB","ondulacao_dB")),r["pontos_fora_min_max"]))
        linhas[chave]=r
        lista.selection_set(chave)
        lista.see(chave)
        detalhe()
    def remover():
        for k in lista.selection():
            del linhas[k]
            lista.delete(k)
        descricao.set("")
    def salvar():
        if not linhas:
            messagebox.showinfo("Limites","Adicione pelo menos uma faixa.",parent=j)
            return
        arq=filedialog.asksaveasfilename(parent=j,defaultextension=".csv",filetypes=[("CSV","*.csv")],
            initialfile=nome("Limites-SIM" if marca else "Limites")+".csv")
        if arq:
            try:
                from saga_medicao import proteger_fontes
                proteger_fontes(dados,arq)
                with _escrita_atomica(Path(arq),encoding="utf-8-sig") as out:
                    w=csv.DictWriter(out,fieldnames=list(next(iter(linhas.values()))))
                    w.writeheader()
                    w.writerows(linhas.values())
            except (ValueError,OSError) as exc:
                messagebox.showerror("Limites",str(exc),parent=j)
    barra=ttk.Frame(p)
    barra.pack(fill="x",pady=8)
    ttk.Button(barra,text="Testar faixa",command=medir,style="BotaoAcento.TButton").pack(side="left")
    ttk.Button(barra,text="Remover",command=remover).pack(side="left",padx=6)
    ttk.Button(barra,text="Salvar CSV…",command=salvar).pack(side="right")
    ttk.Label(p,text="Limite vazio é ignorado. Ondulação = máximo − mínimo. O resultado vale somente para os pontos "
              "amostrados. Verifique a cobertura e o passo antes de aceitar a faixa.",wraplength=745).pack(anchor="w")
