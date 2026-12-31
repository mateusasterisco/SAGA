"""Arquivo de ensaio local. Ler a ficha não extrai nem executa nada do ZIP."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED, BadZipFile
from saga_gate import salvar_janela
from saga_coleta import SIM
from saga_exportar_vna import exportar_dados
from saga_perfis_vna import salvar_perfil

def instantaneo(abas):
    """Captura o estado das páginas no Tk. Só os objetos de dados seguem para o escritor."""
    v,t=(abas.nametowidget(nome) for nome in abas.tabs()[1:3])
    if not v.livre() or t.varredura.ativa or t.varredura.giro:
        raise ValueError("Aguarde o fim da aquisição ou do movimento para arquivar.")
    estado={"gate":v.gate, "calibracao":(v._calibracao_saga,v._grade_calibrada),
            "medicoes":{},"etiquetas":{}}
    if v._dados_capturados is not None:
        estado["medicoes"]["captura.csv"]=v._dados_capturados.copy()
        estado["etiquetas"]["captura"]=v._nome_captura
    if v._dados_exibidos is not None and v._dados_exibidos is not v._dados_capturados:
        nome="SIMULACAO_analise" if v._dados_exibidos.attrs.get("simulacao_saga") else "analise"
        estado["medicoes"][nome+".csv"]=v._dados_exibidos.copy()
        estado["etiquetas"][nome]=v._nome_exibido
    if v._base_gate is not None and v._base_gate[0] is not v._dados_capturados:
        estado["medicoes"]["base_do_gate.csv"]=v._base_gate[0].copy()
    if v._referencia_s11 is not None:
        ref,nome=v._referencia_s11
        estado["medicoes"]["referencia_S11.csv"]=ref.copy()
        estado["etiquetas"]["referencia_S11"]=nome
    p=t.varredura
    estado["torres"]={"ordem":p.ordem.get(),"modo":p.modo.get(),"espera_s":p.espera.get(),
        "tolerancia_graus":t.tol.get(),"usar_gate":p.filtrar.get(),"modelo_mom":p.modo.get()==SIM and p.usar_mom.get() and p.modelo_mom is not None,
        "percursos":{k:{n:v.get() for n,v in plano.items()} for k,plano in p.planos.items()}}
    if estado["torres"]["modelo_mom"]:
        estado["dipolos_torres"]=p.modelo_mom.documento()
    return estado

def _json(path,valor):
    path.write_text(json.dumps(valor,indent=2,ensure_ascii=False,allow_nan=False),encoding="utf-8")

def salvar(destino,estado,ficha,texto):
    destino=Path(destino)
    if destino.suffix.lower()!=".zip":
        raise ValueError("Escolha um arquivo com a extensão .zip.")
    with TemporaryDirectory(prefix=".saga-ensaio-",dir=destino.parent) as nome:
        tmp=Path(nome)
        _json(tmp/"ficha.json",ficha)
        (tmp/"Roteiro.txt").write_text(texto,encoding="utf-8-sig")
        # Projetos só entram quando fornecidos expressamente por um chamador.
        if estado.get("sala") is not None:
            from saga_sala import salvar_sala
            salvar_sala(tmp/"Ambiente.json",estado["sala"])
        if estado.get("cad") is not None:
            from saga_hfss import salvar_projeto
            salvar_projeto(tmp/"CAD.json",*estado["cad"])
        _json(tmp/"Plano das torres.json",estado["torres"])
        if estado.get("dipolos_torres"):
            _json(tmp/"Dipolos das torres.json",estado["dipolos_torres"])
        if estado.get("sim") is not None: _json(tmp/"Dipolos.json",estado["sim"])
        if estado["gate"]: salvar_janela(tmp/"Janela.json",estado["gate"])
        if estado["calibracao"][0] is not None:
            salvar_perfil(tmp/"Calibracao.sagacal",*estado["calibracao"])
        for arq,tabela in estado["medicoes"].items():
            if arq!=Path(arq).name or not arq.lower().endswith((".csv",".s2p")):
                raise ValueError("Nome inválido de medição.")
            exportar_dados(tabela,tmp/arq)
        arquivos=sorted(tmp.iterdir())
        _json(tmp/"Indice.json",{"formato":"SAGA-Ensaio-1","edicao":15,"versao":"15.2",
              "data_utc":datetime.now(timezone.utc).isoformat(),"origens":estado["etiquetas"],
              "descricao":"Estado de cada aba no momento do arquivo. Confira se as configurações e a calibração correspondem à captura. Guarde a pasta da série angular separadamente.",
              "sha256":{p.name:sha256(p.read_bytes()).hexdigest() for p in arquivos}})
        pacote=tmp/"ensaio.zip"
        with ZipFile(pacote,"w",compression=ZIP_DEFLATED) as z:
            for p in arquivos+[tmp/"Indice.json"]: z.write(p,p.name)
        with ZipFile(pacote) as z:
            if z.testzip() is not None: raise ValueError("Falha ao verificar o pacote.")
        pacote.replace(destino)

def carregar_ficha(caminho,titulos):
    """Lê só os campos de texto em memória e exige títulos iguais aos da edição atual."""
    try:
        with ZipFile(caminho) as z:
            def ler(nome):
                if z.namelist().count(nome)!=1 or z.getinfo(nome).file_size>2_000_000:
                    raise ValueError
                return z.read(nome)
            indice=json.loads(ler("Indice.json"))
            conteudo=ler("ficha.json")
            if indice["formato"]!="SAGA-Ensaio-1" or sha256(conteudo).hexdigest()!=indice["sha256"]["ficha.json"]:
                raise ValueError
            f=json.loads(conteudo)
            if not all(isinstance(f[k],str) for k in ("nome","operador")) or list(titulos)!=f["etapas"]:
                raise ValueError
            if len(f["notas"])!=len(titulos) or len(f["feito"])!=len(titulos):
                raise ValueError
            if (not isinstance(f["notas"],list) or not isinstance(f["feito"],list)
               or not all(isinstance(x,str) for x in f["notas"]) or not all(type(x) is bool for x in f["feito"])):
                raise ValueError
            return f
    except (IndexError,KeyError,TypeError,BadZipFile,RuntimeError,ValueError,NotImplementedError,RecursionError) as e:
        raise ValueError("Use uma ficha do SAGA v15 íntegra e com o mesmo roteiro.") from e
