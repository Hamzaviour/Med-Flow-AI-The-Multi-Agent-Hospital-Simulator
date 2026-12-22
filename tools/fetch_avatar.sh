#!/usr/bin/env bash
# Usage: fetch_avatar.sh <Category> <Name>   (Category: Professions | Adults)
set -euo pipefail
cat=$1; name=$2
dst="/e/AGMM/Med Flow AI/assets-src/avatars/$name"
mkdir -p "$dst/Textures"
B="https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/master/Assets/Avatars/$cat/$name"
[ -f "$dst/$name.fbx" ] || curl -sSfL -o "$dst/$name.fbx" "$B/Export/$name.fbx"
for t in $(gh api "repos/microsoft/Microsoft-Rocketbox/contents/Assets/Avatars/$cat/$name/Textures" --jq '.[].name' | grep -v -i specular); do
  [ -f "$dst/Textures/$t" ] || curl -sSfL -o "$dst/Textures/$t" "$B/Textures/$t"
done
echo "$name ok"
