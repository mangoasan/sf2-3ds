#!/usr/bin/env sh
cd "$(dirname "$0")"
if [ -x "./python/bin/python3" ]; then
    exec ./python/bin/python3 sf2_extractor.py "$@"
fi
if ! python3 -c "import PIL, unicorn, elftools" >/dev/null 2>&1; then
    echo "First-time setup: installing required Python packages automatically..."
    python3 -m pip install --disable-pip-version-check -r requirements.txt || python3 -m pip install --user -r requirements.txt
fi
exec python3 sf2_extractor.py "$@"
