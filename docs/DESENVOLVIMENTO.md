# Desenvolvimento do SAGA

Os comandos abaixo partem da raiz do repositório no Windows. A [instalação pelos fontes](../README.md#instalação-pelos-fontes) cria o ambiente `.venv`. O desktop usa Tk e precisa de uma sessão gráfica para os testes de janela. A edição portátil requer Node.js apenas para as verificações.

## Testes

| Verificação | Comando no PowerShell |
| --- | --- |
| Dependências seriais, sem enumerar portas | `.\.venv\Scripts\python.exe -B desktop/iniciar_saga.py --verificar-imports-serial` |
| Abertura, encerramento e regressões | `.\.venv\Scripts\python.exe -B desktop/diagnosticar_saga.py` |
| Suíte Python isolada | `.\.venv\Scripts\python.exe -B -m unittest discover -s desktop -v` |
| Janela, simulador de torres e editor de malhas | `.\.venv\Scripts\python.exe -B desktop/iniciar_saga.py --verificar-janela` |
| Análise e controles da edição portátil | `node portatil/verificar_portatil.cjs` |

O diagnóstico salva um relatório em `desktop/diagnostico-SAGA-*.txt`. Se houver falha, procure a primeira exceção nesse arquivo. A verificação gráfica abre a janela e a fecha automaticamente. Os testes simulam a bancada e a chamada ao Inkscape.

## Distribuição para Windows x64

```powershell
.\.venv\Scripts\python.exe -m pip install PyInstaller==6.22.3
.\.venv\Scripts\python.exe -B desktop/gerar_exe.py
```

O gerador cria uma pasta nova em `desktop/SAGA-EXE-*`. Ele verifica o início, a janela e, quando disponível, o suporte serial no executável compilado. O ZIP contém o EXE, `SHA256.txt` e `LEIA.txt`. Para conferir uma distribuição, extraia o ZIP e compare o resultado de `Get-FileHash -Algorithm SHA256 .\*.exe` com o valor em `SHA256.txt`. A compilação local sem pyserial gera uma edição identificada como offline.

O [fluxo para Windows](../.github/workflows/windows.yml) testa alterações destinadas à `main`, aceita execução manual e exige suporte serial. Cada pacote aprovado fica disponível nos artefatos da execução por 14 dias. Para preservar uma versão, anexe o pacote correspondente a uma Release do mesmo commit.

## Outras formas de entrega

- **Iniciador local** — `scripts/GERAR INICIADOR.cmd` usa o Python já instalado e o compilador C# do .NET Framework. O resultado depende do computador de origem.
- **Projeto e fontes reunidos** — execute `.\.venv\Scripts\python.exe -B scripts/gerar_fonte_unica.py ..\entrega67` com uma pasta nova ou vazia. O comando produz um ZIP do projeto, um TXT com índice e um arquivo Python executável com as dependências instaladas.
- **Conferência histórica** — `scripts/CONFERIR 15.2.cmd` verifica a cópia da edição original 15.2. Para os lotes novos, confira o SHA-256 que acompanha a distribuição.

## Onde trabalhar

| Área | Arquivos em `desktop/` |
| --- | --- |
| Entrada e interface | [iniciar_saga.py](../desktop/iniciar_saga.py), [saga.py](../desktop/saga.py) e [saga_acoes.py](../desktop/saga_acoes.py) |
| LiteVNA e medições | [saga_litevna.py](../desktop/saga_litevna.py), [saga_aquisicao.py](../desktop/saga_aquisicao.py) e [saga_calibracao.py](../desktop/saga_calibracao.py) |
| Cálculo de ganho e radiação | [saga_ganho_rf.py](../desktop/saga_ganho_rf.py), [saga_enlace.py](../desktop/saga_enlace.py) e [saga_radiacao3d.py](../desktop/saga_radiacao3d.py) |
| Editor e malha | [saga_editor.py](../desktop/saga_editor.py), [saga_malha.py](../desktop/saga_malha.py) e [saga_oficina.py](../desktop/saga_oficina.py) |
| ESP32 e torres | [saga_firmware.py](../desktop/saga_firmware.py), [saga_painel_firmware.py](../desktop/saga_painel_firmware.py) e [saga_sensores.py](../desktop/saga_sensores.py) |

Ao criar um módulo da aplicação, atualize também `MODULOS` em [gerar_iniciador.py](../desktop/gerar_iniciador.py). Confira o conteúdo do pacote e a lista de arquivos do Git antes de enviar. Guarde credenciais, calibrações, aquisições e arquivos gerados fora do código.
