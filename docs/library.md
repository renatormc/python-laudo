# laudo como biblioteca Python

Além do programa (janela e linha de comando), o `laudo` pode ser usado dentro de outros projetos Python: para gerar laudos a partir de um sistema próprio, preencher legendas de fotos automaticamente, montar pastas de projeto por script etc.

- [Instalação](#instalação)
- [Visão geral](#visão-geral)
- [Configuração](#configuração)
- [Gerar o documento](#gerar-o-documento)
- [A classe `Project`](#a-classe-project)
- [Legendas das fotos (`laudo.captions`)](#legendas-das-fotos-laudocaptions)
- [Erros](#erros)
- [Exemplos completos](#exemplos-completos)
- [Uso em aplicações web](#uso-em-aplicações-web)
- [Observações](#observações)

---

## Instalação

Adicione o pacote como dependência do seu projeto:

```bash
uv add laudo        # ou: pip install laudo
```

Requer Python 3.13+. Nenhum programa externo é necessário: a biblioteca gera **apenas `.docx`**. Se precisar de PDF, converta o `.docx` com a ferramenta que preferir (veja [PDF](#pdf)).

Instalado assim, **sem** o extra `[gui]`, o pacote não traz a interface gráfica (PySide6 e o terminal embutido): só a biblioteca e a linha de comando. É o indicado para aplicações web, APIs, filas de tarefas e scripts em servidor. Quem quiser também a janela instala `laudo[gui]`.

## Visão geral

A biblioteca trabalha sobre um **arquivo `.lau`**, o mesmo usado pelo programa (veja o [Guia do usuário](https://github.com/renatormc/python-laudo/blob/main/docs/user-guide.md#pasta-do-projeto)):

```
meu_laudo/
├── caso.lau           # textos (.md), variáveis, .json, legendas, template.docx, tabelas.docx e fotos
└── fotos/             # (opcional) as fotos, quando ficam fora do .lau; subpastas viram grupos
```

Toda função que pede o projeto aceita o caminho do `.lau` ou o da pasta. Com a pasta, usa-se o único `.lau` que houver nela; se houver mais de um, a função lança `LaudoError`. Os exemplos abaixo usam as duas formas.

O que o pacote exporta:

| Nome | O que é |
|---|---|
| `laudo.convert(projeto, saida)` | gera o `.docx` |
| `laudo.compile_document(origem, saida)` | numera as referências de um documento gerado com pós-edição |
| `laudo.Project(projeto)` | objeto com tudo de um projeto: textos, variáveis, fotos, legendas e geração |
| `laudo.captions` | funções para listar fotos e ler/alterar legendas e rótulos |
| `laudo.Photo`, `laudo.CaptionUpdate` | tipos usados pelas funções de legenda |
| `laudo.Config` | configuração explícita (pasta de modelos, nome do arquivo gerado) |
| `laudo.LaudoError` e derivados | erros com mensagem pronta para o usuário |
| `laudo.__version__` | versão instalada |

Todos os caminhos aceitam `str` ou `pathlib.Path`, e nenhuma função depende do diretório atual (não é preciso usar `os.chdir`).

## Configuração

Por padrão, a biblioteca lê as preferências do usuário que executa o processo (`~/.config/laudo/config.json`, as mesmas do programa). Num servidor, isso faria o resultado depender da conta do sistema. Passe a configuração explicitamente com `laudo.Config`; assim o arquivo do usuário é ignorado:

```python
from laudo import Config, Project, convert

config = Config(
    templates_folder="/srv/laudo/modelos",   # modelos compartilhados (uma subpasta por modelo)
    output_name="laudo-{pasta}",             # nome padrão do arquivo gerado; {pasta} = nome da pasta, {arquivo} = nome do .lau
)

proj = Project("/srv/casos/123", config=config)
convert("/srv/casos/123", "/srv/casos/123/laudo.docx", config=config)
```

| Campo | Padrão | Uso na biblioteca |
|---|---|---|
| `templates_folder` | `""` | onde procurar o modelo compartilhado escolhido para o laudo (veja [Modelos compartilhados](https://github.com/renatormc/python-laudo/blob/main/docs/user-guide.md#modelos-compartilhados)) |
| `output_name` | `"laudo"` | nome do arquivo quando `generate()`/`compile()` são chamados sem caminho de saída |

`Config()` sem argumentos usa os valores padrão. Os demais campos (fonte do editor, agente de IA…) só valem para o programa.

## Gerar o documento

```python
import laudo

saida = laudo.convert("meu_laudo", "meu_laudo/laudo.docx")
```

A saída precisa terminar em `.docx`; outro formato lança `LaudoError`.

Parâmetros opcionais de `convert`:

| Parâmetro | Padrão | Descrição |
|---|---|---|
| `template` | `None` | caminho de um modelo `.docx`; sem ele, o modelo é procurado como descrito em [Qual modelo é usado](https://github.com/renatormc/python-laudo/blob/main/docs/user-guide.md#qual-modelo-é-usado) |
| `pos_edit` | `False` | deixa as referências `${...}` sem numerar, para editar o documento antes de compilar |
| `config` | `None` | [configuração](#configuração) explícita; `None` lê a do usuário |
| `debug` | `False` | `True` imprime o contexto; um `Path` grava o contexto nesse arquivo (`.pkl` grava em pickle) |

Retorna o `Path` do arquivo gerado.

### Pós-edição

```python
rascunho = laudo.convert("meu_laudo", "meu_laudo/laudo.docx", pos_edit=True)
# ... alguém edita o laudo.docx no Word ...
final = laudo.compile_document(rascunho, "meu_laudo/laudo-final.docx")
```

`compile_document` não altera o arquivo de origem. A saída também precisa ser `.docx`.

### PDF

A biblioteca não converte para PDF: escolha a ferramenta que fizer sentido no seu ambiente (LibreOffice, Microsoft Word, Gotenberg, um serviço de conversão…). Por exemplo, com o LibreOffice:

```python
import subprocess
from pathlib import Path

def para_pdf(docx: Path) -> Path:
    subprocess.run(
        ["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(docx.parent), str(docx)],
        check=True, capture_output=True,
    )
    return docx.with_suffix(".pdf")

pdf = para_pdf(laudo.convert("meu_laudo", "meu_laudo/laudo.docx"))
```

> Ao chamar o LibreOffice várias vezes ao mesmo tempo (ex.: num servidor), dê a cada processo um perfil próprio com `-env:UserInstallation=file:///tmp/perfil-N`; com o mesmo perfil, as conversões simultâneas falham.

## A classe `Project`

`Project` reúne as operações de um laudo. O `.lau` não precisa existir: ele é criado na primeira gravação. Lança `LaudoError` se a pasta não existir. `proj.path` é o caminho do `.lau`, e `proj.folder`, o da pasta.

```python
from laudo import Config, Project

proj = Project("meu_laudo/caso.lau")           # preferências do usuário
proj = Project("meu_laudo", config=Config())   # ignora as preferências (indicado em servidores)
```

### Variáveis

```python
proj.variables()                          # {"requisitante": "Delegacia X", "cols": 2, ...}
proj.update_variables(data_pericia="15/10/2026", cols=3)   # altera/inclui algumas
proj.set_variables({"requisitante": "Delegacia Y"})                 # substitui todas
```

Os valores podem ser `str`, `int`, `float`, `bool`, listas e dicionários (o que cabe em JSON); outros lançam `LaudoError`. Uma variável que já existe mantém o [tipo](https://github.com/renatormc/python-laudo/blob/main/docs/user-guide.md#variáveis) e a descrição se o valor novo servir para ele; senão, o tipo passa a ser o do valor. Datas são texto, `"15/10/2026"`.

### Textos (`.md`)

```python
proj.texts()                    # {"laudo": "laudo.md", "exame_local": "exame local.md"}
proj.read_text("laudo")         # com ou sem ".md"
proj.write_text("conclusao", "# Conclusão\n\nTexto...")
```

`texts()` usa como chave o nome da variável no modelo (espaços viram `_`). Um texto **novo** segue as mesmas regras de nome da janela (nome válido, não repetido, diferente de `pics`); caso contrário, lança `LaudoError`.

### Template e tabelas

```python
proj.set_template("modelos/template.docx")   # copia para o projeto como template.docx
proj.set_tables("modelos/tabelas.docx")      # idem, tabelas.docx
```

Os dois ficam no `.lau`. Um `template.docx` solto na pasta só é usado enquanto não houver um dentro do arquivo; por isso, para trocar o template de um projeto existente, use `set_template`. O `proj.template_path()` devolve o caminho de uma cópia temporária, só para leitura.

### Onde ficam

Variáveis, textos, legendas, template e tabelas ficam no `.lau`. Os métodos que gravam variáveis, textos e documentos não retornam nada. Cada gravação substitui o arquivo de uma vez: quem estiver lendo nunca vê um `.lau` pela metade. Gravações feitas ao mesmo tempo por **processos** diferentes no mesmo projeto podem se sobrepor; nesse caso, use uma trava na sua aplicação.

Em projetos antigos, com os arquivos soltos na pasta (ou em `context/`), a leitura continua funcionando; a primeira gravação (inclusive de uma legenda) cria o `<nome da pasta>.lau` com tudo e apaga os arquivos soltos (os que mudaram de formato ficam também no original, em `laudo/antigo/`, dentro do `.lau`).

### Fotos e legendas

```python
proj.photos()                    # todas as fotos (lista de Photo)
proj.photos("local")             # só as de fotos/local/
proj.groups()                    # ["", "local"]  ("" = fotos soltas em fotos/)
proj.photo("sala")               # uma foto
proj.caption("sala")             # só a legenda
proj.set_caption("sala", "Vista geral da sala")
proj.set_caption("sala", label="Figura")          # só o rótulo
proj.set_captions({"porta": "Porta arrombada", "janela": "Janela"})
proj.clear_caption("sala")
proj.missing_captions()          # fotos ainda sem legenda
proj.export_captions()           # {"sala": {"caption": ..., "label": ...}, ...}
```

São atalhos para as funções de [`laudo.captions`](#legendas-das-fotos-laudocaptions), descritas abaixo.

### Fotos dentro ou fora do `.lau`

As fotos ficam dentro do próprio `.lau` (padrão) ou na pasta `fotos/` ao lado dele; as funções de fotos e legendas funcionam igual nos dois casos. Enquanto o `.lau` não tem fotos dentro, vale a pasta `fotos/`, se ela existir: colocar as fotos nela por script continua funcionando. Sem a pasta, `add_photos()` grava dentro do `.lau`.

```python
proj.photos_inside                      # True: dentro do .lau; False: na pasta fotos/
proj.import_photos()                    # move fotos/ para dentro do .lau
proj.add_photos(["/tmp/sala.jpg"], "local")  # copia fotos para um grupo; nome repetido vira sala_2
proj.export_photos()                    # move para a pasta fotos/
```

- `import_photos()` apaga os originais depois de conferir as cópias. Se outro `.lau` usar a pasta `fotos/`, ela é mantida.
- `export_photos()` renomeia para `fotos-antigas` uma pasta `fotos/` com outras fotos, ou levanta `LaudoError` se outro `.lau` a usar.
- Com as fotos dentro, `Photo.path` é uma cópia temporária, válida enquanto o processo roda: não a altere (a mudança não vai para o `.lau`).

### Geração

```python
proj.template_path()                        # modelo que será usado
proj.context()                              # dicionário entregue ao modelo (útil para depurar)
proj.generate()                             # gera <pasta>/laudo.docx
proj.generate("/tmp/saida.docx", template="outro.docx")
proj.generate(pos_edit=True)                # rascunho para pós-edição
proj.compile()                              # laudo.docx -> laudo-final.docx
```

Como em `convert`, só `.docx` é gerado (veja [PDF](#pdf)).

Sem caminho de saída, o arquivo é criado na pasta do projeto com o nome de `output_name`: o do `Config` passado ao `Project` ou, sem ele, o das preferências do usuário (padrão `laudo`; veja [Configurações](https://github.com/renatormc/python-laudo/blob/main/docs/user-guide.md#configurações)).

## Legendas das fotos (`laudo.captions`)

Funções independentes, que recebem o projeto (o `.lau` ou a pasta) como primeiro argumento:

```python
from laudo import captions
```

### Como as fotos são identificadas

- Fotos são as imagens de `fotos/` (inclusive subpastas) com extensão `.jpg`, `.jpeg`, `.png`, `.tif`, `.tiff` ou `.webp`.
- O **nome** da foto é o nome do arquivo sem extensão: `fotos/local/sala.jpg` → `"sala"`. É o mesmo nome usado em `image(sala)` e `${sala}`.
- Onde se pede um nome, também é aceito o nome com extensão (`"sala.jpg"` ou `"fotos/local/sala.jpg"`), desde que a extensão seja a do arquivo.
- O **grupo** é a subpasta de `fotos/` (`"local"`, `"local/quarto"`), ou `""` para fotos soltas em `fotos/`.
- As legendas e os rótulos ficam no `.lau`, os mesmos do editor de imagens da janela.

### `Photo`

Objeto imutável retornado pelas funções:

| Atributo | Tipo | Descrição |
|---|---|---|
| `name` | `str` | nome da foto (sem extensão) |
| `group` | `str` | subpasta de `fotos/` (`""` se nenhuma) |
| `path` | `Path` | arquivo da imagem |
| `caption` | `str` | legenda (`""` se não houver) |
| `label` | `str` | rótulo efetivo: `"Foto"` (padrão), `"Figura"`, `"Imagem"`… |
| `has_caption` | `bool` | se há legenda não vazia |
| `to_dict()` | `dict` | os campos acima como texto (útil para JSON) |

O rótulo define a numeração: fotos com rótulo `Figura` são numeradas à parte (`Figura 1`, `Figura 2`). No documento, a legenda aparece como `<rótulo> <número> - <legenda>`.

### Consulta

| Função | Retorno |
|---|---|
| `list_photos(pasta, grupo=None)` | `list[Photo]`, ordenada por grupo e nome; `grupo` filtra uma subpasta |
| `list_groups(pasta)` | `list[str]` com os grupos que têm fotos |
| `get_photo(pasta, nome)` | `Photo` |
| `get_caption(pasta, nome)` | `str` |
| `missing_captions(pasta, grupo=None)` | `list[Photo]` sem legenda |
| `export_captions(pasta, grupo=None)` | `{nome: {"caption": ..., "label": ...}}` |
| `resolve_name(pasta, nome)` | nome normalizado (`"sala.jpg"` → `"sala"`) |

`get_photo`, `get_caption` e `resolve_name` lançam `ImageNotFoundError` se a foto não existir; a mensagem lista as fotos disponíveis.

### Alteração

```python
captions.set_caption(pasta, "sala", "Vista geral da sala")        # só a legenda
captions.set_caption(pasta, "sala", label="Figura")               # só o rótulo
captions.set_caption(pasta, "sala", "Vista geral", label="Figura") # os dois
captions.clear_caption(pasta, "sala")
```

`set_caption` retorna a `Photo` atualizada. O valor omitido (`None`) é mantido.

Para várias fotos de uma vez, use `set_captions`, que grava tudo numa única transação. Cada valor pode ser:

| Valor | Efeito |
|---|---|
| `"texto"` | troca a legenda, mantém o rótulo |
| `None` | apaga a legenda |
| `{"caption": "...", "label": "..."}` | troca o que for informado (chaves ausentes são mantidas) |
| `CaptionUpdate(caption=..., label=...)` | igual ao dicionário |

```python
from laudo import CaptionUpdate, captions

atualizadas = captions.set_captions(pasta, {
    "porta": "Porta com sinais de arrombamento",
    "janela": {"label": "Figura"},
    "fachada": CaptionUpdate("Fachada do imóvel", "Imagem"),
})
```

Também aceita uma lista de pares `[("porta", "..."), ("janela", {...})]`. O resultado de `export_captions` pode ser passado de volta a `set_captions` (backup e restauração).

Regras:

- **Tudo ou nada:** todos os nomes e valores são validados antes de gravar. Uma foto inexistente lança `ImageNotFoundError` e nada é alterado.
- A legenda vira **uma linha só**: quebras de linha e espaços repetidos são trocados por um espaço, e as pontas são aparadas.
- O rótulo `"Foto"` é gravado como padrão (vazio); assim ele acompanha o rótulo padrão do programa.
- Informar uma foto sem legenda nem rótulo (`set_caption(pasta, "sala")` ou `{"sala": {}}`) lança `LaudoError`.
- Se o editor de imagens da janela estiver aberto na mesma pasta, ele não percebe a mudança sozinho: feche e abra o editor de novo para vê-la.

## Erros

Todas as falhas previstas derivam de `laudo.LaudoError`, cuja mensagem (em português) pode ser mostrada diretamente ao usuário:

| Erro | Quando |
|---|---|
| `LaudoError` | pasta inexistente, nome inválido, valor inválido, referência `${...}` sem foto… |
| `ImageNotFoundError` | foto ou grupo inexistente (também é `LookupError`) |
| `TemplateNotFoundError` | modelo não encontrado (também é `FileNotFoundError`) |
| `TableNotFoundError` | `table(nome)` sem tabela correspondente no `tabelas.docx` |

```python
import laudo

try:
    laudo.Project("meu_laudo").generate()
except laudo.LaudoError as e:
    print(f"Não foi possível gerar o laudo: {e}")
```

## Exemplos completos

### Montar e gerar um laudo a partir de outro sistema

```python
import shutil
from pathlib import Path

from laudo import Project

def gerar_laudo(caso: dict, fotos: list[tuple[Path, str]], destino: Path) -> Path:
    destino.mkdir(parents=True, exist_ok=True)
    (destino / "fotos").mkdir(exist_ok=True)
    for arquivo, _ in fotos:
        shutil.copy(arquivo, destino / "fotos" / arquivo.name)

    proj = Project(destino)
    proj.set_template("modelos/template.docx")
    proj.update_variables(requisitante=caso["requisitante"], data_pericia=caso["data"])
    proj.write_text("laudo", caso["texto"])
    proj.set_captions({arquivo.stem: legenda for arquivo, legenda in fotos})
    return proj.generate()
```

### Legendas a partir de uma planilha CSV

```python
import csv

from laudo import captions

with open("legendas.csv", encoding="utf-8") as f:        # colunas: foto;legenda;rotulo
    linhas = list(csv.DictReader(f, delimiter=";"))

captions.set_captions("meu_laudo", {
    l["foto"]: {"caption": l["legenda"], "label": l["rotulo"] or None} for l in linhas
})

faltando = captions.missing_captions("meu_laudo")
if faltando:
    print("Sem legenda:", ", ".join(p.name for p in faltando))
```

### Backup e restauração das legendas em JSON

```python
import json
from pathlib import Path

from laudo import captions

dados = captions.export_captions("meu_laudo")
Path("legendas.json").write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")

captions.set_captions("meu_laudo", json.loads(Path("legendas.json").read_text(encoding="utf-8")))
```

## Uso em aplicações web

Um exemplo com FastAPI: cada caso é uma pasta no servidor, as legendas chegam por JSON e o `.docx` é devolvido para download.

```python
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

import laudo

app = FastAPI()
CASOS = Path("/srv/casos")
CONFIG = laudo.Config(templates_folder="/srv/laudo/modelos")
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def projeto(caso: str) -> laudo.Project:
    pasta = (CASOS / caso).resolve()
    if pasta.parent != CASOS:          # impede caminhos como "../outra-pasta"
        raise HTTPException(404)
    try:
        return laudo.Project(pasta, config=CONFIG)
    except laudo.LaudoError:
        raise HTTPException(404)


@app.get("/casos/{caso}/fotos")
def listar_fotos(caso: str) -> list[dict[str, str]]:
    return [p.to_dict() for p in projeto(caso).photos()]


@app.put("/casos/{caso}/legendas")
def alterar_legendas(caso: str, legendas: dict[str, str | dict[str, str]]) -> list[dict[str, str]]:
    try:
        return [p.to_dict() for p in projeto(caso).set_captions(legendas)]
    except laudo.LaudoError as e:
        raise HTTPException(400, str(e))


@app.post("/casos/{caso}/laudo")
async def gerar_laudo(caso: str) -> FileResponse:
    proj = projeto(caso)
    try:
        # a geração é bloqueante: rode fora do event loop
        docx = await run_in_threadpool(proj.generate)
    except laudo.LaudoError as e:
        raise HTTPException(422, str(e))
    return FileResponse(docx, media_type=DOCX, filename=docx.name)
```

Pontos a considerar:

- Casos diferentes podem ser gerados ao mesmo tempo. Gerar o **mesmo caso** em duas requisições simultâneas grava o mesmo arquivo de saída: serialize por caso (uma trava ou fila) ou passe caminhos de saída diferentes.
- A geração é síncrona e pode levar alguns segundos com muitas fotos; em frameworks assíncronos, rode em thread (como acima) ou numa fila de tarefas (Celery, RQ…).
- Valide o nome do caso vindo da URL antes de montar o caminho, como em `projeto()` acima.

## Observações

- A API pública é o que está descrito aqui (`laudo`, `laudo.Project` e `laudo.captions`). Os demais módulos (`laudo.core`, `laudo.db`, `laudo.gui`…) são internos e podem mudar entre versões.
- Gerar o documento cria miniaturas e cópias reduzidas das fotos numa pasta temporária do processo, apagada quando ele termina. Num servidor que fica no ar por muito tempo, elas ocupam espaço até o processo ser reiniciado.
- Cada gravação de legenda, texto ou variável regrava o `.lau` inteiro: para alterar muitas legendas, use `set_captions` uma vez, em vez de `set_caption` em laço. Gravações simultâneas dentro do mesmo processo esperam umas pelas outras; entre processos (ex.: vários workers), use uma trava por caso, senão uma pode desfazer a outra.
