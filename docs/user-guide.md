# laudo — Guia do usuário

Tudo o que dá para fazer com o laudo, da estrutura da pasta a cada filtro disponível nos modelos.

- [Como funciona](#como-funciona)
- [Pasta do projeto](#pasta-do-projeto)
- [Janela principal](#janela-principal)
- [Editor de legendas](#editor-de-legendas)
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

1. O laudo lê a pasta do projeto: variáveis, textos (`.md`) e fotos.
2. Preenche um modelo do Word (`template.docx`) com esse conteúdo.
3. Numera as fotos e as referências (`Foto 1`, `Foto 2`…).
4. Salva o `laudo.docx`, ou o `laudo.pdf` (o PDF precisa do LibreOffice). O nome do arquivo pode ser mudado nas [Configurações](#configurações).

## Pasta do projeto

```
meu_laudo/
├── template.docx        # modelo do Word (veja "Modelos")
├── context.txt          # variáveis: nome = valor
├── dados.json           # (opcional) dados estruturados
├── tabelas.docx         # (opcional) tabelas prontas, inseridas com table(nome)
├── laudo.md             # o seu texto (um ou mais arquivos .md)
├── fotos/               # fotos; subpastas viram grupos
│   ├── porta.jpg
│   └── local/
│       ├── sala.jpg
│       └── cozinha.jpg
└── .laudo/              # criada automaticamente: legendas e cache de imagens
```

- Se existir uma subpasta `context/`, os arquivos `context.txt`, `.json` e `.md` são lidos **dela**, e não da pasta do projeto.
- A pasta `.laudo/` guarda as legendas (`pics.sqlite`) e as cópias reduzidas das fotos (`thumbs/`). Não a apague, a menos que queira perder as legendas.

## Janela principal

Execute `laudo` dentro da pasta do projeto (ou `laudo gui <pasta>`), use **Abrir no laudo** no menu de contexto da pasta ou abra o **Laudo** pelo menu do sistema (veja [Integração com o sistema](#integração-com-o-sistema)). Para trocar de pasta: **Arquivo → Abrir pasta…** (Ctrl+O).

A janela é um editor dos arquivos da pasta (ou da subpasta `context/`, quando existir):

- **À esquerda**, **Variáveis** e, abaixo de **TEXTOS (.md)**, cada arquivo `.md`. Os botões embaixo da lista (ou o clique com o botão direito) criam (**+**, Ctrl+N), excluem (**−**, Del — o arquivo vai para a lixeira) e renomeiam (**✎**, F2 ou dois cliques) os textos.
- **No centro**, o item selecionado:
  - **Variáveis** é um formulário com as variáveis do `context.txt` (nome e valor). Nomes inválidos ou repetidos ficam em vermelho. Ao salvar, os comentários (`#`) e a ordem do arquivo são mantidos.
  - Um texto abre no editor, com cores para títulos, listas, `{{ variáveis }}`, `image(...)`, `table(...)`, `[[seções]]` e `${referências}`. Acima do editor aparece como inserir o texto no modelo (ex.: `{{p exame_local|markdown }}`).
  - Clique com o botão direito no texto para inserir, no ponto clicado:

    | Menu | Insere |
    |---|---|
    | **Inserir imagem** | `image(nome)`. As fotos aparecem separadas por grupo (subpasta de `fotos/`), com a legenda |
    | **Inserir grupo de imagens** | `image_group(grupo, colunas)`. Pergunta o número de colunas |
    | **Inserir tabela** | `table(título)`, com os títulos das tabelas do `tabelas.docx` |
    | **Citar foto** | `${nome}`, que vira "3" em "Foto 3" (veja [Numeração automática](#numeração-automática)) |
    | **Inserir variável** | `{{ nome }}`, com as variáveis do `context.txt` (inclusive as ainda não salvas) |
    | **Formatação** | título 1/2/3, texto normal, negrito, itálico, item de lista e seção `[[nome]]` |

    `image`, `image_group`, `table` e seções precisam ficar sozinhos na linha: se a linha clicada tiver texto, eles entram na linha de baixo.
- **Embaixo**, o resultado das ações (por exemplo, o **Contexto**).

**Ctrl+S** salva todos os arquivos alterados. Itens alterados aparecem com `*` na lista e no título da janela, e o laudo pergunta antes de fechar ou trocar de pasta.

A lista acompanha a pasta: arquivos `.md` criados, apagados ou alterados em outro programa aparecem (ou são recarregados) sozinhos. Se um arquivo com alterações não salvas mudar fora do laudo, a barra de status avisa, e salvar grava a versão do editor.

Barra de ferramentas (também no menu **Laudo**):

| Botão | O que faz |
|---|---|
| **Salvar** | grava os arquivos alterados (Ctrl+S) |
| **Gerar laudo** (F5) | salva e cria o `laudo.docx` na pasta (o nome pode ser mudado nas [Configurações](#configurações)). Marque **PDF** para criar o `laudo.pdf`. Marque **Pós-edição** para manter as marcações `${...}` sem numerar (veja [Pós-edição](#pós-edição)) |
| **Substituir referências** (F6) | numera as referências `${...}` do `laudo.docx` gerado com pós-edição e cria o `laudo-final.docx` (ou `laudo-final.pdf` com **PDF** marcado) |
| **Legendas** | abre o editor de legendas |
| **Contexto** | salva e mostra **tudo** o que está disponível para o modelo (variáveis, textos, fotos). Útil para descobrir o nome exato de uma variável |
| **Editar template** | abre no Word/LibreOffice o `template.docx` usado pelo laudo, na mesma ordem do **Gerar laudo** (veja [Qual modelo é usado](#qual-modelo-é-usado)). Se for o template de um modelo compartilhado, a barra de status avisa: as alterações valem para todos os laudos que usam aquele modelo |
| **Editar tabelas** | abre no Word/LibreOffice o `tabelas.docx` do laudo (veja [Tabelas prontas](#tabelas-prontas)). Se ele não existir, o laudo pergunta e cria um novo com os estilos do template |
| **Agente de IA** (Ctrl+Shift+I) | abre, num painel da própria janela, o Claude Code, opencode ou Antigravity, já instruído a editar os textos e as legendas das fotos sem mexer nas marcações do laudo (veja [Edição com IA](#edição-com-ia)) |

No menu **Arquivo** também ficam **Novo a partir de modelo…** e **Salvar como modelo…** (veja [Modelos compartilhados](#modelos-compartilhados)).

No menu **Configurações → Preferências…** (Ctrl+,) ficam a pasta de modelos, o nome do arquivo gerado, a opção **Abrir laudo após gerar**, a fonte do editor de textos e a ferramenta de IA (veja [Configurações](#configurações)).

No menu **Ferramentas → Reduzir imagens…** dá para reduzir imagens grandes de uma pasta, ou dentro de um `.docx`/`.odt`. No mesmo menu, **Integrar ao sistema…** e **Remover integração com o sistema…** fazem o mesmo que o `laudo install-desktop` (veja [Integração com o sistema](#integração-com-o-sistema)).

**Ajuda → Guia do usuário** (tecla F1) abre este guia no navegador.

As tarefas rodam em segundo plano. Se algo falhar, uma janela mostra o erro e os detalhes.

## Editor de legendas

Aberto pelo botão **Legendas** (ou por `laudo captions`).

- Mostra todas as fotos de `fotos/`, cada uma com um campo de legenda.
- Cada foto também tem um **rótulo** (`Foto`, `Figura`, `Imagem`… ou qualquer texto digitado). O padrão é `Foto`. O rótulo define a numeração: fotos com rótulo `Figura` são numeradas à parte, como `Figura 1`, `Figura 2`.
- Se houver subpastas em `fotos/`, aparece no topo um botão para cada grupo (subpasta): clique num grupo para ver só as fotos dele, ou em **Todos** para ver todas. Fotos soltas direto em `fotos/` ficam em **(sem grupo)**.
- A caixa de busca filtra pelo nome do arquivo ou pela legenda (dentro do grupo selecionado).
- Clique numa foto para vê-la grande. Nessa tela:
  - **Anterior / Próxima** navegam entre as fotos.
  - **Enter** guarda a legenda, copia o texto para a área de transferência e passa para a próxima foto.
- Clique em **Salvar** para gravar as legendas. Fechar sem salvar descarta as alterações.

No laudo, a legenda aparece junto da foto como `<rótulo> 3 - <legenda>` (por exemplo, `Foto 3 - <legenda>`).

## Escrevendo o texto

Cada arquivo `.md` vira uma variável com o nome do arquivo (espaços viram `_`):

| Arquivo | Variável |
|---|---|
| `laudo.md` | `laudo` |
| `exame local.md` | `exame_local` |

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

Escreva `{{ variavel }}` para usar qualquer variável do `context.txt` ou de um arquivo `.json`:

```
Os exames foram iniciados às {{ inicio_pericia }}.
```

Dentro dos arquivos `.md` você pode usar os filtros nativos do Jinja (`{{ nome|upper }}`), mas **não** os [filtros](#filtros) do laudo. Esses só funcionam no modelo.

## Variáveis

### `context.txt`

```
# linhas começando com # são comentários
requisitante = Delegacia de Anápolis
data_pericia = 15/10/2026
cols = 2
```

- Um `nome = valor` por linha. Linhas sem `=` são ignoradas.
- Na janela, o item **Variáveis** edita este arquivo como um formulário.
- Todo valor é **texto**. Use um filtro quando precisar de uma data ou de um número: `{{ data_pericia|data_simples }}`, `{{ cols|int }}`.

### Arquivos `.json`

Cada arquivo `.json` vira uma variável com o nome do arquivo. Com o `pessoas.json`:

```json
[{"nome": "João", "gender": "M"}, {"nome": "Maria", "gender": "F"}]
```

você pode escrever `{% for p in pessoas %}{{ p.nome }}{% endfor %}` no modelo.

## Fotos

Coloque as imagens (`.jpg`, `.jpeg`, `.png`, `.tif`, `.tiff`, `.webp`) em `fotos/`. Subpastas viram **grupos**: as fotos de `fotos/local/` pertencem ao grupo `local`.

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

Cada foto tem: `refname` (nome), `caption` (legenda), `group` (grupo), `label` (rótulo definido no editor de legendas; padrão `"Foto"`), `path` (arquivo original), `reduced` (cópia usada no documento) e `thumb` (miniatura).

Para inserir uma grade de fotos diretamente no modelo:

```
{{p subdoc("image_group", pics=pics.group("anexo"), cols=2) }}
```

O `image_group` também aceita `image_width=<mm>` para forçar a largura de todas as fotos.

Para esconder uma foto de uma lista, comece o nome dela com `_` e use a função `filter_dashes`: `filter_dashes(pics.all(), "refname")`.

## Tabelas prontas

O texto do laudo é escrito em markdown, mas markdown não é bom para tabelas: não dá para mesclar células, escolher larguras de coluna, pintar o cabeçalho, alinhar números à direita ou pôr uma foto dentro de uma célula. E muitas vezes a tabela já existe pronta: veio de uma planilha, de outro laudo ou de um relatório de ferramenta forense, e é mais fácil colar no Word e ajustar lá do que reescrever.

Para esses casos, monte as tabelas direto no Word, do jeito que devem aparecer no laudo, e deixe o resto do texto no `.md`. O laudo copia cada tabela tal como está, com toda a formatação, para o ponto do texto onde você indicar. Assim você usa o Word para o que ele faz melhor (tabelas) e continua escrevendo o texto em markdown.

Todas as tabelas ficam num único arquivo, `tabelas.docx`, na pasta do projeto (ou em `context/`), e cada uma é identificada pelo seu **título**:

Na janela, o botão **Editar tabelas** abre o `tabelas.docx`. Se ele ainda não existir, o laudo cria um a partir do template do laudo (o mesmo usado pelo **Gerar laudo**): o arquivo novo traz os estilos, a numeração e a configuração de página do template, mas não o conteúdo nem o cabeçalho e o rodapé. Assim, as tabelas montadas nele usam os mesmos estilos do laudo final. O arquivo novo vem com uma tabela de exemplo de título `Exemplo`, que pode ser apagada. Sem template, ele é criado em branco.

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
- **Variáveis não são substituídas** dentro do `tabelas.docx`: um `{{ cidade }}` numa célula aparece no laudo como `{{ cidade }}`. Para tabelas com valores do `context.txt` ou com uma linha por item, monte a tabela no próprio modelo com `{%tr for … %}` (veja [Modelos](#modelos)).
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
| `open` | abre um texto no editor (rolando até uma linha ou selecionando um trecho) ou abre o editor de legendas (`captions=1`) |
| `captions` | lista as fotos de `fotos/` com grupo, rótulo, legenda atual e arquivo |
| `caption` | altera a legenda (e, se pedido, o rótulo) de uma ou mais fotos |
| `message` | escreve um aviso no painel de resultados |
| `save` | salva as alterações não salvas (textos e legendas) |
| `gen` | gera o laudo (docx, PDF ou com pós-edição) e vê se deu erro |
| `compile` | numera as referências de um laudo gerado com pós-edição |
| `context` | vê tudo o que o modelo recebe (variáveis, textos, fotos) |
| `check` | confere as marcações do laudo desde o início da sessão |

Basta pedir, por exemplo: "gere o laudo em PDF", "me mostre onde você alterou", "padronize as legendas das fotos" ou "veja as fotos e escreva as legendas". No Claude Code e no Antigravity essas chamadas já vêm autorizadas; o opencode pode pedir sua permissão para rodar o `curl`. Erros da geração pedida pelo agente aparecem no painel de resultados, sem janela de erro. A API existe só enquanto a janela do laudo está aberta (o `laudo ai` no terminal não tem essas ações).

**As marcações do laudo são protegidas.** A sessão começa com a IA lendo o arquivo `.laudo/ai/instrucoes.md`, que diz para não alterar, durante toda a sessão:

- seções `[[nome]]`;
- as linhas `image(...)`, `image_group(...)`, `table(...)` e `tabela(...)`;
- as referências `${nome}` e `${Rótulo|nome}` (por exemplo, não trocar `${sala}` pelo número da foto);
- as variáveis `{{ ... }}` e os comandos `{% ... %}`;
- os demais arquivos (`context.txt`, `.docx`, `fotos/`).

O arquivo também traz a lista das fotos e dos grupos que existem (para a IA citar só fotos que existem) e a instrução de não inventar fatos. No Claude Code, um lembrete dessas regras também vai nas instruções de sistema da sessão.

**Conferência:** quando a sessão termina (você sai da ferramenta ou clica em **Encerrar**), o laudo compara os textos com o início da sessão. Se alguma marcação foi removida, alterada ou acrescentada, ou se a IA mexeu num arquivo fora da sessão, aparece um aviso com a lista e a pergunta se você quer desfazer. Para conferir a qualquer momento, use **Laudo → Conferir marcações após a IA**.

**Desfazer:** **Laudo → Desfazer edição da IA** volta os textos e as legendas das fotos ao que eram no início da última sessão (a cópia fica em `.laudo/ai/backup/`).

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
3. Clique em **Substituir referências** (ou `laudo compile`). As referências são numeradas e o resultado vai para `laudo-final.docx` (`<nome configurado>-final.docx`) (ou `laudo-final.pdf` com **PDF** marcado / `--pdf`).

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

1. O `template.docx` da pasta do projeto; senão,
2. o modelo indicado em `.laudo/.template`, procurado em `<pasta de modelos>/<nome>/template.docx` (a pasta de modelos é definida nas [Configurações](#configurações)).

O `laudo gen --template <arquivo>` usa um arquivo específico.

### Modelos compartilhados

Mantenha uma pasta com uma subpasta por modelo e escolha-a como **Pasta de modelos** em **Configurações → Preferências…** (ou `laudo config templates_folder <pasta>`):

```
modelos/
└── local-de-crime/
    ├── template.docx
    ├── context.txt      # copiado para os projetos novos
    └── laudo.md         # copiado para os projetos novos
```

Numa pasta de projeto nova e vazia, `laudo init local-de-crime` seleciona o modelo e copia os outros arquivos dele (tudo, exceto `.docx`) para o projeto (para a subpasta `context/`, se existir). O `laudo template <nome>` só seleciona o modelo, sem copiar nada.

Na janela:

- **Arquivo → Novo a partir de modelo…** faz o mesmo que o `laudo init`. Se algum arquivo já existir na pasta, o laudo pergunta se deve substituí-lo ou mantê-lo (copiando só os que faltam).
- **Arquivo → Salvar como modelo…** copia os `.md` e o `context.txt` do laudo aberto para `<pasta de modelos>/<modelo>/`. Escolha um modelo da lista ou digite um nome novo (a pasta é criada). Antes de copiar, o laudo mostra os arquivos e quais serão substituídos. Arquivos que já estão no modelo e não existem no laudo não são apagados.

### Subdocumentos (`subdoc`)

`{{p subdoc("capa") }}` insere o `capa.docx`. Ele é procurado na pasta do projeto, depois na pasta de modelos compartilhados e, por fim, entre os modelos que já vêm com o laudo (`image_group`).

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
| `output_name` | `laudo` | **Nome do arquivo gerado**, sem extensão (`.docx` ou `.pdf` é acrescentado). `{pasta}` é trocado pelo nome da pasta do projeto |
| `ai_tool` | `claude` | **Ferramenta de IA** usada em [Edição com IA](#edição-com-ia): `claude`, `opencode` ou `antigravity` |
| `ai_command` | (vazio) | **Comando da IA**: linha de comando completa da sessão, com `{prompt}` (mensagem inicial) e `{system}` (lembrete das regras). Quando preenchido, é usado no lugar de `ai_tool` |
| `open_after_gen` | `false` | **Abrir laudo após gerar**: abre o arquivo no programa padrão do sistema (Word, LibreOffice, leitor de PDF…) depois de **Gerar laudo** ou **Substituir referências**. No terminal, `--no-open` ignora a configuração |
| `editor_font` | (vazio) | **Fonte do editor** de textos (`.md`), por exemplo `Cascadia Code` ou `Georgia`. Vazio usa a fonte monoespaçada padrão do sistema |
| `editor_font_size` | `0` | **Tamanho da fonte do editor** em pontos (`6` a `72`). `0` usa o tamanho padrão do sistema |

Exemplo: com `output_name` = `laudo-{pasta}`, gerar o laudo na pasta `caso-123` cria `laudo-caso-123.docx`. Na [pós-edição](#pós-edição), o resultado de **Substituir referências** fica em `laudo-caso-123-final.docx`.

```bash
laudo config                              # mostra todas as configurações
laudo config output_name "laudo-{pasta}"  # muda uma configuração
laudo config templates_folder D:/modelos
laudo config open_after_gen true          # true/false (ou sim/não)
laudo config editor_font "Cascadia Code"  # "" volta para a fonte padrão
laudo config editor_font_size 13          # 0 volta para o tamanho padrão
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

O `moeda_extenso` precisa de um número: use `{{ valor|float|moeda_extenso }}` para valores do `context.txt`.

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
| `str_list` | `str_list(relatores, revisores)` | separa textos divididos por `, ` numa única lista, ignorando valores vazios: `"a, b"`, `"c"` → `['a', 'b', 'c']` |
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

Todos os comandos aceitam `--dir <pasta>` para trabalhar em outra pasta (padrão: a pasta atual).

| Comando | O que faz |
|---|---|
| `laudo` / `laudo gui [pasta]` | abre a janela principal (padrão: a pasta atual) |
| `laudo gen` | cria o `laudo.docx` |
| `laudo gen --pdf` | cria o `laudo.pdf` |
| `laudo gen --output <arquivo>` | escolhe o arquivo de saída |
| `laudo gen --template <arquivo>` | usa outro modelo |
| `laudo gen --debug [arquivo]` | mostra tudo o que é passado ao modelo (ou salva num arquivo) |
| `laudo gen --pos-edit` | mantém as marcações `${...}` sem numerá-las |
| `laudo config [chave] [valor]` | mostra ou altera as [configurações](#configurações) |
| `laudo compile [arquivo] [--pdf] [--output <arquivo>]` | numera as referências de um laudo gerado com `--pos-edit` (padrão: `laudo.docx` → `laudo-final.docx`, ou `laudo-final.pdf` com `--pdf`) |
| `laudo ai ["<pedido>"] [-f <texto.md>] [--tool <ferramenta>]` | abre neste terminal uma sessão de IA para editar os textos, sem mexer nas marcações do laudo, e confere as marcações ao sair (veja [Edição com IA](#edição-com-ia)). `--check` confere, `--undo` desfaz a última sessão |
| `laudo captions` | abre o editor de legendas |
| `laudo vars` | mostra as variáveis do `context.txt` |
| `laudo context [arquivo]` | mostra (ou salva) tudo o que está disponível para o modelo, em JSON |
| `laudo init <nome>` | inicia um projeto a partir de um modelo compartilhado |
| `laudo template <nome>` | seleciona um modelo compartilhado para a pasta |
| `laudo reduce-images <origem> <destino> [--max N]` | reduz imagens: pasta → pasta, ou dentro de um `.docx`/`.odt`. Sem `--max`, pergunta o tamanho (padrão 450 px). Se o destino for igual à origem, os originais são sobrescritos |
| `laudo install-desktop [--remove]` | integra o laudo ao sistema (ou desfaz, com `--remove`): opção **Abrir no laudo** no menu de contexto das pastas (Dolphin, Nemo, Nautilus ou Explorador do Windows) e atalho **Laudo** no menu de aplicativos / Menu Iniciar. Veja [Integração com o sistema](#integração-com-o-sistema) |

### Integração com o sistema

Na janela, use **Ferramentas → Integrar ao sistema…**, ou execute uma vez no terminal:

```bash
laudo install-desktop
```

A partir daí:

- o **Laudo** aparece no menu de aplicativos (Linux, categoria Escritório) ou no **Menu Iniciar** (Windows). Aberto por ali, ele começa na sua pasta pessoal; use **Arquivo → Abrir pasta…**;
- clique com o botão direito numa pasta de laudo (ou no espaço vazio dentro dela) e escolha **Abrir no laudo**. Funciona em:

  | Gerenciador de arquivos | Onde aparece |
  |---|---|
  | **Dolphin** (KDE Plasma) | direto no menu |
  | **Nemo** (Cinnamon / Linux Mint) | direto no menu |
  | **Nautilus / Arquivos** (GNOME, Ubuntu) | direto no menu se o pacote `python3-nautilus` (ou `nautilus-python`) estiver instalado; sem ele, em **Scripts → Abrir no laudo** |
  | **Explorador de Arquivos** (Windows) | direto no menu (no Windows 11, em **Mostrar mais opções**) |

  Se a opção não aparecer, feche e abra o gerenciador de arquivos (no GNOME: `nautilus -q`; no Cinnamon: `nemo -q`). No GNOME, se você instalar o `python3-nautilus` depois, execute a integração de novo para trocar o script pelo item direto no menu.

Tudo abre a janela sem terminal. Se você reinstalar o laudo em outro lugar, execute o comando de novo. Para remover: **Ferramentas → Remover integração com o sistema…** ou `laudo install-desktop --remove`.

## Solução de problemas

| Mensagem | O que fazer |
|---|---|
| `Imagem 'x' … não encontrada na pasta fotos/` | confira o nome em `image(x)` com os nomes dos arquivos (a mensagem lista os disponíveis) |
| `Grupo de imagens 'x' … não encontrado` | crie `fotos/x/` com fotos, ou corrija o nome do grupo |
| `Tabela 'x' … não encontrada` | confira o **Título** da tabela no `tabelas.docx` (Propriedades da Tabela → Texto Alt); a mensagem lista os títulos existentes |
| `tabelas.docx não encontrado` | crie o `tabelas.docx` na pasta do projeto (ou em `context/`) |
| `Uso inválido de image/image_group na linha …` | deixe o comando sozinho na linha, com o número de colunas no `image_group` |
| `Referência "x" não encontrada` | o `${x}` cita uma foto ou item que não foi inserido no documento |
| `Referência "…" … está duplicada` | o mesmo item (`${Rótulo\|nome}`) foi inserido duas vezes |
| `Template 'x.docx' não encontrado` | a mensagem lista todas as pastas procuradas; adicione o arquivo ou corrija o `.laudo/.template` |
| `No filter named '…'` | esse filtro não existe, ou um filtro do laudo foi usado dentro de um `.md` (só é permitido no modelo) |
| Uma variável aparece vazia | abra **Contexto** e confira o nome exato da variável |
| `A interface gráfica não está instalada` | o laudo foi instalado sem a janela; reinstale com `pipx install --force "laudo[gui]"` |
| `LibreOffice não encontrado` | instale o LibreOffice para gerar PDF |
