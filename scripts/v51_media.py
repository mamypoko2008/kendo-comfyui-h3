"""Prepare uploaded media for ComfyUI."""
from io import BytesIO
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
import uuid

import av

MAX_MEDIA_BYTES = 32 * 1024**2
VIDEO_NAME = re.compile(r"v51-video-[0-9a-f]{32}\.mp4")
UPSCALE_NAME = re.compile(r"v51-upscale-[0-9a-f]{32}\.mp4")
AUDIO_NAME = re.compile(r"v51-audio-[0-9a-f]{32}\.wav")
CONVERSIONS = BoundedSemaphore(2)


def demuxer(data, kind):
    iso_media = data[4:8] == b"ftyp"
    if kind == "video":
        if iso_media:
            return "mov"
        raise ValueError("Video Ref ต้องเป็นไฟล์ MP4")
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        return "wav"
    if data.startswith(b"fLaC"):
        return "flac"
    if data.startswith(b"ID3") or (len(data) >= 2 and data[0] == 255 and data[1] & 224 == 224):
        return "mp3"
    if iso_media:
        return "mov"
    raise ValueError("Audio Ref ต้องเป็น WAV, MP3, FLAC หรือ M4A")


def video_has_audio(path):
    with av.open(str(path), format="mov") as container:
        return bool(container.streams.audio)


def save_upscale_source(data, directory):
    if not 0 < len(data) <= MAX_MEDIA_BYTES:
        raise ValueError("Upscale MP4 must be at most 32 MiB")
    demuxer(data, "video")
    try:
        with av.open(BytesIO(data), format="mov") as container:
            video = next((stream for stream in container.streams.video
                          if not stream.disposition.attached_pic & stream.disposition), None)
            if video is None:
                raise ValueError("No video stream in the MP4")
            if min(video.width, video.height) < 16 or max(video.width, video.height) > 2048 \
                    or video.width * video.height > 1920 * 1088:
                raise ValueError("Upscale input must be at most about 2 MP with neither side over 2048 pixels")
            duration = float(video.duration * video.time_base) if video.duration else 0
            if not 0 < duration <= 30:
                raise ValueError("Upscale input must have a video duration between 0 and 30 seconds")
            if next(container.decode(video), None) is None:
                raise ValueError("The MP4 contains no decodable video")
    except av.error.FFmpegError as error:
        raise ValueError("Could not read the upscale MP4") from error
    name = f"v51-upscale-{uuid.uuid4().hex}.mp4"
    with TemporaryDirectory(dir=directory) as temporary:
        source = Path(temporary) / name
        source.write_bytes(data)
        source.replace(directory / name)
    return name


def save_media(data, directory, kind):
    input_format = demuxer(data, kind)
    is_video = kind == "video"
    extension = "mp4" if is_video else "wav"
    name = f"v51-{kind}-{uuid.uuid4().hex}.{extension}"
    if not CONVERSIONS.acquire(blocking=False):
        raise ValueError("กำลังเตรียมไฟล์อ้างอิงหลายไฟล์ กรุณาลองใหม่")
    try:
        with TemporaryDirectory(dir=directory) as temporary:
            source = Path(temporary) / "input"
            source.write_bytes(data)
            output = Path(temporary) / name
            if is_video:
                settings = [
                    "-map", "0:V:0", "-map", "0:a:0?", "-vf",
                    "scale=w='min(iw,960)':h='min(ih,960)':force_original_aspect_ratio=decrease:force_divisible_by=2,fps=24",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-ar", "48000", "-ac", "2",
                ]
            else:
                settings = ["-map", "0:a:0", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2"]
            command = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
                       "-protocol_whitelist", "file,pipe", "-threads", "2",
                       "-f", input_format, "-i", str(source), "-t", "15", "-map_metadata", "-1",
                       *settings, "-threads", "2", str(output)]
            try:
                subprocess.run(command, check=True, timeout=45, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                with av.open(str(output), format="mov" if is_video else "wav") as container:
                    stream = (container.streams.video if is_video else container.streams.audio)[0]
                    duration = float(stream.duration * stream.time_base) if stream.duration else 0
                    if duration < (2 if is_video else 0.25):
                        raise ValueError("Video Ref ต้องยาวอย่างน้อย 2 วินาที และ Audio Ref อย่างน้อย 0.25 วินาที")
            except (subprocess.SubprocessError, av.error.FFmpegError, IndexError) as error:
                raise ValueError("เปิดไฟล์อ้างอิงไม่ได้ กรุณาตรวจชนิดไฟล์และลองใหม่") from error
            output.replace(directory / name)
    finally:
        CONVERSIONS.release()
    return name


def stored_media(directory, pattern):
    paths = ((path.stat().st_mtime, path.name) for path in directory.iterdir()
             if pattern.fullmatch(path.name) and path.is_file() and not path.is_symlink())
    return [name for _, name in sorted(paths, reverse=True)[:100]]
