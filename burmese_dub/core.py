from __future__ import annotations

import array
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import wave
from dataclasses import dataclass

ROOT = Path(__file__).resolve().parent.parent
_private_tools = [ROOT / '.runtime' / 'tools' / 'ffmpeg-9.0.2-essentials_build' / 'bin',
                  ROOT / '.runtime' / 'tools' / 'node-v24.18.0-win-x64']
os.environ['PATH'] = os.pathsep.join([*(str(p) for p in _private_tools if p.is_dir()), os.environ.get('PATH', '')])
VOICES = ('shoon', 'thazin', 'ko-banyar', 'htet-myat')
REVISION = '3bb67349a64aa700c48964687f02c69635d4eeb9'
MODEL = ROOT / 'models' / 'nara-mini-v1' / REVISION
FONT_DIR = ROOT / 'assets' / 'fonts'
RATE = 24000
MAX_SPEED = 1.15


class DubError(Exception):
    pass


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def file_hash(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    os.replace(temp, path)


def run(args, cwd=None):
    result = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True,
                            encoding='utf-8', errors='replace')
    if result.returncode:
        raise DubError(f'{args[0]} failed:\n{result.stderr[-6000:]}')
    return result.stdout


def ffmpeg(args, cwd=None):
    return run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', *args], cwd)


def probe(path):
    data = json.loads(run(['ffprobe', '-v', 'error', '-show_format', '-show_streams', '-of', 'json', path]))
    return data


