"""Diagnóstico de um pacote extraído. Somente testes locais e arquivos temporários."""
from pathlib import Path
from escolher_python import pasta_log
import sys
import os
import re
import subprocess
import traceback
from importlib import metadata

PADRAO_TK = (r"(?i)invalid command name|exception in tkinter callback|error in background error handler|"
             r"couldn.t invoke .*application has been destroyed")


def rodar(args, pasta, saida, limite=160):
    p = subprocess.run(args, cwd=pasta, capture_output=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONUTF8="1", PYTHONOPTIMIZE="0"), timeout=limite)
    texto = p.stdout + "\n" + p.stderr
    saida.write(texto + "\n")
    saida.flush()
    if p.returncode or re.search(PADRAO_TK, texto):
        raise RuntimeError(f"Falha na etapa {args[-1]} ou aviso de callback no log.")
    return texto


def main():
    pasta = Path(__file__).resolve().parent
    with pasta_log("diagnostico-SAGA-", pasta) as log:
        print("Relatório", log.name, flush=True)
        try:
            log.write("SAGA 15.2 · 6.7\nPython " + sys.version + "\n")
            for dep in ("numpy","pandas","Pillow","matplotlib","openpyxl","pyserial","shapely","vtracer","pyinstaller"):
                try:
                    versao = metadata.version(dep)
                except metadata.PackageNotFoundError:
                    versao = "não encontrado"
                log.write(dep + " " + versao + "\n")
            print("1/3 · Conferindo sintaxe...", flush=True)
            for path in sorted([*pasta.glob("*.py"), *pasta.glob("*.pyw"), *pasta.glob("tests/*.py")]):
                compile(path.read_bytes(), path.name, "exec")
            print("2/3 · Abrindo e fechando em modo offline...", flush=True)
            texto = rodar([sys.executable, "-B", "iniciar_saga.py", "--verificar-inicio"], pasta, log)
            if "SAGA_INICIO_OK" not in texto:
                raise RuntimeError("O SAGA não confirmou o encerramento.")
            print("3/3 · Executando testes do pacote...", flush=True)
            texto = rodar([sys.executable, "-B", "-m", "unittest", "discover", "-v", "-p",
                           "test*.py"], pasta, log, 360)
            obrigatorios = ("test_sol_reprocessa_as_leituras_antes_da_media",
                            "test_marca_ajustes_em_todos_os_formatos",
                            "test_matriz_polar_sem_modificar_original",
                            "test_sessao_portatil_entre_plotters",
                            "test_saga_main_sem_serial", "test_abrir_medidas_preserva_undo_e_documento",
                            "test_pyz_contem_apenas_aplicacao_e_inicializacao", "test_fase_no_corte_e_limite_linear",
                            "test_figuras_tk_juntas_cancelamento_seletivo", "test_dispersao_csv_por_frequencia_apos_reset",
                            "test_arcos_em_duas_direcoes_e_raio_pequeno", "test_curva_com_integral_conhecida_e_subdivisao",
                            "test_escolhe_python_com_bibliotecas", "test_sem_processo_auxiliar_abre_uma_vez",
                            "test_reabrir_csv_de_cortes_sem_mesclar", "test_polar_importacao_automatica_e_reabertura",
                            "test_aulas_e_gif", "test_wav_silencio_e_formato", "test_identificacao_e_indice",
                            "test_limites_ondulacao_e_frequencias",
                            "test_pula_diretorio_sem_permissao", "tests.test_malha.")
            if "skipped" in texto.lower() or not all(n in texto for n in obrigatorios):
                raise RuntimeError("Suíte incompleta ou testes pulados.")
        except Exception:
            traceback.print_exc(file=log)
            print("Confira o relatório do diagnóstico acima.")
            return 1
        print("Abertura e testes concluídos. Hardware não testado.")
        log.write("Diagnóstico concluído sem alertas monitorados.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
