"""Gera um executável Windows do lote 6.8 numa pasta independente. Não instala dependências."""
from importlib.util import find_spec
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def criar_icone(pasta):
    from PIL import Image, ImageDraw
    imagem = Image.new("RGBA", (256, 256))
    caneta = ImageDraw.Draw(imagem)
    caneta.rounded_rectangle((4,4,251,251), radius=56, fill="#101b21")
    caneta.ellipse((29,29,226,226), outline="#54dfbe", width=13)
    caneta.line([(40,130),(77,130),(102,81),(140,174),(164,130),(215,130)],
                fill="#ffbf68", width=13, joint="curve")
    icone = pasta / "SAGA.ico"
    imagem.save(icone, sizes=[(n,n) for n in (16,24,32,48,64,128,256)])
    return icone


def distribuir(exe, offline):
    """Apenas binário testado, hash e guia. Sem fontes, logs ou pastas de build."""
    from zipfile import ZipFile, ZIP_STORED
    destino = exe.with_name(exe.stem + "-Windows.zip")
    auxiliar = destino.with_suffix(".parcial")
    guia = ("SAGA 15.2 · Lote 6.8\r\n"
            "Extraia a pasta antes de usar. Abra " + exe.name + " com dois cliques.\r\n"
            "No aplicativo, F1 abre a ajuda e Ctrl+K localiza um comando.\r\n"
            "Use LiteVNA > Abrir arquivo para analisar uma medição salva.\r\n"
            "Abra Torres > Configurar bancada > Exemplo virtual para praticar sem USB.\r\n"
            "Para gravar, instale o Arduino CLI e o pacote esp32:esp32. Confira o modelo e a fiação.\r\n"
            "Motores precisam de drivers, quatro fins de curso e parada de emergência física.\r\n"
            "Trabalhe em uma pasta nova e preserve os dados originais.\r\n"
            + ("Edição offline. Hardware indisponível.\r\n" if offline else
               "Drivers e hardware devem ser conferidos na bancada antes de uma coleta.\r\n"))
    try:
        with ZipFile(auxiliar, mode="x", compression=ZIP_STORED) as arq:
            arq.write(exe, exe.name)
            arq.write(exe.parent / "SHA256.txt", "SHA256.txt")
            arq.writestr("LEIA.txt", guia.encode("utf-8-sig"))
            for guia_md in ("BANCADA.md", "PERFIL-ESP32.md", "ESP32.md"):
                doc = Path(__file__).resolve().parent.parent / "docs" / guia_md
                if doc.is_file():
                    arq.write(doc, guia_md)
        with ZipFile(auxiliar) as arq:
            if arq.testzip() is not None:
                raise RuntimeError("Erro na leitura da distribuição.")
        auxiliar.rename(destino)
    finally:
        auxiliar.unlink(missing_ok=True)
    return destino


