# Perfil de bancada do ESP32

O perfil descreve uma placa ESP32-DevKitC com módulo **ESP32-WROOM clássico sem PSRAM**. O gerador produz um sketch Arduino com a pinagem e as conversões selecionadas. O perfil inicial mantém as saídas de motor e os sensores desligados. O diagnóstico USB original continua disponível separadamente.

**Antes de energizar** faça a conferência elétrica e mecânica com o responsável pela bancada. O perfil de exemplo não identifica o hardware conectado. Use um corte de potência e intertravamentos independentes do computador. O botão de parada envia um comando pela porta serial e depende do funcionamento da placa. Não utilize esta versão para sustentar cargas, movimentar pessoas ou proteger áreas de risco.

## Pinagem proposta

Os valores abaixo são números GPIO. Os pinos de motor e de fim de curso só entram em uso com a opção de motores ativa. O exemplo Torre recupera a distribuição lógica do projeto anterior e mantém os motores bloqueados. Confira a polaridade na saída da interface elétrica antes de usar um driver antigo.

| Função | Padrão A | Padrão B | Torre A | Torre B |
| --- | ---: | ---: | ---: | ---: |
| STEP | 13 | 19 | 18 | 16 |
| DIR | 14 | 23 | 19 | 17 |
| nENABLE | 18 | 25 | 13 | 14 |
| Fim mínimo | 26 | 32 | 27 | 33 |
| Fim máximo | 27 | 33 | 32 | 23 |
| Entrada auxiliar | 34 | 35 | 25 | 26 |
| Acelerômetro | Desligado | Desligado | ADXL345, 0x53 | ADXL345, 0x1D |

