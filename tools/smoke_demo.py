"""Explicit real-model smoke demo; creates only projects/demo-generated assets."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from burmese_dub.core import ROOT, ffmpeg
from burmese_dub.pipeline import Project, prepare

folder = ROOT / 'projects' / 'demo-generated'
folder.mkdir(parents=True, exist_ok=True)
source = folder / 'source.mp4'
if not source.exists():
    ffmpeg(['-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=25:duration=30',
            '-f', 'lavfi', '-i', 'sine=frequency=220:duration=30', '-af', 'volume=0.1',
            '-c:v', 'libx264', '-preset', 'fast', '-c:a', 'aac', '-shortest', source])
project_path = folder / 'project'
if not (project_path / 'project.json').exists():
    prepare(source, ROOT / 'examples' / 'demo.srt', project_path, 'shoon')
project = Project(project_path)
project.config['blur_regions'] = [{'x': 60, 'y': 280, 'width': 520, 'height': 60, 'start': 0, 'end': 30}]
project.save()
project.preview(start=0, duration=30)
# The synthetic tone bed is not intended for the final demonstration.
project.background_decision('omit')
project.render()
project.frames([3, 12, 24])
print('Demo uses generated test footage and a sine-wave bed, not a production separation-quality test.')
