# Histórico do SAGA 15.2

## Lote 6.7

- O [editor vetorial](docs/DESENHO.md) converte imagens em formas, gera fractais e permite combinar, recortar e exportar malhas em CSV ou OBJ.
- A prévia permite conferir a seleção e abrir uma cópia SVG no Inkscape. Os [exemplos](exemplos/) incluem uma gravata de 100 mm e um triângulo com 729 faces.
- A edição portátil permanece no lote 6.5. O firmware de diagnóstico segue o protocolo do lote 6.6.

### Revisão do repositório

- O código do aplicativo fica em `desktop/`, com as regressões em `desktop/tests/`. A edição portátil, os guias e as ferramentas de distribuição têm pastas próprias.
- Os atalhos do Windows usam o ambiente local `.venv` quando disponível e passam a ação correta ao detectar o Python.
- A abertura offline continua quando uma instalação do Arduino CLI está em uma pasta sem permissão de leitura.
- O gerador de fontes reúne os arquivos do projeto sem copiar os diretórios de compilação, o ambiente Python ou os dados da bancada.

## Lote 6.6

O [painel ESP32](docs/ESP32.md) acrescentou o simulador das torres A e B, a geração de um sketch de diagnóstico USB e a integração opcional com Arduino CLI. O sketch de diagnóstico mantém os motores desativados.

## Lote 6.5

Base anterior da edição desktop com Plotter, aquisição LiteVNA e análise de ganho. A [edição portátil](portatil/) permite abrir arquivos localmente e trocar sessões `.sagaview` com o Plotter.
