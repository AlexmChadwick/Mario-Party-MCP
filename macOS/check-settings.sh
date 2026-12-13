#!/bin/zsh
set -eu
cd "${0:A:h}/.."
macOS/build.sh --test
testapp=.local/WatchTest.app/Contents/MacOS/PartyWatch
token=$(uuidgen)
trap '"$testapp" --keys cleanup "$token"' EXIT
for stage in create replace verify removed; do
    "$testapp" --keys "$stage" "$token"
done
trap - EXIT
"$testapp" --navigation
