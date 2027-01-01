#!/usr/bin/env python3
"""List native imports/exports without executing Android code."""

import argparse
import json
from pathlib import Path
from elftools.elf.elffile import ELFFile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("import_dir", type=Path)
    args = parser.parse_args()
    records = []
    for path in sorted((args.import_dir / "raw/lib").glob("*/*.so")):
        with path.open("rb") as stream:
            elf = ELFFile(stream)
            symbols = elf.get_section_by_name(".dynsym")
            dynamic = elf.get_section_by_name(".dynamic")
            exports, imports = [], []
            if symbols:
                for symbol in symbols.iter_symbols():
                    if symbol["st_info"]["type"] == "STT_FUNC":
                        target = imports if symbol["st_shndx"] == "SHN_UNDEF" else exports
                        target.append(symbol.name)
            libraries = [tag.needed for tag in dynamic.iter_tags()
                         if tag.entry.d_tag == "DT_NEEDED"] if dynamic else []
            records.append({"file": path.relative_to(args.import_dir).as_posix(),
                            "bytes": path.stat().st_size, "machine": elf["e_machine"],
                            "bits": elf.elfclass, "dependencies": libraries,
                            "exported_functions": exports, "imported_functions": imports})
    report = args.import_dir / "native-manifest.json"
    report.write_text(json.dumps(records, indent=2) + "\n")
    print(f"{len(records)} libraries: {report}")


if __name__ == "__main__":
    main()
