#!/usr/bin/env python3
"""Restore flattened Qt framework symlinks without changing library bytes."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

from sf2_recovery import ROOT, sha256


def inventory(path):
    if path.is_file(): return sha256(path.read_bytes())
    return {p.relative_to(path).as_posix():sha256(p.read_bytes()) for p in sorted(path.rglob("*")) if p.is_file()}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repair",action="store_true")
    args=parser.parse_args()
    bundle=ROOT/".tools/azahar/azahar-macos-arm64-2127.1/Azahar.app"
    changes=[]
    for framework in sorted((bundle/"Contents/Frameworks").glob("*.framework")):
        version=framework/"Versions/A"
        if not version.is_dir():raise RuntimeError("Unsupported framework version")
        for path,target,reference in ((framework/"Versions/Current","A",version),
            (framework/framework.stem,"Versions/Current/"+framework.stem,version/framework.stem),
            (framework/"Resources","Versions/Current/Resources",version/"Resources")):
            if path.is_symlink():continue
            if not path.exists() or inventory(path)!=inventory(reference):
                raise RuntimeError(f"Refusing to replace nonidentical framework content: {path}")
            changes.append((path,target))
    if not args.repair:
        print(f"Checked {len(changes)} byte-identical flattened framework aliases; --repair preserves originals in build/")
        return
    backup=ROOT/"build/azahar-bundle-backups"/datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup.mkdir(parents=True)
    applied=[]
    try:
        for path,target in changes:
            relative=path.relative_to(bundle)
            destination=backup/relative
            destination.parent.mkdir(parents=True,exist_ok=True)
            shutil.move(str(path),str(destination))
            applied.append((path,destination))
            path.symlink_to(target,target_is_directory=destination.is_dir())
    except Exception:
        for path,stored in reversed(applied):
            if path.is_symlink():path.unlink()
            shutil.move(str(stored),str(path))
        raise
    report={"bundle":str(bundle),"backup":str(backup),"library_bytes_changed":False,
        "restored_links":[{"path":str(p.relative_to(bundle)),"target":t}for p,t in changes]}
    (backup/"repair.json").write_text(json.dumps(report,indent=2)+"\n")
    print(f"Restored {len(changes)} framework symlinks; originals retained at {backup}")


if __name__=="__main__":main()
