# Karaokê Local (Rede Wi-Fi)

Aplicativo de karaokê simples feito pra rodar na mesma rede Wi-Fi de casa (totalmente LAN). O painel principal fica numa máquina Windows ou Linux e o pessoal usa o celular lendo o QR Code pra mandar músicas do YouTube e votar.

## Como usar (sem precisar instalar Python)

Os executáveis prontos já vêm com Python, `yt-dlp` (busca no YouTube) e todas as telas embutidos.

1. Garanta que o computador e os celulares estejam no **mesmo Wi-Fi**.
2. Baixe a versão do seu sistema na página de **[Releases](https://github.com/The-Televox/Karaoke-Familiar/releases/latest)**:
   - **Windows:** baixe `KaraokeFamiliar-Windows.exe` e dê **dois cliques**. *(Se o Firewall do Windows pedir permissão na primeira vez, clique em **Permitir** para os celulares conseguirem acessar pela rede Wi-Fi.)*
   - **Linux:** baixe `KaraokeFamiliar-Linux.tar.gz`, extraia e rode `./KaraokeFamiliar`.
3. O navegador vai abrir automaticamente no painel do karaokê (ex: `http://localhost:8000`).
4. No celular, aponte a câmera pro QR Code que aparece no painel, coloque seu nome (cadastro único por IP) e escolha entre mandar música ou votar.

## Rodando pelo código-fonte (com Python)

Se preferir rodar direto pelo Python:

```bash
pip install -r requirements.txt
python3 server.py
```

*(O `yt-dlp` é opcional: sem ele, ainda dá pra colar o link do YouTube direto.)*

### Compilando o executável localmente

```bash
pip install -r requirements-build.txt
pyinstaller --clean --noconfirm karaoke.spec
```

O executável será gerado na pasta `dist/`.

### Publicando uma nova Release automática (Windows + Linux)

O GitHub Actions compila automaticamente o `.exe` (Windows) e o `.tar.gz` (Linux) e publica na aba **Releases** sempre que uma tag `v*` é enviada:

```bash
git tag v1.0.0
git push origin v1.0.0
```

Também é possível disparar o build manualmente pela aba **Actions → Build e Release Executáveis → Run workflow**.

## O que tem em cada pasta

- **Raiz (`/`)** — servidor principal ([server.py](server.py)), gerador de QR Code ([qr.py](qr.py)), arquivos de build ([karaoke.spec](karaoke.spec), [requirements.txt](requirements.txt)) e imagem de modelo ([Modelo.jpeg](Modelo.jpeg)).
- **`static/`** — arquivos das telas e scripts do painel e da página dos celulares (HTML, CSS e JS).
- **`data/`** — salva os dados da sessão em `state.json` (nomes por IP, fila, música atual e notas anteriores). Se quiser zerar tudo pra uma festa nova, é só apagar esse arquivo com o servidor parado.
- **`.github/workflows/`** — automação do GitHub Actions que gera os executáveis prontos para Windows e Linux.
