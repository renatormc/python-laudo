# Instalando o laudo

O laudo é distribuído pronto para usar: **não precisa de Python** nem de outro instalador. Baixe a versão mais recente em:

**<https://github.com/renatormc/python-laudo/releases/latest>**

Para gerar PDF, instale também o [LibreOffice](https://pt-br.libreoffice.org/baixe-ja/libreoffice-novo/).

## Windows

1. Baixe `laudo-windows-x86_64.zip`.
2. Extraia o zip e coloque a pasta `laudo` num lugar definitivo, por exemplo `C:\Users\<você>\Programas\laudo`. Não execute o programa de dentro do zip.
3. Dê dois cliques em **`laudo.exe`**.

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

Na janela, use **Ferramentas → Integrar ao sistema…** para ter o **Laudo** no menu e abrir arquivos `.lau` com dois cliques. Se mudar o programa de lugar, faça isso de novo.

## Atualizando

O laudo avisa ao abrir quando há uma versão nova; para consultar na hora, use **Ajuda → Verificar atualizações…**.

Feche o laudo, baixe a versão nova e substitua o arquivo (ou a pasta, no Windows) no mesmo lugar. Os nomes não mudam entre as versões, então a integração com o sistema continua valendo. No Linux, repita o `chmod +x`.

## Vindo da instalação com pipx

O laudo não é mais publicado no PyPI, então `pipx upgrade laudo` não traz versões novas. Remova a instalação antiga com `pipx uninstall laudo`, instale como descrito acima e use **Ferramentas → Integrar ao sistema…** de novo. Os laudos e as configurações continuam os mesmos.
