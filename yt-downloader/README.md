# TubeFlow Downloader

Aplicativo multiplataforma para baixar **vídeos (MP4)**, **músicas (MP3, M4A, FLAC, WAV, OPUS)** e **playlists inteiras** do YouTube, com interface desktop para Windows, modo servidor Web/PWA com **QR Code para Android**, e gerador de executável portátil para computadores de outras pessoas.

## Recursos

- **Playlists completas e seletivas**: analisa playlists e links `watch?v=...&list=...`, exibe todas as faixas para marcação/filtro, acompanha o progresso global (`[3/15]`) e organiza em subpasta ou `.zip`.
- **Modo Celular (Android) & Navegador (PWA)**: interface mobile-first servida por `FastAPI` que pode ser instalada na tela inicial do Android (`Adicionar à tela inicial` no Chrome) e acessada por qualquer dispositivo na rede ou na nuvem.
- **QR Code integrado no Desktop**: clique em **Celular / Web** no aplicativo desktop para iniciar o servidor local, definir um PIN opcional e escanear o QR Code com o celular.
- **Pacote Portátil para Outros PCs**: `build_portable.py` empacota `TubeFlow.exe` junto com `FFmpeg`, `Node.js` e `yt-dlp` para rodar em outros computadores Windows sem instalar Python.
- **Capa e Metadados**: embute título, artista e miniatura nos formatos compatíveis (`MP3`, `M4A`, `FLAC`, `OPUS`, `MP4`).

## Como Usar em Cada Cenário

### 1. No seu Windows (Desktop + Playlists + QR Code)
Dê um duplo clique em `iniciar_sem_console.vbs` (ou `iniciar.bat`), ou rode:

```powershell
.\.venv\Scripts\python.exe app.py
```

Para baixar uma playlist inteira:
1. Cole o link da playlist (ou de um vídeo dentro de uma playlist) e clique em **Analisar**.
2. Use o botão **Itens da Playlist (X/X)** para filtrar ou escolher faixas específicas (todas vêm marcadas por padrão).
3. Garanta que **Baixar playlist inteira** está ativado e clique em **Baixar Agora**.

### 2. No Android (sem instalar nada — via Wi-Fi)
1. Abra o aplicativo no PC e clique no botão **Celular / Web** no topo.
2. O aplicativo inicia o servidor local e mostra um **QR Code** (você também pode definir um PIN opcional).
3. Escaneie o QR Code com a câmera do Android e abra o link no Chrome.
4. *(Opcional)* No menu do Chrome, toque em **Instalar aplicativo** para adicionar o TubeFlow como app na tela inicial.
5. Cole links de músicas, vídeos ou playlists; ao concluir, toque em **Salvar no Dispositivo** ou **Baixar Tudo (.ZIP)** no caso de playlists.

> Caso o Windows Firewall pergunte na primeira vez, permita acesso na rede privada para o celular conseguir alcançar a porta `8765`.

### 3. No Android 100% Independente (via Termux, sem PC)
Se quiser rodar tudo direto no celular sem depender de um computador:
1. Instale o **Termux** (via F-Droid/GitHub), rode `termux-setup-storage` e copie a pasta do projeto.
2. Execute:
```bash
bash android_termux.sh
```
3. Acesse `http://127.0.0.1:8765` no navegador Android.

### 4. No Computador de Outras Pessoas
Você tem duas opções:
- **Sem instalar nada (via Navegador)**:
  - Na mesma rede Wi-Fi, compartilhe o link exibido em **Celular / Web** (ou execute `iniciar_web.bat`).
  - Para uso pela internet (qualquer lugar), suba o repositório via `Dockerfile` / `render.yaml` em serviços como Render, Railway ou VPS e defina `TUBEFLOW_PIN` para proteger o acesso.
- **Executável Portátil Windows (`TubeFlow.exe`)**:
  - Execute `compilar_portatil.bat` (ou `.\.venv\Scripts\python.exe build_portable.py`).
  - Será criada a pasta autossuficiente `dist\TubeFlow\` contendo `TubeFlow.exe`, `web/` e `tools/` (`ffmpeg.exe` e runtime JS). Compacte essa pasta em `.zip` e envie para qualquer outro PC Windows — basta extrair e abrir `TubeFlow.exe`.

## Estrutura do Projeto

- `app.py` — Interface gráfica desktop (`CustomTkinter`).
- `dialogs.py` — Janelas de seleção de itens da playlist e compartilhamento QR Code.
- `downloader.py` — Motor `yt-dlp`, resolução de playlists, progresso global e empacotamento `.zip`.
- `server.py` — Servidor `FastAPI` + API REST + servidor embutido (`EmbeddedWebServer`).
- `web/` — Interface Web/PWA responsiva (`index.html`, `styles.css`, `app.js`, `manifest.json`, `sw.js`, `icon.svg`).
- `config.py` — Presets de formato/qualidade e persistência em `config.json`.
- `build_portable.py` / `compilar_portatil.bat` — Gerador do pacote portátil Windows (`PyInstaller`).
- `Dockerfile` / `render.yaml` / `requirements-server.txt` — Arquivos para hospedagem Web em nuvem.
- `android_termux.sh` — Script de execução local no Android via Termux.
- `tests/test_downloader.py` — Suíte de testes automatizados.

## Testes

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
