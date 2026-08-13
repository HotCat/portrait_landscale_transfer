---
name: extract-portrait-video
description: Extract the original portrait footage embedded in a padded, blurred, mirrored, or image-filled landscape video using FFmpeg. Use when Codex needs to recover a vertical video from a horizontal canvas, remove side padding or pillarboxing, prepare portrait motion-reference footage for SCAIL2 or another motion-transfer pipeline, inspect portrait bounds, or crop a landscape MP4/MOV/WebM into its true portrait region while preserving audio.
---

# Extract Portrait Video

Recover the portrait region from a landscape container with the bundled
`scripts/extract_portrait.py` workflow. Require `ffmpeg` and `ffprobe` on
`PATH`.

## Workflow

1. Probe the source and create a contact sheet before choosing a crop:

   ```bash
   python3 scripts/extract_portrait.py input.mp4 \
     --preview /tmp/portrait-bounds.png
   ```

2. Inspect the contact sheet. Identify whether the portrait content is
   centered and whether it fills the source height. Do not rely on FFmpeg
   `cropdetect` when the padding is blurred, mirrored, or image-filled;
   `cropdetect` normally reports the entire canvas in those cases.

3. Crop using one of these modes:

   - Known centered aspect ratio, such as 9:16 or 2:3:

     ```bash
     python3 scripts/extract_portrait.py input.mp4 \
       --aspect 2:3 --output input_portrait.mp4
     ```

   - Exact measured bounds using `width:height:x:y`:

     ```bash
     python3 scripts/extract_portrait.py input.mp4 \
       --crop 240:360:200:0 --output input_portrait.mp4
     ```

4. Inspect a frame from the output. Confirm that the subject is not clipped,
   the side padding is removed, and the crop does not include a narrow strip
   from either side.

5. Report the output path, dimensions, frame rate, duration, and whether audio
   was preserved.

## Crop Guidance

- Prefer exact bounds after visual inspection when the portrait edge is
  visible.
- Use `--aspect` only when the content is centered, fills the canvas height,
  and its original aspect ratio is known.
- Keep crop width, height, and offsets even for H.264/YUV420 compatibility.
- Preserve the source frame rate. Do not upscale unless the user explicitly
  requests it; cropping cannot restore resolution discarded during padding.
- Copy AAC audio by default. Use `--audio aac` if stream copying is
  incompatible with the requested container, or `--audio none` for a silent
  motion-reference file.
- Never stretch the image to a portrait aspect ratio. Crop spatially instead.

## Output Checks

Do not claim completion until `ffprobe` confirms:

- the output has the requested portrait dimensions;
- the duration differs from the source by no more than one frame;
- the output contains a readable video stream;
- the audio stream exists when preservation was requested and the source had
  audio.

The script performs these checks automatically and prints a JSON summary.
