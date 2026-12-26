# laudo

Escreva o laudo em **Markdown**, coloque as fotos numa pasta e receba um documento **Word (.docx)** ou **PDF** pronto, montado a partir de um modelo.

## Instalação

O laudo é instalado direto do GitHub com o [pipx](https://pipx.pypa.io/stable/installation/). É preciso ter o Python 3.13 ou mais novo e o [Git](https://git-scm.com/downloads):

```bash
# uma versão específica (veja as tags em https://github.com/renatormc/python-laudo/tags)
pipx install "git+https://github.com/renatormc/python-laudo.git@v0.9.0"

# ou o código mais recente
pipx install "git+https://github.com/renatormc/python-laudo.git@main"
```

Depois, abra o programa com o comando `laudo`. Para gerar PDF, instale também o [LibreOffice](https://pt-br.libreoffice.org/baixe-ja/libreoffice-novo/).

O [guia de instalação](https://github.com/renatormc/python-laudo/blob/main/docs/install.md) explica como atualizar, pôr o programa no menu do sistema e migrar do instalador ou do AppImage.

## Primeiros passos

1. Abra o programa e crie o laudo em **Arquivo → Novo laudo…**. Ele é uma pasta: as fotos e os documentos gerados ficam à vista, e os textos, as variáveis, o template e as tabelas, numa subpasta oculta (`.laudo`), editados pela janela.

2. Clique em **Imagens → Adicionar…** e escolha as fotos.

   Se você já tem um `template.docx`, importe-o em **Laudo → Importar template…**.

3. Na janela, à esquerda, aparecem **Variáveis** (nome, tipo e valor de cada uma) e cada texto do laudo. Edite e salve com Ctrl+S; o **+** cria um texto novo. No texto, o clique com o botão direito insere fotos (`image`, `image_group`), tabelas, citações de fotos, variáveis e formatação.
   - **Imagens** — escreva as legendas das fotos, renomeie várias de uma vez e organize-as em grupos.
   - **Gerar laudo** — cria o `laudo.docx` (marque **PDF** para gerar `laudo.pdf`).
   - **Template** / **Tabelas** — abrem o `template.docx` e o `tabelas.docx` no Word/LibreOffice (se o `tabelas.docx` não existir, ele é criado com os estilos do template).

4. Para guardar ou enviar o laudo, use **Arquivo → Fechar laudo (compactar em .lau)**: a pasta vira um único arquivo `.lau`. Para voltar a trabalhar nele, use **Arquivo → Abrir .lau para edição…**.

Para abrir o programa pelo menu do sistema e os arquivos `.lau` com dois cliques, veja [Menu do sistema e arquivos `.lau`](https://github.com/renatormc/python-laudo/blob/main/docs/install.md#menu-do-sistema-e-arquivos-lau).

Em **Configurações → Preferências…** você pode mudar o nome do arquivo gerado (use `{pasta}` para incluir o nome da pasta do laudo, ex.: `laudo-{pasta}`).

Laudos feitos em versões anteriores (arquivos soltos ou à vista numa pasta) são convertidos ao abrir a pasta: **Arquivo → Abrir laudo…**.

## Escrevendo o laudo

### Textos

Escreva normalmente em Markdown: `# Título`, `## Subtítulo`, `**negrito**`, `*itálico*` e `- listas`.

Cada texto vira uma variável no modelo, com o nome dele. Por exemplo, o texto `laudo` é inserido onde o modelo tiver `{{p laudo|markdown }}`.

### Variáveis

Cadastre-as no item **Variáveis** da janela, com nome, tipo (texto, número, sim/não, data, lista…) e valor. Use `{{ nome }}` nos textos e no modelo.

### Fotos

Adicione as fotos em **Imagens → Adicionar…** e organize-as em grupos (por exemplo, `local`).

Dentro do texto:

| Você escreve | Resultado |
|---|---|
| `image(foto1)` | insere a foto `foto1.jpg` com a legenda |
| `image_group(local, 3)` | insere todas as fotos do grupo `local`, 3 por linha (qualquer número de colunas funciona) |
| `${foto1}` | o número dessa foto, ex.: "Conforme Foto ${foto1}" → "Conforme Foto 3" |

- Escreva `image(...)` e `image_group(...)` **sozinhos na linha** (caso contrário, a geração para e mostra a linha a corrigir).
- As fotos são numeradas automaticamente na ordem em que aparecem no documento.
- `${foto1}` só funciona se a foto tiver sido inserida com `image` ou `image_group`; caso contrário, a geração para com um erro.

### Tabelas

Monte as tabelas no Word, no arquivo `tabelas.docx` do laudo (botão **Tabelas**), e dê um **título** a cada uma (botão direito na tabela → **Propriedades da Tabela** → **Texto Alt** → **Título**). No texto, escreva sozinho na linha:

```
table(Valores)
```

A tabela com o título `Valores` é copiada para esse ponto, com a formatação. No modelo, use `{{p table("Valores") }}`. O botão **Tabelas** abre o `tabelas.docx` (ou cria um, com os estilos do template).

### Editar o documento antes de numerar

Marque **Pós-edição** antes de **Gerar laudo**: as marcações `${...}` ficam no documento sem numerar. Edite o `laudo.docx` no Word e depois clique em **Referências** para numerá-las (por padrão, no próprio arquivo; dá para escolher outro destino).

### Modelos compartilhados (opcional)

Se você guarda os modelos numa pasta (um laudo pronto em `.lau`, ou uma subpasta com `template.docx`, por modelo), escolha essa pasta em **Configurações → Preferências…**. Depois, **Arquivo → Novo a partir de modelo…** pede o modelo e o local e cria um laudo com os textos, as variáveis e o template dele, e **Arquivo → Salvar como modelo…** guarda o laudo como um modelo `.lau`, para reaproveitar nos próximos.

## Documentação completa

O [guia do usuário](https://github.com/renatormc/python-laudo/blob/main/docs/user-guide.md) cobre todo o resto: seções dentro dos arquivos `.md`, dados em `.json`, grupos de fotos no modelo, tabelas prontas, numeração de tabelas e figuras, pós-edição, configurações, modelos compartilhados e a lista completa de filtros e funções.

## Licença

MIT
