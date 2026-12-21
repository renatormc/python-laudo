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

1. Abra o programa (comando `laudo`, ou o atalho **Laudo** no menu do sistema) e crie o laudo em **Arquivo → Novo laudo…**. Ele é um único arquivo, com a extensão `.lau`.

2. Coloque as fotos numa pasta `fotos/`, ao lado do arquivo:

   ```
   meu_caso/
   ├── caso.lau     # textos, variáveis, legendas, template e tabelas
   └── fotos/       # as suas fotos
   ```

   Se você já tem um `template.docx`, coloque-o nessa pasta também.

3. Na janela, à esquerda, aparecem **Variáveis** (nome, tipo e valor de cada uma) e cada texto do laudo, todos guardados no `.lau`. Edite e salve com Ctrl+S; o **+** cria um texto novo. No texto, o clique com o botão direito insere fotos (`image`, `image_group`), tabelas, citações de fotos, variáveis e formatação.
   - **Imagens** — escreva as legendas das fotos, renomeie várias de uma vez e organize-as em grupos. Ali você também pode mover as fotos para dentro do `.lau`, para ter um arquivo só.
   - **Gerar laudo** — cria o `laudo.docx` (marque **PDF** para gerar `laudo.pdf`).
   - **Template** / **Tabelas** — abrem o `template.docx` e o `tabelas.docx` no Word/LibreOffice; o que você salvar volta para o `.lau` (se o `tabelas.docx` não existir, ele é criado com os estilos do template).

Para abrir arquivos `.lau` com dois cliques (ou com o botão direito) e ter o programa no menu do sistema, use **Ferramentas → Integrar ao sistema…** (ou `laudo install-desktop`).

Em **Configurações → Preferências…** você pode mudar o nome do arquivo gerado (use `{arquivo}` para incluir o nome do arquivo `.lau`, ou `{pasta}` para o da pasta, ex.: `laudo-{arquivo}`) e marcar **Abrir laudo após gerar** para o documento abrir sozinho no Word/LibreOffice.

Laudos feitos em versões anteriores (arquivos soltos numa pasta) são convertidos ao abrir a pasta: **Arquivo → Converter pasta antiga…**.

Prefere o terminal? Na pasta do laudo, `laudo gen` cria o `laudo.docx`, e `laudo gen --pdf` cria o `laudo.pdf`.

## Escrevendo o laudo

### Textos

Escreva normalmente em Markdown: `# Título`, `## Subtítulo`, `**negrito**`, `*itálico*` e `- listas`.

Cada texto vira uma variável no modelo, com o nome dele. Por exemplo, o texto `laudo` é inserido onde o modelo tiver `{{p laudo|markdown }}`.

### Variáveis

Cadastre-as no item **Variáveis** da janela, com nome, tipo (texto, número, sim/não, data, lista…) e valor. Use `{{ nome }}` nos textos e no modelo.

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

Monte as tabelas no Word, no arquivo `tabelas.docx` do laudo (botão **Tabelas**), e dê um **título** a cada uma (botão direito na tabela → **Propriedades da Tabela** → **Texto Alt** → **Título**). No texto, escreva sozinho na linha:

```
table(Valores)
```

A tabela com o título `Valores` é copiada para esse ponto, com a formatação. No modelo, use `{{p table("Valores") }}`. O botão **Tabelas** abre o `tabelas.docx` (ou cria um, com os estilos do template).

### Editar o documento antes de numerar

Marque **Pós-edição** antes de **Gerar laudo** (ou use `laudo gen --pos-edit`): as marcações `${...}` ficam no documento sem numerar. Edite o `laudo.docx` no Word e depois clique em **Referências** (ou `laudo compile`) para gerar o `laudo-final.docx` numerado.

### Modelos compartilhados (opcional)

Se você guarda os modelos numa pasta (uma subpasta por modelo, cada uma com seu `template.docx`), escolha essa pasta em **Configurações → Preferências…** na janela (ou `laudo config templates_folder <pasta>`). Depois, dentro da pasta do laudo, execute:

```bash
laudo init <nome-do-modelo>
```

Na janela, **Arquivo → Novo a partir de modelo…** faz o mesmo, e **Arquivo → Salvar como modelo…** copia os textos e as variáveis do laudo para o modelo, para reaproveitar nos próximos.

## Outros comandos

| Comando | O que faz |
|---|---|
| `laudo` | abre a janela principal |
| `laudo gen [arquivo.lau] [--pdf]` | gera o laudo |
| `laudo gen --pos-edit` / `laudo compile` | gera sem numerar as referências / numera depois de editar |
| `laudo pack` | reúne num `.lau` os arquivos soltos na pasta (`.md`, `context.txt`, `.json`, `template.docx`, `tabelas.docx`) |
| `laudo captions` | abre só o editor de imagens (legendas, nomes e grupos) |
| `laudo config` | mostra ou altera as configurações (pasta de modelos, nome do arquivo gerado, abrir após gerar) |
| `laudo install-desktop` | faz os arquivos `.lau` abrirem com dois cliques, adiciona **Abrir no laudo** ao menu de contexto deles e coloca o **Laudo** no menu de aplicativos / Menu Iniciar (Dolphin, Nemo, Nautilus e Windows) |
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
