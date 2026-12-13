#!/bin/zsh
set -eu
cd "${0:A:h}/.."
macOS/build.sh --test
.local/WatchTest.app/Contents/MacOS/PartyWatch
