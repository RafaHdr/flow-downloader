# TikFlow Downloader

Aplicativo desktop e Web/PWA para baixar **vídeos do TikTok sem marca d'água**, links curtos (`vm.tiktok`, `vt.tiktok`), **perfis**, **coleções**, **sons** e **áudio (MP3 / M4A / WAV)** — integrado também à extensão **FlowDownloader** para baixar direto na aba do navegador.

## Recursos

- **Sem marca d'água por padrão**: seleciona automaticamente os fluxos limpos (`Sem marca d'água` ou `Compatível H.264 / WhatsApp`) e permite baixar o original com marca d'água opcionalmente.
- **Extração de Áudio**: **MP3 (320 kbps / 192 kbps)**, **M4A (AAC)** e **WAV** via `FFmpeg`.
- **Perfis, Coleções e Sons**: analisa os vídeos recentes (`/@usuario`), permite selecionar itens específicos e compacta múltiplos vídeos em `.zip` no modo Web/Android.
- **Android e Outros PCs**: botão **Celular / Web** gera QR Code para a interface PWA na porta `8767`, além de gerador de executável portátil (`TikFlow.exe`).

## Como Executar

- Desktop: duplo clique em `iniciar_sem_console.vbs` ou `.\.venv\Scripts\python.exe app.py`
- Servidor Web / Extensão: `iniciar_web.bat` ou via `../flow-extension` (`launcher/iniciar_servidores_oculto.vbs`)
- Testes: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`