- **Placa.** Os GPIO 16 e 17 são reservados em módulos WROVER. O gerador exclui os pinos de inicialização, a UART de diagnóstico e os pinos de memória flash. O uso de 13 e 14 pressupõe JTAG desconectado. Os GPIO 34 e 35 são somente entradas e não oferecem resistores internos de polarização. Confira o [mapa da DevKitC](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32/esp32-devkitc/user_guide.html) e as [restrições de GPIO](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/peripherals/gpio.html).
- **Tensão e proteção.** Use sinais compatíveis com 3,3 V. Não aplique 5 V nos GPIO. Motores precisam de fonte e drivers próprios. Garanta por hardware que os drivers permaneçam inibidos na energização, reinicialização, desconexão e gravação. O exemplo pressupõe nENABLE ativo em nível baixo, polarização externa para alto no lado lógico e pulsos STEP de 8 µs na subida. Verifique isolamento, níveis, corrente, temporização, ajuste de corrente e micropassos nas especificações do seu módulo. O [DRV8825 da Texas Instruments](https://www.ti.com/lit/ds/symlink/drv8825.pdf) exemplifica essa convenção. Outros módulos podem exigir interface e polaridade diferentes.
- **Fins de curso.** Quatro contatos secos normalmente fechados para GND, com entrada em pull-up. Um contato aberto ou fio rompido interrompe os dois eixos e invalida o zero. Um curto a GND pode mascarar a abertura. Instale proteção independente e teste cada contato com a potência dos motores isolada.

## Medição e calibração

Escolha uma entrada auxiliar por torre. A seleção de acelerômetros é independente e usa o mesmo modelo nas duas torres. Na opção Torre, confirme a compatibilidade elétrica das saídas digitais dos sensores F249 e desative os canais sem sensor instalado.

| Tipo | Valor bruto | Uso |
| --- | --- | --- |
| Desligado | Ausente | Sem entrada configurada |
| Analógico | Contagem ADC de 0 a 4095 | ADC1 nos GPIO 32, 33, 34 ou 35, se livres |
| Digital | 0 ou 1 | Nível lógico presente no instante da amostra |
| Pulsos | Contador acumulado de 32 bits | Bordas de subida desde a inicialização, com retorno a zero após 4.294.967.295 |

A conversão segue `valor = bruto × ganho + offset`. Em dois pontos conhecidos, use `ganho = (y2 − y1) / (x2 − x1)` e `offset = y1 − ganho × x1`, com leituras brutas diferentes. O ganho precisa ser diferente de zero. Ganho e offset têm módulo máximo de um milhão. Confira com um terceiro padrão e registre o erro e a unidade no ensaio. A contagem do [ADC do ESP32](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/adc.html) precisa de calibração para representar tensão. O contador de pulsos não fornece direção nem posição absoluta.

Para inclinação, o barramento [I²C](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/i2c.html) usa por padrão SDA 21, SCL 22 e 100 kHz. Verifique os resistores de pull-up, endereços e a integridade do barramento na distância instalada. Escolha dois [MPU6050](https://github.com/adafruit/Adafruit_MPU6050) nos endereços 0x68 e 0x69 ou dois [ADXL345](https://www.analog.com/media/en/technical-documentation/data-sheets/adxl345.pdf) nos endereços 0x53 e 0x1D. Oriente o eixo X na direção de inclinação e confira o zero com referência independente. O controlador lê os três eixos em unidades de gravidade fora dos movimentos. Leituras ausentes ficam nulas. Reinicie a placa após corrigir a ligação de um acelerômetro que não foi reconhecido na inicialização.

## Movimento e protocolo

1. Com as saídas fisicamente isoladas, verifique o contato de cada fim de curso, a inibição de ambos os drivers, o sentido e os pulsos em instrumento de bancada. Comece em baixa frequência. Um deslocamento de 90° com 200 passos, 8 micropassos e relação 1 corresponde a 400 pulsos.
2. Configure de 1 a 10.000 passos por volta, micropassos em potência de dois de 1 a 256 e redução de 0,001 a 10.000. O produto dos três fatores deve ficar entre 1 e 1.000.000. A frequência configurada de 1 a 500 pulsos por segundo é um teto. O relógio, a comunicação e as leituras podem reduzir a velocidade. Esta versão não usa rampa de aceleração.
3. Ajuste o limite simétrico dentro do curso real, com margem para cabos, folgas e inércia, até ±180°. O firmware verifica o destino de ambos os eixos antes de iniciar, inclusive após arredondar para passos inteiros. A indicação de ângulo estima os passos enviados. Passos perdidos e deslizamentos exigem conferência independente.
4. Confirme fisicamente as duas torres no zero. O comando ZERO assume essa posição sem procurar batentes. Depois de uma falha ou expiração, recoloque **fisicamente** as torres no zero antes de confirmar novamente.

Uma linha ASCII termina em LF. Todos os comandos começam por `SAGA` e usam um identificador inteiro de 1 a 2.147.483.647. A serial a 115200 envia uma linha JSON aproximadamente a cada 100 ms. O identificador do perfil permite conferir a configuração com a selecionada no aplicativo.

| Comando | Efeito |
| --- | --- |
| `SAGA ZERO id` | Confirma o zero físico das duas torres sem acionar o driver |
| `SAGA GIRO id A alvo` ou `SAGA GIRO id B alvo` | Destino absoluto de uma torre em miligraus |
| `SAGA MOVE id alvoA alvoB` | Destinos absolutos dos dois eixos em miligraus |
| `SAGA PING id` | O aplicativo envia o ID do movimento ativo a cada 200 ms |
| `SAGA STOP id` | Interrompe os passos, inibe os dois drivers e invalida a referência |

A perda do PING correto por 750 ms durante o movimento interrompe as saídas. Após 30 segundos parado desde o zero ou a chegada, os drivers são inibidos e a referência expira. O reinício também volta ao estado sem referência. O campo `motor.habilitado` indica que o firmware oferece acionamento. A saída elétrica só é habilitada para um eixo que precisa se mover e pode permanecer em retenção até a parada ou a expiração. Em modo sem motores, o quadro omite `motor`, os fins de curso são nulos e o sketch não processa ordens de movimento.

Os códigos de erro são 0 para operação normal, 1 para fim aberto, 2 para tempo esgotado, 3 para comando inválido, 4 para ausência de referência, 5 para limite excedido e 6 para comando concorrente.

## Como reproduzir os testes sem placa

Com o ambiente Python do SAGA ativo, execute na raiz `python -B -m unittest discover -s desktop/tests -t desktop -p test_esp32.py -v`. Para incluir o ensaio do próprio sketch com relógio, GPIO, ADC, I²C e serial simulados em C++, defina `SAGA_TEST_CXX` com o caminho absoluto de um compilador g++, clang++ ou Zig. Os dois testes C++ são pulados se a variável estiver ausente. Nenhum abre uma porta física.

Para compilar o sketch exportado com o núcleo Arduino-ESP32 já instalado, execute no diretório que contém a pasta exportada `arduino-cli compile --fqbn esp32:esp32:esp32 SAGA_USB`. A compilação não verifica o funcionamento da bancada. A gravação substitui o programa da placa e deve ser uma ação separada e intencional.
