# SAGA 15.2 · Sistema de Análise de Ganho de Antenas

O SAGA reúne medições com o LiteVNA, cálculo de ganho, diagramas de radiação e desenho de antenas. O **lote 6.8 em validação** acrescenta configuração visual de sensores e dois motores de passo para ESP32-WROOM clássico. A simulação funciona sem placa.

**[Baixar SAGA 6.8 para Windows x64](https://github.com/mateusasterisco/SAGA/releases/download/v15.2.6.8/SAGA-15.2-Lote-6.8-Windows.zip)** · [Todas as versões](https://github.com/mateusasterisco/SAGA/releases)

Extraia o ZIP e abra o EXE. A bancada ESP32 está em validação e ainda precisa de ensaio físico. Consulte as proteções antes de conectar motores.

## Time Gate experimental

[Salve o painel HTML](portatil/Time-Gate.html) pelo botão Download raw file e abra no navegador. Ele também acompanha o ZIP. O painel é separado do executável. Use os sinais simulados ou carregue S2P de 50 Ω, com fase, passo linear e ponto decimal. Compare duas distâncias e exporte um perfil JSON para Time Gate → Abrir perfil. O maior pico pode conter reflexões. A concordância das duas vias calculadas com referência comum não comprova o ganho absoluto. Para validar, faça uma comparação independente com padrão de ganho conhecido.

[Bibliografia técnica](docs/Bibliografia.bib) · [IEEE 149-2021](https://standards.ieee.org/ieee/149/6667/)

## Configurar o laboratório

Em **Torres → Configurar bancada → Exemplo virtual**, defina o zero e mova A até 90°. Confira B em 0° e exporte os dados após desconectar. Para preparar a placa, consulte o [guia da bancada](docs/BANCADA.md) e o [mapa de pinos e proteções](docs/PERFIL-ESP32.md). Os motores começam desativados. O perfil precisa corresponder à montagem física.

[Como desenhar uma antena](docs/DESENHO.md) · [Simulador e ESP32](docs/ESP32.md) · [Desenvolvimento](docs/DESENVOLVIMENTO.md) · [Histórico](CHANGELOG.md)

## Escolha como abrir

| Objetivo | Onde começar |
| --- | --- |
| Usar o lote 6.8 no Windows x64 | Extraia o pacote Windows deste lote e abra o EXE. Para gerar uma cópia local a partir dos fontes, consulte [Desenvolvimento](docs/DESENVOLVIMENTO.md). Confira o número da versão antes de usar pacotes de [Releases](https://github.com/mateusasterisco/SAGA/releases). |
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
