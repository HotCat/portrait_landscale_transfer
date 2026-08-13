#!/usr/bin/env python3
"""Extract portrait footage embedded in a landscape video."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


def command_path(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"{name} is required and was not found on PATH")
    return path


def run_capture(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def probe(path: Path, ffprobe: str) -> dict[str, object]:
    result = run_capture(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=index,codec_type,codec_name,width,height,r_frame_rate",
            "-of",
            "json",
            str(path),
        ]
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"ffprobe could not read {path}")
    data = json.loads(result.stdout)
    video = next(
        (stream for stream in data.get("streams", []) if stream.get("codec_type") == "video"),
        None,
    )
    if not video:
        raise RuntimeError(f"{path} contains no video stream")
    return {
        "duration": float(data.get("format", {}).get("duration", 0.0)),
        "width": int(video["width"]),
        "height": int(video["height"]),
        "frame_rate": str(video.get("r_frame_rate", "0/0")),
        "has_audio": any(
            stream.get("codec_type") == "audio" for stream in data.get("streams", [])
        ),
    }


def parse_ratio(value: str) -> tuple[int, int]:
    try:
        width, height = (int(part) for part in value.split(":"))
    except (ValueError, TypeError):
        raise argparse.ArgumentTypeError("aspect must use width:height, for example 9:16")
    if width <= 0 or height <= 0 or width >= height:
        raise argparse.ArgumentTypeError("aspect must be a positive portrait ratio")
    return width, height


def parse_crop(value: str) -> tuple[int, int, int, int]:
    try:
        width, height, x, y = (int(part) for part in value.split(":"))
    except (ValueError, TypeError):
        raise argparse.ArgumentTypeError("crop must use width:height:x:y")
    if width <= 0 or height <= 0 or x < 0 or y < 0:
        raise argparse.ArgumentTypeError("crop dimensions must be positive and offsets nonnegative")
    return width, height, x, y


def even_dimension(value: float) -> int:
    return max(2, int(round(value / 2.0)) * 2)


def even_offset(value: float) -> int:
    return max(0, int(round(value / 2.0)) * 2)


def centered_crop(source_width: int, source_height: int, ratio: tuple[int, int]) -> tuple[int, int, int, int]:
    ratio_width, ratio_height = ratio
    crop_height = source_height - (source_height % 2)
    crop_width = even_dimension(crop_height * ratio_width / ratio_height)
    if crop_width > source_width:
        crop_width = source_width - (source_width % 2)
        crop_height = even_dimension(crop_width * ratio_height / ratio_width)
    x = even_offset((source_width - crop_width) / 2)
    y = even_offset((source_height - crop_height) / 2)
    return crop_width, crop_height, x, y


def validate_crop(crop: tuple[int, int, int, int], source_width: int, source_height: int) -> None:
    width, height, x, y = crop
    if any(value % 2 for value in crop):
        raise RuntimeError("crop width, height, x, and y must all be even")
    if x + width > source_width or y + height > source_height:
        raise RuntimeError(
            f"crop {width}:{height}:{x}:{y} exceeds source {source_width}x{source_height}"
        )
    if width >= height:
        raise RuntimeError(f"crop {width}x{height} is not portrait")


def create_preview(input_path: Path, output_path: Path, duration: float, ffmpeg: str) -> None:
    sample_count = 6
    timestamps = [duration * (index + 1) / (sample_count + 1) for index in range(sample_count)]
    inputs: list[str] = []
    labels: list[str] = []
    for index, timestamp in enumerate(timestamps):
        inputs.extend(["-ss", f"{timestamp:.3f}", "-i", str(input_path)])
        labels.append(f"[{index}:v]scale=640:-2,setsar=1[v{index}]")
    stack_inputs = "".join(f"[v{index}]" for index in range(sample_count))
    filter_complex = ";".join(labels + [f"{stack_inputs}xstack=inputs=6:layout=0_0|w0_0|2*w0_0|0_h0|w0_h0|2*w0_h0[out]"])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        *inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        "[out]",
        "-frames:v",
        "1",
        str(output_path),
    ]
    result = subprocess.run(command, check=False)
    if result.returncode != 0 or not output_path.exists():
        raise RuntimeError("ffmpeg could not create the contact sheet")


def extract(
    input_path: Path,
    output_path: Path,
    crop: tuple[int, int, int, int],
    audio_mode: str,
    crf: int,
    preset: str,
    overwrite: bool,
    ffmpeg: str,
) -> None:
    if output_path.exists() and not overwrite:
        raise RuntimeError(f"output already exists: {output_path}; pass --overwrite to replace it")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    width, height, x, y = crop
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y" if overwrite else "-n",
        "-i",
        str(input_path),
        "-map",
        "0:v:0",
    ]
    if audio_mode != "none":
        command.extend(["-map", "0:a:0?"])
    command.extend(
        [
            "-vf",
            f"crop={width}:{height}:{x}:{y}",
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            str(crf),
            "-pix_fmt",
            "yuv420p",
        ]
    )
    if audio_mode == "copy":
        command.extend(["-c:a", "copy"])
    elif audio_mode == "aac":
        command.extend(["-c:a", "aac", "-b:a", "192k"])
    else:
        command.append("-an")
    command.extend(["-movflags", "+faststart", str(output_path)])
    result = subprocess.run(command, check=False)
    if result.returncode != 0 or not output_path.exists() or output_path.stat().st_size == 0:
        raise RuntimeError("ffmpeg could not create the portrait video")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="padded landscape video")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--aspect", type=parse_ratio, help="centered portrait ratio, e.g. 9:16 or 2:3")
    mode.add_argument("--crop", type=parse_crop, help="exact width:height:x:y crop")
    parser.add_argument("--output", type=Path, help="portrait MP4 output")
    parser.add_argument("--preview", type=Path, help="write a six-frame contact sheet")
    parser.add_argument("--audio", choices=["copy", "aac", "none"], default="copy")
    parser.add_argument("--crf", type=int, default=18)
    parser.add_argument("--preset", default="medium")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    if not args.input.is_file():
        parser.error(f"input does not exist: {args.input}")
    if not args.preview and not args.output:
        parser.error("provide --preview, --output, or both")
    if args.output and not (args.aspect or args.crop):
        parser.error("--output requires --aspect or --crop")
    if not 0 <= args.crf <= 51:
        parser.error("--crf must be between 0 and 51")

    ffmpeg = command_path("ffmpeg")
    ffprobe = command_path("ffprobe")
    source = probe(args.input, ffprobe)

    if args.preview:
        create_preview(args.input, args.preview, float(source["duration"]), ffmpeg)

    summary: dict[str, object] = {
        "input": str(args.input.resolve()),
        "source_width": source["width"],
        "source_height": source["height"],
        "source_duration": round(float(source["duration"]), 3),
    }
    if args.preview:
        summary["preview"] = str(args.preview.resolve())

    if args.output:
        crop = args.crop or centered_crop(int(source["width"]), int(source["height"]), args.aspect)
        validate_crop(crop, int(source["width"]), int(source["height"]))
        extract(args.input, args.output, crop, args.audio, args.crf, args.preset, args.overwrite, ffmpeg)
        output = probe(args.output, ffprobe)
        frame_rate = str(source["frame_rate"])
        try:
            numerator, denominator = (int(part) for part in frame_rate.split("/"))
            frame_duration = denominator / numerator if numerator else 1 / 30
        except (ValueError, ZeroDivisionError):
            frame_duration = 1 / 30
        if abs(float(output["duration"]) - float(source["duration"])) > frame_duration + 0.02:
            raise RuntimeError("output duration differs from the source by more than one frame")
        if args.audio != "none" and bool(source["has_audio"]) and not bool(output["has_audio"]):
            raise RuntimeError("source audio was not preserved")
        summary.update(
            {
                "output": str(args.output.resolve()),
                "crop": ":".join(str(value) for value in crop),
                "width": output["width"],
                "height": output["height"],
                "frame_rate": output["frame_rate"],
                "duration": round(float(output["duration"]), 3),
                "audio_preserved": bool(output["has_audio"]),
            }
        )

    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
