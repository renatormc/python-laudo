# Instalando o laudo

O laudo é instalado direto do GitHub com o `pipx`. Não há instalador nem pacote no PyPI.

## Antes de instalar

- [Python](https://www.python.org/downloads/) 3.13 ou mais novo
- [Git](https://git-scm.com/downloads)
- [pipx](https://pipx.pypa.io/stable/installation/) (depois de instalá-lo, execute `pipx ensurepath` e abra um terminal novo)
- [LibreOffice](https://pt-br.libreoffice.org/baixe-ja/libreoffice-novo/), só para gerar PDF

## Instalando

Escolha uma versão na [lista de tags](https://github.com/renatormc/python-laudo/tags) e coloque-a depois do `@`:

```bash
pipx install "git+https://github.com/renatormc/python-laudo.git@v0.8.0"
```

Para usar o código mais recente, que pode ter mudanças ainda não lançadas numa versão, instale o branch `main`:

```bash
pipx install "git+https://github.com/renatormc/python-laudo.git@main"
```

Abra o programa com o comando `laudo`, ou `laudo pasta-do-laudo` para abrir um laudo.

Se o pipx usar um Python mais antigo que o 3.13, indique o certo com `--python`, por exemplo `pipx install --python 3.13 "git+https://…"`.

## Menu do sistema e arquivos `.lau`

O pipx só cria o comando `laudo`. O atalho no menu e a abertura de arquivos `.lau` com dois cliques são opcionais.

### Windows

Para criar o atalho no Menu Iniciar, execute no PowerShell:

```powershell
$atalho = (New-Object -ComObject WScript.Shell).CreateShortcut("$([Environment]::GetFolderPath('Programs'))\Laudo.lnk")
$atalho.TargetPath = (Get-Command laudo).Source
$atalho.Save()
```

Para os arquivos `.lau`, clique com o botão direito em um deles, escolha **Abrir com → Escolher outro aplicativo**, aponte para o `laudo.exe` (o comando `(Get-Command laudo).Source` mostra onde ele está) e marque a opção de usar sempre esse aplicativo.

### Linux

Execute no terminal:

```bash
app=$(command -v laudo)
icon=$(ls "$(pipx environment --value PIPX_LOCAL_VENVS)"/laudo/lib/python3*/site-packages/laudo/gui/assets/icon.png)
share=~/.local/share
mkdir -p "$share"/applications "$share"/mime/packages "$share"/icons/hicolor/256x256/{apps,mimetypes}

# Ícone do programa e dos arquivos .lau
cp "$icon" "$share"/icons/hicolor/256x256/apps/laudo.png
cp "$icon" "$share"/icons/hicolor/256x256/mimetypes/application-x-laudo.png

# Entrada no menu
cat > "$share"/applications/laudo.desktop <<EOF
[Desktop Entry]
Type=Application
Name=Laudo
Comment=Editor de laudos
Icon=laudo
Exec="$app" %f
Terminal=false
MimeType=application/x-laudo;
Categories=Office;
StartupWMClass=laudo
EOF

# Tipo de arquivo .lau
cat > "$share"/mime/packages/laudo.xml <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="application/x-laudo">
    <comment>Laudo</comment>
    <sub-class-of type="application/zip"/>
    <glob pattern="*.lau"/>
  </mime-type>
</mime-info>
EOF

update-mime-database "$share"/mime
update-desktop-database "$share"/applications
```

Se algo não aparecer logo, saia da sessão e entre de novo. Ao atualizar o laudo, não é preciso repetir os comandos.

Para desfazer (vale também para a integração feita pela janela nas versões até a 0.6.1):

```bash
share=~/.local/share
rm -f "$share"/applications/laudo.desktop "$share"/mime/packages/laudo.xml
rm -f "$share"/icons/hicolor/256x256/{apps/laudo,mimetypes/application-x-laudo}.png
update-mime-database "$share"/mime
update-desktop-database "$share"/applications
```

## Atualizando

**Ajuda → Verificar atualizações…** consulta se há uma versão nova e mostra o comando para instalá-la. Feche o laudo e instale por cima, com `--force` e a versão desejada:

```bash
pipx install --force "git+https://github.com/renatormc/python-laudo.git@v0.8.0"
```

O mesmo comando serve para voltar a uma versão anterior. Quem usa o branch `main` repete o comando com `@main`. Não use `pipx upgrade laudo`: numa instalação feita por tag, ele continua na mesma versão.

## Removendo

```bash
pipx uninstall laudo
```

Os seus laudos e as configurações não são apagados.

## Vindo do instalador ou do AppImage

As versões 0.6.0 a 0.7.0 também foram distribuídas como programa pronto. Ele não recebe mais versões novas, e a verificação de atualizações dele não avisa sobre as próximas. Os laudos e as configurações continuam os mesmos depois da troca.

- **Windows**: remova o **Laudo** em **Configurações → Aplicativos** (ou apague a pasta, se usava o `.zip` da 0.6.0) e instale como descrito acima.
- **Linux**: apague o AppImage, instale como descrito acima e refaça a parte do [menu do sistema](#linux), porque a entrada antiga aponta para o AppImage.

## Vindo da instalação antiga pelo PyPI

Se você instalou com `pipx install laudo`, use o comando de instalação acima com `--force`: o PyPI não recebe mais versões novas.
