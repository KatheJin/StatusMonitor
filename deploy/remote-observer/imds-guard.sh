#!/bin/sh
# Root-owned administrative gate. No network I/O or AWS client.
set -eu
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
umask 077
test "$(id -u)" = 0
mode=${1:-verify}
cfg=/etc/statusmonitor-observer
policy=$cfg/policy.json
arm=/run/statusmonitor-observer-armed
scratch=
cleanup() {
    if test -n "$scratch"; then
        rm -f -- "$scratch/grant"
        rmdir -- "$scratch"
    fi
}
trap cleanup EXIT
case "$mode" in
    arm|consume)
        scratch=$(mktemp -d /run/statusmonitor-observer.XXXXXXXX)
        if test "$mode" = consume; then
            # Claim before validating. Only one caller can move this grant.
            # A later failure or crash cannot release it for a second attempt.
            test ! -L "$arm"
            test -f "$arm"
            mv -T -- "$arm" "$scratch/grant"
            test ! -L "$scratch/grant"
            test -f "$scratch/grant"
            test "$(stat -c '%u:%g:%a' "$scratch/grant")" = 0:0:600
        fi ;;
    install|verify) ;;
    *) exit 2 ;;
esac
uid=$(id -u sm-observer)
test "$uid" -gt 0
test "$(id -Gn sm-observer)" = sm-observer
test "$(getent passwd sm-observer | cut -d: -f7)" = /usr/sbin/nologin
test "$(passwd -S sm-observer | cut -d' ' -f2)" = L

check_family() {
    tool=$1 address=$2 rejection=$3
    shift 3
    set -- -d "$address" -m owner --uid-owner "$uid" -j REJECT --reject-with "$rejection"
    # A missing subsystem or unreadable ruleset is an error. Never change chain policy.
    "$tool" -w 3 -S OUTPUT >/dev/null
    if ! "$tool" -w 3 -C OUTPUT "$@" 2>/dev/null; then
        test "$mode" = install || return 1
        "$tool" -w 3 -I OUTPUT 1 "$@"
    fi
    # An earlier ACCEPT must not silently bypass the guard. Unknown rendering fails closed.
    first=$("$tool" -w 3 -S OUTPUT 1)
    test "$first" = "-A OUTPUT $*"
}
check_family iptables 169.254.169.254/32 icmp-port-unreachable
check_family ip6tables fd00:ec2::254/128 icmp6-port-unreachable

case "$mode" in install|verify) exit 0 ;; esac
test ! -L "$cfg"
test "$(stat -c '%u:%g:%a' "$cfg")" = 0:0:755
test ! -L "$policy"
test -f "$policy"
test "$(stat -c '%u:%g:%a' "$policy")" = 0:0:644
# The root-owned policy stays fixed while a run is in progress.
sum=$(sha256sum -- "$policy")
digest=${sum%% *}
read -r uptime idle < /proc/uptime
now=${uptime%.*}
boot=$(cat /proc/sys/kernel/random/boot_id)
if test "$mode" = arm; then
    cd /opt/statusmonitor-observer
    /usr/sbin/runuser -u sm-observer -- /usr/bin/setpriv --no-new-privs -- /usr/bin/env -i PATH=/usr/bin:/bin \
        .venv/bin/python -B -E -s -c '
from pathlib import Path
from reporting.remote_observer import policy_from
from urllib.parse import urlsplit
import sys
p = policy_from(Path(sys.argv[1]))
if (p["scope"] != "external" or p["clock_error_ms"] is not None
        or set(p["targets"]) != {"owned-health"}
        or urlsplit(p["targets"]["owned-health"]).hostname.endswith(".invalid")):
    sys.exit("Expected one approved external target")
' "$policy"
    printf '%s %s %s\n' "$boot" "$now" "$digest" > "$scratch/grant"
    ln -T -- "$scratch/grant" "$arm"
else
    read -r saved_boot issued saved_digest extra < "$scratch/grant"
    case "$issued" in ''|*[!0-9]*) exit 1 ;; esac
    test -z "$extra"
    test "$saved_boot" = "$boot"
    test "$saved_digest" = "$digest"
    test "$now" -ge "$issued"
    test "$((now - issued))" -lt 300
fi
