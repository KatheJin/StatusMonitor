#!/bin/sh
# Administrative install into new paths only. Stage the reviewed lock and guard first.
set -eu
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
umask 022
rev=4a7b94e1d5661179dbf80deacd23632bfe60d904
app=/opt/statusmonitor-observer
cfg=/etc/statusmonitor-observer
state=/var/lib/statusmonitor-observer
test "$(id -u)" = 0
test "$(uname -m)" = x86_64
/usr/bin/python3 -I -c 'import sys; assert sys.version_info[:2] == (3, 12)'
for bin in git tar runuser setpriv curl iptables ip6tables useradd getent timeout sha256sum; do command -v "$bin" >/dev/null; done
test ! -L "$cfg"
test "$(stat -c '%u:%g:%a' "$cfg")" = 0:0:755
for f in ubuntu-wheels.txt imds-guard.sh check-imds.py; do
    test -f "$cfg/$f"
    test ! -L "$cfg/$f"
    test "$(stat -c '%u:%g:%a' "$cfg/$f")" = 0:0:644
done
cd "$cfg"
sha256sum --strict --check <<'SHA256'
e5a4787d98751a44ff40f8dd98ba93b67f10846d479dd2e158ab6893d5431198  ubuntu-wheels.txt
1fe8966bd6b5a0cbc3f6895c1f59f72aa6549dc790880db47f433fba80ded1a8  imds-guard.sh
cc6c0f071f5f9ed79b2353eeca1f8cb742fdda3d710c0e69e242e0d35278548a  check-imds.py
SHA256
for p in "$app" "$state" "$cfg/policy.json" /run/statusmonitor-observer-armed; do
    test ! -e "$p" && test ! -L "$p" || { echo 'Existing deployment: review before continuing' >&2; exit 1; }
done
if getent passwd sm-observer >/dev/null || getent group sm-observer >/dev/null; then
    echo 'Existing account or group: review before continuing' >&2; exit 1
fi
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
clean_git() {
    /usr/bin/env -i PATH="$PATH" HOME="$stage" GIT_CONFIG_NOSYSTEM=1 GIT_TERMINAL_PROMPT=0 \
        timeout 120 git -C "$stage" -c credential.helper= "$@"
}
clean_git init -q
clean_git fetch -q --no-tags --depth=1 https://github.com/KatheJin/StatusMonitor.git "$rev"
test "$(clean_git rev-parse 'FETCH_HEAD^{commit}')" = "$rev"
set -- app/http_status.py ml/profile_db.py
for mod in active_network connection_environment evidence host host_history host_monitor local_network \
    network_fixture network_path network_resolver path_history provider proxy_fixture proxy_paths remote_contract \
    remote_observer signals; do
    set -- "$@" "reporting/$mod.py"
done
clean_git archive --format=tar -o "$stage/source.tar" "$rev" "$@"
# Check venv/ensurepip is installed before writing the release.
/usr/bin/python3 -m venv "$stage/check"
mkdir -m 0755 "$app"
tar -xf "$stage/source.tar" -C "$app" --no-same-owner --no-same-permissions
/usr/bin/python3 -m venv "$app/.venv"
/usr/bin/env -i PATH="$PATH" HOME="$stage" PIP_CONFIG_FILE=/dev/null "$app/.venv/bin/python" -I -m pip --isolated --disable-pip-version-check install \
    --no-cache-dir --only-binary=:all: --no-deps --require-hashes --retries 0 --timeout 15 \
    --index-url https://pypi.org/simple -r "$cfg/ubuntu-wheels.txt"
"$app/.venv/bin/python" -I -m pip check
cd "$app"
printf '%s\n' "$rev" > "$app/REVISION"
useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin sm-observer
install -d -m 0700 -o sm-observer -g sm-observer "$state"
/bin/sh "$cfg/imds-guard.sh" install
/usr/sbin/runuser -u sm-observer -- /usr/bin/setpriv --no-new-privs -- /usr/bin/env -i PATH=/usr/bin:/bin \
    "$app/.venv/bin/python" -B -E -s -m reporting.remote_observer --help >/dev/null
echo 'Installed. No external policy or one-shot arm has been created.'
