#!/bin/zsh
set -eu
cd "${0:A:h}/.."
app="Party Watch.app"
flags=()
if [[ "${1:-}" == "--test" ]]; then
    app=".local/WatchTest.app"
    flags=(-D UI_TEST)
fi
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources" .local/SwiftCache
.venv/bin/python - "$app" <<'PY'
import sys, json, plistlib
from pathlib import Path
from party.rom import NAMES
from party.maps import NOTES
folder=Path(sys.argv[1])/'Contents'
info=dict(CFBundleExecutable='PartyWatch',CFBundleIdentifier='local.marioparty.'+folder.parent.stem.replace(' ',''),
CFBundleName='Party Watch',CFBundleShortVersionString='1.7.0',CFBundleVersion='12',CFBundlePackageType='APPL',
NSHighResolutionCapable=True,NSDownloadsFolderUsageDescription='Read local N64 or Wii games for the selected match.',
NSDocumentsFolderUsageDescription='Use your Mario Party project and local game openings.',
PartyProject=str(Path.cwd()),CFBundleIconFile='PartyWatch.icns')
(folder/'Info.plist').write_bytes(plistlib.dumps(info))
boards=[[dict(name=name,tip=NOTES[g][i]) for i,name in enumerate(NAMES[g][:8 if g==1 else 6])] for g in (1,2,3)]
boards.extend([[], [], [], [], [dict(name="Koopa’s Tycoon Town",tip="Models choose investments, routes, purchases, Candy use, discards and Slowgo rolls (1–5). CPUs handle ordinary rolls, darts and minigames.")]])
(folder/'Resources'/'Boards.json').write_text(json.dumps(boards))
PY
swiftc -parse-as-library -module-cache-path .local/SwiftCache "${flags[@]}" macOS/*.swift -o "$app/Contents/MacOS/PartyWatch"
if [[ ! -f .local/studio/PartyWatch.icns || macOS/icon/main.swift -nt .local/studio/PartyWatch.icns ]]; then
    mkdir -p .local/studio
    swiftc -module-cache-path .local/SwiftCache macOS/icon/main.swift -o .local/studio/MakeIcon
    .local/studio/MakeIcon
    iconutil -c icns -o .local/studio/PartyWatch.icns .local/studio/PartyWatch.iconset
fi
cp .local/studio/PartyWatch.icns "$app/Contents/Resources/"
codesign --force --sign - "$app"
