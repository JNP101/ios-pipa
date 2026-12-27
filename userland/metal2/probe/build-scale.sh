#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../../.."
src=userland/metal2/probe
dst=shim/out
mkdir -p "$dst"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
inc="${VULKAN_HEADERS:-/usr/include}"
if [[ ! -f "$inc/vulkan/vulkan_core.h" && -z "${VULKAN_HEADERS:-}" ]]; then inc="$PWD/shim/out/vulkan-headers"; fi
test -f "$inc/vulkan/vulkan_core.h" || { echo "Set VULKAN_HEADERS to the Vulkan-Headers include directory" >&2; exit 1; }
ln -s "$inc/vulkan" "$tmp/vulkan"
ln -s "$inc/vk_video" "$tmp/vk_video"
glslangValidator -V --target-env vulkan1.1 --vn air_spv -o "$tmp/air_spv.h" "$src/air.comp"
if [[ "${1:-}" == test ]]; then
    clang -O2 -Wall -Wextra -Werror -I"$tmp" "$src/air_scale.c" -ldl -o "$tmp/verify"
    "$tmp/verify"
    exit
fi
cat > "$tmp/libSystem.tbd" <<'STUB'
--- !tapi-tbd
tbd-version: 4
targets: [ arm64-ios ]
install-name: /usr/lib/libSystem.B.dylib
exports:
  - targets: [ arm64-ios ]
    symbols: [ _dlopen, _dlsym, _dlerror, _dprintf, _dlclose, _getenv, _getprogname, _strcmp, _dispatch_time, _dispatch_after_f, _dispatch_get_global_queue, _usleep, _memset, _memcpy, ___stack_chk_fail, ___stack_chk_guard, dyld_stub_binder ]
...
STUB
clang -target arm64-apple-ios16.0 -ffreestanding -O2 -Wall -Wextra -Werror -I"$tmp" -fstack-protector-strong -c "$src/air_scale.c" -o "$tmp/air.o"
ld64.lld -dylib -install_name /usr/local/lib/pscale.dylib -arch arm64 -platform_version ios 16.0 16.0 -adhoc_codesign -L"$tmp" "$tmp/air.o" -lSystem -o "$dst/pscale.dylib"
