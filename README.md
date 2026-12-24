# Karaokê Local (Rede Wi-Fi)

Aplicativo de karaokê simples feito pra rodar na mesma rede Wi-Fi de casa (totalmente LAN). O painel principal fica numa maquina win/linux e o pessoal usa o celular lendo o QR Code pra mandar músicas do YouTube e votar.

## Como rodar

1. Garanta que o win/linux e os celulares estejam no mesmo Wi-Fi.
2. Abra o terminal na pasta do projeto e rode:

```bash
python3 server.py
```

3. Abra no navegador o endereço que aparecer no terminal (normalmente `http://localhost:8000`).
4. No celular, é só apontar a câmera pro QR Code que aparece no painel, colocar o nome (cadastro único por IP) e escolher entre mandar música ou votar.

*(Opcional)* Para funcionar a busca automática de karaokê no YouTube pelo nome da música, precisa ter o `yt-dlp` instalado:

```bash
pip install yt-dlp
```

Se não tiver, ainda dá pra colar o link do YouTube direto.

## O que tem em cada pasta

- **Raiz (`/`)** — onde fica o servidor principal (`server.py`), o gerador de QR Code (`qr.py`) e a imagem de modelo do painel (`Modelo.jpeg`).
- **`static/`** — arquivos das telas e scripts do painel do notebook e da página dos celulares (HTML, CSS e JS).
- **`data/`** — salva os dados da sessão em `state.json` (nomes por IP, queue, música atual e notas anteriores). Se quiser zerar tudo pra uma festa nova, é só apagar esse arquivo com o servidor parado.
- **`__pycache__/`** — cache automático que o próprio Python cria quando roda; pode ignorar ou apagar sem problema.
