# laudo

Escreva o laudo em **Markdown**, coloque as fotos numa pasta e receba um documento **Word (.docx)** ou **PDF** pronto, montado a partir de um modelo.

## Instalação

Você precisa do **Python 3.13+** e do **pipx** ([como instalar o pipx](https://github.com/renatormc/python-laudo/blob/main/docs/install-pipx.md)). Depois, execute:

```bash
pipx install "laudo[gui]"
```

O `[gui]` instala também a janela do programa. Sem ele, ficam só a linha de comando e a [biblioteca](https://github.com/renatormc/python-laudo/blob/main/docs/library.md).

Para gerar PDF, instale também o [LibreOffice](https://pt-br.libreoffice.org/baixe-ja/libreoffice-novo/).

Para atualizar depois: `pipx upgrade laudo`

> Instalou uma versão anterior com `pipx install laudo`? Reinstale com `pipx install --force "laudo[gui]"` para continuar recebendo a janela nas atualizações.

## Primeiros passos

1. Crie uma pasta para o laudo:

   ```
   meu_laudo/
   ├── template.docx    # o modelo do Word
   ├── context.txt      # (opcional) variáveis
   ├── laudo.md         # o seu texto
   ├── tabelas.docx     # (opcional) tabelas prontas
   └── fotos/           # as suas fotos
   ```

2. Abra o programa dentro dessa pasta:

   ```bash
   cd meu_laudo
   laudo
   ```

3. Na janela, à esquerda, aparecem **Variáveis** (o `context.txt`, editado como formulário) e cada arquivo `.md` da pasta. Edite e salve com Ctrl+S; o **+** cria um texto novo. No texto, o clique com o botão direito insere fotos (`image`, `image_group`), tabelas, citações de fotos, variáveis e formatação.
   - **Legendas** — escreva uma legenda para cada foto.
   - **Gerar laudo** — cria o `laudo.docx` (marque **PDF** para gerar `laudo.pdf`).
   - **Editar template** / **Editar tabelas** — abrem o `template.docx` e o `tabelas.docx` no Word/LibreOffice (se o `tabelas.docx` não existir, ele é criado com os estilos do template).

Para abrir o laudo pelo menu do sistema ou clicando com o botão direito numa pasta, use **Ferramentas → Integrar ao sistema…** (ou `laudo install-desktop`).

Em **Configurações → Preferências…** você pode mudar o nome do arquivo gerado (use `{pasta}` para incluir o nome da pasta do laudo, ex.: `laudo-{pasta}`) e marcar **Abrir laudo após gerar** para o documento abrir sozinho no Word/LibreOffice.

Prefere o terminal? `laudo gen` cria o `laudo.docx`, e `laudo gen --pdf` cria o `laudo.pdf`.

## Escrevendo o laudo

### Texto (arquivos `.md`)

Escreva normalmente em Markdown: `# Título`, `## Subtítulo`, `**negrito**`, `*itálico*` e `- listas`.

Cada arquivo `.md` vira uma variável no modelo, com o nome do arquivo. Por exemplo, o `laudo.md` é inserido onde o modelo tiver `{{p laudo|markdown }}`.

### Variáveis (`context.txt`)

Uma variável por linha:

```
requisitante = Delegacia de Anápolis
data_pericia = 15/10/2026
```

Use-as no modelo ou no texto como `{{ requisitante }}`.

### Fotos

Coloque as fotos em `fotos/`. Subpastas viram grupos (por exemplo, `fotos/local/`).

Dentro do texto:

| Você escreve | Resultado |
|---|---|
| `image(foto1)` | insere a foto `foto1.jpg` com a legenda |
| `image_group(local, 3)` | insere todas as fotos de `fotos/local/`, 3 por linha (qualquer número de colunas funciona) |
| `${foto1}` | o número dessa foto, ex.: "Conforme Foto ${foto1}" → "Conforme Foto 3" |

- Escreva `image(...)` e `image_group(...)` **sozinhos na linha** (caso contrário, a geração para e mostra a linha a corrigir).
- As fotos são numeradas automaticamente na ordem em que aparecem no documento.
- `${foto1}` só funciona se a foto tiver sido inserida com `image` ou `image_group`; caso contrário, a geração para com um erro.

### Tabelas

Monte as tabelas no Word, num arquivo `tabelas.docx` na pasta do laudo, e dê um **título** a cada uma (botão direito na tabela → **Propriedades da Tabela** → **Texto Alt** → **Título**). No texto, escreva sozinho na linha:

```
table(Valores)
```

A tabela com o título `Valores` é copiada para esse ponto, com a formatação. No modelo, use `{{p table("Valores") }}`. O botão **Editar tabelas** abre o `tabelas.docx` (ou cria um, com os estilos do template).

### Editar o documento antes de numerar

Marque **Pós-edição** antes de **Gerar laudo** (ou use `laudo gen --pos-edit`): as marcações `${...}` ficam no documento sem numerar. Edite o `laudo.docx` no Word e depois clique em **Substituir referências** (ou `laudo compile`) para gerar o `laudo-final.docx` numerado.

### Modelos compartilhados (opcional)

Se você guarda os modelos numa pasta (uma subpasta por modelo, cada uma com seu `template.docx`), escolha essa pasta em **Configurações → Preferências…** na janela (ou `laudo config templates_folder <pasta>`). Depois, dentro da pasta do laudo, execute:

```bash
laudo init <nome-do-modelo>
```

Na janela, **Arquivo → Novo a partir de modelo…** faz o mesmo, e **Arquivo → Salvar como modelo…** copia os `.md` e o `context.txt` do laudo para a pasta do modelo, para reaproveitar nos próximos.

## Outros comandos

| Comando | O que faz |
|---|---|
| `laudo` | abre a janela principal |
| `laudo gen [--pdf]` | gera o laudo |
| `laudo gen --pos-edit` / `laudo compile` | gera sem numerar as referências / numera depois de editar |
| `laudo captions` | abre só o editor de legendas |
| `laudo config` | mostra ou altera as configurações (pasta de modelos, nome do arquivo gerado, abrir após gerar) |
| `laudo install-desktop` | coloca o **Laudo** no menu de aplicativos / Menu Iniciar e adiciona **Abrir no laudo** ao menu das pastas (Dolphin, Nemo, Nautilus e Windows) |
| `laudo reduce-images fotos fotos` | reduz fotos grandes (você escolhe o tamanho máximo). **Sobrescreve os originais**: use outra pasta de destino para preservá-los |
| `laudo --help` | lista todos os comandos e opções |

## Documentação completa

O [guia do usuário](https://github.com/renatormc/python-laudo/blob/main/docs/user-guide.md) cobre todo o resto: seções dentro dos arquivos `.md`, dados em `.json`, grupos de fotos no modelo, tabelas prontas, numeração de tabelas e figuras, pós-edição, configurações, modelos compartilhados e a lista completa de filtros e funções.

Para usar o laudo dentro de outro programa Python (gerar laudos, manipular legendas das fotos), veja [laudo como biblioteca](https://github.com/renatormc/python-laudo/blob/main/docs/library.md):

```python
from laudo import Project

proj = Project("meu_laudo")
proj.set_caption("sala", "Vista geral da sala")
proj.generate()          # gera o .docx
```

## Licença

MIT
