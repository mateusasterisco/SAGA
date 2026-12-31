# Primeiros passos com as duas torres

Este roteiro descreve o simulador inicial e o diagnóstico USB passivo. Para selecionar sensores, gerar o firmware de controle e monitorar os eixos, abra **Torres → Configurar bancada** e siga o [guia do lote 6.8](BANCADA.md). Gravar o diagnóstico em uma placa configurada substitui o firmware de controle.

## 1. Treine sem comprar uma placa

Abra **Torres → ESP32 e firmware → Simulador**. O treino funciona sem internet ou dispositivo USB. Os mostradores A e B representam azimutes virtuais independentes.

1. Clique em **Zerar A e B**. O programa atribui 0° à posição de referência de cada eixo virtual.
2. Mantenha 200 passos por volta, 8 micropassos e redução 1. Simule A em 90°. O ponteiro de A gira e o de B permanece em 0°.
3. Troque A para 45°. O comando pede uma posição absoluta. A partir de 90°, são −200 pulsos para voltar a 45°.
4. Selecione B e digite −45°. O mostrador de A deve permanecer em 45°. Experimente **Parar simulação** durante um giro e depois refaça o zero.
5. Troque a redução para 5. Zere e simule 90° de novo. Agora serão 2.000 pulsos. A redução representa quantas voltas o motor dá por volta da torre.

O cálculo multiplica passos por volta, micropassos e redução. A posição em pulsos é o inteiro mais próximo do ângulo desejado vezes os pulsos por volta, dividido por 360. O deslocamento é a diferença entre a posição pedida e a anterior. O valor de 200 passos é um exemplo. Para configurar a bancada real, são necessários os dados do seu motor, da transmissão e do driver.

## 2. Entenda o que o SAGA envia

| Exemplo exibido | Significado no exercício |
|---|---|
| `SAGA ZERO 1` | O pedido 1 estabelece a referência dos dois eixos. |
| `SAGA GIRO 2 A 90000` | O pedido 2 seleciona A e pede 90.000 miligraus, equivalentes a 90°. |
| `SAGA STOP 3` | O pedido 3 interrompe o treino e exige nova referência. |

Esses exemplos aparecem na tela para estudo. O simulador não escreve na porta USB. O firmware de diagnóstico não executa comandos de movimento. O controlador físico das torres exige uma implementação específica para a montagem e seus sensores.

## 3. Verifique o programa da placa sem conectar hardware

O programa do PC está no EXE. O programa do microcontrolador está em **Firmware e USB → Exportar .ino**. Escolha uma pasta vazia. Abra o arquivo SAGA_USB/SAGA_USB.ino em um editor para estudar as duas funções. A função `setup()` inicia a porta serial em 115200 baud. A função `loop()` imprime uma mensagem JSON com a identificação do diagnóstico e o contador de tempo da placa, seguida por uma espera de 125 ms.

Para compilar pelo SAGA, instale o [Arduino CLI](https://docs.arduino.cc/arduino-cli/installation/) e o [pacote ESP32 da Espressif](https://docs.espressif.com/projects/arduino-esp32/en/latest/installing.html). O SAGA não instala ferramentas no PC. Se o CLI já estiver disponível, esta é uma opção de preparação manual em terminal, com acesso à internet.

```
arduino-cli core update-index --additional-urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli core install esp32:esp32 --additional-urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli core list
```

Use **Localizar** se o caminho do Arduino CLI estiver vazio. Para compilar o exemplo sem placa selecione **ESP32 Dev Module (WROOM)** e clique em **Verificar sem placa**. O perfil usado é `esp32:esp32:esp32`. A compilação local de referência usou Arduino CLI 1.2.2 e o pacote esp32:esp32 2.0.17. O botão compila somente a cópia interna do diagnóstico, mesmo que você edite o arquivo exportado.

## 4. Depois de identificar a sua placa

O exemplo é para ESP32 clássico WROOM sem PSRAM, com conexão USB serial. Se a placa for diferente ou estiver sem identificação, continue no simulador. Mantenha a placa isolada de motores, drivers e demais circuitos. A gravação substitui o programa anterior da placa. Preserve uma cópia dele antes de prosseguir.

1. Desconecte o LiteVNA e a sessão de sensores. Feche outros programas que usam a serial. Para identificar a porta, compare a lista antes e depois de conectar o ESP32 por um cabo USB de dados.
2. Confira o perfil, verifique o diagnóstico e use **Atualizar portas**. Selecione a porta correspondente à placa. Confira a identificação física antes de confirmar a gravação. Uma porta COM, sozinha, não comprova o modelo.
3. Clique em **Gravar na placa** somente quando quiser substituir o firmware. Aguarde o resultado. Se houver erro, leia o registro e confira o modelo, o cabo e a porta antes de tentar de novo.
4. Em **Sensores e pinos**, atualize e conecte a mesma porta. Aguarde **Diagnóstico USB confirmado**. A confirmação exige três mensagens identificadas com contadores diferentes e próximos. Os campos de sensores permanecem vazios. O diagnóstico não gera leituras fictícias.

O retorno confirma a transmissão da placa para o PC. Ele não comprova torque, sentido, ângulo real, fins de curso, resposta a comandos ou parada de emergência. Para a próxima etapa, registre o modelo da placa, motor, driver, fonte, relação de transmissão, sensores, limites mecânicos e esquema elétrico. Uma referência de software não substitui a conferência do zero físico.

## 5. Projetos para estudar no GitHub

| Projeto | O que observar |
|---|---|
| [AoXAntennaTestRig](https://github.com/jakkra/AoXAntennaTestRig) | Como relacionar movimento, aquisição de dados e relatórios de uma bancada de antenas controlada por Python. |
| [EU1KY/rotator](https://github.com/EU1KY/rotator) | Como um rotor de antenas leves combina ESP32, motor de passo e interface web. |
| [K3NG Rotator Controller](https://github.com/k3ng/k3ng_rotator_controller) | Como separar a interface do computador e o controle de azimute e elevação por protocolos de rotor. |

São referências de estudo. A compatibilidade com a mecânica e o protocolo SAGA precisa ser verificada antes de qualquer integração. Consulte também os comandos oficiais [compile](https://docs.arduino.cc/arduino-cli/commands-reference/arduino-cli_compile/) e [upload](https://docs.arduino.cc/arduino-cli/commands-reference/arduino-cli_upload/).
