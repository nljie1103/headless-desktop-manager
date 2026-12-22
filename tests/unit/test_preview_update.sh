#!/usr/bin/env bash
# Offline end-to-end test of the pinned-main install path. No GitHub/real system writes.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "$0")/../.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf -- "$TMP"' EXIT
export HDM_ETC="$TMP/etc" HDM_STATE="$TMP/state" HDM_CACHE="$TMP/cache" HDM_LOG_DIR="$TMP/log"
export HDM_UPDATE_BASE="$TMP/install"
mkdir -p "$TMP/source" "$TMP/install/releases" "$TMP/log"
cp -a "$ROOT/." "$TMP/source/"
# A release archive contains source files, never local Git internals or developer
# environments. Keep this fixture deterministic after Web dependencies are installed.
rm -rf "$TMP/source/.git" "$TMP/source/web/backend/.venv" \
  "$TMP/source/web/frontend/node_modules" "$TMP/source/web/frontend/dist"
LOCAL_VERSION=$(cat "$ROOT/VERSION")
IFS=. read -r major minor patch <<< "$LOCAL_VERSION"
NEXT_VERSION="$major.$minor.$((patch+1))"
printf '%s\n' "$NEXT_VERSION" > "$TMP/source/VERSION"
SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
mv "$TMP/source" "$TMP/headless-desktop-manager-$SHA"
tar -czf "$TMP/valid.tar.gz" -C "$TMP" "headless-desktop-manager-$SHA"
ln -s "$ROOT" "$TMP/install/current"
source "$ROOT/core/common.sh"
source "$ROOT/modules/updater/updater.sh"
hdm_root() { return 0; }
hdm_danger() { return 0; }
hdm_update_preview_metadata() { printf '%s\t%s\n' "$NEXT_VERSION" "$SHA"; }
curl() {
    local dest='' prev='' arg
    for arg in "$@"; do
        if [[ $prev == -o ]]; then dest=$arg; break; fi
        prev=$arg
    done
    [[ -n $dest ]] || return 1
    cp -- "$TMP/valid.tar.gz" "$dest"
}
umask 077
hdm_update_preview_install > "$TMP/normal.out"
[[ -x $TMP/install/releases/v${NEXT_VERSION}/hdm.sh ]]
[[ $(stat -c %a "$TMP/install/releases/v${NEXT_VERSION}/hdm.sh") == 755 ]]
[[ $(stat -c %a "$TMP/install/releases/v${NEXT_VERSION}") == 755 ]]
[[ $(readlink "$TMP/install/current") == "$TMP/install/releases/v${NEXT_VERSION}" ]]
[[ -f $TMP/install/releases/v${NEXT_VERSION}/VERSION ]]
[[ $(cat "$TMP/install/releases/v${NEXT_VERSION}/VERSION") == "$NEXT_VERSION" ]]
# A same-version install should not overwrite an already installed version.
if hdm_update_preview_install > "$TMP/retry.out" 2>&1; then
    echo 'Unexpected overwrite on repeat preview install' >&2
    exit 1
fi
[[ $(readlink "$TMP/install/current") == "$TMP/install/releases/v${NEXT_VERSION}" ]]
# Unsafe archive must not change the current symlink.
rm -rf "$TMP/install/releases/v${NEXT_VERSION}"
ln -sfn "$ROOT" "$TMP/install/current"
printf 'bad archive' > "$TMP/invalid.tar.gz"
curl() {
    local dest='' prev='' arg
    for arg in "$@"; do
        if [[ $prev == -o ]]; then dest=$arg; break; fi
        prev=$arg
    done
    [[ -n $dest ]] || return 1
    cp -- "$TMP/invalid.tar.gz" "$dest"
}
if hdm_update_preview_install > "$TMP/rejected.out" 2>&1; then
    echo 'Unsafe preview archive accepted' >&2
    exit 1
fi
[[ $(readlink "$TMP/install/current") == "$ROOT" ]]
if hdm_update_newer 0.3.3 0.3.4; then exit 1; fi
hdm_update_newer "$NEXT_VERSION" "$LOCAL_VERSION"
printf 'PASS offline preview update, atomic pointer, no overwrite, unsafe archive rejection\n'
