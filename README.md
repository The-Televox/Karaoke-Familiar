# Karaokê Local (Rede Wi-Fi)

Aplicativo de karaokê simples feito para rodar na mesma rede Wi-Fi de casa (100% LAN). O painel principal fica em um computador Windows ou Linux, e o pessoal usa o celular lendo o QR Code para enviar músicas do YouTube e votar.

## Como usar (sem instalar Python)

O compilado já reúne o runtime necessário, `yt-dlp` (busca no YouTube) e as interfaces web.

1. Coloque o computador e os celulares na **mesma rede Wi-Fi**.
2. Baixe o pacote do seu sistema em **[Releases](https://github.com/The-Televox/Karaoke-Familiar/releases/latest)**:
   - **Windows:** baixe `KaraokeFamiliar-Windows.exe` e dê dois cliques. *(Se o Firewall do Windows perguntar, clique em **Permitir** para os celulares acessarem a rede local.)*
   - **Linux:** baixe `KaraokeFamiliar-Linux.tar.gz`, extraia, garanta permissão (`chmod +x KaraokeFamiliar`) e execute `./KaraokeFamiliar`.
3. O navegador deve abrir o painel (ex.: `http://localhost:8000`).
4. No celular, escaneie o QR Code exibido no painel, informe seu nome (vínculo por IP) e envie músicas ou vote na fila.

## Rodando pelo código-fonte (Python)

```bash
pip install -r requirements.txt
python3 server.py
