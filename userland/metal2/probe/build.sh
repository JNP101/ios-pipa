#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../../.."
mkdir -p shim/out
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# A link stub only. All implementations are supplied by the tablet's libSystem.
cat > "$tmp/libSystem.tbd" <<'STUB'
--- !tapi-tbd
tbd-version: 4
targets: [ arm64-ios ]
install-name: /usr/lib/libSystem.B.dylib
exports:
  - targets: [ arm64-ios ]
    symbols: [ _dlopen, _dlsym, _dlerror, _dprintf, _dlclose, _getenv, _getprogname, _strcmp, _dispatch_time, _dispatch_after_f, _dispatch_get_global_queue, _open, _close, _unlink, _mkdir, _write, _read, ___stack_chk_fail, ___stack_chk_guard, dyld_stub_binder ]
...
STUB
case "${1:-mtlprobe}" in
  mtlprobe) source=mtlprobe; output=mtlprobe; flags=() ;;
  ca) source=ca_status; output=pca.dylib; flags=(-dylib -install_name /usr/local/lib/pca.dylib) ;;
  *) exit 2 ;;
esac
defines=()
if [[ "$source" == ca_status && "${PIPA_CA_TIMING:-0}" == 1 ]]; then
  defines+=(-DPIPA_CA_TIMING=1)
fi
clang -target arm64-apple-ios16.0 -O2 -Wall -Wextra -Werror -fstack-protector-strong "${defines[@]}" -c userland/metal2/probe/"$source".c -o "$tmp/probe.o"
ld64.lld "${flags[@]}" -arch arm64 -platform_version ios 16.0 16.0 -adhoc_codesign -L"$tmp" "$tmp/probe.o" -lSystem -o "shim/out/$output"
