# SAGA 15.2 · Sistema de Análise de Ganho de Antenas

O SAGA reúne medições com o LiteVNA, cálculo de ganho, diagramas de radiação e desenho de antenas. O **lote 6.7** inclui vetorização de imagens, operações com malhas e um simulador para duas torres. É possível explorar essas ferramentas sem conectar a bancada.

[Como desenhar uma antena](docs/DESENHO.md) · [Simulador e ESP32](docs/ESP32.md) · [Desenvolvimento](docs/DESENVOLVIMENTO.md) · [Histórico](CHANGELOG.md)

## Escolha como abrir

| Objetivo | Onde começar |
| --- | --- |
| Usar o programa completo no Windows x64 | Em [Actions](https://github.com/mateusasterisco/SAGA/actions/workflows/windows.yml), escolha uma execução concluída com sucesso na `main`. Baixe o pacote Windows em **Artifacts**, extraia o ZIP e abra o EXE. |
| Analisar arquivos sem instalar Python | Salve a [edição portátil 6.5](portatil/SAGA-Portatil-6.5.html) e abra o HTML no navegador. Ela funciona localmente e não controla instrumentos. |
| Alterar o programa | Siga a instalação abaixo. Depois, use **ABRIR SAGA.cmd** na raiz do projeto. |

## Primeiro exercício sem equipamento

1. Abra **Torres → ESP32 e firmware → Simulador**. Também é possível pressionar **Ctrl+K** e buscar “firmware”.
2. Clique em **Zerar A e B**. Mantenha 200 passos por volta, 8 micropassos e redução 1.
3. Simule o giro de A até 90°. O painel deve indicar **400 pulsos** e a torre B deve permanecer em 0°.

Para experimentar o editor, abra **Desenho vetorial** e importe a [gravata de 100 mm](exemplos/Gravata-100mm.svg) ou o [triângulo de 729 faces](exemplos/Triangulo-729.svg). Use **F1** para consultar a ajuda da aba atual.

## Instalação pelos fontes

No Windows, com Python 3.12 x64 e Tk instalados, abra o PowerShell na pasta que contém este README.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B desktop/iniciar_saga.py
```

O atalho **DIAGNOSTICO.cmd** testa a abertura e o encerramento das dez abas e executa a suíte Python. Os [comandos de teste e compilação](docs/DESENVOLVIMENTO.md) também podem ser executados separadamente.

## Mapa do projeto

| Pasta | Conteúdo |
| --- | --- |
| [desktop](desktop/) | Programa em Python, comunicação, cálculos de RF e editor vetorial |
| [desktop/tests](desktop/tests/) | Testes de regressão e simulações de bancada |
| [portatil](portatil/) | Visualizador HTML e verificações em Node.js |
| [docs](docs/) | Guias de uso, desenvolvimento e [pendências de bancada](docs/CONTINUIDADE.md) |
| [exemplos](exemplos/) | Desenhos SVG editáveis |
| [scripts](scripts/) | Geração de executável, iniciador e fontes reunidos |
| [licencas](licencas/) | Licenças de componentes de terceiros |
| [.github/workflows](.github/workflows/) | Validação e empacotamento para Windows |

## Antes de medir

Os testes automatizados usam simulação. O firmware de diagnóstico do ESP32 envia telemetria pela USB e deixa os motores desativados. A bancada física ainda precisa de validação.

Preserve o `registro.json` e os arquivos NPZ originais. Mantenha medições, perfis de calibração e credenciais fora do repositório. Confira o plano de referência, o campo distante, a polarização e os limites de cada torre. A calibração SOL de reflexão e a resposta direta com THRU não substituem uma calibração bidirecional de 12 termos.
