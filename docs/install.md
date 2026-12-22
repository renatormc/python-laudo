# Instalando o laudo

O laudo é distribuído pronto para usar: **não precisa de Python** nem de outro instalador. Baixe a versão mais recente em:

**<https://github.com/renatormc/python-laudo/releases/latest>**

Para gerar PDF, instale também o [LibreOffice](https://pt-br.libreoffice.org/baixe-ja/libreoffice-novo/).

## Windows

1. Baixe `laudo-windows-x86_64-setup.exe` e execute-o. Não é preciso ser administrador: o programa é instalado só para o seu usuário.
2. Abra o **Laudo** pelo Menu Iniciar.

O instalador já cria o atalho e faz os arquivos `.lau` abrirem com dois cliques. Para remover o programa, use **Configurações → Aplicativos** do Windows; os seus laudos não são apagados.

O Windows pode mostrar o aviso "O Windows protegeu o computador", porque o programa não tem assinatura digital: clique em **Mais informações → Executar assim mesmo**.

## Linux

Baixe `laudo-linux-x86_64.AppImage`, coloque-o num lugar definitivo e dê permissão de execução:

```bash
mkdir -p ~/Applications
mv ~/Downloads/laudo-linux-x86_64.AppImage ~/Applications/
chmod +x ~/Applications/laudo-linux-x86_64.AppImage
~/Applications/laudo-linux-x86_64.AppImage
```

Funciona em distribuições x86_64 com glibc 2.35 ou mais nova (Ubuntu 22.04, Debian 12, Fedora 36 e posteriores). Se aparecer um erro sobre **FUSE**, instale o pacote `fuse3` da sua distribuição, ou execute com `--appimage-extract-and-run`.

## Menu do sistema e arquivos `.lau`

No Windows, o instalador já cuida disso.

No Linux, para ter o **Laudo** no menu de aplicativos e abrir arquivos `.lau` com dois cliques, execute no terminal (ajuste a primeira linha se o AppImage estiver em outro lugar):

```bash
app=~/Applications/laudo-linux-x86_64.AppImage
share=~/.local/share
mkdir -p "$share"/applications "$share"/mime/packages "$share"/icons/hicolor/256x256/{apps,mimetypes}

# Ícone do programa e dos arquivos .lau
(cd "$(mktemp -d)" && "$app" --appimage-extract laudo.png >/dev/null &&
  cp squashfs-root/laudo.png "$share"/icons/hicolor/256x256/apps/laudo.png &&
  cp squashfs-root/laudo.png "$share"/icons/hicolor/256x256/mimetypes/application-x-laudo.png)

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

Se algo não aparecer logo, saia da sessão e entre de novo. Se mudar o programa de lugar, execute os comandos de novo.

Para desfazer (vale também para a integração feita pela janela nas versões até a 0.6.1):

```bash
share=~/.local/share
rm -f "$share"/applications/laudo.desktop "$share"/mime/packages/laudo.xml
rm -f "$share"/icons/hicolor/256x256/{apps/laudo,mimetypes/application-x-laudo}.png
update-mime-database "$share"/mime
update-desktop-database "$share"/applications
```

## Atualizando

O laudo avisa ao abrir quando há uma versão nova; para consultar na hora, use **Ajuda → Verificar atualizações…**.

Feche o laudo e baixe a versão nova.

- **Windows**: execute o instalador novo; ele substitui a versão instalada. Se você usava o `.zip` da versão 0.6.0, instale e depois apague a pasta antiga.
- **Linux**: substitua o AppImage no mesmo lugar e repita o `chmod +x`. O nome não muda entre as versões, então a entrada no menu continua valendo.

## Vindo da instalação com pipx

O laudo não é mais publicado no PyPI, então `pipx upgrade laudo` não traz versões novas. Remova a instalação antiga com `pipx uninstall laudo` e instale como descrito acima (no Linux, refaça também a parte do menu do sistema). Os laudos e as configurações continuam os mesmos.
