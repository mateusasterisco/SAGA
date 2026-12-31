"""Gera um iniciador para o Python já instalado. Não faz download nem altera o sistema."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

from diagnosticar_saga import rodar, PADRAO_TK

NOME = "SAGA-15.2-Lote-6.7"
MODULOS = (
    "saga_malha.py", "saga_oficina.py",
    "saga_firmware.py", "saga_painel_firmware.py",
    "saga.py", "saga_abertura.py", "saga_acoes.py", "saga_ajuda.py",
    "saga_alinhamento.py", "saga_analise_rf.py", "saga_aquisicao.py",
    "saga_arquivo.py", "saga_calculos.py", "saga_calibracao.py",
    "saga_canvas.py", "saga_ciclo_tk.py", "saga_coleta.py",
    "saga_conferencia.py", "saga_controle_rf.py", "saga_cortes.py",
    "saga_cotas.py", "saga_cursor.py", "saga_dados_polares.py",
    "saga_dipolos_torres.py", "saga_editor.py", "saga_enlace.py",
    "saga_enlaces_lote.py", "saga_ensaio.py", "saga_equacoes.py",
    "saga_exportar_vna.py", "saga_fluxo.py", "saga_ganho_rf.py",
    "saga_gate.py", "saga_geometrias.py", "saga_hfss.py",
    "saga_indices_duplos.py", "saga_instrumento.py", "saga_janela_gate.py",
    "saga_litevna.py", "saga_lote_vna.py", "saga_medicao.py",
    "saga_mom.py", "saga_normalizacao.py", "saga_painel.py",
    "saga_parametrico.py", "saga_perfis_vna.py", "saga_plano.py",
    "saga_polar3d.py", "saga_polarizacao.py", "saga_previa_vna.py",
    "saga_programacao.py", "saga_radiacao3d.py", "saga_reabrir.py",
    "saga_reflexoes.py", "saga_relatorio.py", "saga_repetibilidade.py",
    "saga_roteiro.py", "saga_sala.py", "saga_sensores.py", "saga_sessao_portatil.py",
    "saga_limites.py", "saga_saidas.py", "saga_serie_torre.py", "saga_sobre.py", "saga_sons.py", "saga_animacoes.py", "saga_tempo_vna.py",
    "saga_torre_mom.py", "saga_touchstone.py", "saga_tracado.py",
    "saga_vetorial_svg.py", "saga_visor.py", "saga_visual.py",
)


def montar_pyz(origem, destino):
    fontes = [origem / s for s in ("__main__.py", "iniciar_saga.py", "conferir_inicio.py", "escolher_python.py")]
    fontes += [origem / nome for nome in MODULOS]
    if any(not p.is_file() for p in fontes):
        raise ValueError("Extraia o lote completo em uma pasta nova.")
    with zipfile.ZipFile(destino, "x", compression=zipfile.ZIP_STORED) as z:
        for caminho in fontes:
            conteudo = caminho.read_bytes()
            compile(conteudo, caminho.name, "exec")
            z.writestr(caminho.name, conteudo)
    with zipfile.ZipFile(destino) as z:
        if z.testzip() is not None:
            raise ValueError("Falha ao conferir o conteúdo do PYZ.")


def main():
    if sys.platform != "win32" or sys.version_info < (3, 10):
        raise SystemExit("Use um Windows com Python 3.10 ou posterior.")
    origem = Path(__file__).resolve().parent
    raiz = Path(os.environ["SystemRoot"]) / "Microsoft.NET"
    compiladores = (raiz / p / "v4.0.30319" / "csc.exe" for p in ("Framework64", "Framework"))
    csc = next((p for p in compiladores if p.is_file()), None)
    if csc is None:
        raise SystemExit("Compilador do .NET Framework não localizado. Use ABRIR SAGA.cmd. Nada foi instalado.")
    python = Path(sys.executable).absolute()
    janela = python.with_name("pythonw.exe")
    if not janela.is_file():
        janela = python
    print("Este iniciador usa o Python e as bibliotecas deste computador.", flush=True)
    print("Python", python, flush=True)
    pasta = Path(tempfile.mkdtemp(prefix="SAGA-Iniciador-", dir=origem))
    print("Pasta de saída", pasta, flush=True)
    pyz = pasta / (NOME + ".pyz")
    montar_pyz(origem, pyz)
    with (pasta / "pre-teste.log").open("x", encoding="utf-8") as log:
        saida = rodar([str(python), "-B", str(pyz), "--verificar-inicio"], pasta, log)
        if "SAGA_INICIO_OK" not in saida:
            raise SystemExit("O PYZ não confirmou a abertura. Consulte pre-teste.log.")
    modelo = (origem / "IniciadorSaga.cs").read_text(encoding="utf-8")
    codigo = modelo.replace("__PYTHON_LOCAL__", str(python).replace('"', '""'))
    codigo = codigo.replace("__PYTHON_JANELA__", str(janela).replace('"', '""'))
    fonte = pasta / "IniciadorSaga.cs"
    fonte.write_text(codigo, encoding="utf-8-sig")
    exe = pasta / (NOME + "-iniciador.exe")
    with (pasta / "compilacao.log").open("xb") as log:
        rc = subprocess.call([str(csc), "/nologo", "/target:winexe", "/optimize+",
                              "/reference:System.Windows.Forms.dll", "/out:"+str(exe), str(fonte)],
                             cwd=pasta, stdout=log, stderr=subprocess.STDOUT)
    if rc or not exe.is_file():
        raise SystemExit("O compilador não gerou o iniciador. Consulte compilacao.log.")
    teste = subprocess.run([str(exe), "--verificar-inicio"], cwd=pasta, timeout=180)
    logs = list(pasta.glob("inicio-*.log"))
    texto = logs[0].read_text(encoding="utf-8") if len(logs) == 1 else ""
    if teste.returncode or "SAGA_INICIO_OK" not in texto or re.search(PADRAO_TK, texto):
        raise SystemExit("O iniciador não confirmou a abertura. Confira os registros na pasta de saída.")
    print("Iniciador verificado em modo offline. Hardware não testado.")
    print("Abra", exe)
    print("Mantenha o PYZ na mesma pasta e o Python no local atual.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
