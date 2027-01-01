#!/bin/sh
cd "$(dirname "$0")"
if [ -x "./python/bin/python3" ]; then
    exec ./python/bin/python3 sf2_extractor.py
fi
if command -v python3 >/dev/null 2>&1; then
    if ! python3 -c "import PIL, unicorn, elftools" >/dev/null 2>&1; then
        echo "First-time setup: installing required Python packages automatically..."
        python3 -m pip install --disable-pip-version-check -r requirements.txt || python3 -m pip install --user -r requirements.txt
    fi
    exec python3 sf2_extractor.py
else
    echo "Python 3 is required. Install Python 3 from https://www.python.org/downloads/"
    read -r _
fi
