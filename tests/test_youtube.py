import contextlib
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from burmese_dub.core import DubError, ffmpeg
from burmese_dub.youtube import youtube_url, looks_like_link, download_video


class YouTubeTests(unittest.TestCase):
    def test_single_video_urls_and_timestamp_normalization(self):
        expected = ('https://www.youtube.com/watch?v=BaW_jenozKc', 'BaW_jenozKc')
        for url in ['https://youtu.be/BaW_jenozKc?si=share&t=20',
                    'www.youtube.com/watch?v=BaW_jenozKc&list=playlist',
                    'https://m.youtube.com/shorts/BaW_jenozKc',
                    'https://www.youtube.com/embed/BaW_jenozKc',
                    'https://youtube.com/live/BaW_jenozKc']:
            self.assertEqual(youtube_url(url), expected)

    def test_non_video_and_other_hosts_rejected(self):
        for url in ['https://youtube.com/playlist?list=PLx', 'https://youtube.com/@channel',
                    'https://youtube.com.evil.example/watch?v=BaW_jenozKc',
                    'https://example.com/movie.mp4', 'https://user:pass@youtube.com/watch?v=BaW_jenozKc']:
            with self.assertRaises(DubError, msg=url):
                youtube_url(url)
        self.assertFalse(looks_like_link(r'C:\Videos\source.mp4'))
        self.assertTrue(looks_like_link('youtu.be/BaW_jenozKc'))

    def test_actual_downloader_local_fixture_and_cached_reuse(self):
        # Exercise yt-dlp's real download and after-move pipeline on generated media.
        # No live YouTube requests, user cookies, or third-party media are involved.
        import yt_dlp
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            media = root / 'fixture.mp4'
            ffmpeg(['-f', 'lavfi', '-i', 'testsrc2=size=160x120:rate=10:duration=1',
                    '-f', 'lavfi', '-i', 'sine=duration=1', '-c:v', 'libx264', '-c:a', 'aac', '-shortest', media])
            class Handler(SimpleHTTPRequestHandler):
                def log_message(self, *args):
                    pass
            server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(root)))
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            local_url = f'http://127.0.0.1:{server.server_port}/fixture.mp4'
            original = yt_dlp.YoutubeDL
            class FixtureDownloader(original):
                def extract_info(self, url, *args, **kwargs):
                    if url.startswith('https://www.youtube.com/watch?'):
                        url = local_url
                    return super().extract_info(url, *args, **kwargs)
            result = root / 'result.json'
            try:
                with patch('yt_dlp.YoutubeDL', FixtureDownloader), contextlib.redirect_stdout(io.StringIO()):
                    metadata = download_video('https://youtu.be/BaW_jenozKc', quality='best', result=result, download_root=root / 'downloads')
                downloaded = Path(metadata['path'])
                self.assertTrue(downloaded.is_file())
                self.assertEqual(downloaded.read_bytes(), media.read_bytes())
                self.assertEqual(json.loads(result.read_text(encoding='utf-8'))['video_id'], 'BaW_jenozKc')
                with patch('yt_dlp.YoutubeDL', side_effect=AssertionError('Cache should not contact YouTube')), contextlib.redirect_stdout(io.StringIO()):
                    reused = download_video('https://youtube.com/watch?v=BaW_jenozKc&t=15', quality='best', download_root=root / 'downloads')
                self.assertEqual(reused['path'], metadata['path'])
            finally:
                server.shutdown(); server.server_close(); thread.join(2)


if __name__ == '__main__':
    unittest.main()
