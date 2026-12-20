# Dub

Local Windows desktop app for Burmese voiceover, subtitle rendering, and caption blur. Import a local video or a YouTube link and supply your translated SRT. Routine processing runs locally without paid TTS credits or Codex requests.

## Download the desktop app

1. [Download the Windows installer from GitHub Releases](https://github.com/koko986/DUB/releases/latest).
2. Run **Dub-Setup-0.1.0-windows-x64.exe** and click **Install**. Python, FFmpeg, Node.js, all four voices and CPU background separation are installed automatically. No administrator account or separate runtime setup is needed.
3. Open **Dub** from the desktop or Start menu. Initial setup requires internet and at least 6 GB free disk space. Routine dubbing works offline afterward.

The setup EXE is an **online installer** for Windows 10/11 x64. It downloads pinned dependencies into `%LOCALAPPDATA%\Programs\Dub`, verifies the FFmpeg and Node.js archives, and leaves system PATH unchanged. It is currently unsigned; Windows may show an unknown-publisher warning. Source and model license notices remain available. Projects and downloaded videos are preserved by uninstall. Installation details are in `.cache\install.log` inside the app folder; rerunning setup or **Repair Dub setup** retries an interrupted installation.

For a source checkout instead, download the repository ZIP, extract it, and run **Install-Dub.cmd**. It now installs the same prerequisites automatically. The root **Dub.exe** is only the launcher; the separate **Dub-Setup** release EXE is the installer.

Installation was tested in an isolated folder with system Python, FFmpeg and Node.js removed from PATH, followed by actual synthesis with all four voices, a subtitle/blur video render, CPU background separation and desktop startup. This is not a clean virtual-machine certification.

Maintainers can rebuild with `./tools/build_installer.ps1 -Version 0.1.0 -Compiler 'path/to/ISCC.exe'` using Inno Setup 6.7.4. The EXE and SHA256SUMS.txt are written to `dist/`. `tools/publish_release.ps1` uploads a draft using the existing Git credential; `-Publish` publishes it after uploading. Model weights, runtime downloads and installer binaries are excluded from Git source history; installers belong in Releases.

**Double-click `Dub.exe` to open the native Windows desktop app.** Keep it in this folder beside `.venv`, `models`, and the application files. The launcher uses the installed local runtime; it is not a standalone installer.

1. **New project:** paste a YouTube video link **or** browse/drop a local video. Choose your translated SRT, name the project, and choose a narrator. If the video field contains a link, **Create project** downloads it first automatically.
2. **Studio:** use **Preview this voice** to audition your narrator locally, then **Generate preview** to render voice, subtitles and blur together. **Larger video** hides the cue table and settings for a bigger view while preserving the source aspect ratio. Select cue rows to assign voices, or edit a cue yourself. The original imported SRT is untouched; the project copy keeps a backup before your first edit.
3. **Blur:** pause on a useful frame, click **Select area on this frame**, and drag over the old captions. That location applies to the **whole video by default**. You can optionally restrict the time range, or restore it with **Apply selected area to whole video**. Generate preview to see the rendered result.
4. **Exports:** compare narration-only and separated-background previews, choose which to keep, then **Export / resume**. Double-click an output to open it.

Tasks run in the background. **Stop** ends the current child process tree; completed speech remains cached. **Details** shows local errors. **Only issues** filters cues using the last timing report; regenerate after changes to update that report.

### Voice samples and narration

The Voice tab offers **Preview this voice**, **Preview selected speaker**, **Stop voice sample**, and **Download all four voices**. Samples are generated on CPU once and cached locally by voice, model revision and sample text. They do not need a video or use Codex credits. The desktop installer downloads all four Nara voices.

**Generate preview** processes the selected excerpt only. **Generate all narration** processes every SRT cue, reports timing problems, and writes the complete narration WAV if all cues fit. Both reuse cached speech. A missing voice or a line exceeding the project's speed-up limit blocks rendering; the affected cue and exact reason appear in the status, cue list and Details. The default limit is 15%. An explicitly configured `"timing": {"max_speed": 1.20}` in project.json allows up to 20% for that project only; the Voice tab displays its limit. Changing the limit reuses original speech but refits its timing. Existing preview files are not presented as successful new renders after a failure.

Subtitle font sizes are source-video pixels. Use **Use automatic subtitle size** for readable sizing; a value such as 6 is extremely small in a 720p video. Regenerating a preview releases the old file and reloads the new render even when its filename is unchanged.

CLI equivalents: `./dub.ps1 voice-sample --voice ko-banyar` and `./dub.ps1 narration ./projects/example`.

Project speed limits support up to `"max_speed": 2.0` (100% faster). This is a ceiling: each cue is accelerated only as much as needed, with pitch preserved. Opt in separately for each project; other projects retain their own limits or the 15% default.

### YouTube import

Paste a normal YouTube, Shorts, or `youtu.be` video link into the video field. Choose **Up to 1080p** (default), **Up to 720p**, or **Best available**. **Download video** downloads it without requiring an SRT yet; alternatively, select your SRT and click **Create project** to download and continue in one step. The resulting local file and video title fill in automatically.

Downloads use [yt-dlp](https://github.com/yt-dlp/yt-dlp), FFmpeg, and the local Node.js runtime. Internet is needed for this step; no Codex request is made. Completed downloads are reused, and retrying the same link/quality retains yt-dlp's partial-download resume behavior. Files are stored in `downloads/youtube/`. Sharing parameters, playlist membership, and start timestamps are stripped so one complete video is imported, keeping your full-video SRT timing meaningful.

Channels, playlist-only links, and ongoing/upcoming live streams are not imported. Dub does not automatically use browser cookies or accounts. If YouTube makes a video unavailable or requires sign-in, the error appears in **Details** and you can browse a local copy instead. Translated subtitles still come from your supplied SRT.

The downloader and a private Node.js runtime are installed by `setup -Desktop`. If a later YouTube change breaks downloads, update the downloader with:

```powershell
.\.runtime\uv.exe pip install --python .venv\Scripts\python.exe --upgrade "yt-dlp[default]"
```

Command-line import is also available: `./dub.ps1 youtube "https://www.youtube.com/watch?v=VIDEO_ID" --quality 1080`.

### Codex and AI usage

- Normal dubbing, model inference, subtitle rendering, blur, separation, and export make **no Codex requests**. These run on your computer and use local compute/storage.
- **Ask Codex** is optional help for troubleshooting. Click **Check connection** to reuse your existing Codex CLI sign-in, or **Sign in** if needed. No credentials are copied into Dub.
- Only clicking **Ask Codex** sends a model request. It sends your question plus the displayed, optional technical summary. Video, audio, subtitle text, and raw error logs are not automatically attached. You can uncheck the summary.
- Help requests use your signed-in account's allowance (or API billing if your CLI uses API-key authentication). Connecting does not bypass usage limits. The panel displays tokens reported for the last request, not remaining account quota.
- Responses are suggestions only. The helper runs in read-only mode with shell tools disabled; it never automatically rewrites text or changes project settings. Rendering continues to work if Codex is unavailable.
- Listen for pronunciation mistakes, unusual names/numbers, and speech remnants in separated background audio. Local AI does not guarantee these are correct.

The integration uses the official [`codex exec` interface](https://developers.openai.com/codex/noninteractive) with [saved CLI authentication](https://developers.openai.com/codex/auth). See [Codex usage information](https://developers.openai.com/codex/pricing) for current limits.

For a fresh desktop installation, run `./dub.ps1 setup -Desktop -Separation`. For the already installed app in this workspace, simply open `Dub.exe`. The following sections document the command-line workflow as well.

Windows workflow for a video plus an already-translated, correctly timed UTF-8 SRT. Speech generation and editing run locally after setup. No cloud TTS, transcription, translation, or Codex calls are made by this program.

## Setup

Open PowerShell in this folder:

```powershell
.\dub.ps1 setup -Voices shoon -Separation
```

Setup installs a workspace-local Python 3.11 environment, pinned TTS dependencies, the selected Nara voice, Noto Sans Myanmar, and (with `-Separation`) Demucs and its model. Downloads can be several GB with CUDA/PyTorch. Existing system Python is unchanged. FFmpeg and FFprobe must be on PATH. For a narration-only installation, omit `-Separation`.

Available voices: `shoon`, `thazin`, `ko-banyar`, `htet-myat`. Add another later with `./dub.ps1 setup -Voices thazin`. To install several in PowerShell, use `-Voices shoon,thazin`. Unselected voice weights and full-precision checkpoints are not downloaded. Model, font, and dependency licenses remain with their packages; Nara's LICENSE and NOTICE are in `models/nara-mini-v1/<revision>/`.

If your PowerShell policy prevents launching local scripts, use `powershell -ExecutionPolicy Bypass -File .\dub.ps1 ...` for that invocation; no persistent policy change is needed.

## First project

```powershell
.\dub.ps1 prepare --video 'D:\Videos\source.mp4' --srt 'D:\Videos\burmese.srt' --project '.\projects\example' --voice shoon
.\dub.ps1 preview '.\projects\example'
```

Open `projects/example/output/preview/narration-only.mp4` and, when separation succeeds, `with-background.mp4`. The default preview is 30 seconds beginning just before the first cue. Choose another section with `--start 120 --duration 45` (maximum 60 seconds). Speech crossing a preview boundary is cropped only in the preview; final speech is never cut to fit.

Listen for pronunciation, intelligibility, music/effect damage, and original speech remnants. Demucs is a music separation model, so successful processing does not guarantee clean dialogue removal. Choose the result yourself:

```powershell
.\dub.ps1 background '.\projects\example' --decision keep
# Or: .\dub.ps1 background '.\projects\example' --decision omit
.\dub.ps1 render '.\projects\example'
```

`keep` requires a successful preview for the current source. `omit` produces narration only. A pending choice blocks rendering when the source has audio; this prevents accidentally retaining unwanted dialogue. If separation fails, the narration-only preview remains available. Final rendering has no network dependency.

## Voices and timing

```powershell
.\dub.ps1 voices '.\projects\example' --voice ko-banyar
.\dub.ps1 voices '.\projects\example' --voice thazin --from-cue 12 --to-cue 18
.\dub.ps1 voices '.\projects\example' --clear-overrides
.\dub.ps1 check '.\projects\example'
.\dub.ps1 resume '.\projects\example'
```

Cue numbers refer to numeric IDs in the SRT, not row positions. Conflicting voice overrides are rejected. Download each selected voice before use. The workflow uses the upstream pronunciation and number-normalization rules; subtitles remain the supplied text. Set `tts.normalize_numbers` to `false` in `project.json` to disable spoken-number normalization.

Every cue starts at its original timestamp. Only excess boundary silence is removed. Short speech remains at natural speed; the remaining slot stays silent. Long speech is accelerated by at most 15% with preserved pitch. A line that still cannot fit blocks export and is listed in `output/timing-report.json`. It is never silently truncated, omitted, rewritten, or moved. You must resolve the flagged line yourself, for example by choosing another voice or explicitly correcting the source SRT.

Raw speech cache keys include text, voice, model revision, and TTS settings. Timing and visual changes reuse speech. Completed files are written atomically; `resume` runs the same pipeline using valid cached work. Do not run two processes against the same project simultaneously.

## Cover old subtitles

Extract full-resolution frames to identify the caption rectangle:

```powershell
.\dub.ps1 frames '.\projects\example' --times 10 30 90
```

Edit `blur_regions` in `project.json`, with coordinates in displayed-video pixels and time in seconds:

```json
"blur_regions": [
  {"x": 100, "y": 850, "width": 1720, "height": 180, "start": 0, "end": 120}
]
```

Use coordinates within your video's dimensions. Multiple rectangles and time ranges are supported. Blur runs before the new subtitles are drawn. It obscures captions rather than reconstructing the image underneath. Moving captions require additional regions/ranges. Separate subtitle tracks are excluded automatically.

Subtitle text is white with a dark outline, centered at the bottom. `subtitles.font_size` and `subtitles.margin_bottom` accept pixel values; `null` selects defaults scaled to video height. Check Burmese shaping, line wrapping, and clipping in the preview. ASS timing is rounded to centiseconds; exported SRT retains its original millisecond timing. Presentation tags are omitted from speech, and SRT HTML styling is rendered as plain text.

## Outputs and limitations

`output/` contains `dubbed.mp4` (H.264/AAC), `narration.wav`, `subtitles.srt`, `subtitles.ass`, `timing-report.json`, `validation.json`, and `dubbed.checks.json`. Source files are never overwritten. Source display resolution and variable frame timing are preserved without shot edits. Odd dimensions use H.264 4:4:4 rather than resizing; some players may not support that format. This initial renderer targets SDR footage; HDR color preservation is not supported.

Long jobs generate one cue at a time and assemble audio on disk at absolute sample offsets, preventing cumulative timing drift. Background separation uses overlapping five-minute disk chunks and five-second GPU windows, with CPU fallback on GPU memory errors. Separation quality and pronunciation need human preview review. Automatic checks cover timing, dimensions, stream layout, and cue errors, not perceptual quality or lip sync. The CPU TTS backend works without a GPU; separation attempts CUDA when available.

Generated caches and intermediate audio can occupy considerable disk space for long videos. They are intentionally retained for resume. Remove an entire project only after keeping its outputs if you no longer need its cache.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Tests use deterministic synthetic audio to verify timing, cache recovery, voice assignment, and FFmpeg rendering without spending model inference time. A separate real Nara preview should be reviewed on your actual script before a production run.

Desktop tests additionally cover manual cue editing, voice overrides, privacy filtering, public Codex event parsing, blur coordinates, background jobs, and startup without model requests. `tools/desktop_smoke.py` checks actual project playback and the saved Codex sign-in without making an inference request; review screenshots are saved in `assets/screenshots/`.

To run the real-model demonstration after setup:

```powershell
.\.venv\Scripts\python.exe tools\smoke_demo.py
```

It creates a 30-second test-pattern video, Burmese narration, and subtitle/blur previews under `projects/demo-generated`. Its sine-wave background tests the separation pipeline technically, not the quality of removing dialogue from real footage.

Sources: [Nara Mini v1](https://huggingface.co/YeeNyunn/nara-mini-v1), [Demucs](https://github.com/facebookresearch/demucs), [Noto Sans Myanmar](https://github.com/google/fonts/tree/main/ofl/notosansmyanmar).
