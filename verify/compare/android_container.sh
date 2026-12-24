#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# android_container.sh <redroid image> <jobs dir>: compare_release.py run on
# Android booted in a container, for an arm64 runner. The jobs directory has
# smb_compare, old.so, new.so and names; old.tsv and new.tsv go there.
#
# Samba and the hostile server run in the network of that container, on its
# 127.0.0.1: Android 16 reaches nothing outside it.
set -euo pipefail
image="$1" jobs="$(cd "$2" && pwd)"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
python='python@sha256:9d944bbbe74e157fd2489f44c5217fdf29c5edde90a11f1a99626570ae0ce193' # 3.14-alpine
# Most kernels of the runner have binder; the others have it in a package.
binder() { sudo modprobe binder_linux devices=binder,hwbinder,vndbinder; }
binder || { sudo apt-get update && sudo apt-get install -y "linux-modules-extra-$(uname -r)" && binder; }
docker pull -q "$image"
docker pull -q "$python"
prop() { docker exec droid /system/bin/getprop "$1" 2> /dev/null || true; }
running() { [ "$(docker inspect -f '{{.State.Running}}' droid)" = true ]; }
# Android's init now and then ends the container as it boots, three times in a
# row too (exit 129): eight starts.
for start in 1 2 3 4 5 6 7 8; do
  docker run -d --privileged --name droid -v "$jobs:/data/local/tmp/jobs" "$image" \
    androidboot.redroid_gpu_mode=guest > /dev/null
  for _ in $(seq 60); do
    if ! running || [ "$(prop sys.boot_completed)" = 1 ]; then break; fi
    sleep 2
  done
  running && break
  echo "::warning::start $start of Android ended: $(docker inspect -f 'exit {{.State.ExitCode}} {{.State.Error}}' droid)"
  docker logs --tail 20 droid
  docker rm -f droid > /dev/null
  [ "$start" != 8 ] || { echo "::error::Android did not stay up in eight starts"; exit 1; }
  sleep 5
done
echo "Android $(prop ro.build.version.release), $(prop ro.product.cpu.abi), boot completed: $(prop sys.boot_completed)"
docker exec droid /system/bin/chmod 755 /data/local/tmp/jobs/smb_compare
NETWORK=container:droid bash "$ROOT/verify/device/start_samba.sh" "$RUNNER_TEMP/share"
at=/data/local/tmp/jobs
python3 "$ROOT/verify/compare/compare_release.py" run --client "docker exec droid $at/smb_compare" \
  --old "$at/old.so" --new "$at/new.so" --names "$at/names" \
  --server "docker run --rm -i --network container:droid -v $ROOT/verify:/verify:ro $python python -B /verify/compare/compare_release.py" \
  --samba 127.0.0.1 public testuser testpass --out "$RUNNER_TEMP/tsv" ||
  { docker exec droid /system/bin/sh -c 'logcat -d | tail -40' || true; exit 1; }
sudo cp "$RUNNER_TEMP"/tsv/*.tsv "$jobs/"
sudo chown -R "$(id -u)" "$jobs"
