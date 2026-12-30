# laudo — Guia do usuário

Tudo o que dá para fazer com o laudo, da estrutura da pasta a cada filtro disponível nos modelos.

- [Como funciona](#como-funciona)
- [Pasta do projeto](#pasta-do-projeto)
- [Janela principal](#janela-principal)
- [Editor de imagens](#editor-de-imagens)
- [Escrevendo o texto](#escrevendo-o-texto)
- [Variáveis](#variáveis)
- [Fotos](#fotos)
- [Numeração automática](#numeração-automática)
- [Scripts](#scripts)
- [Modelos](#modelos)
- [Filtros](#filtros)
- [Funções](#funções)
- [Solução de problemas](#solução-de-problemas)

---

## Como funciona

1. O laudo lê a pasta do laudo: variáveis, textos `.md`, legendas e fotos.
2. Preenche um modelo do Word (`template.docx`) com esse conteúdo.
3. Numera as fotos e as referências (`Foto 1`, `Foto 2`…).
4. Salva o `laudo.docx`, ou o `laudo.pdf` (o PDF precisa do LibreOffice). O nome do arquivo pode ser mudado nas [Configurações](#configurações).

## Pasta do projeto

Enquanto você trabalha nele, o laudo é uma **pasta comum**. Para guardá-lo ou enviá-lo, você o compacta num único arquivo `.lau`.

```
meu_caso/
├── fotos/               # fotos; subpastas viram grupos
│   ├── porta.jpg
│   └── local/
│       └── sala.jpg
├── laudo.docx           # documento gerado
└── .laudo/              # pasta oculta: tudo o que é editado pela janela
    ├── template.docx    # modelo do Word (veja "Modelos")
    ├── tabelas.docx     # (opcional) tabelas prontas, inseridas com table(nome)
    ├── variaveis.json   # variáveis: nome, tipo e valor
    ├── laudo.md         # um ou mais textos .md
    ├── dados.json       # (opcional) dados estruturados
    ├── importar.py      # (opcional) scripts em Python, executados quando você quiser
    └── interno/         # legendas das fotos, modelo escolhido e outros dados do programa
```

- À vista ficam só as fotos, os documentos gerados e o que você mesmo puser na pasta (planilhas, documentos `.docx` inseridos com `subdoc` etc.).
- **Não apague a pasta `.laudo/`**: o laudo está nela. Para vê-la, mostre os arquivos ocultos no gerenciador de arquivos (Ctrl+H em muitos deles no Linux).
- Todo `.md` e `.json` que estiver direto em `.laudo/` faz parte do laudo. Você pode editar os arquivos em outros programas: as alterações nos textos, nas variáveis e nos scripts aparecem na janela. Um `.md` ou `template.docx` fora dela não é usado.
- **Template** e **Tabelas** abrem os próprios arquivos do laudo no Word/LibreOffice. Para começar com um template pronto, use **Laudo → Importar template…**.
- As cópias reduzidas das fotos são temporárias: o laudo as refaz quando precisa e as apaga ao terminar.

### Fechar o laudo e abrir para edição

O arquivo **`.lau`** serve para guardar ou enviar o laudo: é um arquivo só, com **tudo** o que está na pasta, inclusive documentos gerados e arquivos de outros programas. Só ficam de fora os ambientes virtuais do Python (`.venv`), que o uv recria. Ele não é editado diretamente; para trabalhar no laudo, é preciso descompactá-lo.

- **Arquivo → Fechar laudo (compactar em .lau)** guarda a pasta aberta num `.lau` com o mesmo nome, ao lado dela, e volta à tela inicial: a pasta `caso` vira `caso.lau`.
- **Arquivo → Abrir .lau para edição…** (ou dois cliques no `.lau`) faz o contrário: `caso.lau` vira a pasta `caso`, que é aberta na janela. O laudo confirma antes.

Nos dois casos, o conteúdo é conferido, e só então a versão anterior vai para a lixeira. Se não houver lixeira (como em algumas pastas de rede), o laudo pergunta antes de apagar.

- Para sair do laudo **sem** compactar, use **Arquivo → Voltar à tela inicial** (Ctrl+W), abra outro ou feche a janela: a pasta continua lá, e você a reabre em **Arquivo → Abrir laudo…**.
- Se houver outros arquivos `.lau` dentro da pasta, tire-os de lá antes de compactar.
- Se já houver outro laudo ou arquivos que se misturariam com os dele no destino, nada é feito, e a janela diz o que está no caminho.
- Antes de compactar, feche o template e as tabelas no Word/LibreOffice e encerre o agente de IA.
- O `.lau` é um zip comum com outra extensão. Se você mesmo o montar, deixe os arquivos na raiz, numa pasta `context/` ou todos numa única pasta.

### Laudos de versões anteriores

- **Arquivo `.lau`**: antes ele era editado diretamente. Agora, abra-o para edição como descrito acima. Se ele usava uma pasta `fotos/` ao lado, as fotos são copiadas para a pasta do laudo e as originais continuam lá, porque outro `.lau` pode usá-las. Os `.docx` usados com `subdoc` ficavam fora do `.lau`: a janela lista os que encontrar, para você copiar os necessários. O que tiver ficado numa pasta `.laudo/` ao lado dele também é aproveitado.
- **Pasta com arquivos soltos** (ou em `context/`, com as legendas em `.laudo/pics.sqlite`): abra-a em **Arquivo → Abrir laudo…** e confirme a conversão. O laudo continua na mesma pasta, e o original do que mudou de formato (como o `context.txt` e o `pics.sqlite`) é guardado em `.laudo/interno/antigo/`.
- **Pasta com os textos, o template e uma subpasta `laudo/` à vista**: ao ser aberta, os arquivos são levados para a pasta oculta `.laudo/`, sem perguntar, e a janela avisa. As fotos, os documentos gerados e os `.docx` de `subdoc` ficam onde estão. O `preprocess.py`, que rodava antes de gerar o laudo, passa a ser um [script](#scripts) como os outros: só roda quando você o executa, e, se lê ou grava os arquivos do laudo, precisa usar `.laudo/` nos caminhos (ex.: `.laudo/variaveis.json`).

As versões anteriores não reconhecem a pasta do laudo, mas abrem o `.lau` (a partir da versão que criou esse formato). Elas ignoram os scripts.

## Janela principal

Abra a pasta de um laudo em **Arquivo → Abrir laudo…** (Ctrl+O). Para um arquivo `.lau`, use **Arquivo → Abrir .lau para edição…** ou dois cliques nele (no Linux, depois de [associar os arquivos ao programa](install.md#menu-do-sistema-e-arquivos-lau)): ele é [descompactado](#fechar-o-laudo-e-abrir-para-edição) numa pasta. **Arquivo → Abrir recentes** tem os últimos 10 laudos, também mostrados na tela inicial (**Limpar lista** esvazia a lista, sem apagar nenhum laudo).

Para começar um laudo, use **Arquivo → Novo laudo…** (Ctrl+Shift+N) e digite o nome da pasta dele, ou **Arquivo → Novo a partir de modelo…** para começar com os textos, as variáveis e o template de um dos [modelos compartilhados](#modelos-compartilhados). Para usar uma pasta que já existe (com uma `fotos/` pronta, por exemplo), indique o nome dela.

O comando `laudo` dentro da pasta de um laudo o abre. Numa pasta sem laudo, a janela oferece criar um dentro dela, **em branco** ou **a partir de modelo**, e pede o nome da subpasta; o que já está na pasta não é alterado. O mesmo acontece ao abrir uma pasta sem laudo em **Arquivo → Abrir laudo…**. A pergunta não aparece na sua pasta pessoal, em que o programa começa quando é aberto pelo menu do sistema.

A janela é um editor da pasta do laudo:

- **À esquerda**, **Variáveis** e, abaixo de **TEXTOS**, cada texto (e arquivo `.json`, se houver). Os botões embaixo da lista (ou o clique com o botão direito) criam (**+**, Ctrl+N), excluem (lixeira, Del — uma cópia do texto vai para a lixeira) e renomeiam (lápis, F2 ou dois cliques) os textos. Os [scripts](#scripts), se houver, aparecem no fim da lista, abaixo de **SCRIPTS**.
- **No centro**, o item selecionado:
  - **Variáveis** é um formulário com dois modos, trocados no alto à direita: **Preencher** mostra só os valores, e **Editar** permite adicionar, renomear e remover variáveis e mudar o **tipo** e a descrição (veja [Variáveis](#variáveis)). Nomes inválidos ou repetidos e valores que não combinam com o tipo ficam em vermelho; passe o mouse para ver o motivo.
  - Um texto abre no editor, com cores para títulos, listas, `{{ variáveis }}`, `image(...)`, `table(...)`, `[[seções]]` e `${referências}`. Acima do editor aparece como inserir o texto no modelo (ex.: `{{p exame_local|markdown }}`).
  - Clique com o botão direito no texto para inserir, no ponto clicado:

    | Menu | Insere |
    |---|---|
    | **Inserir imagem** | `image(nome)`. As fotos aparecem separadas por grupo (subpasta de `fotos/`), com a legenda |
    | **Inserir grupo de imagens** | `image_group(grupo, colunas)`. Pergunta o número de colunas |
    | **Inserir tabela** | `table(título)`, com os títulos das tabelas do `tabelas.docx` |
    | **Citar foto** | `${nome}`, que vira "3" em "Foto 3" (veja [Numeração automática](#numeração-automática)) |
    | **Inserir variável** | `{{ nome }}`, com as variáveis do laudo (inclusive as ainda não salvas) |
    | **Formatação** | título 1/2/3, texto normal, negrito, itálico, item de lista e seção `[[nome]]` |

    `image`, `image_group`, `table` e seções precisam ficar sozinhos na linha: se a linha clicada tiver texto, eles entram na linha de baixo.
  - Um script abre num editor de código, com cores e números de linha. Tab e Shift+Tab mudam o recuo das linhas selecionadas, e **Executar** (Shift+F5) o roda.
- **Embaixo**, uma barra com avisos curtos (como "Salvo") e o caminho do laudo aberto.

**Ctrl+S** salva todos os arquivos alterados. Itens alterados aparecem com `*` na lista e no título da janela, e o laudo pergunta antes de fechar ou abrir outro laudo.

A lista acompanha a pasta: textos criados, apagados ou alterados nela por outro programa aparecem (ou são recarregados) sozinhos. Se um arquivo com alterações não salvas mudar fora do laudo, a barra de status avisa, e salvar grava a versão do editor.

Barra de ferramentas (também no menu **Laudo**). Numa janela estreita, os botões que não cabem ficam na seta do fim da barra:

| Botão | O que faz |
|---|---|
| **Salvar** | grava os arquivos alterados (Ctrl+S) |
| **Gerar laudo** (F5) | salva e cria o `laudo.docx` na pasta (o nome pode ser mudado nas [Configurações](#configurações)). Marque **PDF** para criar o `laudo.pdf`. Marque **Pós-edição** para manter as marcações `${...}` sem numerar (veja [Pós-edição](#pós-edição)) |
| **Referências** (F6; no menu, **Substituir referências**) | numera as referências `${...}` de um documento gerado com pós-edição. Uma janela pergunta o arquivo e o destino (veja [Pós-edição](#pós-edição)) |
| **Imagens** | abre o [editor de imagens](#editor-de-imagens): legendas, nomes e grupos das fotos |
| **Contexto** | salva e mostra **tudo** o que está disponível para o modelo (variáveis, textos, fotos). Útil para descobrir o nome exato de uma variável |
| **Template** (no menu, **Editar template**) | abre no Word/LibreOffice o `template.docx` usado pelo laudo, na mesma ordem do **Gerar laudo** (veja [Qual modelo é usado](#qual-modelo-é-usado)). Se for o template de um modelo compartilhado, a barra de status avisa: as alterações valem para todos os laudos que usam aquele modelo. Se não houver nenhum template, a janela oferece **Importar…** (escolher um `.docx` pronto) ou **Criar em branco**, e em seguida o abre |
| **Tabelas** (no menu, **Editar tabelas**) | abre no Word/LibreOffice o `tabelas.docx` do laudo (veja [Tabelas prontas](#tabelas-prontas)). Se ele não existir, o laudo pergunta e cria um novo com os estilos do template |
| **Scripts** | lista os [scripts](#scripts) do laudo: clique em um para executá-lo. Ali também fica **Novo script…** |
| **Agente de IA** (Ctrl+Shift+I) | abre, num painel da própria janela, o Claude Code, opencode ou Antigravity, já instruído a editar os textos e as legendas das fotos sem mexer nas marcações do laudo (veja [Edição com IA](#edição-com-ia)) |

No menu **Laudo**, **Importar template…** copia um `.docx` do computador para dentro do laudo, como o template dele. Se o laudo já tiver um, a janela pergunta antes de substituí-lo. O arquivo original não é alterado, e a partir daí o template do laudo vale no lugar do modelo compartilhado. Se o template atual estiver aberto no Word/LibreOffice, feche-o antes.

No menu **Arquivo**, **Fechar laudo (compactar em .lau)** guarda o laudo num arquivo, e **Voltar à tela inicial** (Ctrl+W) sai dele sem compactar (veja [Fechar o laudo e abrir para edição](#fechar-o-laudo-e-abrir-para-edição)). As duas perguntam antes se há alterações não salvas. **Mostrar no gerenciador de arquivos** abre a pasta do laudo. Ali também fica **Salvar como modelo…** (veja [Modelos compartilhados](#modelos-compartilhados)).

No menu **Configurações → Preferências…** (Ctrl+,) ficam a pasta de modelos, o nome do arquivo gerado, a fonte do editor de textos e a ferramenta de IA (veja [Configurações](#configurações)).

As fotos são reduzidas sozinhas ao gerar o laudo, sem alterar os originais.

A janela usa a aparência e as cores do sistema operacional, inclusive se elas mudarem com o laudo aberto.

**Ajuda → Guia do usuário** (tecla F1) abre este guia no navegador.

**Ajuda → Verificar atualizações…** consulta no GitHub se há uma versão nova e, se houver, mostra o comando para instalá-la. O laudo não se atualiza sozinho nem faz essa consulta por conta própria (veja [Atualizando](https://github.com/renatormc/python-laudo/blob/main/docs/install.md#atualizando)). Nenhum dado dos laudos é enviado.

As tarefas rodam em segundo plano, e o resultado aparece numa janela. Depois de gerar um laudo, ela tem os botões **Abrir** e **Abrir pasta**. Se algo falhar, a janela mostra o erro e os detalhes.

## Editor de imagens

Aberto pelo botão **Imagens**. Mostra as fotos do laudo para escrever legendas, renomear, organizar em grupos, adicionar e excluir.

### Legendas

- Cada foto tem um campo de legenda e um **rótulo** (`Foto`, `Figura`, `Imagem`… ou qualquer texto digitado). O padrão é `Foto`. O rótulo define a numeração: fotos com rótulo `Figura` são numeradas à parte, como `Figura 1`, `Figura 2`.
- Os botões de grupo, no alto, mostram só as fotos de um grupo. A caixa de busca filtra pelo nome do arquivo ou pela legenda, dentro do grupo escolhido.
- Clique numa foto para vê-la grande e percorrer as demais. Ali, **Enter** guarda a legenda, copia o texto para a área de transferência e passa para a próxima foto.
- Clique em **Salvar legendas** para gravá-las. Fechar sem salvar descarta as legendas alteradas.

### Renomear e organizar

Selecione as fotos pela caixinha acima da legenda, com **Ctrl+clique** na foto, com **Shift+clique** (de uma até a outra) ou com **Selecionar todas** (as que estão sendo mostradas). Depois:

- **Renomear…** (F2) renomeia as selecionadas. Escreva o novo nome com `{n}` para o número, `{nome}` para o nome atual e `{grupo}` para o grupo: `sala_{n}` gera `sala_01`, `sala_02`… Dá para escolher o número inicial e a quantidade de dígitos, trocar um trecho do nome atual e corrigir qualquer nome direto na lista. Nomes inválidos ou repetidos aparecem em vermelho.
- **Mover para** leva as selecionadas para outro grupo, para um **Novo grupo…** ou para fora dos grupos.
- **Grupo** cria um grupo, ou renomeia e exclui o que está sendo mostrado. Só um grupo vazio pode ser excluído. Um nome como `casa/quarto` cria um grupo dentro de outro.
- **Desfazer** volta a última dessas operações, uma de cada vez, enquanto o editor está aberto.
- **Adicionar…** copia fotos de qualquer pasta para o laudo, no grupo que está sendo mostrado. Caracteres que o laudo não aceita no nome, como parênteses, viram `_`, e um nome repetido ganha um número (`sala_2`).
- **Excluir** manda as selecionadas para a lixeira. As citações nos textos não são apagadas. **Desfazer** não traz de volta uma foto excluída, nem as operações anteriores a ela: recupere a foto na lixeira.

Diferente das legendas, essas operações mudam as fotos **na hora**. O laudo atualiza junto a legenda e as citações nos textos: `image(sala)`, `${sala}`, `${Foto|sala}` e, ao renomear um grupo, `image_group(local, 2)`. O que **não** muda sozinho:

- nomes de fotos e grupos escritos no `template.docx` (ex.: `pics.group("anexo")`) ou em comandos `{% ... %}` e `{{ ... }}` dos textos;
- ao **mover** uma foto, os textos ficam como estão: ela sai do `image_group` do grupo antigo e entra no do novo.

## Escrevendo o texto

Cada texto vira uma variável com o nome dele (espaços viram `_`). Na pasta, os textos são arquivos `.md`; na janela eles aparecem só pelo nome, sem a extensão, e você também não precisa digitá-la ao criar ou renomear.

| Texto | Variável |
|---|---|
| `laudo` | `laudo` |
| `exame local` | `exame_local` |

No modelo, insira o texto com `{{p laudo|markdown }}`.

### Formatação suportada

| Você escreve | Resultado |
|---|---|
| `# Título` | título de nível 1 (também `##` e `###`) |
| `**texto**` | **negrito** |
| `*texto*` | *itálico* |
| `- item` | item de lista com marcador |
| linha em branco | ignorada (cada linha é um parágrafo) |

Os títulos usam os estilos de título do modelo, então a numeração e as fontes vêm do modelo.

### Seções dentro de um arquivo

Um único `.md` pode alimentar várias variáveis. Comece cada parte com `[[nome]]`:

```
[[historico]]
Texto do histórico…

[[conclusao]]
Texto da conclusão…
```

Isso cria as variáveis `historico` e `conclusao` (nesse caso, a variável com o nome do arquivo **não** é criada).

### Variáveis dentro do texto

Escreva `{{ variavel }}` para usar qualquer variável do laudo ou de um arquivo `.json`:

```
Os exames foram iniciados às {{ inicio_pericia }}.
```

Dentro dos arquivos `.md` você pode usar os filtros nativos do Jinja (`{{ nome|upper }}`), mas **não** os [filtros](#filtros) do laudo. Esses só funcionam no modelo.

## Variáveis

### Variáveis

Preencha-as na janela, no item **Variáveis**, que abre no modo **Preencher**, só com os valores. No modo **Editar**, **Adicionar variável** cria uma linha com o nome, o tipo e o valor:

| Tipo | O que digitar | No modelo |
|---|---|---|
| **Texto** | qualquer texto numa linha (também códigos, como `007`) | `{{ requisitante }}` |
| **Texto longo** | texto com várias linhas | `{{ historico }}` |
| **Número inteiro** | `2` | `{{ cols }}`, `{% if cols > 1 %}` |
| **Número decimal** | `10,5` (vírgula para os decimais) | `{{ valor\|moeda_extenso }}` |
| **Sim/Não** | escolha na lista | `{% if urgente %}…{% endif %}` |
| **Data** | `15/10/2026` | `{{ data_pericia\|data_mes_extenso }}` |
| **Lista** | um item por linha | `{% for p in peritos %}{{ p }}{% endfor %}`, ou `{{ peritos }}` → `Ana, Rui` |
| **JSON** | dados estruturados, ex.: `{"nome": "Ana"}` | `{{ pessoa.nome }}` |

- Dá para trocar o tipo depois, no modo **Editar**: o que já foi digitado é aproveitado (um texto separado por vírgulas vira uma lista, por exemplo).
- Números e datas podem ficar vazios, para preencher depois.
- No modo **Editar**, o botão de nota da linha guarda uma descrição da variável, mostrada acima dela nos dois modos.
- Um número decimal escrito direto no modelo sai com ponto (`10.5`). Para sair com vírgula: `{{ valor|string|replace(".", ",") }}`.
- Uma **Data** chega ao modelo como texto no formato `dd/mm/aaaa`; veja em [Filtros](#filtros) os que precisam de `|datetime`.

As variáveis ficam no `variaveis.json`, na pasta `.laudo/` do laudo:

```json
{
  "requisitante": {"tipo": "texto", "valor": "Delegacia de Anápolis"},
  "cols": {"tipo": "inteiro", "valor": 2, "descricao": "colunas das fotos"}
}
```

Os tipos no arquivo são `texto`, `texto_longo`, `inteiro`, `decimal`, `logico`, `data`, `lista` e `json`. Se outro programa gerar o arquivo, pode usar a forma curta, `{"cols": 2}`: o laudo deduz o tipo pelo valor.

**Laudos com `context.txt`** (`nome = valor`, usado antes) continuam abrindo. Ao salvar qualquer coisa, ele é convertido para o `variaveis.json`: todas as variáveis entram como **Texto** (troque o tipo no modo **Editar** se quiser), o comentário logo acima de uma variável vira a descrição dela, e o arquivo original é guardado em `.laudo/interno/antigo/`.

### Arquivos `.json`

Também ficam na pasta `.laudo/` e podem ser editados na janela: para criar um, clique em **+** e digite o nome com a extensão (ex.: `pessoas.json`). Cada arquivo `.json` vira uma variável com o nome do arquivo. Com o `pessoas.json`:

```json
[{"nome": "João", "gender": "M"}, {"nome": "Maria", "gender": "F"}]
```

você pode escrever `{% for p in pessoas %}{{ p.nome }}{% endfor %}` no modelo.

## Fotos

Coloque as imagens (`.jpg`, `.jpeg`, `.png`, `.tif`, `.tiff`, `.webp`) no laudo com **Adicionar…**, no [editor de imagens](#editor-de-imagens). Elas ficam na pasta `fotos/` do laudo; você também pode copiá-las direto para lá. Subpastas viram **grupos**: as fotos de `fotos/local/` pertencem ao grupo `local`.

O **nome** de uma foto é o nome do arquivo sem a extensão: `fotos/local/sala.jpg` → `sala`. Os nomes precisam ser únicos, mesmo entre subpastas diferentes.

Fotos grandes são inseridas como cópias reduzidas (no máximo 450 px). Os originais nunca são alterados.

### No texto (`.md`)

| Você escreve | Resultado |
|---|---|
| `image(sala)` | a foto `sala` com a legenda |
| `image_group(local, 2)` | todas as fotos do grupo `local`, 2 por linha (qualquer número de colunas funciona) |
| `image_group(local, cols)` | número de colunas vindo de uma variável |
| `table(Valores)` | a tabela de título `Valores` do `tabelas.docx` (veja [Tabelas prontas](#tabelas-prontas)) |

Escreva esses comandos **sozinhos na linha**. Caso contrário, a geração para e mostra a linha a corrigir.

### No modelo

A variável `pics` dá acesso a todas as fotos:

| Expressão | Resultado |
|---|---|
| `pics.all()` | lista com todas as fotos |
| `pics.group("local")` | fotos de um grupo (lista vazia se não houver) |
| `pics.get("sala")` | uma foto, ou nada se ela não existir |
| `pics.require("sala")` / `pics.require_group("local")` | o mesmo, mas para com um erro claro se faltar |
| `{% if pics %}` | verdadeiro quando há pelo menos uma foto |

Cada foto tem: `refname` (nome), `caption` (legenda), `group` (grupo), `label` (rótulo definido no editor de imagens; padrão `"Foto"`), `path` (arquivo original), `reduced` (cópia usada no documento) e `thumb` (miniatura).

Para inserir uma grade de fotos diretamente no modelo:

```
{{p subdoc("image_group", pics=pics.group("anexo"), cols=2) }}
```

O `image_group` também aceita `image_width=<mm>` para forçar a largura de todas as fotos.

Para esconder uma foto de uma lista, comece o nome dela com `_` e use a função `filter_dashes`: `filter_dashes(pics.all(), "refname")`.

## Tabelas prontas

O texto do laudo é escrito em markdown, mas markdown não é bom para tabelas: não dá para mesclar células, escolher larguras de coluna, pintar o cabeçalho, alinhar números à direita ou pôr uma foto dentro de uma célula. E muitas vezes a tabela já existe pronta: veio de uma planilha, de outro laudo ou de um relatório de ferramenta forense, e é mais fácil colar no Word e ajustar lá do que reescrever.

Para esses casos, monte as tabelas direto no Word, do jeito que devem aparecer no laudo, e deixe o resto do texto no `.md`. O laudo copia cada tabela tal como está, com toda a formatação, para o ponto do texto onde você indicar. Assim você usa o Word para o que ele faz melhor (tabelas) e continua escrevendo o texto em markdown.

Todas as tabelas ficam num único arquivo, `tabelas.docx`, na pasta `.laudo/` do laudo, e cada uma é identificada pelo seu **título**:

Na janela, o botão **Tabelas** abre o `tabelas.docx`. Se ele ainda não existir, o laudo cria um a partir do template do laudo (o mesmo usado pelo **Gerar laudo**): o arquivo novo traz os estilos, a numeração e a configuração de página do template, mas não o conteúdo nem o cabeçalho e o rodapé. Assim, as tabelas montadas nele usam os mesmos estilos do laudo final. O arquivo novo vem com uma tabela de exemplo de título `Exemplo`, que pode ser apagada. Sem template, ele é criado em branco.

1. No `tabelas.docx`, clique com o botão direito na tabela → **Propriedades da Tabela** → aba **Texto Alt** → preencha o **Título** (por exemplo, `Valores`).
2. No texto (`.md`), escreva `table(Valores)` **sozinho na linha**, como no `image(...)`. No modelo, use `{{p table("Valores") }}`, também sozinho no parágrafo.

```
Os valores apurados estão na tabela abaixo.

table(Valores)
```

`tabela(...)` funciona igual a `table(...)`, nos `.md` e no modelo.

A tabela é copiada com a formatação (estilo, bordas, cores, células mescladas, imagens dentro das células). O resto do `tabelas.docx` é ignorado, então ele pode ter textos e tabelas sem título à vontade.

### Exemplo completo

Um `tabelas.docx` pode guardar várias tabelas, com anotações para você mesmo entre elas:

```
tabelas.docx
┌─────────────────────────────────────────────┐
│ Valores apurados (rascunho — não vai p/ o   │  ← texto solto: ignorado
│ laudo)                                      │
│ ┌──────────────┬──────────┐                 │
│ │ Item         │ Valor    │                 │  ← Título (Texto Alt): Valores
│ │ Notebook     │ R$ 3.000 │                 │
│ └──────────────┴──────────┘                 │
│ ┌──────────────┬──────────┐                 │
│ │ Nome         │ Função   │                 │  ← Título (Texto Alt): Pessoas
│ │ Fulano       │ Perito   │                 │
│ └──────────────┴──────────┘                 │
│ ┌──────────────┐                            │
│ │ ...          │                            │  ← sem título: ignorada
│ └──────────────┘                            │
└─────────────────────────────────────────────┘
```

E no `.md`, com a legenda numerada logo acima de cada tabela:

```
Os bens apreendidos e seus valores estão listados na tabela ${valores}.

${Tabela|valores} Valores dos bens apreendidos

table(Valores)

As pessoas envolvidas constam na tabela ${pessoas}.

${Tabela|pessoas} Pessoas envolvidas

tabela(Pessoas)
```

→ "…listados na tabela 1", "Tabela 1 Valores dos bens apreendidos", a tabela, e assim por diante.

### Cuidados

- Maiúsculas/minúsculas e espaços extras no título não importam: `table(valores)` também encontra `Valores`.
- Dois títulos iguais no `tabelas.docx` param a geração com um erro.
- **Só a tabela é copiada**: uma legenda escrita no `tabelas.docx` acima ou abaixo da tabela não vai para o laudo. Escreva a legenda no `.md` (como no exemplo) ou dentro de uma célula da própria tabela.
- Para numerar a tabela, use `${Tabela|nome}` na legenda (veja [Numeração automática](#numeração-automática)). Isso funciona também dentro das células da tabela.
- **Variáveis não são substituídas** dentro do `tabelas.docx`: um `{{ cidade }}` numa célula aparece no laudo como `{{ cidade }}`. Para tabelas com variáveis ou com uma linha por item, monte a tabela no próprio modelo com `{%tr for … %}` (veja [Modelos](#modelos)).
- A tabela é inserida com uma linha em branco antes e outra depois, para não ficar colada no texto. No modelo, `{{p table("Valores", space=False) }}` insere a tabela sem essas linhas.
- O `tabelas.docx` pode ficar aberto no Word durante a geração (ele só é lido), mas salve-o antes de gerar, senão as últimas alterações não entram.

## Edição com IA

O laudo abre uma ferramenta de IA de linha de comando num terminal dentro da própria janela, como se você a tivesse aberto no terminal, mas já preparada para editar os textos do laudo: ela sabe quais arquivos pode mexer, quais fotos existem e quais marcações não pode alterar. A partir daí, você conversa com a IA normalmente, na interface da própria ferramenta (pedir revisão, reescrita, novos parágrafos etc.).

A ferramenta precisa estar instalada e com login feito:

| Ferramenta | Programa | Sessão aberta com |
|---|---|---|
| Claude Code (padrão) | `claude` | `claude --append-system-prompt {system} {prompt}` |
| opencode | `opencode` | `opencode --prompt {prompt}` |
| Antigravity CLI | `agy` | `agy --dangerously-skip-permissions -i {prompt}` (aprova automaticamente as ações da ferramenta) |

Na janela, clique em **Agente de IA** (Ctrl+Shift+I): os arquivos alterados são salvos e o agente abre no painel **Agente de IA**, à direita, na pasta do laudo, podendo editar todos os textos. Converse com ele ali mesmo. Conforme a IA altera os arquivos, os textos são recarregados no editor.

No topo do painel ficam a escolha do agente (a escolha é lembrada) e o botão **Iniciar**/**Encerrar**. O painel pode ser arrastado para baixo, solto como janela à parte ou fechado no **×** (o agente continua rodando; clique de novo em **Agente de IA** para mostrá-lo). No terminal do painel:

- tudo o que você digita vai para o agente, inclusive atalhos como Ctrl+S e F5;
- **Ctrl+V** (ou o botão do meio do mouse) cola; selecione com o mouse e use **Ctrl+Shift+C** (ou **Ctrl+C** com algo selecionado) para copiar; o botão direito também tem **Copiar** e **Colar**;
- **Shift+Enter** quebra a linha na mensagem;
- a roda do mouse e **Shift+PageUp**/**Shift+PageDown** rolam o histórico.

Ao fechar o laudo com o agente aberto, ele pergunta antes de encerrá-lo.

**O agente também comanda o editor.** A janela do laudo tem um servidor MCP (Model Context Protocol), só acessível neste computador e protegido por uma senha que muda a cada sessão, e o agente já é iniciado configurado para usá-lo: as ações abaixo aparecem para ele como ferramentas do servidor `laudo`. Assim, ele pode:

| Ferramenta | O que faz |
|---|---|
| `status` | vê quais textos existem, qual está aberto e o que tem alterações não salvas (textos e legendas) |
| `open` | abre um texto no editor (rolando até uma linha ou selecionando um trecho) ou abre o editor de imagens |
| `list_captions` | lista as fotos de `fotos/` com grupo, rótulo, legenda atual e arquivo |
| `set_captions` | altera a legenda (e, se pedido, o rótulo) de uma ou mais fotos |
| `list_scripts` | lê os [scripts](#scripts) em Python do laudo |
| `write_script`, `delete_script` | cria ou altera um script; manda um script para a lixeira |
| `run_script` | executa um script e vê o que ele escreveu ou o erro |
| `message` | mostra um aviso numa janela |
| `save` | salva as alterações não salvas (textos e legendas) |
| `generate` | gera o laudo (docx, PDF ou com pós-edição) e vê se deu erro |
| `compile` | numera as referências de um laudo gerado com pós-edição, sem perguntar nada: lê o `laudo.docx` e cria o `laudo-final.docx` (ou `.pdf`) |
| `context` | vê tudo o que o modelo recebe (variáveis, textos, fotos) |
| `check` | confere as marcações do laudo desde o início da sessão |

Basta pedir, por exemplo: "gere o laudo em PDF", "me mostre onde você alterou", "padronize as legendas das fotos" ou "veja as fotos e escreva as legendas". Também dá para pedir um script: "crie um script que leia a planilha aparelhos.xlsx e monte a variável aparelhos". Erros da geração pedida pelo agente voltam para ele, sem janela de erro. O servidor existe só enquanto a janela do laudo está aberta.

Como cada agente recebe o servidor:

- **Claude Code**: pela opção `--mcp-config`, com as ferramentas do `laudo` já autorizadas (as suas outras configurações de MCP continuam valendo);
- **opencode**: pela variável de ambiente `OPENCODE_CONFIG_CONTENT`, somada à sua configuração; ele pode pedir sua permissão para usar as ferramentas;
- **Antigravity CLI**: pelo arquivo `.agents/mcp_config.json` na pasta do laudo, criado ao iniciar o agente e apagado ao encerrá-lo (os outros servidores que você tiver nesse arquivo são mantidos);
- **comando personalizado** (`ai_command`): escreva `{mcp_config}` onde o programa espera o caminho de um arquivo `{"mcpServers": {"laudo": {"type": "http", "url": ...}}}`, ou `{mcp_url}` para o endereço do servidor.

**O que a IA programa só roda com a sua autorização.** Enquanto o agente está aberto, sempre que os scripts mudam, a janela mostra o código, em **Mostrar detalhes**, e pede autorização antes de executar.

**As marcações do laudo são protegidas.** A sessão começa com a IA lendo um arquivo de instruções, que diz para não alterar, durante toda a sessão:

- seções `[[nome]]`;
- as linhas `image(...)`, `image_group(...)`, `table(...)` e `tabela(...)`;
- as referências `${nome}` e `${Rótulo|nome}` (por exemplo, não trocar `${sala}` pelo número da foto);
- as variáveis `{{ ... }}` e os comandos `{% ... %}`;
- os demais arquivos (`variaveis.json`, os outros `.json`, `.lau`, `.docx`, `fotos/`). Os scripts ela só altera quando você pede, pelas ações acima.

O arquivo também traz a lista das fotos e dos grupos que existem (para a IA citar só fotos que existem) e a instrução de não inventar fatos. No Claude Code, um lembrete dessas regras também vai nas instruções de sistema da sessão.

**Onde a IA edita:** ela trabalha numa cópia dos textos, numa pasta `.laudo/ai/` que existe só durante a sessão, e o programa leva as alterações para os textos do laudo (e as suas para a cópia) enquanto a sessão está aberta. Se o mesmo texto mudar nos dois lados ao mesmo tempo, fica a versão da IA, e a outra é guardada em `.laudo/interno/conflitos/`, com um aviso.

**Conferência:** quando a sessão termina (você sai da ferramenta ou clica em **Encerrar**), o laudo compara os textos com o início da sessão. Se alguma marcação foi removida, alterada ou acrescentada, ou se a IA mexeu num arquivo fora da sessão, aparece um aviso com a lista e a pergunta se você quer desfazer. Para conferir a qualquer momento, use **Laudo → Conferir marcações após a IA**.

**Desfazer:** **Laudo → Desfazer edição da IA** volta os textos, as legendas das fotos e os scripts ao que eram no início da última sessão. Os scripts criados desde então são guardados em `.laudo/interno/conflitos/`.

### Configurar

Em **Configurações → Preferências…**:

- **Ferramenta de IA** (`ai_tool`): a ferramenta padrão.
- **Comando da IA** (`ai_command`): linha de comando completa, para usar outra ferramenta ou outras opções. `{prompt}` marca onde entra a mensagem inicial (sem ele, ela vai no final), `{system}`, um lembrete curto das regras, e `{mcp_config}`/`{mcp_url}`, o servidor MCP da janela (veja acima).

Confira sempre o texto editado pela IA antes de gerar o laudo.

## Numeração automática

Toda foto inserida com `image`, `image_group` ou `caption(...)` recebe um número, na ordem em que aparece no documento: `Foto 1`, `Foto 2`…

Para citar uma foto no texto, escreva o nome dela entre `${ }`:

```
Conforme Foto ${sala}, a porta estava aberta.
```

→ "Conforme Foto 3, a porta estava aberta."

Dá para numerar outras coisas do mesmo jeito. Escreva `${Rótulo|nome}` onde o item aparece e `${nome}` onde você o cita:

```
${Tabela|valores} Valores encontrados
…
ver tabela ${valores}
```

→ "Tabela 1 Valores encontrados … ver tabela 1". Cada rótulo (`Foto`, `Tabela`, `Figura`…) tem a sua própria sequência.

A geração para com um erro quando:

- um `${nome}` cita algo que nunca foi inserido, ou
- o mesmo `${Rótulo|nome}` aparece duas vezes.

### Pós-edição

Para editar o documento gerado antes de numerar as referências:

1. Gere com **Pós-edição** marcado na janela. O `laudo.docx` (ou o nome configurado) sai com as marcações `${...}` intactas.
2. Edite o `laudo.docx` à vontade (pode inserir, remover ou mover fotos e citações `${...}`).
3. Salve e feche o documento no Word e clique em **Referências**. Na janela que aparece, confira:
   - **Arquivo**: o `.docx` em que as referências serão numeradas. Já vem com o laudo gerado, se ele existir.
   - **Destino**: onde salvar o resultado, em `.docx` ou `.pdf`. Por padrão é o próprio arquivo, que é **sobrescrito**. Com **PDF** marcado na barra, é um `.pdf` de mesmo nome.

Depois de sobrescrito, o documento não tem mais as marcações `${...}`, e as referências não podem ser renumeradas. Se ainda for inserir ou mover fotos, escolha outro destino: o arquivo original não é alterado, e dá para repetir quantas vezes quiser. Os mesmos erros de referência (não encontrada / duplicada) são mostrados aqui; nesse caso, nada é gravado.

## Scripts

Um laudo pode ter quantos scripts em **Python** você quiser. Eles funcionam como macros: cada um faz uma tarefa, como montar um `.json` a partir de uma planilha, preencher variáveis ou tratar fotos, e **só roda quando você o executa**. Gerar o laudo não executa nenhum.

- **Criar**: **Scripts → Novo script…** na barra de ferramentas (ou o botão direito na lista à esquerda). Dê um nome que diga o que ele faz. Você também pode pedir um ao [agente de IA](#edição-com-ia).
- **Executar**: escolha-o no botão **Scripts**, ou abra-o e clique em **Executar** (Shift+F5). As alterações não salvas são salvas antes. O que ele escrever com `print` aparece numa janela, e os textos e variáveis que ele mudar são recarregados.
- **Renomear e excluir**: como os textos, na lista à esquerda.

Os scripts são executados com o [uv](https://docs.astral.sh/uv/getting-started/installation/), que precisa estar instalado e baixa sozinho as bibliotecas externas. Cada script diz as que usa em `dependencies`, no início do arquivo:

```python
# /// script
# requires-python = ">=3.11"
# dependencies = ["openpyxl"]
# ///
import json
from openpyxl import load_workbook

planilha = load_workbook("dados.xlsx").active
itens = [{"nome": nome, "valor": valor} for nome, valor in planilha.iter_rows(values_only=True)]
with open(".laudo/itens.json", "w", encoding="utf-8") as f:
    json.dump(itens, f, ensure_ascii=False)
```

- Os scripts rodam **na pasta do laudo**: uma planilha na pasta é `"dados.xlsx"`, as fotos estão em `"fotos"`, e os arquivos do laudo, em `".laudo/"` (ex.: `".laudo/variaveis.json"`).
- Um script pode importar outro: o `util.py`, com `import util`. As bibliotecas externas são só as declaradas no script executado. Não dê a um script o nome de uma biblioteca (ex.: `openpyxl.py`).
- Se um script terminar com erro, a janela mostra o que ele escreveu. Depois de 10 minutos, ele é interrompido. Não há como digitar respostas para ele.
- Na primeira vez, o uv pode precisar de internet para baixar as bibliotecas.
- Os scripts vão junto quando o laudo é compactado.
- **Segurança:** na primeira execução em cada laudo, a janela mostra o código de todos os scripts e pede autorização. Tenha cuidado com laudos recebidos de outras pessoas: um script pode fazer tudo o que você pode fazer no computador.

## Modelos

O modelo é um documento normal do Word com marcações (sintaxe do [docxtpl](https://docxtpl.readthedocs.io/) / Jinja2):

| Sintaxe | Uso |
|---|---|
| `{{ variavel }}` | insere um valor |
| `{{ variavel\|filtro }}` | insere um valor transformado por um [filtro](#filtros) |
| `{{p laudo\|markdown }}` | insere um texto `.md` como parágrafos formatados (precisa estar sozinho no parágrafo) |
| `{%p if condicao %}` … `{%p endif %}` | mostra parágrafos só quando a condição é verdadeira |
| `{%p for item in lista %}` … `{%p endfor %}` | repete parágrafos para cada item |
| `{%tr for … %}` / `{%tc for … %}` | repete linhas / colunas de tabela |
| `{{p subdoc("nome", var=valor) }}` | insere outro `.docx` (veja abaixo) |
| `{{p table("título") }}` | insere uma tabela do `tabelas.docx` (veja [Tabelas prontas](#tabelas-prontas)) |
| `{{ image(caminho, width=50) }}` | insere uma imagem |

### Qual modelo é usado

1. O `template.docx` do laudo (na pasta `.laudo/`); senão,
2. o modelo compartilhado escolhido para o laudo, procurado em `<pasta de modelos>/<nome>/template.docx` (a pasta de modelos é definida nas [Configurações](#configurações)).

### Modelos compartilhados

Mantenha uma pasta com os modelos e escolha-a como **Pasta de modelos** em **Configurações → Preferências…**:

```
modelos/
├── celular.lau              # um laudo pronto, usado como modelo
└── local-de-crime/          # ou uma subpasta
    ├── template.docx
    └── local-de-crime.lau   # textos e variáveis copiados para os projetos novos
```

Cada modelo é um laudo pronto (um arquivo `.lau`, ou a pasta de um laudo) ou uma subpasta com o template e os textos.

Numa subpasta, o `template.docx` do modelo fica solto, **fora** do `.lau`, porque é usado por todos os laudos do modelo. Modelos com os `.md` e as variáveis (`variaveis.json` ou o antigo `context.txt`) soltos na pasta do modelo também funcionam.

Na janela:

- **Arquivo → Novo a partir de modelo…** pede o modelo e depois o local e o nome da pasta do laudo, que é criado e aberto. O laudo que estava aberto não é alterado. O novo recebe os textos, as variáveis, os `.json` e os scripts `.py` do modelo, e:
    - se o modelo é um **laudo pronto**, também uma cópia do template, das tabelas, das fotos e das legendas dele (troque as fotos pelas do caso; se a pasta escolhida já tiver uma `fotos/`, as do modelo não são copiadas). Os documentos gerados e os demais arquivos da pasta do modelo não são copiados;
    - se é uma **subpasta**, usa o `template.docx` dela, e os outros arquivos (exceto `.docx`) são copiados para a pasta do laudo.
- **Arquivo → Salvar como modelo…** guarda o laudo aberto como um modelo, sempre compactado num único arquivo: `<pasta de modelos>/<nome>.lau`. Vão os textos, as variáveis, os scripts, o template e as tabelas. As fotos, as legendas e os dados `.json`, que costumam ser do caso, só vão se você marcar essa opção; os documentos gerados nunca vão. Se já houver um `.lau` com o nome escolhido, ele é substituído por inteiro, depois de confirmar, e o anterior vai para a lixeira. Modelos em subpasta não são alterados. **Confira os valores das variáveis e os textos antes de salvar**: eles vão como estão no laudo.

### Subdocumentos (`subdoc`)

`{{p subdoc("capa") }}` insere o `capa.docx`. Ele é procurado na pasta do laudo, depois na pasta de modelos compartilhados e, por fim, entre os modelos que já vêm com o laudo (`image_group`).

Para passar valores ao subdocumento: `{{p subdoc("capa", titulo=nome_exame) }}`. Dentro do `capa.docx`, use `{{ titulo }}`.

### Imagens no modelo

`{{ image(caminho, width=50) }}` insere uma imagem. Os tamanhos são em **milímetros**.

- Informe `width` (largura) **ou** `height` (altura), não os dois.
- `max_height` / `max_width` limitam o outro lado: `image(p.reduced, 150, max_height=220)`.
- O arquivo precisa existir. Se não existir, aparece o texto `None` no lugar.

## Configurações

As configurações valem para todos os projetos e ficam no arquivo `~/.config/laudo/config.json` (no Windows, `C:\Users\<você>\.config\laudo\config.json`). Edite pela janela em **Configurações → Preferências…**:

| Configuração | Padrão | O que é |
|---|---|---|
| `templates_folder` | (vazio) | **Pasta de modelos**: pasta com uma subpasta ou um `.lau` por modelo (veja [Modelos compartilhados](#modelos-compartilhados)) |
| `output_name` | `laudo` | **Nome do arquivo gerado**, sem extensão (`.docx` ou `.pdf` é acrescentado). `{pasta}` é trocado pelo nome da pasta do laudo; `{arquivo}` tem o mesmo efeito |
| `ai_tool` | `claude` | **Ferramenta de IA** usada em [Edição com IA](#edição-com-ia): `claude`, `opencode` ou `antigravity` |
| `ai_command` | (vazio) | **Comando da IA**: linha de comando completa da sessão, com `{prompt}` (mensagem inicial), `{system}` (lembrete das regras) e, opcionalmente, `{mcp_config}`/`{mcp_url}` (servidor MCP da janela). Quando preenchido, é usado no lugar de `ai_tool` |
| `editor_font` | (vazio) | **Fonte do editor** de textos (`.md`), por exemplo `Cascadia Code` ou `Georgia`. Vazio usa a fonte monoespaçada padrão do sistema |
| `editor_font_size` | `0` | **Tamanho da fonte do editor** em pontos (`6` a `72`). `0` usa o tamanho padrão do sistema |

Exemplo: com `output_name` = `laudo-{pasta}`, gerar o laudo na pasta `caso-123` cria `laudo-caso-123.docx`.

Quem usava a variável de ambiente `LAUDOS_TEMPLATES_FOLDER`: ela só é lida enquanto o arquivo de configuração não existe. Depois de salvar as configurações, vale a **Pasta de modelos**.

## Filtros

Use-os no modelo como `{{ valor|filtro }}`, ou com argumentos como `{{ valor|filtro(arg) }}`. Todos os [filtros nativos do Jinja](https://jinja.palletsprojects.com/en/stable/templates/#list-of-builtin-filters) (`upper`, `lower`, `title`, `default`, `int`, `join`, `length`, `replace`…) também funcionam.

### Texto

| Filtro | Exemplo | Resultado |
|---|---|---|
| `markdown` | `{{p laudo\|markdown }}` | texto `.md` como parágrafos formatados |
| `not_null` | `{{ x\|not_null }}` | `""` quando o valor é vazio (None) |
| `xxx` | `{{ x\|xxx }}` | `XXX` quando o valor é vazio (None) |
| `str` | `{{ 12\|str }}` | converte para texto |
| `file_stem` | `{{ "fotos/a.jpg"\|file_stem }}` | `a` |
| `join_enumerate` | `{{ ["a","b","c"]\|join_enumerate }}` | `a, b e c` |
| | `{{ ["a","b"]\|join_enumerate(true) }}` | `"a" e "b"` |
| `br` | `{{ item\|br(loop) }}` dentro de um `for` | quebra de linha antes de cada item, exceto o primeiro |
| `is_male` | `{{ "João Silva"\|is_male }}` | `True` quando o primeiro nome termina em "o" |

### Datas

| Filtro | Exemplo | Resultado |
|---|---|---|
| `data_simples` | `{{ "2026-10-15"\|data_simples }}` | `15/10/2026` |
| `data_mes_extenso` | `{{ "15/10/2026"\|data_mes_extenso }}` | `15 de outubro de 2026` (dia 1 → `1°`) |
| `datetime` | `{{ "15/10/2026"\|datetime }}` | converte texto `dd/mm/aaaa` em data |
| `data_completa` | `{{ "15/10/2026"\|datetime\|data_completa }}` | `15 (quinze) dias do mês de outubro do ano de 2026 (dois mil e vinte e seis)` |
| `dia` | `{{ d\|dia }}` | `15` |
| `dia_extenso` | `{{ d\|dia_extenso }}` | `15 (quinze)` |
| `mes_extenso` | `{{ d\|mes_extenso }}` | `outubro` |
| `hora_minuto` | `{{ d\|hora_minuto }}` | `14:05` |
| `ornow` | `{{ data_laudo\|ornow\|data_mes_extenso }}` | o valor, ou **hoje** quando estiver vazio |

`data_simples` e `data_mes_extenso` aceitam texto (`15/10/2026` ou `2026-10-15`). Já `data_completa`, `dia`, `dia_extenso`, `mes_extenso` e `hora_minuto` precisam de uma data: converta o texto antes com `|datetime`. Caso contrário, devolvem um texto vazio ou `XXX`.

### Números e valores

| Filtro | Exemplo | Resultado |
|---|---|---|
| `numero_extenso_masc` | `{{ 1234\|numero_extenso_masc }}` | `um mil, duzentos e trinta e quatro` |
| `numero_extenso_fem` | `{{ 2\|numero_extenso_fem }}` | `duas` |
| `get_extenso` | `{{ 200\|get_extenso(true) }}` | `duzentas` (`true` = feminino) |
| `moeda_extenso` | `{{ 10.5\|moeda_extenso }}` | `R$ 10,50 (dez reais e cinquenta centavos)` |

O `moeda_extenso` precisa de um número: use uma variável do tipo **Número decimal** ou, se ela for texto, `{{ valor|float|moeda_extenso }}`.

### Números de perícia (`rg/ano`)

| Filtro | Exemplo | Resultado |
|---|---|---|
| `perrg` | `{{ "1234/2026"\|perrg }}` | `1234` |
| `perano` | `{{ "1234/2026"\|perano }}` | `2026` |
| `rgano` | `{{ "1234/2026"\|rgano }}` | `{'rg': 1234, 'ano': 2026}` |

## Funções

Chame-as no modelo como `{{ funcao(argumentos) }}`.

### Listas

| Função | Exemplo | Resultado |
|---|---|---|
| `str_list` | `str_list(relatores, revisores)` | junta numa única lista textos divididos por `, ` e variáveis do tipo **Lista**, ignorando valores vazios: `"a, b"`, `"c"` → `['a', 'b', 'c']` |
| `to_table` | `to_table(pics.all(), 3)` | divide uma lista em linhas de 3 (para grades) |
| `len` | `len(peritos)` | quantidade de itens |
| `join_lists` | `join_lists(a, b)` | junta listas |
| `remove_nulls` | `remove_nulls(itens, "campo")` | remove itens vazios e itens com `campo` vazio |
| `filter_dashes` | `filter_dashes(pics.all(), "refname")` | remove itens cujo campo começa com `_` |
| `count_qtd` | `count_qtd(itens, "qtd")` | soma do campo `qtd` (ou dos números da lista) |
| `get_paragraphs` | `get_paragraphs(texto)` | divide um texto em linhas |

### Gênero e plural

| Função | Exemplo | Resultado |
|---|---|---|
| `plural` | `plural("perito", 2)` | `peritos` (acrescenta `s` quando o número é > 1) |
| `ifplural` | `ifplural(peritos, "s")` | `s` quando a lista tem mais de um item; o 3º argumento é a forma singular (padrão: vazio) |
| `gender` | `gender(pessoa, "perito")` | `perita` quando `pessoa.gender` é `"F"` |
| `male_female` | `male_female(pessoa, "o", "a")` | `"o"` ou `"a"` conforme `pessoa.gender` (`"M"`/`"F"`) |

### Outras

| Função | Exemplo | Resultado |
|---|---|---|
| `not_null_or` | `not_null_or(x, "não informado")` | `x`, ou o valor padrão quando `x` está vazio |
| `case_` | `case_(tipo, {"a": "Arma", "default": "Outro"})` | o valor da chave, ou o `default` |
| `caption` | `caption("Foto", p.refname, p.caption)` | `${Foto\|sala} - legenda` (numerado depois) |
| `join_path` | `join_path("fotos", "a.jpg")` | junta partes de um caminho |
| `subdoc`, `image` | veja [Modelos](#modelos) | |

## Solução de problemas

| Mensagem | O que fazer |
|---|---|
| `Imagem 'x' … não encontrada nas fotos do laudo` | confira o nome em `image(x)` com os nomes dos arquivos (a mensagem lista os disponíveis) |
| `Grupo de imagens 'x' … não encontrado` | crie o grupo `x` no editor de imagens e ponha fotos nele, ou corrija o nome do grupo |
| `Tabela 'x' … não encontrada` | confira o **Título** da tabela no `tabelas.docx` (Propriedades da Tabela → Texto Alt); a mensagem lista os títulos existentes |
| `tabelas.docx não encontrado` | clique em **Tabelas** para criá-lo |
| `Uso inválido de image/image_group na linha …` | deixe o comando sozinho na linha, com o número de colunas no `image_group` |
| `Referência "x" não encontrada` | o `${x}` cita uma foto ou item que não foi inserido no documento |
| `Referência "…" … está duplicada` | o mesmo item (`${Rótulo\|nome}`) foi inserido duas vezes |
| `Template 'x.docx' não encontrado` | a mensagem lista todas as pastas procuradas; adicione o arquivo ou use **Laudo → Importar template…** |
| `No filter named '…'` | esse filtro não existe, ou um filtro do laudo foi usado dentro de um `.md` (só é permitido no modelo) |
| `O laudo … não existe mais` | o `.lau` ou a pasta do laudo foi movido ou renomeado (ou a subpasta oculta `.laudo/` foi apagada) com a janela aberta; volte-o ao lugar e salve |
| `Não foi possível ler ….lau` | o arquivo está corrompido, tem senha ou não é um zip; restaure uma cópia. |
| `… não está em UTF-8` | o texto foi salvo em outra codificação; salve-o como UTF-8 |
| Uma variável aparece vazia | abra **Contexto** e confira o nome exato da variável |
| `LibreOffice não encontrado` | instale o LibreOffice para gerar PDF |
