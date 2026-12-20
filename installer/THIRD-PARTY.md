# Downloaded components

The installer downloads these components directly from their upstream distributors. They are not embedded in the setup EXE. Original archive license files are retained alongside installed tools.

- Python 3.11: https://github.com/astral-sh/python-build-standalone (Python license and dependency notices in its distribution).
- uv 0.9.18: https://github.com/astral-sh/uv (MIT/Apache-2.0).
- FFmpeg 9.0.2 essentials: https://www.gyan.dev/ffmpeg/builds/ (GPL build; source and configuration links provided by that distributor; licenses remain in the extracted archive).
- Node.js 24.18.0: https://nodejs.org/dist/v24.18.0/ (MIT and bundled dependency notices in LICENSE).
- Nara Mini v1: https://huggingface.co/YeeNyunn/nara-mini-v1 (pinned release LICENSE and NOTICE downloaded with all voices).
- Noto Sans Myanmar: https://github.com/google/fonts/tree/main/ofl/notosansmyanmar (SIL Open Font License, retained as OFL.txt).
- PySide6/Qt, ONNX Runtime, PyTorch, Demucs, yt-dlp and other Python dependencies retain their package metadata and license files in the private Python environment. Exact direct versions are in the requirements files and setup.ps1.

Installer builder: Inno Setup 6.7.4, https://jrsoftware.org/. The builder is not shipped as an application dependency.
