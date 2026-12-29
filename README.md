# FlowDownloader — YouTube, Instagram & TikTok Suite

Pacote completo para baixar vídeos, áudios, playlists, fotos e carrosséis diretamente pelo navegador (**Chrome / Edge**), pelo app desktop (**Windows**) ou pela interface Web/PWA no **Android / outro PC** na mesma rede Wi-Fi.

## O que está incluído

- **`flow-extension/`** (`v1.1.4`) — Extensão Chrome/Edge MV3 com botões direto na aba:
  - **YouTube & YouTube Music (`:8765`)**: MP4 (até 4K/1080p), MP3 320 kbps, M4A, FLAC, playlists completas e botão **Conectar Sessão YT** (caso o YouTube peça confirmação anti-bot).
  - **Instagram (`:8766`)**: Reels, Vídeos (original e H.264 compatível com WhatsApp), **Fotos e Carrosséis (JPG/PNG)**, áudio MP3 e sincronização opcional de sessão para posts que exigem login.
  - **TikTok (`:8767`)**: Vídeos **Sem Marca d'Água**, H.264 compatível com celular/WhatsApp e áudio MP3.
- **`yt-downloader/`** — Servidor + App Desktop TubeFlow (YouTube).
- **`ig-downloader/`** — Servidor + App Desktop InstaFlow (Instagram Vídeos, Fotos & Carrosséis).
- **`tt-downloader/`** — Servidor + App Desktop TikFlow (TikTok).

---

## Instalação Rápida no Windows (para quem recebeu este link)

1. Baixe este repositório (**Code → Download ZIP** e extraia a pasta, ou use `git clone`).
2. Dê dois cliques em **`INSTALAR.bat`** na pasta raiz:
   - Verifica Python 3.10+, **FFmpeg** e **Node.js** (necessário para YouTube). Se faltar algo e o `winget` estiver disponível, o script tenta instalar automaticamente.
   - Cria os ambientes virtuais (`.venv`) de `yt-downloader`, `ig-downloader` e `tt-downloader` e instala todas as dependências Python.
   - Opcionalmente registra a inicialização automática com o Windows para os servidores nunca mais caírem.
3. Carregue a extensão no Chrome / Edge:
   - Abra `chrome://extensions` (ou `edge://extensions`).
   - Ative o **Modo do desenvolvedor** (canto superior direito).
   - Clique em **Carregar sem compactação** (**Load unpacked**).
   - Selecione a pasta **`flow-extension`** dentro desta pasta.
4. Dê dois cliques em **`INICIAR_OCULTO.vbs`** (ou **`INICIAR_SERVIDORES.bat`** para ver os logs no terminal) para deixar os 3 servidores ativos em segundo plano.

---

## Requisitos

- **Windows 10 / 11** (ou Linux/macOS executando `server.py` manualmente).
- **Python 3.10+** (marcar **"Add Python to PATH"** no instalador caso instale manualmente).
- **FFmpeg** (necessário para converter MP3 e unir áudio/vídeo em 1080p+/4K).
- **Node.js** (ou Deno — necessário para decodificação de streams do YouTube no `yt-dlp`).

---

## Por que aparece "Servidores Offline"?

Uma extensão do navegador não executa `yt-dlp` / `FFmpeg` sozinha — ela envia o download para os 3 motores Python locais (`127.0.0.1:8765`, `:8766` e `:8767`). Se você carregou apenas a pasta `flow-extension` no Chrome sem rodar o instalador, vai aparecer offline.

Para resolver em 1 passo: execute **`INSTALAR.bat`** (ele instala dependências, configura a inicialização automática com o Windows e confirma os 3 servidores online). Depois disso, sempre que precisar reiniciar manualmente, basta clicar em **`INICIAR_SERVIDORES.bat`** (ou **`INICIAR_OCULTO.vbs`**).

---

## Solução rápida de problemas

- **Extensão mostra Offline:** dê dois cliques em `INICIAR_SERVIDORES.bat` e veja as mensagens ou confira `flow-extension/launcher/servers.log`.
- **Erro `Extension context invalidated`:** atualize a aba (F5) após atualizar a extensão em `chrome://extensions`.
- **YouTube pedindo confirmação ("Sign in to confirm you're not a bot"):** entre na sua conta Google em `youtube.com` no navegador, abra a extensão → aba **YouTube** → clique em **Conectar Sessão YT** (ou clique direto em **Conectar YT e Tentar** no card da aba **Fila**).
- **Instagram pedindo login em post restrito:** clique no ícone da extensão → aba **Instagram** → **Conectar Sessão IG** (com o Instagram aberto/logado no navegador).
