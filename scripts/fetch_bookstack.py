"""Download official BookStack inputs without model calls or account credentials."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import urllib.request
import zipfile


def extract(data, kind, output):
    prefix=f'arc-bench-{kind}--bookstack/'
    files={}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            if not name.startswith(prefix) or name.endswith('/'):
                continue
            relative=Path(name)
            if relative.is_absolute() or '..' in relative.parts:
                raise ValueError('Unsafe archive path')
            content=archive.read(name); target=output/relative
            target.parent.mkdir(parents=True,exist_ok=True); target.write_bytes(content)
            files[name]=hashlib.sha256(content).hexdigest()
    if prefix+'requirements.yaml' not in files:
        raise ValueError('Official archive lacks expected BookStack requirement')
    return {'url':f'https://arc-bench.com/api/competitions/arc-bench-{kind}/requirements-download',
            'archive_sha256':hashlib.sha256(data).hexdigest(),'files':files}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--kind',choices=['lite','web','both'],default='both')
    args=parser.parse_args();manifest={}
    for kind in (['lite','web'] if args.kind=='both' else [args.kind]):
        url=f'https://arc-bench.com/api/competitions/arc-bench-{kind}/requirements-download'
        with urllib.request.urlopen(url,timeout=120) as response:
            manifest[kind]=extract(response.read(),kind,args.output)
    (args.output/'manifest.json').write_text(json.dumps(manifest,indent=2))
    print(json.dumps({k:{'files':len(v['files']),'archive_sha256':v['archive_sha256']} for k,v in manifest.items()},indent=2))
