# SAGA 15.2 · Lote 6.5

Sistema de Análise de Ganho de Antenas. A edição Python reúne o Plotter, o editor vetorial, a comunicação com LiteVNA, a automação de torres e as análises de ganho e radiação.

## Como abrir

- Para examinar arquivos localmente, abra SAGA-Portatil-6.5.html no navegador. A versão portátil não acessa instrumentos.
- Para o programa completo, use Python 3.10 ou posterior com Tk e as dependências em requirements.txt. Abra ABRIR SAGA.cmd ou execute python -B iniciar_saga.py. Sem pyserial, o aplicativo permite trabalhar offline.
- Para os comandos da aba use F1 ou Ctrl+K. O Plotter aceita arquivos .sagaview da edição portátil e salva curvas RF nesse formato.
- GERAR EXE.cmd requer PyInstaller e dependências previamente disponíveis no Windows. O repositório não inclui um executável compilado.

## Validação

O lote passou em 160 testes com Python 3.12.16 no Windows. Os testes de inicialização sem serial e de janela abriram e encerraram as dez abas. Para repetir, use DIAGNOSTICO.cmd ou python -B diagnosticar_saga.py. Para conferir a janela use python -B iniciar_saga.py --verificar-janela. Para a edição portátil, use node verificar_portatil.cjs em ambiente com Node disponível.

O equipamento físico não foi testado. A calibração de reflexão SOL e a resposta direta com THRU não equivalem à calibração bidirecional de 12 termos. Guarde o registro.json e os arquivos NPZ originais antes de corrigir uma média. Confira o plano de referência, o campo distante, a polarização e os limites das torres antes do ensaio.

## Dados do laboratório

Mantenha projetos, aquisições, credenciais e perfis de calibração em pasta separada. O arquivo .gitignore protege as extensões usuais contra inclusão acidental. Revise cada contribuição antes de enviar.
