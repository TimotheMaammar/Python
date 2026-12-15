#!/usr/bin/env python3
"""YT_Clipper.py: download a time range of a YouTube video (yt-dlp + FFmpeg).

Tries a range-only download first; on failure (e.g. HTTP 403) it downloads the
full video and cuts the range locally.

Requirements:
    pip install -U "yt-dlp[default]"      # yt-dlp + EJS components
    winget install Gyan.FFmpeg            # FFmpeg, required to cut ranges
    winget install DenoLand.Deno          # JS runtime, avoids 403 / missing formats

Examples:
    python YT_Clipper.py "https://www.youtube.com/watch?v=XXXXXXX" 35:30 36:00
    python YT_Clipper.py "https://www.youtube.com/watch?v=XXXXXXX" 1:02:03 1:03:00 --max-height 720 --no-reencode --full-then-cut --keep-full
"""

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

try:
    import yt_dlp
    from yt_dlp.utils import download_range_func
except ImportError:
    sys.exit('yt-dlp is missing. Install it with: pip install -U "yt-dlp[default]"')

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def parse_time(value: str) -> float:
    """Convert 'SS', 'MM:SS' or 'HH:MM:SS' (decimals allowed) to seconds."""
    parts = value.strip().split(":")
    if not 1 <= len(parts) <= 3:
        raise argparse.ArgumentTypeError(f"invalid time: {value!r}")
    try:
        numbers = [float(p) for p in parts]
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid time: {value!r}")
    seconds = 0.0
    for n in numbers:
        seconds = seconds * 60 + n
    return seconds


def normalize_url(source: str) -> str:
    """Accept a full URL or a bare 11-character video id."""
    if VIDEO_ID_RE.match(source):
        return f"https://www.youtube.com/watch?v={source}"
    if "youtube.com" in source or "youtu.be" in source:
        return source
    raise SystemExit(
        "Source must be a YouTube URL or an 11-character video id "
        "(TubeChop links are not downloadable: use the YouTube link shown on the page)."
    )


def format_selector(args: argparse.Namespace) -> str:
    if args.audio:
        return "bestaudio/best"
    h = args.max_height
    return f"bv*[height<={h}]+ba/b[height<={h}]/b"


def common_options(args: argparse.Namespace) -> dict:
    opts = {"noplaylist": True, "quiet": False, "no_warnings": False}
    # Use deno automatically if present; otherwise yt-dlp picks what it finds.
    return opts


def download_range(url: str, args: argparse.Namespace, start: float, end: float) -> None:
    """Strategy 1: let yt-dlp (through ffmpeg) fetch only the requested range."""
    out_dir = Path(args.output_dir)
    name = args.name or "%(title).80B"
    opts = common_options(args)
    opts.update(
        {
            "outtmpl": str(out_dir / f"{name}_{int(start)}-{int(end)}.%(ext)s"),
            "format": format_selector(args),
            "download_ranges": download_range_func(None, [(start, end)]),
            # Cut on exact times (re-encodes around the cut) unless --no-reencode is set.
            "force_keyframes_at_cuts": not args.no_reencode,
        }
    )
    if args.audio:
        opts["postprocessors"] = [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
        ]
    else:
        opts["merge_output_format"] = "mp4"
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])


def download_full_then_cut(url: str, args: argparse.Namespace, start: float, end: float) -> None:
    """Strategy 2: download the whole video, then cut the range locally with FFmpeg."""
    out_dir = Path(args.output_dir)
    opts = common_options(args)
    opts.update(
        {
            "outtmpl": str(out_dir / "_full_%(id)s.%(ext)s"),
            "format": format_selector(args),
            "merge_output_format": "mp4",
        }
    )
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        full_path = Path(info["requested_downloads"][0]["filepath"])
        title = ydl.sanitize_info(info).get("title", "clip")

    safe_title = re.sub(r'[\\/:*?"<>|]+', "_", title)[:80]
    prefix = args.name or safe_title
    ext = "mp3" if args.audio else "mp4"
    target = out_dir / f"{prefix}_{int(start)}-{int(end)}.{ext}"

    cmd = ["ffmpeg", "-y", "-ss", str(start), "-to", str(end), "-i", str(full_path)]
    if args.audio:
        cmd += ["-vn", "-c:a", "libmp3lame", "-q:a", "2"]
    elif args.no_reencode:
        cmd += ["-c", "copy"]
    else:
        cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "20", "-c:a", "aac"]
    cmd.append(str(target))

    print("Cutting with FFmpeg:", " ".join(cmd))
    subprocess.run(cmd, check=True)
    print(f"Clip written: {target}")

    if args.keep_full:
        print(f"Full video kept: {full_path}")
    else:
        # Only the temporary file created by this script is removed.
        full_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Download a clip of a YouTube video.")
    parser.add_argument("source", help="YouTube URL or 11-character video id")
    parser.add_argument("start", type=parse_time, help="start time (SS, MM:SS or HH:MM:SS)")
    parser.add_argument("end", type=parse_time, help="end time (SS, MM:SS or HH:MM:SS)")
    parser.add_argument("-o", "--output-dir", default="clips", help="output folder (default: clips)")
    parser.add_argument("-n", "--name", help="output file name prefix (default: video title)")
    parser.add_argument("--audio", action="store_true", help="extract audio only (mp3)")
    parser.add_argument("--max-height", type=int, default=1080, help="max video height (default: 1080)")
    parser.add_argument(
        "--no-reencode",
        action="store_true",
        help="faster, but the cut snaps to the nearest keyframe",
    )
    parser.add_argument(
        "--full-then-cut",
        action="store_true",
        help="skip the range download and go straight to download-full-then-cut",
    )
    parser.add_argument(
        "--keep-full",
        action="store_true",
        help="with the full-then-cut strategy, keep the full video file",
    )
    args = parser.parse_args()

    if args.end <= args.start:
        parser.error("end must be greater than start")
    if shutil.which("ffmpeg") is None:
        sys.exit("FFmpeg not found in PATH (winget install Gyan.FFmpeg, then open a new terminal).")

    Path(args.output_dir).mkdir(parents=True, exist_ok=True)
    url = normalize_url(args.source)

    if not args.full_then_cut:
        try:
            download_range(url, args, args.start, args.end)
            return 0
        except yt_dlp.utils.DownloadError as exc:
            print(f"\nRange download failed: {exc}", file=sys.stderr)
            print("Falling back to full download then local cut...\n", file=sys.stderr)

    try:
        download_full_then_cut(url, args, args.start, args.end)
    except (yt_dlp.utils.DownloadError, subprocess.CalledProcessError) as exc:
        print(f"Download failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
