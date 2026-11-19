# Adaptive activation tutorial

Current source: media/help-videos/Konto_aktivieren.mp4, 4K/60 fps, 311 MB.
Public release: media/public/help-videos/activation-5a707b24e20d-hls-v1/.
Contains 480p, 720p and 1080p H.264 Main/30 fps, AAC stereo 128 kbps/48 kHz,
4-second aligned independent HLS segments and a fast-start 720p MP4 fallback.
All media plus fallback: approximately 79 MB; fallback alone: 17 MB.
Source file remains untouched and is not used by the new player.

No media downloads until Play. Native HLS is preferred (including Safari);
otherwise self-hosted hls.js provides automatic bandwidth/viewport adaptation.
A fatal streaming failure falls back once to MP4. Without JS the native MP4
controls remain usable. Closing the card pauses and stops HLS.js segment loading.
The card keeps the existing width, keyboard interaction and collapsed default.

Build with tools/build_help_stream.py using FFmpeg on PATH or imageio-ffmpeg
in the local Python environment. FFmpeg is only a build tool, not needed on the
server. Never regenerate a published URL: change the version directory for a
new source or encoding recipe. Checksums are stored in deploy/help-stream-checksums.json.
Media remains outside Git. Old MP4 files stay available for previously opened pages.

Deploy with deploy/Deploy-HelpStreaming.ps1 -Deploy (no database migration).
The nginx /media/public/ location must serve .m3u8 as application/vnd.apple.mpegurl
and .ts as video/mp2t; deployment checks this via public HTTPS before success.
It installs only the versioned media directory and the targeted player changes,
runs collectstatic, restarts the portal and verifies the rendered HTML and playlist.
No private media directory is exposed and no external video provider is used.

Checks: 39 Django tests; real Chromium native-HLS/HLS.js/MP4-fallback playback,
quality switching, pause/resume and no initial media requests; all audio tracks
decode without errors; production static manifest builds successfully.
Actual iOS/Android hardware and production throughput still require a live check.

References: https://github.com/video-dev/hls.js/blob/v1.7.4/docs/API.md