def video_info(path):
    data = probe(path)
    videos = [s for s in data['streams'] if s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic')]
    if not videos:
        raise DubError('Input has no video stream.')
    v = videos[0]
    rotation = next((s.get('rotation', 0) for s in v.get('side_data_list', []) if 'rotation' in s), 0)
    width, height = v['width'], v['height']
    sar = v.get('sample_aspect_ratio', '1:1')
    try:
        sn, sd = map(int, sar.split(':'))
        pixel_ratio = sn / sd if sn > 0 and sd > 0 else 1
    except (ValueError, ZeroDivisionError):
        pixel_ratio = 1
    display_ratio = width * pixel_ratio / height
    if abs(rotation) % 180 == 90:
        width, height = height, width
        display_ratio = 1 / display_ratio
    duration = float(v.get('duration') or data['format']['duration'])
    return {'duration': duration, 'width': width, 'height': height, 'display_ratio': display_ratio,
            'video_index': v['index'], 'has_audio': any(s['codec_type'] == 'audio' for s in data['streams']),
            'frame_rate': v.get('avg_frame_rate', '0/0'), 'frame_count': v.get('nb_frames')}


@dataclass(frozen=True)
class Cue:
    number: int
    start: float
    end: float
    text: str


def timestamp(text):
    match = re.fullmatch(r'(\d{2,}):([0-5]\d):([0-5]\d)[,.](\d{3})', text.strip())
    if not match:
        raise DubError(f'Invalid SRT timestamp: {text}')
    h, m, s, ms = map(int, match.groups())
    return h * 3600 + m * 60 + s + ms / 1000


def read_srt(path):
    text = Path(path).read_text(encoding='utf-8-sig').replace('\r\n', '\n').replace('\r', '\n')
    cues = []
    seen = set()
    for block in re.split(r'\n\s*\n', text.strip()):
        lines = block.splitlines()
        if len(lines) < 3 or not lines[0].strip().isdigit():
            raise DubError('Each SRT entry needs a numeric cue ID, timestamps, and text.')
        number = int(lines[0])
        times = re.fullmatch(r'\s*(\S+)\s+-->\s+(\S+)\s*', lines[1])
        if not times:
            raise DubError(f'Cue {number}: invalid timestamp line.')
        if number in seen:
            raise DubError(f'Duplicate cue number {number}.')
        seen.add(number)
        try:
            cues.append(Cue(number, timestamp(times[1]), timestamp(times[2]), '\n'.join(lines[2:])))
        except DubError as e:
            raise DubError(f'Cue {number}: {e}') from e
    if not cues:
        raise DubError('SRT is empty.')
    return cues


def validate_cues(cues, duration):
    errors = []
    previous = None
    for c in cues:
        if c.end <= c.start:
            errors.append({'cue': c.number, 'error': 'End must follow start.'})
        if c.end > duration + 0.001:
            errors.append({'cue': c.number, 'error': 'Cue ends beyond the video.'})
        if not c.text.strip():
            errors.append({'cue': c.number, 'error': 'Empty subtitle text.'})
        if previous and c.start < previous.end:
            errors.append({'cue': c.number, 'error': f'Unsorted or overlaps cue {previous.number}.'})
        previous = c
    return errors


def voice_for(cue, config):
    voice = config['voice']
    matches = 0
    for override in config.get('voice_overrides', []):
        if int(override['from']) <= cue.number <= int(override['to']):
            voice = override['voice']
            matches += 1
    if voice not in VOICES or matches > 1:
        raise DubError(f'Cue {cue.number}: invalid voice or conflicting voice overrides.')
    return voice


def spoken_text(text):
    # SRT presentation markup is not spoken. The original subtitle is retained.
    return re.sub(r'<[^>]*>|\{\\[^}]*\}', '', text).replace('\n', ' ').strip()


def wav_info(path):
    with wave.open(str(path), 'rb') as f:
        if (f.getnchannels(), f.getsampwidth(), f.getframerate()) != (1, 2, RATE):
            raise DubError(f'Invalid speech WAV format: {path}')
        frames = f.getnframes()
        if frames <= 0:
            raise DubError(f'Empty speech WAV: {path}')
        f.setpos(frames - 1)
        if len(f.readframes(1)) != 2:
            raise DubError(f'Truncated speech WAV: {path}')
        return frames


def write_wav(path, samples):
    with wave.open(str(path), 'wb') as f:
        f.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        f.writeframes(samples)


def trim_boundaries(source, target):
    with wave.open(str(source), 'rb') as f:
        if (f.getnchannels(), f.getsampwidth(), f.getframerate()) != (1, 2, RATE):
            raise DubError('TTS returned an unsupported WAV format.')
        values = array.array('h', f.readframes(f.getnframes()))
    if sys.byteorder != 'little':
        values.byteswap()
    # Only boundary silence, with 60 ms protection for consonant onsets/tails.
    active = [i for i in range(0, len(values), 240)
              if max((abs(x) for x in values[i:i+240]), default=0) > 32]
    if not active:
        raise DubError('TTS returned silence.')
    start = max(0, active[0] - 1440)
    end = min(len(values), active[-1] + 240 + 1440)
    values = values[start:end]
    if sys.byteorder != 'little':
        values.byteswap()
    write_wav(target, values.tobytes())


def fitted_audio(source, target, available, max_speed=MAX_SPEED):
    if not math.isfinite(max_speed) or not 1 <= max_speed <= 2.00:
        raise DubError('Speech speed limit must be between 1.00x and 2.00x.')
    frames = wav_info(source)
    capacity = int(round(available * RATE))
    speed = max(1.0, frames / capacity) if capacity > 0 else math.inf
    if speed > max_speed:
        raise DubError(f'Speech needs {speed:.3f}x speed; limit is {max_speed:.2f}x.')
    if frames <= capacity:
        return source, 1.0
    # Small headroom handles atempo output-length rounding; never trim speech.
    speed = min(max_speed, speed * 1.003)
    temporary = target.with_suffix('.tmp.wav')
    ffmpeg(['-i', source, '-af', f'atempo={speed:.9f}', '-ac', '1', '-ar', str(RATE),
            '-c:a', 'pcm_s16le', temporary])
    if wav_info(temporary) > capacity:
        temporary.unlink()
        raise DubError('Speech still exceeds its slot after gentle speed adjustment.')
    os.replace(temporary, target)
    return target, speed


def write_zeros(handle, samples):
    block = bytes(1024 * 1024)
    remaining = samples * 2
    while remaining:
        n = min(remaining, len(block))
        handle.write(block[:n])
        remaining -= n


def assemble_pcm(clips, target, start, duration):
    """Place clips by absolute sample index; never accumulate floating point gaps."""
    begin = round(start * RATE)
    total = round(duration * RATE)
    position = 0
    with Path(target).open('wb') as output:
        for cue, path in clips:
            absolute = round(cue.start * RATE) - begin
            with wave.open(str(path), 'rb') as audio:
                skip = max(0, -absolute)
                length = min(audio.getnframes() - skip, total - max(0, absolute))
                if length <= 0:
                    continue
                dest = max(0, absolute)
                if dest < position:
                    raise DubError(f'Cue {cue.number} overlaps generated speech.')
                write_zeros(output, dest - position)
                audio.setpos(skip)
                remaining = length
                while remaining:
                    n = min(remaining, RATE * 10)
                    output.write(audio.readframes(n))
                    remaining -= n
                position = dest + length
        write_zeros(output, total - position)


def ass_time(seconds):
    # ASS has centisecond resolution; the original SRT stays millisecond precise.
    cs = round(seconds * 100)
    return f'{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}'


def ass_text(text):
    text = re.sub(r'<[^>]*>', '', text)
    # Break literal ASS escapes without altering visible punctuation.
    return text.replace('\\', '\\\ufeff').replace('{', r'\{').replace('}', r'\}').replace('\n', r'\N')


def write_ass(path, cues, info, config, start=0, duration=None):
    style = config['subtitles']
    size = int(style.get('font_size') or max(18, round(info['height'] * .075)))
    margin = style.get('margin_bottom')
    margin = int(round(info['height'] * .055) if margin is None else margin)
    header = f'''[Script Info]
ScriptType: v4.00+
PlayResX: {info['width']}
PlayResY: {info['height']}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Noto Sans Myanmar,{size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,2,0,2,30,30,{margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    events = []
    for cue in cues:
        a, b = max(0, cue.start - start), cue.end - start
        if duration is not None:
            b = min(b, duration)
        if b > a:
            events.append(f'Dialogue: 0,{ass_time(a)},{ass_time(b)},Default,,0,0,0,,{ass_text(cue.text)}')
    Path(path).write_text(header + '\n'.join(events) + '\n', encoding='utf-8-sig')
