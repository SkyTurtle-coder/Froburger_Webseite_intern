"""Build immutable VOD HLS renditions and a 720p MP4 fallback from the tutorial."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "media/help-videos/Konto_aktivieren.mp4"
DIGEST = "5a707b24e20dc5d149975cfd95cab052c568942b61f0aebb214c5c7cb5121c17"
DEST = ROOT / "media/public/help-videos/activation-5a707b24e20d-hls-v1"


def main():
    with SOURCE.open("rb") as source:
        assert hashlib.file_digest(source, "sha256").hexdigest() == DIGEST, "Source changed: use a new release directory"
    if (DEST / "checksums.json").exists():
        raise SystemExit("Release already built. Do not overwrite published video URLs.")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    DEST.mkdir(parents=True, exist_ok=True)
    levels = [(480, "1000k", "2000k", "3.1"), (720, "1900k", "3800k", "3.1"), (1080, "3600k", "7200k", "4.0")]
    command = [ffmpeg, "-hide_banner", "-y", "-threads", "4", "-i", str(SOURCE),
               "-filter_complex_threads", "2", "-filter_complex",
               "[0:v]fps=30,split=3[v0][v1][v2];[v0]scale=854:480[v480];[v1]scale=1280:720[v720];[v2]scale=1920:1080[v1080]"]
    for height, rate, buffer, level in levels:
        command += ["-map", f"[v{height}]", "-map", "0:a:0", "-c:v", "libx264", "-threads", "4",
                    "-preset", "veryfast", "-crf", "22", "-maxrate", rate, "-bufsize", buffer,
                    "-profile:v", "main", "-level:v", level, "-pix_fmt", "yuv420p",
                    "-g", "120", "-keyint_min", "120", "-sc_threshold", "0",
                    "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
                    "-map_metadata", "-1", "-movflags", "+faststart", str(DEST / f"{height}.mp4")]
    with (DEST / "encode.log").open("w") as log:
        subprocess.run(command, stdout=log, stderr=log, check=True)
    master = ["#EXTM3U", "#EXT-X-VERSION:3"]
    for height, _, _, level in levels:
        folder = DEST / str(height)
        folder.mkdir(exist_ok=True)
        subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(DEST / f"{height}.mp4"),
                        "-map", "0:v:0", "-map", "0:a:0", "-c", "copy", "-f", "hls",
                        "-hls_time", "4", "-hls_playlist_type", "vod", "-hls_flags", "independent_segments",
                        "-hls_segment_filename", str(folder / "segment-%03d.ts"), str(folder / "index.m3u8")], check=True)
        lines = (folder / "index.m3u8").read_text().splitlines()
        segments = []
        for index, line in enumerate(lines):
            if line.startswith("#EXTINF:"):
                duration = float(line.split(":")[1].rstrip(","))
                segments.append(((folder / lines[index + 1]).stat().st_size, duration))
        peak = int(max(size * 8 / duration for size, duration in segments) * 1.1)
        average = int(sum(size for size, _ in segments) * 8 / sum(duration for _, duration in segments))
        width = {480: 854, 720: 1280, 1080: 1920}[height]
        codec = "4d401f" if level == "3.1" else "4d4028"
        master += [f'#EXT-X-STREAM-INF:BANDWIDTH={peak},AVERAGE-BANDWIDTH={average},RESOLUTION={width}x{height},FRAME-RATE=30.000,CODECS="avc1.{codec},mp4a.40.2"', f"{height}/index.m3u8"]
    (DEST / "master.m3u8").write_text("\n".join(master) + "\n", encoding="ascii")
    (DEST / "720.mp4").rename(DEST / "fallback.mp4")
    for height in (480, 1080):
        (DEST / f"{height}.mp4").unlink()
    files = {}
    for file in sorted(DEST.rglob("*")):
        if file.is_file() and file.suffix in {".ts", ".m3u8", ".mp4"}:
            with file.open("rb") as stream:
                files[file.relative_to(DEST).as_posix()] = hashlib.file_digest(stream, "sha256").hexdigest()
    (DEST / "checksums.json").write_text(json.dumps(files, indent=2) + "\n")
    print(f"Built {len(files)} files; {sum((DEST / f).stat().st_size for f in files) / 1e6:.1f} MB total", flush=True)


if __name__ == "__main__":
    main()
