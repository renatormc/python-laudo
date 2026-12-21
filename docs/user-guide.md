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
- [Modelos](#modelos)
- [Filtros](#filtros)
- [Funções](#funções)
- [Linha de comando](#linha-de-comando)
- [Solução de problemas](#solução-de-problemas)

Para usar o laudo dentro de outro programa Python, veja [laudo como biblioteca](library.md).

---

## Como funciona

1. O laudo lê o arquivo `.lau` (variáveis, textos `.md` e legendas) e as fotos, de dentro do próprio `.lau` ou da pasta `fotos/`.
2. Preenche um modelo do Word (`template.docx`) com esse conteúdo.
3. Numera as fotos e as referências (`Foto 1`, `Foto 2`…).
4. Salva o `laudo.docx`, ou o `laudo.pdf` (o PDF precisa do LibreOffice). O nome do arquivo pode ser mudado nas [Configurações](#configurações).

## Pasta do projeto

```
meu_caso/
└── caso.lau             # tudo do laudo:
    ├── template.docx    #   modelo do Word (veja "Modelos")
    ├── tabelas.docx     #   (opcional) tabelas prontas, inseridas com table(nome)
    ├── variaveis.json   #   variáveis: nome, tipo e valor
    ├── laudo.md         #   um ou mais textos .md
    ├── dados.json       #   (opcional) dados estruturados
    ├── laudo/           #   legendas das fotos, modelo escolhido e outros dados do programa
    └── fotos/           #   fotos; subpastas viram grupos (também pode ficar fora, ao lado do .lau)
        ├── porta.jpg
        └── local/
            ├── sala.jpg
            └── cozinha.jpg
```

- O arquivo **`.lau`** é o laudo. A janela cria e atualiza esse arquivo; você não precisa compactar nem extrair nada. Ele é um zip comum com outra extensão: para olhar dentro, abra-o num programa de zip. Se você mesmo montar o zip, deixe os arquivos na raiz, numa pasta `context/` ou todos numa única pasta; ao salvar, o laudo os põe na raiz.
- As **fotos** ficam **dentro** do `.lau`; para levar o laudo a outro computador, basta copiar esse arquivo. Se preferir, [mova as fotos para uma pasta `fotos/`](#fotos-dentro-ou-fora-do-lau) ao lado dele; nesse caso, copie os dois.
- Uma pasta pode ter mais de um `.lau`. Cada um tem seus textos, suas legendas e suas fotos; para usarem as mesmas fotos, deixe-as na pasta `fotos/`. Nesse caso, use `{arquivo}` no [nome do arquivo gerado](#configurações), para um laudo não sobrescrever o outro.
- Para editar o template e as tabelas, use **Template** e **Tabelas**. O Word/LibreOffice abre uma cópia que fica dentro de `.laudo/`, e cada vez que você salva nele o laudo leva a alteração para o `.lau`. Se a janela do laudo estiver fechada, isso acontece na próxima vez que você abrir ou gerar o laudo; por isso, faça-o antes de enviar o `.lau` a alguém.
- Para começar com um template pronto, use **Laudo → Importar template…** e escolha o `.docx` (com qualquer nome): uma cópia dele vai para dentro do `.lau`. Também dá para colocar um `template.docx` na pasta do `.lau`: ele é usado dali enquanto não houver um dentro do arquivo, e passa para dentro quando você clica em **Template**.
- Outros documentos `.docx` (inseridos com `subdoc`) ficam **fora** do `.lau`, na mesma pasta.
- Uma pasta `.laudo/` aparece ao lado do `.lau` **só enquanto** o template ou as tabelas estão abertos no Word/LibreOffice, ou durante uma sessão de IA. O laudo a remove quando você fecha a janela ou abre outro laudo; se o Word ainda estiver com o documento aberto, ela fica até a próxima vez. Não a apague com algo aberto.
- As cópias reduzidas das fotos são temporárias: o laudo as refaz quando precisa e as apaga ao terminar.
- Se a pasta `.laudo/` veio de uma versão anterior, abrir o laudo na janela (ou executar `laudo pack`) leva o conteúdo dela para o `.lau`: as legendas passam a valer, o resto fica em `laudo/antigo/`, e as miniaturas são descartadas. Com mais de um `.lau` na pasta, só as miniaturas são descartadas, porque não dá para saber de qual deles é o resto.

### Projetos com arquivos soltos

Antes do `.lau`, o laudo era uma pasta com os arquivos soltos (ou em `context/`) e as legendas em `.laudo/pics.sqlite`. Para converter, abra a pasta em **Arquivo → Converter pasta antiga…** e confirme, ou execute `laudo pack` dentro dela. O laudo cria `<nome da pasta>.lau` com os textos, as variáveis, os `.json`, as legendas, o template, as tabelas e o modelo escolhido. Os arquivos soltos são apagados depois de copiados para dentro dele; o que mudou de formato (como o `context.txt` e o `pics.sqlite`) é guardado também no original, em `laudo/antigo/`, dentro do `.lau`.

- Um `.docx` que esteja aberto no Word/LibreOffice nessa hora continua solto, e o laudo segue usando-o; feche-o e clique em **Template** (ou **Tabelas**) para incluí-lo.
- Depois que o `.lau` existe, só ele vale: um `.md` solto na pasta é ignorado, e também um `template.docx`, `tabelas.docx` ou `.json`, se já houver um com o mesmo nome dentro dele. Para incluir ou trocar um arquivo, coloque-o na pasta e execute `laudo pack` (o que já houver com o mesmo nome é **substituído**).
- Se houver fotos na pasta `fotos/`, a janela pergunta se deve movê-las para dentro do `.lau`. O `laudo pack` não mexe nelas; para movê-las, execute depois `laudo photos import`.
- O `laudo gen` gera o laudo de uma pasta antiga sem convertê-la.

Versões anteriores do laudo não abrem arquivos `.lau`. Se outras pessoas trabalham nos mesmos laudos, atualizem todas.

## Janela principal

Abra um laudo com dois cliques no arquivo `.lau` (depois da [integração com o sistema](#integração-com-o-sistema)), em **Arquivo → Abrir laudo…** (Ctrl+O), em **Arquivo → Abrir recentes** (os últimos 10 laudos abertos; **Limpar lista** esvazia a lista, sem apagar nenhum laudo) ou com `laudo gui caso.lau`. Para começar um laudo, use **Arquivo → Novo laudo…** (Ctrl+Shift+N) e escolha onde salvar o `.lau`. Se já houver ali uma pasta `fotos/` com fotos, o laudo pergunta se deve movê-las para dentro do arquivo.

O comando `laudo` dentro de uma pasta abre o `.lau` que estiver ali; se houver mais de um, o laudo pergunta qual.

A janela é um editor do `.lau`:

- **À esquerda**, **Variáveis** e, abaixo de **TEXTOS**, cada texto (e arquivo `.json`, se houver). Os botões embaixo da lista (ou o clique com o botão direito) criam (**+**, Ctrl+N), excluem (lixeira, Del — uma cópia do texto vai para a lixeira) e renomeiam (lápis, F2 ou dois cliques) os textos.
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
- **Embaixo**, uma barra com avisos curtos (como "Salvo") e o caminho do laudo aberto.

**Ctrl+S** salva todos os arquivos alterados. Itens alterados aparecem com `*` na lista e no título da janela, e o laudo pergunta antes de fechar ou abrir outro laudo.

A lista acompanha o `.lau`: textos criados, apagados ou alterados nele por outro programa aparecem (ou são recarregados) sozinhos. Se um arquivo com alterações não salvas mudar fora do laudo, a barra de status avisa, e salvar grava a versão do editor.

Barra de ferramentas (também no menu **Laudo**). Numa janela estreita, os botões que não cabem ficam na seta do fim da barra:

| Botão | O que faz |
|---|---|
| **Salvar** | grava os arquivos alterados (Ctrl+S) |
| **Gerar laudo** (F5) | salva e cria o `laudo.docx` na pasta (o nome pode ser mudado nas [Configurações](#configurações)). Marque **PDF** para criar o `laudo.pdf`. Marque **Pós-edição** para manter as marcações `${...}` sem numerar (veja [Pós-edição](#pós-edição)) |
| **Referências** (F6; no menu, **Substituir referências**) | numera as referências `${...}` do `laudo.docx` gerado com pós-edição e cria o `laudo-final.docx` (ou `laudo-final.pdf` com **PDF** marcado) |
| **Imagens** | abre o [editor de imagens](#editor-de-imagens): legendas, nomes e grupos das fotos |
| **Contexto** | salva e mostra **tudo** o que está disponível para o modelo (variáveis, textos, fotos). Útil para descobrir o nome exato de uma variável |
| **Template** (no menu, **Editar template**) | abre no Word/LibreOffice o `template.docx` usado pelo laudo, na mesma ordem do **Gerar laudo** (veja [Qual modelo é usado](#qual-modelo-é-usado)). Se for o template de um modelo compartilhado, a barra de status avisa: as alterações valem para todos os laudos que usam aquele modelo. Se não houver nenhum template, a janela oferece **Importar…** (escolher um `.docx` pronto) ou **Criar em branco**, e em seguida o abre |
| **Tabelas** (no menu, **Editar tabelas**) | abre no Word/LibreOffice o `tabelas.docx` do laudo (veja [Tabelas prontas](#tabelas-prontas)). Se ele não existir, o laudo pergunta e cria um novo com os estilos do template |
| **Agente de IA** (Ctrl+Shift+I) | abre, num painel da própria janela, o Claude Code, opencode ou Antigravity, já instruído a editar os textos e as legendas das fotos sem mexer nas marcações do laudo (veja [Edição com IA](#edição-com-ia)) |

No menu **Laudo**, **Importar template…** copia um `.docx` do computador para dentro do `.lau`, como o template do laudo. Se o laudo já tiver um, a janela pergunta antes de substituí-lo. O arquivo original não é alterado, e a partir daí o template do laudo vale no lugar do modelo compartilhado. Se o template atual estiver aberto no Word/LibreOffice, feche-o antes.

No menu **Arquivo**, **Abrir pasta do laudo** abre no gerenciador de arquivos a pasta onde está o `.lau` (com os documentos gerados e, se houver, a pasta `fotos/`). Ali também ficam **Novo a partir de modelo…** e **Salvar como modelo…** (veja [Modelos compartilhados](#modelos-compartilhados)).

No menu **Configurações → Preferências…** (Ctrl+,) ficam a pasta de modelos, o nome do arquivo gerado, a opção **Abrir laudo após gerar**, o tema (claro ou escuro), a fonte do editor de textos e a ferramenta de IA (veja [Configurações](#configurações)).

As fotos são reduzidas sozinhas ao gerar o laudo, sem alterar os originais.

No menu **Ferramentas**, **Integrar ao sistema…** e **Remover integração com o sistema…** fazem o mesmo que o `laudo install-desktop` (veja [Integração com o sistema](#integração-com-o-sistema)).

A janela tem um tema claro e um escuro. Por padrão ela segue o do sistema, inclusive se ele mudar com o laudo aberto. Para usar sempre o mesmo, escolha **Claro** ou **Escuro** em **Tema**, nas preferências; a troca vale na hora.

**Ajuda → Guia do usuário** (tecla F1) abre este guia no navegador.

As tarefas rodam em segundo plano, e o resultado aparece numa janela. Depois de gerar um laudo, ela tem os botões **Abrir** e **Abrir pasta**; se **Abrir laudo após gerar** estiver ligado nas preferências, o documento abre direto, sem essa janela. Se algo falhar, a janela mostra o erro e os detalhes.

## Editor de imagens

Aberto pelo botão **Imagens** (ou por `laudo captions`). Mostra as fotos do laudo para escrever legendas, renomear, organizar em grupos, adicionar e excluir. É também onde você escolhe se elas ficam [dentro ou fora do `.lau`](#fotos-dentro-ou-fora-do-lau).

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

Diferente das legendas, essas operações mudam as fotos **na hora**. O laudo atualiza junto a legenda e as citações nos textos: `image(sala)`, `${sala}`, `${Foto|sala}` e, ao renomear um grupo, `image_group(local, 2)`. Se outros `.lau` usarem a mesma pasta `fotos/`, também são atualizados. O que **não** muda sozinho:

- nomes de fotos e grupos escritos no `template.docx` (ex.: `pics.group("anexo")`) ou em comandos `{% ... %}` e `{{ ... }}` dos textos;
- ao **mover** uma foto, os textos ficam como estão: ela sai do `image_group` do grupo antigo e entra no do novo.

### Fotos dentro ou fora do `.lau`

As fotos de um laudo ficam num lugar só, à sua escolha: dentro do próprio `.lau` ou na pasta `fotos/`, ao lado dele. O botão embaixo, à esquerda, mostra onde elas estão e permite trocar. Ao trocar, o laudo **move** as fotos, com os grupos, de um lugar para o outro.

- **Dentro do arquivo .lau** (padrão): um único arquivo para guardar ou enviar. Para pôr fotos novas, use **Adicionar…**. O arquivo cresce o tamanho das fotos, e salvar fica um pouco mais lento quando há centenas de MB.
- **Na pasta fotos/**: dá para mexer nas fotos com outros programas, e vários `.lau` podem usar a mesma pasta.

Laudos que já usam a pasta `fotos/` continuam com ela até você trocar. Da mesma forma, um laudo ainda sem fotos usa a pasta `fotos/` se você criar uma ao lado dele. Depois que há fotos dentro do `.lau`, só elas valem: o que estiver na pasta é ignorado.

O laudo só apaga as fotos do lugar antigo depois de conferir que chegaram inteiras ao novo. Casos especiais:

- Se **outro `.lau` usa a mesma pasta** `fotos/`, ela é mantida para ele, e este laudo passa a usar só as fotos de dentro do arquivo.
- Arquivos da pasta `fotos/` que não são fotos (como `.txt` ou vídeos) continuam lá.
- Se, na volta, já houver uma pasta `fotos/` com **outras** fotos, ela é renomeada para `fotos-antigas`, para não misturar.

As fotos são guardadas sem nenhuma alteração. O resto funciona igual nos dois casos: `image(...)`, grupos, legendas e geração. Enquanto o laudo está aberto, as fotos de dentro do `.lau` ocupam também espaço na pasta temporária do sistema.

No terminal: `laudo photos` mostra onde as fotos estão, `laudo photos import` as move para dentro do `.lau` e `laudo photos export`, para a pasta.

No laudo, a legenda aparece junto da foto como `<rótulo> 3 - <legenda>` (por exemplo, `Foto 3 - <legenda>`).

## Escrevendo o texto

Cada texto vira uma variável com o nome dele (espaços viram `_`). Dentro do `.lau`, os textos são arquivos `.md`; na janela eles aparecem só pelo nome, sem a extensão, e você também não precisa digitá-la ao criar ou renomear.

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

As variáveis ficam no `variaveis.json`, dentro do `.lau`:

```json
{
  "requisitante": {"tipo": "texto", "valor": "Delegacia de Anápolis"},
  "cols": {"tipo": "inteiro", "valor": 2, "descricao": "colunas das fotos"}
}
```

Os tipos no arquivo são `texto`, `texto_longo`, `inteiro`, `decimal`, `logico`, `data`, `lista` e `json`. Se outro programa gerar o arquivo, pode usar a forma curta, `{"cols": 2}`: o laudo deduz o tipo pelo valor.

**Laudos com `context.txt`** (`nome = valor`, usado antes) continuam abrindo. Ao salvar qualquer coisa, ele é convertido para o `variaveis.json`: todas as variáveis entram como **Texto** (troque o tipo no modo **Editar** se quiser), o comentário logo acima de uma variável vira a descrição dela, e o arquivo original é guardado dentro do `.lau`, em `laudo/antigo/`.

### Arquivos `.json`

Também ficam no `.lau` e podem ser editados na janela: para criar um, clique em **+** e digite o nome com a extensão (ex.: `pessoas.json`). Um `.json` solto na pasta também é lido, se não houver outro com o mesmo nome no `.lau`. Cada arquivo `.json` vira uma variável com o nome do arquivo. Com o `pessoas.json`:

```json
[{"nome": "João", "gender": "M"}, {"nome": "Maria", "gender": "F"}]
```

você pode escrever `{% for p in pessoas %}{{ p.nome }}{% endfor %}` no modelo.

## Fotos

Coloque as imagens (`.jpg`, `.jpeg`, `.png`, `.tif`, `.tiff`, `.webp`) no laudo com **Adicionar…**, no [editor de imagens](#editor-de-imagens). Elas ficam na `fotos/` de dentro do `.lau` (ou na pasta `fotos/` ao lado dele, [se você preferir](#fotos-dentro-ou-fora-do-lau)). Subpastas viram **grupos**: as fotos de `fotos/local/` pertencem ao grupo `local`.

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

Todas as tabelas ficam num único arquivo, `tabelas.docx`, guardado no `.lau`, e cada uma é identificada pelo seu **título**:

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

**O agente também comanda o editor.** Nas instruções da sessão, ele recebe o endereço de uma API local da janela do laudo (só acessível neste computador e protegida por uma senha que muda a cada sessão) e a chama com `curl`. Assim, ele pode:

| Ação | O que faz |
|---|---|
| `status` | vê quais textos existem, qual está aberto e o que tem alterações não salvas (textos e legendas) |
| `open` | abre um texto no editor (rolando até uma linha ou selecionando um trecho) ou abre o editor de imagens (`captions=1`) |
| `captions` | lista as fotos de `fotos/` com grupo, rótulo, legenda atual e arquivo |
| `caption` | altera a legenda (e, se pedido, o rótulo) de uma ou mais fotos |
| `message` | mostra um aviso numa janela |
| `save` | salva as alterações não salvas (textos e legendas) |
| `gen` | gera o laudo (docx, PDF ou com pós-edição) e vê se deu erro |
| `compile` | numera as referências de um laudo gerado com pós-edição |
| `context` | vê tudo o que o modelo recebe (variáveis, textos, fotos) |
| `check` | confere as marcações do laudo desde o início da sessão |

Basta pedir, por exemplo: "gere o laudo em PDF", "me mostre onde você alterou", "padronize as legendas das fotos" ou "veja as fotos e escreva as legendas". No Claude Code e no Antigravity essas chamadas já vêm autorizadas; o opencode pode pedir sua permissão para rodar o `curl`. Erros da geração pedida pelo agente aparecem no painel de resultados, sem janela de erro. A API existe só enquanto a janela do laudo está aberta (o `laudo ai` no terminal não tem essas ações).

**As marcações do laudo são protegidas.** A sessão começa com a IA lendo um arquivo de instruções, que diz para não alterar, durante toda a sessão:

- seções `[[nome]]`;
- as linhas `image(...)`, `image_group(...)`, `table(...)` e `tabela(...)`;
- as referências `${nome}` e `${Rótulo|nome}` (por exemplo, não trocar `${sala}` pelo número da foto);
- as variáveis `{{ ... }}` e os comandos `{% ... %}`;
- os demais arquivos (`variaveis.json`, os outros `.json`, `.lau`, `.docx`, `fotos/`).

O arquivo também traz a lista das fotos e dos grupos que existem (para a IA citar só fotos que existem) e a instrução de não inventar fatos. No Claude Code, um lembrete dessas regras também vai nas instruções de sistema da sessão.

**Onde a IA edita:** ela trabalha numa cópia dos textos, numa pasta `.laudo/` que existe só durante a sessão, e o laudo leva as alterações para o `.lau` (e as suas para a cópia) enquanto a sessão está aberta. Se o mesmo texto mudar nos dois lados ao mesmo tempo, fica a versão da IA, e a outra é guardada dentro do `.lau`, em `laudo/conflitos/`, com um aviso.

**Conferência:** quando a sessão termina (você sai da ferramenta ou clica em **Encerrar**), o laudo compara os textos com o início da sessão. Se alguma marcação foi removida, alterada ou acrescentada, ou se a IA mexeu num arquivo fora da sessão, aparece um aviso com a lista e a pergunta se você quer desfazer. Para conferir a qualquer momento, use **Laudo → Conferir marcações após a IA**.

**Desfazer:** **Laudo → Desfazer edição da IA** volta os textos e as legendas das fotos ao que eram no início da última sessão.

### Configurar

Em **Configurações → Preferências…**:

- **Ferramenta de IA** (`ai_tool`): a ferramenta padrão.
- **Comando da IA** (`ai_command`): linha de comando completa, para usar outra ferramenta ou outras opções. `{prompt}` marca onde entra a mensagem inicial (sem ele, ela vai no final) e `{system}`, um lembrete curto das regras.

```bash
laudo config ai_tool opencode
laudo config ai_command "claude --model sonnet --append-system-prompt {system} {prompt}"
```

### Pelo terminal

`laudo ai` abre a sessão no próprio terminal e, ao sair da ferramenta, confere as marcações:

```bash
laudo ai                                            # todos os textos
laudo ai "Revise a ortografia." -f exame.md         # só o exame.md, com um primeiro pedido
laudo ai --tool antigravity                         # outra ferramenta
laudo ai --check                                    # confere as marcações desde o início da sessão
laudo ai --undo                                     # desfaz a última sessão
```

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

1. Gere com **Pós-edição** marcado na janela (ou `laudo gen --pos-edit`). O `laudo.docx` (ou o nome configurado) sai com as marcações `${...}` intactas.
2. Edite o `laudo.docx` à vontade (pode inserir, remover ou mover fotos e citações `${...}`).
3. Clique em **Referências** (ou `laudo compile`). As referências são numeradas e o resultado vai para `laudo-final.docx` (`<nome configurado>-final.docx`) (ou `laudo-final.pdf` com **PDF** marcado / `--pdf`).

O `laudo.docx` editado não é alterado, então dá para corrigir e compilar de novo quantas vezes quiser. Os mesmos erros de referência (não encontrada / duplicada) são mostrados na compilação.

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

1. O `template.docx` de dentro do `.lau`; se não houver, um `template.docx` solto na mesma pasta; senão,
2. o modelo compartilhado escolhido para o laudo, procurado em `<pasta de modelos>/<nome>/template.docx` (a pasta de modelos é definida nas [Configurações](#configurações)).

O `laudo gen --template <arquivo>` usa um arquivo específico.

### Modelos compartilhados

Mantenha uma pasta com uma subpasta por modelo e escolha-a como **Pasta de modelos** em **Configurações → Preferências…** (ou `laudo config templates_folder <pasta>`):

```
modelos/
└── local-de-crime/
    ├── template.docx
    └── local-de-crime.lau   # textos e variáveis copiados para os projetos novos
```

O `template.docx` do modelo fica solto na pasta dele, **fora** do `.lau`, porque é usado por todos os laudos do modelo. Modelos com os `.md` e as variáveis (`variaveis.json` ou o antigo `context.txt`) soltos na pasta do modelo também funcionam.

Numa pasta nova e vazia, `laudo init local-de-crime` cria o `<nome da pasta>.lau`, seleciona o modelo e copia os textos, as variáveis e os `.json` dele. Os outros arquivos do modelo (exceto `.docx`) são copiados para a pasta. O `laudo template <nome>` só seleciona o modelo, sem copiar nada.

Na janela:

- **Arquivo → Novo a partir de modelo…** faz o mesmo no laudo aberto. Se algum arquivo já existir na pasta, o laudo pergunta se deve substituí-lo ou mantê-lo (copiando só os que faltam).
- **Arquivo → Salvar como modelo…** copia os textos e as variáveis do laudo aberto para `<pasta de modelos>/<modelo>/<modelo>.lau` (se o modelo ainda tem arquivos soltos, eles continuam soltos, para quem usa uma versão anterior do laudo). Escolha um modelo da lista ou digite um nome novo (a pasta é criada); com a pasta de modelos ainda vazia, basta digitar o nome do primeiro. Antes de copiar, o laudo mostra os arquivos e quais serão substituídos. Arquivos que já estão no modelo e não existem no laudo não são apagados.

### Subdocumentos (`subdoc`)

`{{p subdoc("capa") }}` insere o `capa.docx`. Ele é procurado na pasta do `.lau`, depois na pasta de modelos compartilhados e, por fim, entre os modelos que já vêm com o laudo (`image_group`).

Para passar valores ao subdocumento: `{{p subdoc("capa", titulo=nome_exame) }}`. Dentro do `capa.docx`, use `{{ titulo }}`.

### Imagens no modelo

`{{ image(caminho, width=50) }}` insere uma imagem. Os tamanhos são em **milímetros**.

- Informe `width` (largura) **ou** `height` (altura), não os dois.
- `max_height` / `max_width` limitam o outro lado: `image(p.reduced, 150, max_height=220)`.
- O arquivo precisa existir. Se não existir, aparece o texto `None` no lugar.

## Configurações

As configurações valem para todos os projetos e ficam no arquivo `~/.config/laudo/config.json` (no Windows, `C:\Users\<você>\.config\laudo\config.json`). Edite pela janela em **Configurações → Preferências…** ou pelo terminal:

| Configuração | Padrão | O que é |
|---|---|---|
| `templates_folder` | (vazio) | **Pasta de modelos**: pasta com uma subpasta por modelo (veja [Modelos compartilhados](#modelos-compartilhados)) |
| `output_name` | `laudo` | **Nome do arquivo gerado**, sem extensão (`.docx` ou `.pdf` é acrescentado). `{pasta}` é trocado pelo nome da pasta, e `{arquivo}`, pelo nome do `.lau` |
| `ai_tool` | `claude` | **Ferramenta de IA** usada em [Edição com IA](#edição-com-ia): `claude`, `opencode` ou `antigravity` |
| `ai_command` | (vazio) | **Comando da IA**: linha de comando completa da sessão, com `{prompt}` (mensagem inicial) e `{system}` (lembrete das regras). Quando preenchido, é usado no lugar de `ai_tool` |
| `open_after_gen` | `false` | **Abrir laudo após gerar**: abre o arquivo no programa padrão do sistema (Word, LibreOffice, leitor de PDF…) depois de **Gerar laudo** ou **Substituir referências**. No terminal, `--no-open` ignora a configuração |
| `editor_font` | (vazio) | **Fonte do editor** de textos (`.md`), por exemplo `Cascadia Code` ou `Georgia`. Vazio usa a fonte monoespaçada padrão do sistema |
| `editor_font_size` | `0` | **Tamanho da fonte do editor** em pontos (`6` a `72`). `0` usa o tamanho padrão do sistema |
| `theme` | `sistema` | **Tema** da janela: `claro`, `escuro` ou `sistema` (igual ao do sistema) |

Exemplo: com `output_name` = `laudo-{pasta}`, gerar o laudo na pasta `caso-123` cria `laudo-caso-123.docx`. Na [pós-edição](#pós-edição), o resultado de **Substituir referências** fica em `laudo-caso-123-final.docx`.

```bash
laudo config                              # mostra todas as configurações
laudo config output_name "laudo-{pasta}"  # muda uma configuração
laudo config templates_folder D:/modelos
laudo config open_after_gen true          # true/false (ou sim/não)
laudo config editor_font "Cascadia Code"  # "" volta para a fonte padrão
laudo config editor_font_size 13          # 0 volta para o tamanho padrão
laudo config theme escuro                 # claro, escuro ou sistema
```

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

## Linha de comando

Os comandos trabalham no `.lau` da pasta atual. Para usar outro, passe `--dir` com o arquivo `.lau` ou a pasta dele (obrigatório quando a pasta tem mais de um).

| Comando | O que faz |
|---|---|
| `laudo` / `laudo gui [arquivo.lau]` | abre a janela principal (padrão: o `.lau` da pasta atual) |
| `laudo gen [arquivo.lau]` | cria o `laudo.docx` |
| `laudo gen --pdf` | cria o `laudo.pdf` |
| `laudo gen --output <arquivo>` | escolhe o arquivo de saída |
| `laudo gen --template <arquivo>` | usa outro modelo |
| `laudo gen --debug [arquivo]` | mostra tudo o que é passado ao modelo (ou salva num arquivo) |
| `laudo gen --pos-edit` | mantém as marcações `${...}` sem numerá-las |
| `laudo config [chave] [valor]` | mostra ou altera as [configurações](#configurações) |
| `laudo compile [arquivo] [--pdf] [--output <arquivo>]` | numera as referências de um laudo gerado com `--pos-edit` (padrão: `laudo.docx` → `laudo-final.docx`, ou `laudo-final.pdf` com `--pdf`) |
| `laudo ai ["<pedido>"] [-f <texto.md>] [--tool <ferramenta>]` | abre neste terminal uma sessão de IA para editar os textos, sem mexer nas marcações do laudo, e confere as marcações ao sair (veja [Edição com IA](#edição-com-ia)). `--check` confere, `--undo` desfaz a última sessão |
| `laudo captions [arquivo.lau]` | abre o editor de imagens |
| `laudo photos [import\|export]` | mostra onde ficam as fotos, ou as move para dentro (`import`) ou para fora (`export`) do `.lau` (veja [Fotos dentro ou fora do `.lau`](#fotos-dentro-ou-fora-do-lau)) |
| `laudo pack` | reúne num `.lau` os arquivos soltos na pasta (`.md`, `context.txt`, `.json`, `template.docx`, `tabelas.docx`) e as legendas antigas (veja [Projetos com arquivos soltos](#projetos-com-arquivos-soltos)) |
| `laudo vars` | mostra as variáveis (nome e valor) em JSON |
| `laudo context [arquivo]` | mostra (ou salva) tudo o que está disponível para o modelo, em JSON |
| `laudo init <nome>` | inicia um projeto a partir de um modelo compartilhado |
| `laudo template <nome>` | seleciona um modelo compartilhado para a pasta |
| `laudo reduce-images <origem> <destino> [--max N]` | reduz imagens: pasta → pasta, ou dentro de um `.docx`/`.odt`. Sem `--max`, pergunta o tamanho (padrão 450 px). Se o destino for igual à origem, os originais são sobrescritos |
| `laudo install-desktop [--remove]` | integra o laudo ao sistema (ou desfaz, com `--remove`): arquivos `.lau` abertos com dois cliques e atalho **Laudo** no menu de aplicativos / Menu Iniciar. Veja [Integração com o sistema](#integração-com-o-sistema) |

### Integração com o sistema

Na janela, use **Ferramentas → Integrar ao sistema…**, ou execute uma vez no terminal:

```bash
laudo install-desktop
```

A partir daí:

- dois cliques num arquivo **`.lau`** o abrem no laudo;
- o **Laudo** aparece no menu de aplicativos (Linux, categoria Escritório) ou no **Menu Iniciar** (Windows). Aberto por ali, ele começa sem nenhum laudo; use **Arquivo → Abrir laudo…** ou **Novo laudo…**.

Versões anteriores também punham **Abrir no laudo** no menu do botão direito; ao integrar de novo, ele sai de lá. Em qualquer sistema, o gerenciador de arquivos continua mostrando o seu próprio **Abrir** para os `.lau`, como para qualquer arquivo.

No Linux, se algo não aparecer logo, saia da sessão e entre de novo.

Tudo abre a janela sem terminal. Se você reinstalar o laudo em outro lugar, execute o comando de novo. Para remover: **Ferramentas → Remover integração com o sistema…** ou `laudo install-desktop --remove`.

## Solução de problemas

| Mensagem | O que fazer |
|---|---|
| `Imagem 'x' … não encontrada nas fotos do laudo` | confira o nome em `image(x)` com os nomes dos arquivos (a mensagem lista os disponíveis) |
| `Grupo de imagens 'x' … não encontrado` | crie o grupo `x` no editor de imagens e ponha fotos nele, ou corrija o nome do grupo |
| `Tabela 'x' … não encontrada` | confira o **Título** da tabela no `tabelas.docx` (Propriedades da Tabela → Texto Alt); a mensagem lista os títulos existentes |
| `tabelas.docx não encontrado` | clique em **Tabelas** para criá-lo, ou coloque um `tabelas.docx` na pasta do `.lau` |
| `Uso inválido de image/image_group na linha …` | deixe o comando sozinho na linha, com o número de colunas no `image_group` |
| `Referência "x" não encontrada` | o `${x}` cita uma foto ou item que não foi inserido no documento |
| `Referência "…" … está duplicada` | o mesmo item (`${Rótulo\|nome}`) foi inserido duas vezes |
| `Template 'x.docx' não encontrado` | a mensagem lista todas as pastas procuradas; adicione o arquivo ou escolha outro modelo com `laudo template <nome>` |
| `No filter named '…'` | esse filtro não existe, ou um filtro do laudo foi usado dentro de um `.md` (só é permitido no modelo) |
| `Há mais de um arquivo .lau em …` | informe qual usar: `laudo gen caso.lau`, ou `--dir caso.lau` nos outros comandos |
| `O arquivo … não existe mais` | o `.lau` foi movido ou renomeado com a janela aberta; volte-o ao lugar e salve |
| `Não foi possível ler ….lau` | o arquivo está corrompido, tem senha ou não é um zip; restaure uma cópia. O laudo não grava por cima dele |
| `… não está em UTF-8` | o texto foi salvo em outra codificação; salve-o como UTF-8 |
| Um `.md`, `template.docx` ou `tabelas.docx` da pasta é ignorado | o laudo usa os de dentro do `.lau`; execute `laudo pack` para incluir (ou trocar) o arquivo |
| Uma variável aparece vazia | abra **Contexto** e confira o nome exato da variável |
| `A interface gráfica não está instalada` | o laudo foi instalado sem a janela; reinstale com `pipx install --force "laudo[gui]"` |
| `LibreOffice não encontrado` | instale o LibreOffice para gerar PDF |
