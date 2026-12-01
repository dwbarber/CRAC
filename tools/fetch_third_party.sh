#!/usr/bin/env bash
# Re-create the read-only reference clones in third_party/ at the exact commits used
# (third_party/README.md). Only third_party/psram_model is in git; the rest are not needed
# to build or test, except digilent-xdc for the optional XDC-vs-master pin check.
#   tools/fetch_third_party.sh            all of them
#   tools/fetch_third_party.sh tinyQV     just one
set -euo pipefail
cd "$(dirname "$0")/../third_party"
REPOS=(
  "ttsky26a_TinyGPU_v3        https://github.com/pongsagon/ttsky26a_TinyGPU_v3.git         4bf02bd66ad72ec3036ffe354e20e7a846bf047c"
  "tt_um_pongsagon_tinygpu_v2 https://github.com/pongsagon/tt_um_pongsagon_tinygpu_v2.git  09c0ede417039003a901de8071f347b246f51e1a"
  "tinyQV                     https://github.com/MichaelBell/tinyQV.git                    858986b72975157ebf27042779b6caaed164c57b"
  "qspi-pmod                  https://github.com/mole99/qspi-pmod.git                      250aee2c4e1e92606529e1285b97740970104465"
  "picorv32                   https://github.com/YosysHQ/picorv32.git                      ef203c2b0a3fb793280f5114941416c425c5b461"
  "tt08-vga-donut             https://github.com/a1k0n/tt08-vga-donut.git                  3d86fffed0486bcd8c5d60d14a1d1cb5a08b2ff3"
  "gpu                        https://github.com/arghunter/gpu.git                         341b7ec37d382ceb6eb22386ec2a73b3952f45b7"
  "vortex                     https://github.com/vortexgpgpu/vortex.git                    f53bc480d2fa06a6f728ae78ba4b83cdd20a289e"
  "Borg                       https://github.com/gonsolo/Borg.git                          b7e74b06c92aa22ab2b3f2c86706136f934d3672"
  "digilent-xdc               https://github.com/Digilent/digilent-xdc.git                 c8644a9fe31cc803789643124545d56b3bef4600"
)
for entry in "${REPOS[@]}"; do
  read -r dir url sha <<< "$entry"
  if [ $# -gt 0 ] && [[ ! " $* " == *" $dir "* ]]; then continue; fi
  if [ -d "$dir/.git" ]; then echo "$dir: already present, skipped"; continue; fi
  echo "== $dir @ ${sha:0:12}"
  git init -q "$dir"
  git -C "$dir" remote add origin "$url"
  if [ "$dir" = vortex ]; then                 # only the raster docs + RTL are used
    git -C "$dir" sparse-checkout set docs hw/rtl/raster
  fi
  git -C "$dir" fetch -q --depth 1 origin "$sha"
  git -C "$dir" checkout -q FETCH_HEAD
done
