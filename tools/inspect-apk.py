#!/usr/bin/env python3
"""Print compact fingerprints of local Shadow Fight 2 APKs."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import BadZipFile, ZipFile


MARMALADE_SHA256 = "ae5ba7a2c72966a9db0e8359e17a3b2058ad6a269619ff49f04bdb65090c463a"
VITA_S3E_SHA256 = "4b22b4f9255e138d0c7bdfb8cc08eb451411fa9719f3123b99954301697048e7"
DEFAULT_APK = Path(__file__).resolve().parents[1] / "input" / "special-edition.apk"
GAME_CONTAINER = "assets/ShadowFight2.s3e"
UNITY_LIBRARIES = {"libunity.so", "libil2cpp.so", "libmono.so", "libmonobdwgc-2.0.so"}
UNITY_METADATA_SUFFIXES = (
    "/il2cpp_data/Metadata/global-metadata.dat",
    "/Managed/Metadata/global-metadata.dat",
)


def inspect_apk(apk: Path) -> dict:
    digest = hashlib.sha256()
    with apk.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)

    with ZipFile(apk) as archive:
        names = archive.namelist()
        libraries = [
            name.split("/") for name in names
            if name.startswith("lib/") and name.count("/") == 2 and name.endswith(".so")
        ]
        container = archive.getinfo(GAME_CONTAINER).file_size if GAME_CONTAINER in names else None
        s3e_digest = hashlib.sha256(archive.read(GAME_CONTAINER)).hexdigest() if container else None
        unity_version = None
        if "assets/bin/Data/globalgamemanagers" in names:
            import re
            version = re.search(rb"20\d{2}\.\d+\.\d+[abfp]\d+\x00",
                                archive.read("assets/bin/Data/globalgamemanagers")[:512])
            if version:
                unity_version = version.group()[:-1].decode("ascii")

    sha256 = digest.hexdigest()
    return {
        "file": apk.name,
        "sha256": sha256,
        "matches_marmalade_1_9_38_1000109": sha256 == MARMALADE_SHA256,
        "abis": sorted({abi for _, abi, _ in libraries}),
        "unity_libraries": sorted({name for _, _, name in libraries} & UNITY_LIBRARIES),
        "unity_metadata": any(name.endswith(UNITY_METADATA_SUFFIXES) for name in names),
        "marmalade_container_bytes": container,
        "marmalade_container_sha256": s3e_digest,
        "compatible_with_vita_v1_0": s3e_digest == VITA_S3E_SHA256,
        "unity_version": unity_version,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path, nargs="*", default=[DEFAULT_APK])
    args = parser.parse_args()
    try:
        result = [inspect_apk(apk) for apk in args.apk]
    except (OSError, BadZipFile) as error:
        parser.exit(2, f"{error}\n")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
