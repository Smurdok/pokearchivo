"""Apple Vision bridge: input remains local; diagnostics are not confidence."""
import json
import subprocess
from pathlib import Path


class VisionOCR:
    def __init__(self, executable: Path):
        self.executable=executable.resolve(strict=True)

    def read_regions(self, image: Path):
        run=subprocess.run([str(self.executable),str(image.resolve(strict=True))],capture_output=True,text=True,timeout=60,check=True)
        lines=json.loads(run.stdout)[0]['lines']
        return {region:[x['text'] for x in lines if x['region']==region]
                for region in ('header','footer','footer_detail','body')}

    def read(self, image: Path):
        raw=self.read_regions(image)
        return raw['header'],raw['footer']
