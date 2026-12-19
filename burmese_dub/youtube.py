"""Optional YouTube import using the established yt-dlp downloader."""
import json
from pathlib import Path
import re
import shutil
import time
from urllib.parse import parse_qs, urlparse

from .core import ROOT, DubError, atomic_json, video_info

QUALITIES = ('1080', '720', 'best')
EVENT_PREFIX = 'DUB_DOWNLOAD_EVENT '


def youtube_url(value):
    value = value.strip()
    if not value.lower().startswith(('https://', 'http://')):
        value = 'https://' + value
    url = urlparse(value)
    if url.scheme not in ('http', 'https') or url.username or url.password:
        raise DubError('Paste a YouTube video link, or browse a local video file.')
    host = (url.hostname or '').lower()
    if url.port not in (None, 80, 443):
        raise DubError('Use a standard YouTube video link.')
    if host in ('youtu.be', 'www.youtu.be'):
        video_id = url.path.strip('/')
    elif host in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com',
                  'youtube-nocookie.com', 'www.youtube-nocookie.com'):
        if url.path.rstrip('/') == '/watch':
            video_id = parse_qs(url.query).get('v', [''])[0]
        else:
            match = re.fullmatch(r'/(?:shorts|embed|live)/([\w-]{11})/?', url.path, re.ASCII)
            video_id = match[1] if match else ''
    else:
        raise DubError('This field supports YouTube video links. Use Browse for local files.')
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
        raise DubError('Use a link to one YouTube video, not a channel or playlist.')
    # A shared playlist/timestamp link imports just the full video, preserving SRT timing.
    return f'https://www.youtube.com/watch?v={video_id}', video_id


def looks_like_link(value):
    return value.strip().lower().startswith(('https://', 'http://', 'youtube.com/', 'www.youtube.com/',
                                            'm.youtube.com/', 'music.youtube.com/', 'youtu.be/', 'www.youtu.be/'))


def emit_event(phase, **values):
    print(EVENT_PREFIX + json.dumps({'phase': phase, **values}, ensure_ascii=False), flush=True)


def download_video(url, quality='1080', result=None, download_root=None):
    canonical, video_id = youtube_url(url)
    if quality not in QUALITIES:
        raise DubError('Choose 1080p, 720p, or original quality.')
    folder = Path(download_root or ROOT / 'downloads' / 'youtube') / video_id / quality
    folder = folder.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    manifest = folder / 'download.json'
    if manifest.exists():
        try:
            cached = json.loads(manifest.read_text(encoding='utf-8'))
            path = Path(cached['path']).resolve()
            if (path.parent == folder and path.is_file() and path.stat().st_size == cached['size']
                    and cached['url'] == canonical and cached['quality'] == quality):
                video_info(path)
                if result:
                    atomic_json(result, cached)
                emit_event('complete', path=str(path), title=cached['title'], reused=True)
                return cached
        except (OSError, ValueError, KeyError, DubError):
            pass
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        raise DubError('FFmpeg and FFprobe must be installed to import video and audio together.')
    try:
        from yt_dlp import YoutubeDL
        from yt_dlp.postprocessor import PostProcessor
        from yt_dlp.utils import DownloadError
        from yt_dlp.networking.exceptions import RequestError, NoSupportingHandlers
    except ImportError as e:
        raise DubError('YouTube import is not installed. Run dub.ps1 setup -Desktop.') from e

    captured = {}
    last_progress = [0.0]

    class CaptureFile(PostProcessor):
        def run(self, info):
            captured.update(path=info.get('filepath'), title=info.get('title') or video_id)
            return [], info

    def progress(data):
        status = data.get('status')
        if status == 'finished':
            emit_event('processing', message='Combining video and audio…')
        elif status == 'downloading' and time.monotonic() - last_progress[0] >= .5:
            last_progress[0] = time.monotonic()
            total = data.get('total_bytes') or data.get('total_bytes_estimate')
            percent = min(100, 100 * data.get('downloaded_bytes', 0) / total) if total else None
            emit_event('downloading', percent=percent)

    def match_filter(info, *, incomplete=False):
        if info.get('is_live') or info.get('live_status') in ('is_live', 'is_upcoming'):
            return 'This video is live or upcoming. Import a finished video instead.'
        return None

    class Logger:
        def debug(self, message):
            if not message.startswith('[debug] '):
                print(message, flush=True)
        def warning(self, message):
            print(f'YouTube: {message}', flush=True)
        def error(self, message):
            print(f'YouTube: {message}', flush=True)

    limit = '' if quality == 'best' else f'[height<={quality}]'
    options = {
        'format': f'bv*{limit}+ba/b{limit}', 'format_sort': ['res', 'vcodec:h264', 'acodec:aac'],
        'merge_output_format': 'mp4', 'outtmpl': str(folder / 'source.%(ext)s'),
        'noplaylist': True, 'continuedl': True, 'overwrites': False,
        'windowsfilenames': True, 'quiet': True, 'noprogress': True, 'no_color': True,
        'retries': 3, 'fragment_retries': 3, 'socket_timeout': 20,
        'cachedir': str(ROOT / '.cache' / 'yt-dlp'),
        'progress_hooks': [progress], 'match_filter': match_filter, 'logger': Logger(),
        'writethumbnail': False, 'writesubtitles': False, 'writeautomaticsub': False,
    }
    node = shutil.which('node')
    if node:
        options['js_runtimes'] = {'node': {'path': node}}
    emit_event('starting', message='Connecting to YouTube…')
    try:
        with YoutubeDL(options) as downloader:
            downloader.add_post_processor(CaptureFile(), when='after_move')
            info = downloader.extract_info(canonical, download=True)
    except (DownloadError, RequestError, NoSupportingHandlers, OSError) as e:
        raise DubError(f'YouTube download failed: {e}\nYou can retry, or browse a local video instead.') from e
    if not info or not captured.get('path'):
        raise DubError('No finished video was downloaded. Live or unavailable videos cannot be imported.')
    path = Path(captured['path']).resolve()
    if path.parent != folder or not path.is_file():
        raise DubError('The downloaded video could not be found.')
    video_info(path)
    metadata = {'url': canonical, 'video_id': video_id, 'quality': quality, 'title': captured['title'],
                'path': str(path), 'size': path.stat().st_size}
    atomic_json(manifest, metadata)
    if result:
        atomic_json(result, metadata)
    emit_event('complete', path=str(path), title=metadata['title'], reused=False)
    return metadata
