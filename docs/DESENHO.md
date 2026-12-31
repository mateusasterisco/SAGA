# SAGA 15.2 · Desenho vetorial

## Primeiro teste em um minuto

Abra **Desenho vetorial → Fractais…** e escolha **Gravata de Sierpinski**. Preencha os campos abaixo e clique em **Atualizar prévia**.

| Campo | Valor |
| --- | ---: |
| Largura total | 100 mm |
| Iterações | 4 |
| Recuo por lado | 0,25 mm |
| Abertura central | 2 mm |
| Refino da malha | 0 |

A prévia deve mostrar 402 triângulos e uma área de aproximadamente 1.196,022 mm². Desmarque **Arestas** para ver o preenchimento. Amplie com a roda do mouse e arraste para inspecionar um recorte. **Ajustar** centraliza a prévia. Clique em **Inserir no desenho** para criar uma camada editável. **Desfazer** reverte a inserção inteira.

Também é possível usar **Abrir…** com os dois exemplos do projeto.

- [Gravata de 100 mm](../exemplos/Gravata-100mm.svg) contém os dois braços do exemplo.
- [Triângulo de 729 faces](../exemplos/Triangulo-729.svg) usa seis iterações, recuo zero e refino zero. Nessa construção geométrica, as faces se tocam pelos vértices.

A gravata é um exemplo de geometria. A abertura central não cria automaticamente um terminal de alimentação. O recuo de cada lado dos furos deixa mais cobre entre os vazios, mas não especifica a largura mínima de uma trilha. Antes de fabricar, confira a continuidade, a largura das ligações, o substrato e a alimentação. A geometria por si só não determina frequência, impedância ou ganho.

## De uma imagem aos triângulos

1. Abra **Desenho vetorial → Vetorizar… → Escolher imagem…**. Use PNG, JPEG, BMP, TIFF ou WebP. Prefira um desenho de alto contraste, em vista perpendicular. Não inclua legendas ou cotas na silhueta.
2. Escolha **Contorno** e alterne **Original** para conferir a imagem. O limiar vai de 0 a 255. Por padrão, entram os pixels mais escuros que o limiar. Use **Vetorizar as partes claras** para inverter. Pixels com alfa menor que 128 ficam de fora.
3. Ajuste **Remover ruído** para filtrar pequenas ilhas. Reduza **Simplificar** para manter detalhes finos. Zero mantém a fronteira dos pixels na resolução de trabalho. Confira fendas e vazios antes de continuar.
4. Defina a largura em milímetros. No modo vetorial essa largura mede a silhueta, sem as margens. A proporção é mantida. No mosaico a largura mede a imagem inteira.
5. Escolha o resultado na tabela. Para começar, experimente **Malha** com uma subdivisão. A prévia informa a quantidade de faces, dimensões, área e nós. Para salvar as faces diretamente, use **Exportar malha…** e escolha a extensão desejada.

| Resultado | O que produz |
| --- | --- |
| Contorno | Caminhos fechados separados, incluindo as bordas dos vazios. |
| Cobre | Silhueta preenchida. Regiões com furos são decompostas em triângulos para manter os recortes. |
| Malha | Triangulação de Delaunay restrita ao contorno e aos furos. Cada subdivisão divide uma face em quatro e mantém a área. |
| Fractalizar | Retira o centro de cada triângulo em cada nível. Restam três triângulos menores por face e 75% da área anterior por etapa. Podem ocorrer contatos pontuais. |
| Mosaico colorido | Triângulos com cores amostradas da foto inteira, com transparência sobre branco. É uma representação visual. As cores não identificam regiões condutoras. |

Para uma foto, o mosaico aceita entre 10 e 5.000 pontos e concentra mais pontos nas variações de luminância. Se quiser uma antena em forma de silhueta, volte a **Malha** ou **Fractalizar** e confirme as margens.

## Escolha do modelo fractal

