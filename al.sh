#!/bin/bash
# melonDS 1.1 kaynağını indirir ve ARM9 kanca yamasını uygular.
set -e
cd "$(dirname "$0")"
if [ ! -d melonds-src ]; then
  git clone -q --depth 1 --branch 1.1 https://github.com/melonDS-emu/melonDS.git melonds-src
fi
test "$(git -C melonds-src rev-parse HEAD)" = b86390e4428bf38ce4c1ce0e9ca446d6d25955e8
if git -C melonds-src apply --check ../kaynak/arm_kanca.patch 2>/dev/null; then
  git -C melonds-src apply ../kaynak/arm_kanca.patch
fi
grep -q emuhook.h melonds-src/src/ARM.cpp && echo "kaynak hazır"
