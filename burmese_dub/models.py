"""Pinned model downloads and the upstream Nara inference adapter."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import ssl
from types import SimpleNamespace
import urllib.request

from .core import ROOT, MODEL, REVISION, FONT_DIR, VOICES, DubError, atomic_json, file_hash, write_wav, digest, wav_info

VOICE_SAMPLE_TEXT = 'မင်္ဂလာပါ။ ဒီအသံကို ဗီဒီယိုအတွက် အသုံးပြုနိုင်ပါတယ်။'


def voice_sample_path(voice):
    key = digest({'voice': voice, 'revision': REVISION, 'text': VOICE_SAMPLE_TEXT, 'sample': 1})
    return ROOT / '.cache' / 'voice-samples' / f'{voice}-{key}.wav'


def voice_sample(voice):
    if voice not in VOICES:
        raise DubError('Choose one of the four available voices.')
    path = voice_sample_path(voice)
    if path.exists():
        try:
            wav_info(path)
            return path
        except (OSError, ValueError, EOFError, DubError):
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp.wav')
    NaraEngine().synthesize(VOICE_SAMPLE_TEXT, voice, temp)
    wav_info(temp)
    os.replace(temp, path)
    return path


def environment():
    os.environ['HF_HOME'] = str(ROOT / '.cache' / 'huggingface')
    os.environ['TORCH_HOME'] = str(ROOT / 'models' / 'torch')
    os.environ['HF_HUB_DISABLE_XET'] = '1'


def download(voices, separation=False):
    environment()
    # requests otherwise uses certifi rather than Windows' trusted certificates.
    if sys.platform == 'win32':
        bundle = ROOT / '.cache' / 'windows-ca.pem'
        bundle.parent.mkdir(parents=True, exist_ok=True)
        certificates = ssl.create_default_context().get_ca_certs(binary_form=True)
        bundle.write_text(''.join(ssl.DER_cert_to_PEM_cert(c) for c in certificates), encoding='ascii')
        os.environ.setdefault('REQUESTS_CA_BUNDLE', str(bundle))
    if voices:
        from huggingface_hub import snapshot_download
        patterns = ['synthesize.py', 'frontend/*', 'config.json', 'inference_config.json',
                    'requirements.txt', 'LICENSE', 'NOTICE', 'README.md', 'SHA256SUMS']
        for voice in voices:
            if voice not in VOICES:
                raise DubError(f'Unknown voice: {voice}')
            patterns.append(f'onnx/{voice}/*')
        snapshot_download('YeeNyunn/nara-mini-v1', revision=REVISION, local_dir=MODEL,
                          allow_patterns=patterns)
        # Verify all downloaded release files against the upstream manifest.
        manifest = MODEL / 'SHA256SUMS'
        for line in manifest.read_text(encoding='utf-8').splitlines():
            parts = line.split(maxsplit=1)
            if len(parts) != 2:
                continue
            expected, name = parts
            path = MODEL / name.lstrip('*').removeprefix('./')
            if path.is_file() and file_hash(path) != expected:
                raise DubError(f'Model checksum mismatch: {name}')
        atomic_json(MODEL / 'installed.json', {'revision': REVISION, 'voices': [v for v in VOICES if (MODEL / 'onnx' / v / 'decoder.onnx').is_file()]})
    FONT_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in {
        'NotoSansMyanmar-Regular.ttf': 'https://raw.githubusercontent.com/google/fonts/main/ofl/notosansmyanmar/NotoSansMyanmar%5Bwdth,wght%5D.ttf',
        'OFL.txt': 'https://raw.githubusercontent.com/google/fonts/main/ofl/notosansmyanmar/OFL.txt',
    }.items():
        target = FONT_DIR / name
        if not target.exists():
            temp = target.with_suffix('.download')
            urllib.request.urlretrieve(url, temp)
            os.replace(temp, target)
    atomic_json(FONT_DIR / 'manifest.json', {p.name: file_hash(p) for p in FONT_DIR.iterdir() if p.suffix in ('.ttf', '.txt')})
    if separation:
        from demucs.pretrained import get_model
        get_model('htdemucs')
    print('Selected models and font are ready for offline use.')


class NaraEngine:
    def __init__(self, threads=4, normalize_numbers=True):
        self.threads = threads
        self.normalize_numbers = normalize_numbers
        self.module = None

    def _load(self):
        if self.module:
            return
        if not (MODEL / 'synthesize.py').exists():
            raise DubError('Nara model is not installed. Run dub.ps1 setup.')
        environment()
        os.environ['HF_HUB_OFFLINE'] = '1'
        os.environ['TRANSFORMERS_OFFLINE'] = '1'
        sys.path.insert(0, str(MODEL))
        spec = importlib.util.spec_from_file_location('nara_release_synthesize', MODEL / 'synthesize.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        # Keep one voice's encoder/decoder loaded across cues, bounded to two sessions.
        original = module.ort
        sessions = {}

        def session(path, options, providers):
            key = str(path)
            if key not in sessions:
                if len(sessions) >= 2:
                    sessions.clear()
                sessions[key] = original.InferenceSession(path, options, providers=providers)
            return sessions[key]

        module.ort = SimpleNamespace(SessionOptions=original.SessionOptions, InferenceSession=session)
        self.module = module

    def synthesize(self, text, voice, output):
        self._load()
        folder = MODEL / 'onnx' / voice
        if not all((folder / name).exists() for name in ('encoder.onnx', 'decoder.onnx', 'voice.json')):
            raise DubError(f'Voice {voice} is not installed. Run dub.ps1 setup -Voices {voice}.')
        samples = self.module.synthesize(folder, text, threads=self.threads,
                                         normalize_numbers=self.normalize_numbers)
        write_wav(output, (samples * 32767).astype('<i2').tobytes())
