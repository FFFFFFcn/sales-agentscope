#!/usr/bin/env python3
"""Create a source-only, allowlisted Docker build context without reading local secrets/state."""
import argparse
import hashlib
import io
import json
import re
import shutil
import tarfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def source_paths(root):
    fixed = ['pom.xml', 'mvnw', 'run.sh', '.dockerignore', 'scripts/build_release.py', 'scripts/check_production_container.py',
             'scripts/requirements-sop.txt', 'scripts/repurchase_usage_guide.json', 'config/reply-review.json',
             'frontend/package.json', 'frontend/package-lock.json', 'frontend/index.html']
    paths = {root / name for name in fixed}
    for base, extensions in [('src', {'.java', '.json'}), ('deploy', {'.sh', '.yaml', '.conf', '.md', '.runtime', '.web', '.json'}),
                             ('frontend/src', {'.ts', '.tsx', '.css', '.json', '.svg', '.png', '.jpg', '.woff', '.woff2'}),
                             ('frontend/tests', {'.ts', '.tsx'}),
                             ('frontend/public', {'.svg', '.png', '.jpg', '.jpeg', '.ico', '.webp', '.woff', '.woff2', '.html', '.md', '.txt'})]:
        directory = root / base
        if directory.exists():
            for path in directory.rglob('*'):
                if path.is_file() and path.suffix in extensions:
                    paths.add(path)
    paths.update((root / 'frontend').glob('tsconfig*.json'))
    paths.update((root / 'frontend').glob('vite.config.*'))
    paths.update((root / 'frontend').glob('vitest.config.*'))
    paths.update(path for path in (root / 'scripts').glob('*.py')
                 if not path.name.startswith(('check_', 'test_', 'build_')) and path.name != 'local_services.py')
    for path in sorted(paths):
        if path.is_symlink() or not path.is_file():
            raise ValueError('Missing regular source file: ' + str(path.relative_to(root)))
        if any(part.startswith('.') and part != '.dockerignore' for part in path.relative_to(root).parts):
            raise ValueError('Hidden source path rejected')
        yield path

def create_release(root, output, release_id):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}', release_id):
        raise ValueError('release-id must be 1-80 safe ASCII characters')
    files = list(source_paths(root))
    source_entries = [{'path': p.relative_to(root).as_posix(),
                       'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for p in files]
    source_sha = hashlib.sha256(json.dumps(source_entries, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    output.mkdir(parents=True, exist_ok=False)
    context = output / 'context'
    context.mkdir()
    for path in files:
        target = context / path.relative_to(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        target.chmod(0o755 if path.name in {'mvnw', 'run.sh', 'runtime-entrypoint.sh'} else 0o644)
    metadata = {'release_id': release_id, 'source_sha256': source_sha,
                'created_at': datetime.now(timezone.utc).isoformat(), 'platform': 'linux/amd64',
                'java': '21', 'agentscope_harness': '2.0.4', 'python': '3.12', 'agentscope_python': '2.0.9',
                'image_digests': None, 'validation': 'source package only; image and runtime acceptance required',
                'source_files': source_entries}
    (context / 'release.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n')
    manifest = ''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(context).as_posix()}\n'
                       for p in sorted(context.rglob('*')) if p.is_file())
    (context / 'SHA256SUMS').write_text(manifest)
    archive = output / (release_id + '.tar.gz')
    with tarfile.open(archive, 'w:gz') as tar:
        for path in sorted(context.rglob('*')):
            if path.is_file():
                info = tarfile.TarInfo(path.relative_to(context).as_posix())
                info.size, info.mode, info.mtime = path.stat().st_size, path.stat().st_mode & 0o777, 0
                tar.addfile(info, io.BytesIO(path.read_bytes()))
    print(json.dumps({'release_id': release_id, 'source_sha256': source_sha,
                      'context': str(context.resolve()), 'archive': str(archive.resolve()),
                      'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest()}, ensure_ascii=False))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-id', required=True)
    parser.add_argument('--output', required=True, type=Path, help='New directory; existing paths are rejected')
    args = parser.parse_args()
    create_release(ROOT, args.output.resolve(), args.release_id)

if __name__ == '__main__':
    main()