def main():
    if sys.platform != "win32":
        raise SystemExit("A geração do EXE deve ser feita no Windows.")
    if sys.version_info < (3, 10):
        raise SystemExit("O SAGA precisa do Python 3.10 ou posterior.")
    origem = Path(__file__).resolve().parent
    if not (origem / "saga.py").is_file():
        raise SystemExit("Extraia a pasta completa antes de gerar o EXE.")
    print("Python usado", sys.executable, flush=True)
    ausentes = [m for m in ("tkinter", "numpy", "pandas", "PIL", "matplotlib", "openpyxl",
                            "shapely", "vtracer", "PyInstaller") if find_spec(m) is None]
    if ausentes:
        raise SystemExit("Faltam módulos neste Python para gerar o EXE: " + ", ".join(ausentes)
                         + ". Nenhum pacote foi instalado. Use ABRIR SAGA se faltar apenas PyInstaller.")
    subprocess.run([sys.executable, "-B", "-m", "PyInstaller", "--version"], check=True)
    arquivos = list(origem.glob("*.py"))
    for arq in arquivos:
        compile(arq.read_bytes(), str(arq), "exec")
    from saga_aquisicao import diagnostico_serial
    aviso = diagnostico_serial()
    if aviso:
        print(aviso)
        print("O EXE gerado agora ficará offline. Para habilitar a bancada, faça outra "
              "compilação com pyserial disponível.")
    pasta = Path(tempfile.mkdtemp(prefix="SAGA-EXE-", dir=origem))
    print("Pasta de saída", pasta, flush=True)
    from diagnosticar_saga import rodar, PADRAO_TK
    with (pasta / "pre-teste.log").open("w", encoding="utf-8") as log:
        saida = rodar([sys.executable, "-B", "iniciar_saga.py", "--verificar-inicio"], origem, log)
        if "SAGA_INICIO_OK" not in saida:
            raise SystemExit("O teste de abertura dos fontes não terminou.")
    print("Início offline dos fontes conferido. Gerando EXE, aguarde...", flush=True)
    nome = "SAGA-15.2-Lote-6.8" + ("-offline" if aviso else "")
    cmd = [sys.executable, "-B", "-m", "PyInstaller", "--onefile", "--windowed", "--noupx",
           "--icon", str(criar_icone(pasta)), "--distpath", str(pasta), "--workpath", str(pasta / "build"), "--specpath", str(pasta),
           "--paths", str(origem), "--name", nome, "--hidden-import", "matplotlib.backends.backend_tkagg",
           "--hidden-import", "openpyxl", "--hidden-import", "winsound",
           "--collect-all", "shapely", "--collect-all", "vtracer",
           "--add-data", str(origem.parent / "licencas") + ";licencas",
           "--hidden-import", "PIL.GifImagePlugin", "--hidden-import", "PIL.ImageTk"]
    if aviso:
        cmd.extend(["--exclude-module", "serial"])
    else:
        for modulo in ("serial.tools.list_ports", "serial.tools.list_ports_windows",
                       "serial.urlhandler.protocol_socket"):
            cmd.extend(["--hidden-import", modulo])
    cmd.append(str(origem / "iniciar_saga.py"))
    with (pasta / "compilacao.log").open("wb") as log:
        codigo = subprocess.call(cmd, cwd=origem, stdout=log, stderr=subprocess.STDOUT)
    exe = pasta / (nome + ".exe")
    if codigo or not exe.is_file():
        raise SystemExit(f"Falha na geração. Consulte {pasta / 'compilacao.log'}")
    with exe.open("rb") as f:
        if f.read(2) != b"MZ":
            raise SystemExit("O arquivo produzido não tem cabeçalho de executável Windows.")
    print("Arquivo gerado", exe)
    print("Verificando a abertura offline do executável em processo separado...", flush=True)
    testes = [("--verificar-inicio", "SAGA_INICIO_OK"),
              ("--verificar-janela", "SAGA_JANELA_OK")]
    if not aviso:
        testes.append(("--verificar-imports-serial", "SAGA_IMPORTS_OK"))
    for opcao, marcador in testes:
        antes = set(pasta.glob("inicio-*.log"))
        proc = subprocess.run([str(exe), opcao], cwd=pasta, timeout=180)
        logs = list(set(pasta.glob("inicio-*.log")) - antes)
        texto = logs[0].read_text(encoding="utf-8") if len(logs) == 1 else ""
        if proc.returncode or marcador not in texto or re.search(PADRAO_TK, texto):
            raise SystemExit(f"Falha em {opcao}. Verifique os registros em {pasta}.")
    if not aviso:
        print("Importações seriais disponíveis no EXE. Nenhuma porta foi aberta.")
    from hashlib import sha256
    with exe.open("rb") as arq:
        digest = sha256()
        for dados in iter(lambda: arq.read(1024 * 1024), b""):
            digest.update(dados)
    (pasta / "SHA256.txt").write_text(digest.hexdigest()+"  "+exe.name+"\n", encoding="utf-8")
    print("Janela exibida e fechada no teste offline do EXE. Hardware não testado.")
    print("Abra", exe)
    print("Distribuição verificada", distribuir(exe, bool(aviso)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
