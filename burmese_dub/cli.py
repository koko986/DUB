import argparse
import importlib.util
import json
import sys

from .core import ROOT, MODEL, FONT_DIR, VOICES, DubError, run
from .models import download, NaraEngine, voice_sample
from .pipeline import Project, prepare


def parser():
    p = argparse.ArgumentParser(description='Local Burmese voiceover and subtitles. Start with prepare, then preview.')
    sub = p.add_subparsers(dest='command', required=True)
    d = sub.add_parser('download', help='Download selected model files/font; explicit online operation')
    d.add_argument('--voices', nargs='*', choices=VOICES, default=[])
    d.add_argument('--separation', action='store_true')
    sub.add_parser('doctor', help='Check local dependencies')
    sample = sub.add_parser('voice-sample', help='Generate or reuse a short local narrator sample')
    sample.add_argument('--voice', choices=VOICES, required=True)
    youtube = sub.add_parser('youtube', help='Download one YouTube video for local dubbing')
    youtube.add_argument('url')
    youtube.add_argument('--quality', choices=('1080', '720', 'best'), default='1080')
    youtube.add_argument('--result', help='Write final download metadata as JSON')
    prep = sub.add_parser('prepare', help='Create a project from a video and timed UTF-8 SRT')
    prep.add_argument('--video', required=True)
    prep.add_argument('--srt', required=True)
    prep.add_argument('--project', required=True)
    prep.add_argument('--voice', choices=VOICES, default='shoon')
    for name in ('preview', 'render', 'resume', 'narration', 'check', 'frames', 'background', 'voices'):
        cmd = sub.add_parser(name)
        cmd.add_argument('project', help='Project directory containing project.json')
        if name == 'preview':
            cmd.add_argument('--start', type=float)
            cmd.add_argument('--duration', type=float)
        if name == 'background':
            cmd.add_argument('--decision', choices=('keep', 'omit'), required=True,
                             help='Choose keep only after listening to with-background.mp4')
        if name == 'frames':
            cmd.add_argument('--times', type=float, nargs='+', required=True)
        if name == 'voices':
            cmd.add_argument('--voice', choices=VOICES)
            cmd.add_argument('--from-cue', type=int)
            cmd.add_argument('--to-cue', type=int)
            cmd.add_argument('--clear-overrides', action='store_true')
    return p


def doctor():
    errors = []
    print(f'Python: {sys.version.split()[0]}')
    for exe in ('ffmpeg', 'ffprobe'):
        try:
            print(run([exe, '-version']).splitlines()[0])
        except (OSError, DubError) as e:
            errors.append(str(e))
    for module in ('numpy', 'onnxruntime', 'misaki', 'phonemizer', 'espeakng_loader'):
        if importlib.util.find_spec(module) is None:
            errors.append(f'Missing dependency: {module}')
    if not (FONT_DIR / 'NotoSansMyanmar-Regular.ttf').exists():
        errors.append('Noto Sans Myanmar font is not installed.')
    print('Installed voices: ' + ', '.join(v for v in VOICES if (MODEL / 'onnx' / v / 'decoder.onnx').exists()))
    print('Demucs: ' + ('installed' if importlib.util.find_spec('demucs') else 'optional, not installed'))
    if errors:
        raise DubError('\n'.join(errors))


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == 'download':
            download(args.voices, args.separation)
        elif args.command == 'voice-sample':
            print(voice_sample(args.voice))
        elif args.command == 'youtube':
            from .youtube import download_video
            download_video(args.url, args.quality, args.result)
        elif args.command == 'doctor':
            doctor()
        elif args.command == 'prepare':
            prepare(args.video, args.srt, args.project, args.voice)
        else:
            project = Project(args.project)
            if args.command == 'preview':
                project.preview(args.start, args.duration)
            elif args.command in ('render', 'resume'):
                project.render()
            elif args.command == 'narration':
                project.validate()
                clips = project.synthesize(project.cues)
                project.narration(clips, project.output, 0, project.info['duration'])
                print('All narration is ready: ' + str(project.output / 'narration.wav'))
            elif args.command == 'check':
                project.validate()
                print('SRT and project configuration are valid.')
            elif args.command == 'frames':
                project.frames(args.times)
            elif args.command == 'background':
                project.background_decision(args.decision)
            elif args.command == 'voices':
                if args.clear_overrides:
                    project.config['voice_overrides'] = []
                if args.voice:
                    if args.from_cue is None and args.to_cue is None:
                        project.config['voice'] = args.voice
                    elif args.from_cue is not None:
                        last = args.to_cue if args.to_cue is not None else args.from_cue
                        if args.from_cue > last:
                            raise DubError('Invalid cue range.')
                        project.config['voice_overrides'].append({'from': args.from_cue, 'to': last, 'voice': args.voice})
                    else:
                        raise DubError('--to-cue requires --from-cue.')
                project.validate()
                project.save()
                print(json.dumps({'default': project.config['voice'], 'overrides': project.config['voice_overrides'],
                                  'available': VOICES}, ensure_ascii=False, indent=2))
    except (DubError, OSError, ValueError, KeyError, ImportError) as e:
        print(f'ERROR: {e}', file=sys.stderr)
        return_code = 2
    except KeyboardInterrupt:
        print('Interrupted. Completed speech is cached; use resume to continue.', file=sys.stderr)
        return_code = 130
    else:
        return_code = 0
    if return_code:
        raise SystemExit(return_code)
