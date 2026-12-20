## Install Dub on Windows

Download **Dub-Setup-0.1.0-windows-x64.exe**, open it, and click Install. Python, FFmpeg, Node.js, all four Nara voices, and CPU background separation are installed automatically. Launch Dub from the desktop or Start menu afterward.

- Windows 10/11 x64, internet for initial downloads, at least 6 GB free disk space.
- Private per-user installation; no administrator account or system PATH changes.
- Local Burmese voiceover, subtitles, caption blur, and optional YouTube import.
- Projects and downloaded media are kept when uninstalling.
- Online installer, not an offline bundle. Currently unsigned; Windows may show an unknown-publisher warning.
- SHA256SUMS.txt contains the installer checksum.

Validation: installation with system Python/FFmpeg/Node absent from PATH; all four voices; actual narration, subtitles, blur and CPU separation; desktop startup; successful reinstall; uninstall preserving projects/media; 28 regression tests passing. This is not a clean virtual-machine certification.