- **Triângulo de Sierpinski** gera 3 elevado ao número de iterações quando o recuo e o refino são zero. Por exemplo, 4 produz 81 faces, 6 produz 729 e 8 produz 6.561.
- **Gravata de Sierpinski** cria dois braços espelhados. A largura total inclui a abertura central.
- **Floco de Koch** gera saliências nas bordas. Admite até seis iterações.
- **Tapete de Sierpinski** repete os recortes quadrados. Admite até quatro iterações.

Os dois primeiros modelos permitem até nove iterações sem recuo e seis com recuo. Um recuo grande demais fecha os menores furos e é rejeitado. O refino da malha acrescenta triângulos sem acrescentar vazios.

## Processar uma seleção ou retomar um projeto

**Salvar** grava o desenho em SAGAVEC. Os fractais entram como caminhos editáveis. Para experimentar novos parâmetros de geração, volte a **Fractais…**. O controle **Arestas** na parte inferior do editor exibe as divisões internas dos triângulos preenchidos sem adicionar traços aos arquivos.

Selecione os itens desejados e abra **Malha e operações…**. Com o foco na área de desenho, Ctrl+A seleciona tudo que estiver visível e desbloqueado.

- **Faces atuais** preserva os triângulos preenchidos e as cores após editar, mover, girar ou reabrir o desenho. Exporte essa seleção diretamente. Cada face é contada uma vez, inclusive se houver sobreposição.
- **União** combina as áreas antes de recalcular a malha. Para recortar, **Diferença** subtrai as outras formas da primeira na ordem do documento.
- **Interseção** mantém a área comum. **Exclusão** alterna as áreas sobrepostas e recompõe furos de contornos aninhados.
- **Traço em área** aplica a largura do traço a caminhos abertos ou fechados com extremidades arredondadas. A tolerância controla a aproximação das curvas de Bézier.
- **Expandir / recuar** altera a fronteira em milímetros. Valores negativos recuam. Oculte a camada original depois da inserção se ela estiver preenchendo os vazios. A substituição é opcional e bloqueada para modelos paramétricos.

## Arquivos e limites

| Destino | Convenções |
| --- | --- |
| SVG | Desenho vetorial para intercâmbio, em mm. Preserve também o SAGAVEC para a edição no SAGA. |
| CSV | Uma linha por face, três pares X e Y em mm, área em mm² e cor. Origem no alto à esquerda, Y para baixo. Separador vírgula e decimal ponto. |
| OBJ | Faces planas, vértices coincidentes compartilhados, uma unidade por mm. Origem no canto inferior esquerdo, Y para cima e Z igual a zero. Sem materiais. Confira a escala no programa de destino. |

O editor aceita 10 mil objetos e 30 mil nós no total. Para uma malha maior, use **Exportar malha…** na prévia, até 100 mil faces. Acima disso, reduza iterações ou subdivisões. A imagem de entrada admite até 40 megapixels. O processamento utiliza o primeiro quadro, com até 1.536 pixels no maior lado. Imagens muito ruidosas podem exigir limpeza prévia.

## Código aberto e edição externa

O SAGA processa imagens localmente com [VTracer](https://github.com/visioncortex/vtracer) e usa [Shapely](https://github.com/shapely/shapely) com [GEOS](https://libgeos.org/) para a geometria plana e a [triangulação restrita](https://shapely.readthedocs.io/en/stable/reference/shapely.constrained_delaunay_triangles.html). As licenças estão em [licencas](../licencas/). O executável já inclui os componentes necessários. Ao usar os fontes, instale as dependências de requirements.txt com suporte a GEOS 3.10 ou posterior.

O botão **Inkscape…** abre uma cópia com um nome SVG novo no [Inkscape](https://gitlab.com/inkscape/inkscape) instalado. As edições externas não são sincronizadas. Para voltar, exporte um SVG simples com caminhos individuais e cores sólidas e use **Abrir…**. Textos, máscaras, estilos complexos, caminhos compostos e recursos externos podem exigir conversão. Confira as medidas e os furos após o retorno.

[Graphite](https://github.com/GraphiteEditor/Graphite) e [SVG-Edit](https://github.com/SVG-Edit/svgedit) são outros editores abertos avaliados para esse fluxo. O SAGA não incorpora esses dois editores nem todas as funções do Inkscape.
