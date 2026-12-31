"""Gera edições para leitura e execução sem copiar bibliotecas de terceiros."""
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED

origem = Path(__file__).resolve().parents[1]
topo = '''# SAGA 15.2   |   Lote 6.8   |   Edição Python em um só arquivo
# Requer Python 3.10+ com Tk e os pacotes de requirements.txt.
# Cada seção contém o código de um módulo. Use Ctrl+F para ir ao nome.
# Os módulos são carregados na memória conforme o programa solicita.
import importlib.abc
import importlib.util
import sys
import linecache

FONTES = {}
'''
rodape = '''
class ModulosSAGA(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in FONTES:
            return importlib.util.spec_from_loader(fullname, self, origin=fullname+".py")
        return None

    def create_module(self, spec):
        return None

    def get_source(self, fullname):
        return FONTES[fullname]

    def exec_module(self, module):
        source = self.get_source(module.__name__)
        filename = "<SAGA/" + module.__name__ + ".py>"
        module.__file__ = filename
        linecache.cache[filename] = (len(source), None, source.splitlines(True), filename)
        exec(compile(source, filename, "exec", dont_inherit=True), module.__dict__)


def executar():
    from multiprocessing import freeze_support
    freeze_support()
    sys.meta_path.insert(0, ModulosSAGA())
    from iniciar_saga import iniciar
    return iniciar()


if __name__ == "__main__":
    raise SystemExit(executar())
'''


def arquivos(destino):
    """Reúne somente as pastas do projeto, sem percorrer builds ou ambientes."""
    padroes = (
        ".gitignore", ".gitattributes", ".github/workflows/*.yml",
        "README.md", "CHANGELOG.md", "requirements.txt", "*.cmd",
        "desktop/*.py", "desktop/*.pyw", "desktop/*.cs", "desktop/tests/*.py",
        "docs/*.md", "exemplos/*.svg", "licencas/*.txt", "portatil/*.html",
        "portatil/*.cjs", "scripts/*.cmd", "scripts/*.py",
    )
    return sorted(p for padrao in padroes for p in origem.glob(padrao)
                  if p.is_file() and not p.is_symlink()
                  and p.resolve().is_relative_to(origem)
                  and not p.resolve().is_relative_to(destino))


def bloco_py(p):
    fonte = p.read_text(encoding="utf-8-sig")
    partes = fonte.split("'"*3)
    exp = (' + "'+"'"*3+'" + ').join("r"+"'"*3+trecho+"'"*3 for trecho in partes)
    return f"FONTES[{p.stem!r}] = ({exp})\n"


def montar(pasta):
    pasta = pasta.resolve()
    pasta.mkdir(parents=True,exist_ok=True)
    if any(pasta.iterdir()):
        raise FileExistsError("Escolha uma pasta nova ou vazia para os arquivos de saída.")
    arquivos_base = arquivos(pasta)
    chave = "SAGA-15.2-6.8"
    with ZipFile(pasta/(chave+"-Projeto.zip"),"x",ZIP_DEFLATED) as z:
        for p in arquivos_base:
            z.write(p,"SAGA-6.8/"+p.relative_to(origem).as_posix())
    for formato in ("py", "txt"):
        programa = formato=="py"
        lista = [p for p in arquivos_base if not programa or p.parent == origem/"desktop" and p.suffix==".py" and
                 (p.name.startswith("saga") or p.stem in {"escolher_python","iniciar_saga","conferir_inicio"})]
        intro = topo if programa else ("SAGA 15.2   |   LOTE 6.8   |   PROJETO COMPLETO\n"
                "Índice por arquivo. Busque a marca [001] ou o nome para localizar cada seção.\n"
                "Inclui módulos, firmware, testes, ferramentas, documentação e edição portátil.\n")
        intro += "\n# ÍNDICE    •    ARQUIVO" + " "*46 + "LINHA\n"
        atual = intro.count("\n") + len(lista) + 1
        partes = []
        for i,p in enumerate(lista,1):
            nome=p.relative_to(origem).as_posix()
            intro += f"# [{i:03}]  {nome:<51} {atual:>7}\n"
            barra = "# " + "="*77 + "\n"
            texto = barra + f"# [{i:03}]  {nome}\n" + barra
            texto += bloco_py(p) if programa else p.read_text(encoding="utf-8-sig")
            texto += "\n\n"
            partes.append(texto)
            atual += texto.count("\n")
        saida=intro+"".join(partes)+(rodape if programa else "")
        if programa:
            compile(saida,"SAGA.py","exec")
        with (pasta/(chave+"-Fonte."+formato)).open("x",encoding="utf-8-sig",newline="\n") as f:
            f.write(saida)


if __name__=="__main__":
    montar(Path(sys.argv[1]).resolve() if len(sys.argv)>1 else origem.parent/"entrega67")
