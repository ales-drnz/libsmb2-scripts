#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# =============================================================================
# start_samba.sh <share dir>
#
# Starts the Samba that device_smoke talks to from an emulator or under
# qemu-user: share "public" on <share dir>, user testuser, password
# testpass, port 445 of 127.0.0.1 (an emulator's user-mode network reaches
# it as 10.0.2.2). The image is the one dart_smb2's integration tests pin by
# digest. Waits until the share answers; the container is named
# libsmb2-device-samba and stays up (docker rm -f it after). With NETWORK,
# such as container:droid, it is on port 445 of that network instead.
# =============================================================================

set -euo pipefail

SHARE="${1:?usage: start_samba.sh <share dir>}"
NAME="${NAME:-libsmb2-device-samba}"
PORT="${PORT:-445}"
IMAGE="${IMAGE:-ghcr.io/servercontainers/samba@sha256:f4b569b4557c46b06bc05a0602e8d72173b973143b292ae785d60612111176e4}"

mkdir -p "$SHARE"
SHARE="$(cd "$SHARE" && pwd)"
docker rm -f "$NAME" >/dev/null 2>&1 || true
network=(-p "127.0.0.1:$PORT:445")
[ -z "${NETWORK:-}" ] || network=(--network "$NETWORK")
docker run -d --name "$NAME" "${network[@]}" \
  -v "$SHARE:/shares/public" \
  -e ACCOUNT_testuser=testpass -e "UID_testuser=$(id -u)" -e GROUPS_testuser=users \
  -e SAMBA_VOLUME_CONFIG_public="[public]
    path = /shares/public
    valid users = testuser
    read only = no
    browseable = yes
    force user = testuser" \
  "$IMAGE" >/dev/null

# Docker's port opens before smbd listens: ask the share itself, from inside
# the container, with the account the clients use.
for _ in $(seq 90); do
  if docker exec "$NAME" smbclient -U testuser%testpass -m SMB3 //127.0.0.1/public -c ls >/dev/null 2>&1; then
    echo "start_samba.sh: //127.0.0.1:$PORT/public is up ($SHARE)"
    exit 0
  fi
  sleep 1
done
docker logs "$NAME" | tail -20
echo "start_samba.sh: Samba did not answer on port $PORT" >&2
exit 1
