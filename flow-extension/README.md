# FlowDownloader — Extensão Chrome / Edge (YouTube, Instagram & TikTok)

Extensão Manifest V3 que adiciona botões de download **direto dentro das abas do YouTube, Instagram e TikTok**, além de popup completo com seleção de playlist/perfis/carrosséis, fila ao vivo e salvamento automático nos Downloads do navegador.

## Recursos

- **YouTube (`youtube.com`, `m.youtube.com`, `music.youtube.com`)**: `Baixar MP4`, `MP3`, menu `▾` (`4K`, `1080p`, `720p`, `M4A`, `FLAC` e **Baixar Playlist Inteira**), dock em Shorts/Playlists/Music e sincronização opcional **Conectar Sessão YT**.
- **Instagram (`instagram.com`)**: botões rápidos nos cards do feed (`Baixar Foto`, `Baixar MP4`, `H.264`, `MP3`), suporte a fotos/carrosséis (JPG/PNG), dock em Reels/Posts/Stories e botão opcional **Conectar Sessão IG**.
- **TikTok (`tiktok.com`)**: botões direto no feed e dock flutuante com **Sem Marca** (sem marca d'água), **H.264** e **MP3**.
- **Salvamento Automático**: baixa o `.mp4`, `.mp3` ou `.zip` direto para a barra de downloads do navegador.

## Como Instalar / Atualizar no Chrome / Edge

1. Abra `chrome://extensions` (ou `edge://extensions`), ative o **Modo do desenvolvedor**, clique em **Carregar sem compactação** e selecione a pasta `flow-extension`.
   *(Se já estava instalada, clique no ícone **Recarregar `↻`** no card da extensão).*

## Como Ligar os 3 Motores Locais

Execute `launcher\iniciar_servidores_oculto.vbs` (segundo plano) ou `launcher\iniciar_servidores_extensao.bat` — ele inicia automaticamente:
- **TubeFlow** (`127.0.0.1:8765`) — YouTube
- **InstaFlow** (`127.0.0.1:8766`) — Instagram
- **TikFlow** (`127.0.0.1:8767`) — TikTok
