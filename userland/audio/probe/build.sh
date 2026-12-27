#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../../.."
mkdir -p shim/out
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cat > "$tmp/libSystem.tbd" <<'STUB'
--- !tapi-tbd
tbd-version: 4
targets: [ arm64-ios ]
install-name: /usr/lib/libSystem.B.dylib
exports:
  - targets: [ arm64-ios ]
    symbols: [ _dlopen, _dlsym, _dprintf, _sleep, _memcpy, _memset, ___stack_chk_fail, ___stack_chk_guard, dyld_stub_binder ]
...
STUB
clang -ffreestanding -target arm64-apple-ios16.0 -O2 -Wall -Wextra -Werror -fstack-protector-strong -c userland/audio/probe/btp.c -o "$tmp/btp.o"
ld64.lld -arch arm64 -platform_version ios 16.0 16.0 -adhoc_codesign -L"$tmp" "$tmp/btp.o" -lSystem -o shim/out/btp
