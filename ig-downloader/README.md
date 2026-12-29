# InstaFlow Downloader

Aplicativo desktop e Web/PWA em português para baixar **Reels**, **Posts de vídeo**, **Carrosséis com múltiplos vídeos**, **Stories**, **vídeos de Perfis** e **Áudio (MP3 / M4A / WAV)** do Instagram.

## Recursos

- **Links do aplicativo móvel (`/share/...` e `instagr.am`)**: resolve redirecionamentos automaticamente e remove parâmetros de rastreamento (`?igsh=...`).
- **Formatos de Vídeo**: *Melhor qualidade (Original MP4)*, *Compatível H.264 (WhatsApp / Celular)*, *HD (720p)* e *SD (480p)*.
- **Extração de Áudio**: **MP3 (320 kbps / 192 kbps)**, **M4A (AAC)** e **WAV** via `FFmpeg`, com capa e metadados embutidos quando suportado.
- **Carrosséis e Perfis**: analisa todos os vídeos da coleção e permite selecionar itens específicos (`Selecionar Vídeos`) ou compactar em `.zip` pelo celular.
- **Cookies / Login Opcional**: suporte a modo público, arquivo `cookies.txt` (Netscape) ou cookies de navegador (`Firefox`, `Chrome`, `Edge`, `Brave`) para Stories, Perfis ou casos de limite anônimo do Instagram.
- **Uso no Android e Outros Computadores**: botão **Celular / Web** gera QR Code na rede Wi-Fi para interface PWA instalável no Android, além de gerador portátil `InstaFlow.exe` e `Dockerfile`.

## Como Executar

### No Windows (Interface Desktop)
Dê duplo clique em `iniciar_sem_console.vbs` (ou `iniciar.bat`), ou execute:

```powershell
.\.venv\Scripts\python.exe app.py
```

### No Android / Outro PC (via Wi-Fi + QR Code)
1. Abra o aplicativo no PC e clique em **Celular / Web** no topo.
2. Escaneie o QR Code no Android (ou abra o link exibido no navegador de outro computador).
3. No Chrome do Android, você pode tocar em **Instalar aplicativo** para fixar o InstaFlow na tela inicial.

### Pacote Portátil para Outros Computadores Windows
Execute `compilar_portatil.bat` (ou `.\.venv\Scripts\python.exe build_portable.py`). Será gerada a pasta `dist\InstaFlow\` contendo `InstaFlow.exe`, `web/` e `tools\ffmpeg.exe`, pronta para copiar ou compactar em `.zip`.

## Pasta de Destino Padrão

```text
%USERPROFILE%\Downloads\InstaFlow
```

## Testes

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
