#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.
#
# samba_macos.sh: a real SMB server on a macOS runner, which cannot run the
# container of verify/device/start_samba.sh: Samba from Homebrew, on
# 127.0.0.1:4445 so that it never meets macOS's own smbd on 445. The runner's
# own user signs in to the share "public", with a password of the share's own.
#
# Writes SMB_SERVER to $GITHUB_ENV: the address, share, user and password for
# compare_release.py. Needs sudo: smbd switches to the user it serves.
set -euo pipefail

port=4445
pass=testpass
user="$(id -un)"
root="${RUNNER_TEMP:?}/samba"
mkdir -p "$root"/{share,private,lock,state,cache,run,ncalrpc,logs}
chmod 700 "$root/private"

brew list samba >/dev/null 2>&1 || HOMEBREW_NO_AUTO_UPDATE=1 brew install samba
prefix="$(brew --prefix samba)"
# Homebrew renames smbd, which macOS has a binary of its own by.
smbd="$prefix/sbin/samba-dot-org-smbd"
[[ -x "$smbd" ]] || smbd="$prefix/sbin/smbd"
pdbedit="$prefix/bin/pdbedit"
smbclient="$prefix/bin/smbclient"
"$smbd" --version

conf="$root/smb.conf"
cat > "$conf" <<CONF
[global]
  server role = standalone server
  smb ports = $port
  interfaces = 127.0.0.1
  bind interfaces only = yes
  server min protocol = SMB2_02
  map to guest = never
  passdb backend = tdbsam:$root/private/passdb.tdb
  private dir = $root/private
  lock directory = $root/lock
  state directory = $root/state
  cache directory = $root/cache
  pid directory = $root/run
  ncalrpc dir = $root/ncalrpc
  log file = $root/logs/log.%m
  # Enough to name the cause of a refusal; the logs print only on failure.
  log level = 3
  # macOS has no user.* extended attributes, where Samba keeps the DOS
  # attributes and NT ACLs by default: without them a create failed with
  # STATUS_ACCESS_DENIED. The modes alone stand in.
  store dos attributes = no
  ea support = no
  nt acl support = no
  load printers = no
  printing = bsd
  printcap name = /dev/null
  disable spoolss = yes
  # The RPC services behind a share listing start when one is asked for.
  rpc start on demand helpers = yes

[public]
  path = $root/share
  valid users = $user
  read only = no
  browseable = yes
  create mask = 0664
  directory mask = 0775
  vfs objects =
CONF

sudo chown -R "$user" "$root/share" "$root/logs"

printf '%s\n%s\n' "$pass" "$pass" | sudo "$pdbedit" -s "$conf" -a -u "$user" -t
sudo "$smbd" -D -s "$conf"

# Up when the port takes connections.
for _ in $(seq 30); do
  if nc -z 127.0.0.1 "$port" 2>/dev/null; then break; fi
  sleep 1
done
nc -z 127.0.0.1 "$port" || {
  echo "::error::smbd is not listening on 127.0.0.1:$port"
  sudo cat "$root"/logs/* 2>/dev/null || true
  exit 1
}

# Ready when a share listing, the slowest call to start, answers.
for _ in $(seq 30); do
  if "$smbclient" -L 127.0.0.1 -p "$port" -U "$user%$pass" -m SMB3 >/dev/null 2>&1; then break; fi
  sleep 2
done
"$smbclient" -L 127.0.0.1 -p "$port" -U "$user%$pass" -m SMB3 || {
  echo "::error::smbd lists no shares on 127.0.0.1:$port"
  sudo cat "$root"/logs/* 2>/dev/null || true
  exit 1
}
# Kept warm for the rest of the job: started on demand, samba-dcerpcd exits
# once idle, and a cold start can take longer than smbd waits for it.
nohup bash -c "while sleep 5; do
  '$smbclient' -L 127.0.0.1 -p $port -U '$user%$pass' -m SMB3 >/dev/null 2>&1
done" >/dev/null 2>&1 &
disown
echo "smbd listens on 127.0.0.1:$port, share public, user $user"

echo "SMB_SERVER=127.0.0.1:$port public $user $pass" >> "${GITHUB_ENV:?}"
