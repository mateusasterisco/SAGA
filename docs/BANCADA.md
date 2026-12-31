# Primeira medição com o ESP32

Abra **Torres → Configurar bancada**. O mesmo botão fica em **ESP32 e firmware**. O [diagnóstico USB anterior](ESP32.md) continua disponível para testar a comunicação. Para medir e controlar as torres, use o firmware gerado pelo configurador. Gravar qualquer um deles substitui o programa da placa.

## Teste sem placa

1. Em **Motores**, escolha **Exemplo virtual**. O SAGA abre o **Monitor** com dados simulados, sem usar USB nem alterar seu perfil.
2. Clique em **Definir zero A e B**. No **Alvo em °** da torre A, digite `90` e clique em **Mover A**. No exemplo, A chega a 90° e B permanece em 0°. Os alvos são absolutos.
3. Clique em **PARAR** e confira a perda da referência. Use **Desconectar → Exportar CSV…** antes da próxima sessão. O arquivo identifica a origem das últimas 10.000 amostras.

## Prepare o perfil do laboratório

Comece com **Padrão** e mantenha os motores desligados. Em **Sensores**, escolha a entrada de cada torre e o GPIO. Se necessário, selecione o par de acelerômetros. **Usar pinagem SAGA_Torre…** recupera uma configuração antiga que exige conferência física.

Use **Validar → Salvar…** para guardar o perfil JSON. Em **Monitor → Simular perfil**, teste suas escolhas. Desconecte antes de editar.

## Instale o compilador uma vez no Windows

Baixe o [Arduino CLI para Windows de 64 bits](https://docs.arduino.cc/arduino-cli/installation/). Extraia o executável e abra o PowerShell nessa pasta. Com internet, [instale o núcleo](https://arduino.github.io/arduino-cli/latest/commands/arduino-cli_core_install/) usando o [índice estável da Espressif](https://docs.espressif.com/projects/arduino-esp32/en/latest/installing.html).

```powershell
$indice = 'https://espressif.github.io/arduino-esp32/package_esp32_index.json'
.\arduino-cli.exe core update-index --additional-urls $indice
.\arduino-cli.exe core install esp32:esp32 --additional-urls $indice
.\arduino-cli.exe core list
```

Confira se aparece `esp32:esp32`. Em **Firmware → Localizar CLI…**, selecione `arduino-cli.exe`. Escolha a placa e use **Verificar sem placa**. Para guardar o código, use **Exportar .ino…**.

## Meça pela USB

1. Confira o [mapa de pinos e as proteções elétricas](PERFIL-ESP32.md) com o responsável pelo laboratório. Use ESP32-WROOM clássico sem PSRAM, sinais de 3,3 V e potência dos motores isolada. Os [GPIO 34 e 35](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/peripherals/gpio.html) não possuem resistores internos de polarização.
2. Encerre outras conexões. Em **Firmware → Listar portas**, confira a porta USB, escolha **Gravar na placa…** e confirme a substituição. Em **Monitor → Conectar USB…**, confira o perfil e as leituras.
3. Anote dois valores brutos distintos e as referências conhecidas. Desconecte, preencha **Sensores → Calibração por dois pontos** e clique em **Aplicar**. Salve, verifique e grave novamente. Confira um terceiro padrão e registre a unidade e o erro junto ao CSV.

## Antes do primeiro movimento físico

**PARAR depende da comunicação. Mantenha um corte físico independente.** Siga o [procedimento de ensaio](PERFIL-ESP32.md#movimento-e-protocolo). Mantenha a potência dos motores isolada durante a configuração e os testes elétricos.

Em **Motores**, marque **Incluir acionamento das duas torres no firmware**. Ajuste os passos, micropassos, redução e limites dentro do curso real, com margem. O máximo configurável é ±180° e a frequência vai de 1 a 500 pulsos/s. Valide, simule, salve e grave o perfil atualizado.

Teste os quatro fins de curso normalmente fechados, a inibição dos drivers e os sinais STEP, DIR e nENABLE antes de liberar potência. Comece com um pequeno deslocamento sem carga, em baixa velocidade e sob supervisão.

**Definir zero A e B** assume que ambas as torres já estão fisicamente no zero. O ângulo exibido é estimado. A referência expira após 30 s parado. Perder o sinal de controle por 750 ms em movimento interrompe as saídas. Após uma parada, falha ou expiração, confira e restabeleça o zero físico antes de confirmar novamente.
