# SAGA 15.2 · Lote 6.8 em validação

O [guia do operador](BANCADA.md) cobre simulação, preparação da placa e aquisição. Consulte a [especificação de hardware](PERFIL-ESP32.md) antes de ligar a montagem.

- `saga_esp32.py` valida os perfis e gera o sketch Arduino. `saga_firmware.py` compila, confere os arquivos e condiciona a gravação à confirmação e à identidade da porta.
- `saga_bancada.py` implementa as sessões virtuais e USB. `saga_bancada_ui.py` integra configuração, calibração, monitor e CSV. `saga_sensores.py` interpreta a telemetria e supervisiona a fila de comandos.
- `test_esp32.py` também aceita o caminho de um compilador C++ em `SAGA_TEST_CXX` para executar o firmware com periféricos simulados. A abertura automatizada do EXE inclui um exercício sem placa.
- Para validar a bancada física, documente placa, sensores, drivers, fonte, redução, polaridades, velocidade, fins de curso e intertravamentos. Confirme o ângulo com uma referência externa e o comportamento após perda de comunicação. Registre o perfil usado junto dos dados brutos.

## Histórico do lote 6.7

O lote 6.7 dá continuidade ao editor vetorial da edição desktop do lote 6.6. O firmware de diagnóstico e a edição HTML permanecem nas versões anteriores. Consulte [DESENHO.md](DESENHO.md) para repetir os exemplos.

- `saga_malha.py` concentra a vetorização, a geometria, as operações sobre a seleção, a geração de fractais e as saídas CSV e OBJ.
- `saga_oficina.py` implementa a prévia interativa e a abertura de uma cópia SVG no Inkscape instalado.
- `saga_editor.py` integra as ferramentas, o controle visual das arestas e a exibição de conjuntos maiores de triângulos. `saga_acoes.py` inclui os comandos em Ctrl+K e na ajuda.
- `test_malha.py` cobre a leitura, os recortes, a conservação de área, as operações, as exportações, as duas formas de salvar um desenho e o histórico. A chamada externa ao Inkscape é simulada no teste.
- `conferir_inicio.py` confere a janela, o contorno com furo e a inserção reversível de um fractal de 81 triângulos. Use `python -B desktop/iniciar_saga.py --verificar-janela` e `python -B -m unittest discover -s desktop -v` com tela disponível.
- Para gerar um executável em Windows x64, instale as dependências de requirements.txt, Tk e PyInstaller. Use `scripts/GERAR EXE.cmd` em uma pasta de trabalho sem dados de laboratório.

## Histórico do lote 6.6

A base é o ZIP do lote 6.5. O painel usa o protocolo local de diagnóstico. A configuração não pressupõe uma pinagem ou hardware instalado.

- `saga_firmware.py` contém o simulador, o sketch de diagnóstico e o controle dos processos de compilação e gravação.
- `saga_painel_firmware.py` concentra a interface. O Tk consulta o processo pelo agendador da janela. Não há uma thread de interface para o Arduino CLI.
- `saga_ensaio.py`, `saga_programacao.py`, `saga_aquisicao.py`, `saga_acoes.py` e `saga.py` integram navegação e bloqueios.
- `saga_sensores.py` reconhece o perfil de diagnóstico sem habilitar movimento.
- `test_firmware.py` cobre o treino, a telemetria e as proteções de gravação com portas e processos simulados.
- `conferir_inicio.py` inclui o exercício de 90° na verificação gráfica das dez abas. Use `python -B desktop/iniciar_saga.py --verificar-janela` num ambiente com tela.
- Para distribuir no Windows, use o gerador do repositório em Python 3.12 com as dependências de requirements.txt, Tk e PyInstaller. A edição HTML permanece no lote 6.5.

## Verificação do lote 6.7 no Windows x64

O diagnóstico em Python 3.12 concluiu 191 testes. A janela abriu as dez abas, simulou 400 pulsos para 90°, inseriu 81 faces e desfez a operação. A edição portátil passou em 41 verificações do núcleo e 16 dos controles simulados. Os [comandos de validação](DESENVOLVIMENTO.md) permitem repetir essas verificações sem conectar equipamentos.

## Pendências registradas no lote 6.7

Confirmar o modelo de placa antes de gravar o diagnóstico. Depois validar a porta USB e registrar a eletrônica da torre. Recuperar o sketch de acionamento da montagem real, se disponível. Verificar os limites, a referência, as mensagens de estado e o comportamento em perda de comunicação antes de considerar movimento físico. O diagnóstico deste lote é passivo e não configura GPIO de motor.
