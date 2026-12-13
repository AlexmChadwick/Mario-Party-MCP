#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
rev=0678b22da67efe193456c79b27a3922a826d7047
src=.local/dolphin-src
out=.local/dolphin-build
mkdir -p .local
if [ ! -d "$src/.git" ]; then
  git init -q "$src"
  git -C "$src" fetch --depth 1 https://github.com/dolphin-emu/dolphin.git "$rev"
  git -C "$src" checkout -q --detach FETCH_HEAD
  git -C "$src" submodule update --init --recursive --depth 1 --jobs 8
fi
test "$(git -C "$src" rev-parse HEAD)" = "$rev"
cmake -G Ninja -S "$src" -B "$out" -DCMAKE_BUILD_TYPE=Release \
 -DCMAKE_DISABLE_FIND_PACKAGE_FFmpeg=TRUE -DENABLE_QT=OFF -DENABLE_CUBEB=OFF -DENABLE_NOGUI=ON -DENABLE_TESTS=OFF \
 -DUSE_SYSTEM_LIBS=OFF -DENABLE_VULKAN=OFF -DUSE_BUNDLED_MOLTENVK=OFF \
 -DUSE_DISCORD_PRESENCE=OFF -DENABLE_SDL=OFF -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
 -DENABLE_AUTOUPDATE=OFF -DCMAKE_OSX_ARCHITECTURES=arm64 \
 "-DCMAKE_PROJECT_dolphin-emu_INCLUDE=$PWD/wii/Frontend.cmake"
ninja -C "$out" -j "${JOBS:-8}" dolphin-nogui dolphin-tool
mkdir -p "$out/Binaries/Contents/Resources"
ln -sfn "$PWD/$src/Data/Sys" "$out/Binaries/Contents/Resources/Sys"
