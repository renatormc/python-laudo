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

No Windows, o instalador já cuida disso. No Linux, na janela, use **Ferramentas → Integrar ao sistema…** para ter o **Laudo** no menu e abrir arquivos `.lau` com dois cliques. Se mudar o programa de lugar, faça isso de novo.

## Atualizando

O laudo avisa ao abrir quando há uma versão nova; para consultar na hora, use **Ajuda → Verificar atualizações…**.

Feche o laudo e baixe a versão nova.

- **Windows**: execute o instalador novo; ele substitui a versão instalada. Se você usava o `.zip` da versão 0.6.0, instale e depois apague a pasta antiga.
- **Linux**: substitua o AppImage no mesmo lugar e repita o `chmod +x`. O nome não muda entre as versões, então a integração com o sistema continua valendo.

## Vindo da instalação com pipx

O laudo não é mais publicado no PyPI, então `pipx upgrade laudo` não traz versões novas. Remova a instalação antiga com `pipx uninstall laudo`, instale como descrito acima e use **Ferramentas → Integrar ao sistema…** de novo. Os laudos e as configurações continuam os mesmos.
