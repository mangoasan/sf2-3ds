#!/usr/bin/env python3
"""Read-only audit of immutable recovery snapshots and committed blobs."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from sf2_recovery import ROOT, sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--git-ref',default='HEAD')
    parser.add_argument('--checkpoint',action='append',help='default: all checkpoint directories')
    args = parser.parse_args()
    history = ROOT/'docs/recovery/history'
    checkpoints = [history/n for n in args.checkpoint] if args.checkpoint else sorted(
        p.parent for p in history.glob('*/snapshot-manifest.json'))
    batch = subprocess.Popen(['git','cat-file','--batch'],cwd=ROOT,
        stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    def blob_hash(path):
        query = f'{args.git_ref}:{path.relative_to(ROOT).as_posix()}\n'.encode()
        batch.stdin.write(query); batch.stdin.flush()
        header = batch.stdout.readline().decode().strip().split()
        if len(header)!=3 or header[1]!='blob':
            raise RuntimeError(f'Missing committed blob: {path}')
        remaining = int(header[2]); digest = hashlib.sha256()
        while remaining:
            data = batch.stdout.read(min(remaining,1024*1024))
            if not data: raise RuntimeError('Unexpected end of git blob stream')
            digest.update(data); remaining -= len(data)
        if batch.stdout.read(1)!=b'\n': raise RuntimeError('Malformed git batch response')
        return digest.hexdigest()
    result = {}
    try:
        for directory in checkpoints:
            manifest_path = directory/'snapshot-manifest.json'
            if blob_hash(manifest_path)!=sha256(manifest_path.read_bytes()):
                raise RuntimeError(f'Manifest filesystem/Git differs: {directory.name}')
            manifest = json.loads(manifest_path.read_text())
            for name,digest in manifest['files'].items():
                path = directory/'snapshot'/name
                if sha256(path.read_bytes())!=digest or blob_hash(path)!=digest:
                    raise RuntimeError(f'Snapshot filesystem/Git hash mismatch: {path}')
                # Flat report/doc copies are also preserved when present.
                flat = directory/Path(name).name
                if flat.is_file():
                    if sha256(flat.read_bytes())!=digest or blob_hash(flat)!=digest:
                        raise RuntimeError(f'Flat snapshot copy differs: {flat}')
            for name,digest in manifest.get('result_sha256',{}).items():
                if json.loads((directory/name).read_text())['result_sha256']!=digest:
                    raise RuntimeError(f'Snapshot result digest differs: {directory.name}/{name}')
            result[directory.name] = len(manifest['files'])
            print(f'PASS {directory.name}: {result[directory.name]} SHA-256 filesystem + Git blobs',flush=True)
    finally:
        batch.stdin.close(); batch.stdout.close(); batch.wait()
    print(f'PASS immutable history: {len(result)} checkpoints, {sum(result.values())} manifest hashes; ref={args.git_ref}')


if __name__ == '__main__':
    main()
