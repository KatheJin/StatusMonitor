# Ubuntu EC2 one-shot observer pilot

Application revision `4a7b94e1d5661179dbf80deacd23632bfe60d904` (PR #35). Use the six deployment files from the **same reviewed deployment merge commit**. Record that separate SHA in the private installation log. The application pin is independent. SSM is a developer transport. The Windows application does not require an AWS account.

## 1. Read-only inventory in the AWS console

Select the approved region in **EC2 → Instances**. Match the instance ID, owner account, running state, instance role and metadata options against the operator's private inventory. In **Systems Manager → Fleet Manager**, match that exact ID and confirm Online. Record current capacity only in the private inventory. The installer targets Ubuntu 24.04 on x86_64 with Python 3.12.

For the administrative blocks below use **Systems Manager → Run Command → Run command → AWS-RunShellScript** in the already authorized administrator session. Paste **one block at a time** into Commands. Select **Choose instances manually**, the one matching ID, concurrency 1, error threshold 0. Leave optional S3, CloudWatch output, notifications and alarms disabled. Inspect the exit code and stdout for that instance before proceeding. This console path runs as root. Do not give this document to an ordinary probe caller. [AWS console instructions](https://docs.aws.amazon.com/systems-manager/latest/userguide/running-commands-console.html)

```sh
set -eu
id -u
uname -m
. /etc/os-release && printf '%s\n' "$PRETTY_NAME"
python3 --version
curl --version | head -1
for x in git tar runuser setpriv iptables ip6tables ip unshare useradd timeout; do command -v "$x"; done
python3 -I -c 'import ensurepip, sqlite3, venv'
for svc in snap.amazon-ssm-agent.amazon-ssm-agent.service amazon-ssm-agent.service; do
  if systemctl is-active --quiet "$svc"; then systemctl show -p ActiveState -p MainPID "$svc"; fi
done
timedatectl show -p NTPSynchronized
df -h /opt /var /tmp
grep MemAvailable /proc/meminfo
getent passwd sm-observer || true
getent group sm-observer || true
for p in /etc/statusmonitor-observer /opt/statusmonitor-observer /var/lib/statusmonitor-observer /run/statusmonitor-observer-armed; do
  if test -e "$p" || test -L "$p"; then printf 'Existing deployment path: %s\n' "$p"; fi
done
```

Check the two OUTPUT chains and any existing firewall management with the instance owner. Leave the Agent, instance metadata settings, system DNS, route tables and security groups as they are. An existing account/path, an unsupported firewall backend, or missing OS packages requires review before installation. For example, missing `ensurepip` on Ubuntu may require a separately approved `python3.12-venv` package install. This kit does not run apt, start daemons or change IAM.

## 2. Stage and install, only after approving host changes

Installation writes three host directories, creates the locked system account/group, and inserts two outbound filter rules scoped to its numeric UID. The source fetch uses public GitHub HTTPS. pip downloads four SHA-256-locked wheels from public PyPI and its file CDN (5,545,615 bytes total wheel payload). There is no source build. Software download sends the instance egress address to those providers. Proceed only if that traffic is approved on the existing route. Do not create NAT, endpoints, storage, inbound rules or a new instance. Keep at least enough space for a temporary shallow fetch, the release and two small venvs. Actual host peak space and RAM remain to be measured.

**First admin block** (new installation only):

```sh
set -eu
mkdir -m 0755 /etc/statusmonitor-observer
```

On the **Windows workstation**, start in a clean checkout of the published deployment commit, compare `git rev-parse HEAD` with the delivery SHA, and run `git status --short -- deploy/remote-observer docs/ec2-observer-console.md`. Proceed only if it has no output. Define the function below. Run it for **one named file at a time**, paste the result into a separate admin block, and verify Success before copying the next. It normalizes LF, checks the transfer digest, and refuses to overwrite existing files.

```powershell
function Copy-ObserverFile([ValidateSet('ubuntu-wheels.txt','imds-guard.sh','check-imds.py','ubuntu-install.sh')][string]$Name) {
    $text = [IO.File]::ReadAllText((Resolve-Path "deploy/remote-observer/$Name").Path).Replace("`r`n", "`n")
    $bytes = [Text.Encoding]::UTF8.GetBytes($text)
    $b64 = [Convert]::ToBase64String($bytes, [Base64FormattingOptions]::InsertLineBreaks).Replace("`r`n", "`n")
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $digest = [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','').ToLowerInvariant() }
    finally { $sha.Dispose() }
    $block = @'
set -eu
cd /etc/statusmonitor-observer
test "$(stat -c '%u:%g:%a' .)" = 0:0:755
t=$(mktemp .incoming.XXXXXX)
trap 'rm -f -- "$t"' EXIT
base64 -d > "$t" <<'BASE64'
PAYLOAD
BASE64
printf '%s  %s\n' 'DIGEST' "$t" | sha256sum -c -
chmod 0644 "$t"
ln -T -- "$t" 'DEST'
'@
    Set-Clipboard ($block.Replace('PAYLOAD',$b64).Replace('DIGEST',$digest).Replace('DEST',$Name))
}
Copy-ObserverFile ubuntu-wheels.txt
# After running that block, repeat individually for imds-guard.sh and check-imds.py.
```

Read the installer before staging it. The installer verifies pinned SHA-256 digests for the lock, firewall guard and acceptance checker before fetching code or changing the account or firewall. Each wheel has its own pinned SHA-256. Nineteen application files come from the verified PR #35 commit. psycopg is an import dependency only. The venv, application and policy are administrator-owned. The ledger directory belongs to the dedicated UID. An interrupted install leaves the release unarmed. Inspect any partial paths before resuming.

```powershell
Copy-ObserverFile ubuntu-install.sh
```

After staging the installer, run this separate admin block. No policy or grant is created by installation.

```sh
set -eu
/bin/sh /etc/statusmonitor-observer/ubuntu-install.sh
```

## 3. Check the actual UID, IMDS filter and SSM Agent

This admin block does a TCP-only check against the two **instance-local** metadata addresses as the service UID. It sends no HTTP bytes and does not request tokens, role names or credentials. A timeout alone is insufficient. The expected IPv4 evidence is an increment to the matching rejection rule. With no IPv6 route the tool explicitly reports the unexercised path and verifies that the IPv6 rule is installed. A successful connect, missing rule, unverified IPv4 rejection, or an unexpected result blocks arming. The two OUTPUT rules are not installed for any other UID. [AWS IMDS guidance](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/instance-metadata-limiting-access.html)

```sh
set -eu
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
id sm-observer
passwd -S sm-observer | cut -d' ' -f1,2
cd /opt/statusmonitor-observer
cat REVISION
du -sh . .venv
python3 -I /etc/statusmonitor-observer/check-imds.py
runuser -u sm-observer -- setpriv --no-new-privs -- env -i PATH=/usr/bin:/bin sh -ec '
  id
  grep -E "^(CapEff|NoNewPrivs):" /proc/self/status
  test ! -w /opt/statusmonitor-observer
  test ! -w /opt/statusmonitor-observer/.venv
  test ! -w /etc/statusmonitor-observer
  test -w /var/lib/statusmonitor-observer
  for p in /root/.aws/credentials /home/ubuntu/.aws/credentials /var/lib/amazon/ssm/credentials /run/docker.sock; do
    test ! -r "$p"
  done'
systemctl is-active --quiet snap.amazon-ssm-agent.amazon-ssm-agent.service || systemctl is-active --quiet amazon-ssm-agent.service
echo 'UID checks and local SSM service check passed'
```

Expect a locked account (`L`), the single dedicated group, zero effective capabilities and `NoNewPrivs: 1`. Review access to any instance-specific credential brokers, proxies, mounted secrets or application-specific credential files with the owner. Checking modes on standard paths cannot prove the absence of other local credential sources. An existing redirect to a metadata proxy, accessible credential relay or untrusted firewall manager warrants a stop. Reconfirm **Online** and submit a separate benign admin command (`date -u; id -u`), requiring Success and response code 0. This verifies Agent connectivity after the rule change.

## 4. Native loopback acceptance before public authorization

The next admin block creates only a temporary network namespace and enables **its own** loopback device. It has no interface connected to the VPC. The Python process drops privileges before starting the fixture. Its ephemeral listener is confined to the namespace. This exercises the original curl measurement path without AWS credentials, a public target, or a change to the instance network. The original application deliberately restricts its two-node `scope=lab` policy to Docker.

```sh
set -eu
cd /opt/statusmonitor-observer
unshare --net sh -ec '
  /usr/sbin/ip link set lo up
  exec /usr/sbin/runuser -u sm-observer -- /usr/bin/setpriv --no-new-privs -- /usr/bin/env -i PATH=/usr/bin:/bin .venv/bin/python -B -E -s -
' <<'PY'
import socket
from reporting.network_fixture import service
from reporting.network_path import measure
assert [name for _, name in socket.if_nameindex()] == ["lo"]
with service() as local:
    for path, expected in [("/ok", 200), ("/down", 503)]:
        sample = measure({"zone": "loopback", "url": local + path})
        assert sample["status"] == expected, sample["outcome"]
        print(path, sample["status"], sample["outcome"])
PY
```

Keep the host unarmed at this checkpoint. Record instance ID privately, release SHA, Agent status, both firewall results and the two local HTTP statuses.

## 5. Review the SSM document and caller before any public run

For an instance already installed and checked using the PR #35 application pin, resume here. The compatibility update changes only the two documents' `Ticket.allowedPattern`. The same ASCII allowlist appears twice, with adjacent bounds `{1,1000}` and `{0,24}`. Their combined range remains 1–1024 characters. This avoids Go's per-repetition ceiling of 1000 during validation. The instance installer, dependency lock and application revision are unchanged. [Go regexp syntax](https://pkg.go.dev/regexp/syntax#hdr-Syntax)

| Document | Intended use | Release file SHA-256 (Git blob contents, LF) |
| --- | --- | --- |
| `ssm-guarded.json` | EC2 registration | `0d7c91d8abe78a32bde519a38bac2456b1db9a71e09046ee9f09661868f7b884` |
| `ssm-document.json` | Original template, for contract comparison only | `98ae21f54a0f4e51c50dda52280531be7e701457fe75f042e6bb489ee2a99c4b` |

From the reviewed release checkout, verify the guarded document locally. This reads committed bytes, so Windows checkout line endings do not affect the digest.

```powershell
python -c "import hashlib, subprocess; print(hashlib.sha256(subprocess.check_output(['git','cat-file','blob','HEAD:deploy/remote-observer/ssm-guarded.json'])).hexdigest())"
```

In **Systems Manager → Documents → Owned by me**, inspect `StatusMonitor-ObserveOnce`, its owner, every accessible version and its content. The PR #35 template uses `ENV_VAR`, stdin, the 25-second `observe` step and `runuser`. Only `ssm-guarded.json` adds runtime checks of the UID, locked login and both firewall rules, and applies no-new-privileges. Administration creates one root-only grant bound to the approved policy SHA-256, boot ID and five-minute uptime limit. Dispatch atomically claims it before checking the policy and firewall. A changed policy, stale grant, failed probe, or concurrent duplicate cannot reuse the grant. Keep the firewall and policy stable until the invocation finishes. [AWS SSM document semantics](https://docs.aws.amazon.com/systems-manager/latest/userguide/documents-schemas-features.html)

Document registration is a later operator step. This release covers design and review only. If the document is absent, leave it pending. At authorized registration, use **Documents → Create document → Command → JSON** or a reviewed version of an existing Command document. Use the exact guarded content, private to the account. Record AWS's numeric version, reported hash and hash algorithm and compare retrieved JSON semantically against the release. Select that numeric version on invocation. If any reachable version bypasses the guard, keep the deployment disarmed. Sending the generic root shell is outside the probe caller's role.

Use existing caller permissions only. Review the effective identity including grants from other policies. Scope `ssm:SendCommand` to **both** `arn:aws:ssm:REGION:ACCOUNT:document/StatusMonitor-ObserveOnce` and `arn:aws:ec2:REGION:ACCOUNT:instance/INSTANCE-ID`. Verify denial for a different instance, unreviewed document and arbitrary shell, using the authorized administrator's policy review or simulator, never a live negative send. The caller needs narrowly justified read access to the command result. Some read/list actions have no resource-level scope and can reveal other command output. Review that exposure before using the principal. Keep publishing, creating new versions, changing defaults, session shells, `iam:PassRole`, and generic Run Command outside the ordinary caller's privileges. An administrator who already has generic root shell access is a separate trust boundary. `AmazonSSMManagedInstanceCore` on the **instance role** enables Agent management. It does not establish caller authorization. Stop on missing permissions rather than extending IAM. [AWS Run Command access](https://docs.aws.amazon.com/systems-manager/latest/userguide/run-command-setting-up.html) · [AWS action/resource reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ssm.html)

## 6. First public run, only after approving an actual URL and the dedicated channel

Prefer an **already published, operator-controlled** HTTPS page or health path. For example, if the account already operates a GitHub Pages site, its existing `https://OWNER.github.io/PROJECT/` path requires no new domain or server. Confirm ownership, publication, canonical lowercase hostname and intended path in the owner's own configuration. The experiment would measure reachability of the hosted page. It would not establish the health of the Windows installation. If no such target exists, keep the local result. A third-party control such as a public repository page requires explicit approval of the third-party hostname and relaxation of the operator-owned-host pilot scope. Do not enable hosting or add an endpoint automatically.

Approve a single EC2 OS IPv4 resolution and at most one certificate-verified HTTPS HEAD to the selected public answer, port 443, using the instance's existing system egress. No retry, redirect, payload download, fallback to Windows or scheduled job. DNS services can see the hostname. The destination can see egress IP, requested path, TLS and HEAD metadata. DNS caches and resolver-internal transactions can affect wire counts. Keep `clock_error_ms` null. Run Command, instance time, network path and transfer accounting are separate. No new infrastructure is required; existing EC2 or networking charges may still apply.

After separate target approval, use the same single-target policy on the workstation and instance. Replace `approved-host.invalid` with the reviewed canonical hostname and path. Publish it once. Do not replace an existing policy or re-arm a trial after an uncertain send. The grant authorizes one matching ticket and expires using elapsed time on this boot. The probe separately checks the ticket's UTC timestamp. The documented hold time includes system suspend.

```sh
set -eu
cd /opt/statusmonitor-observer
cfg=/etc/statusmonitor-observer
test ! -e /run/statusmonitor-observer-armed
test ! -L /run/statusmonitor-observer-armed
t=$(mktemp "$cfg/.policy.XXXXXX")
trap 'rm -f -- "$t"' EXIT
cat > "$t" <<'JSON'
{"version":"remote-observer-v1","scope":"external","clock_error_ms":null,"targets":{"owned-health":"https://approved-host.invalid/"}}
JSON
if grep -Fq '.invalid/' "$t"; then exit 1; fi
chmod 0644 "$t"
ln -T -- "$t" "$cfg/policy.json"
/bin/sh "$cfg/imds-guard.sh" arm
```

Prepare the Run Command form with the **approved custom document, exact numeric version and single instance ID** before generating the real ticket. On Windows, store the matching policy and receipts outside Git in a private operator directory. Use the repository's Python environment. Generate and copy the small Ticket JSON:

```powershell
$py = (Resolve-Path .\.venv-test\Scripts\python.exe).Path
$env:PYTHONPATH = (Get-Location).Path
# Set $trial to the new private trial folder containing the matching policy.json.
Set-Location -LiteralPath $trial
$ticket = & $py -m reporting.remote_observer plan --policy .\policy.json --target owned-health --local windows-local --remote ec2-observer
if ($LASTEXITCODE -ne 0) { throw 'Ticket generation failed' }
[IO.File]::WriteAllText((Join-Path $PWD 'ticket.json'), $ticket)
Set-Clipboard $ticket
```

Start the PowerShell block in the repository root and choose a new private trial folder outside Git. Paste the exact Ticket value. Submit **once**, recording command ID, region, instance ID, version and UTC time. The ticket is valid for 60 s and must start with more than 12 s remaining. If the console cannot pin a version, stop. On a lost acknowledgement, inspect command history and retain the ledger. Expiry, timeout, validation failure and uncertain dispatch end this trial. Do not resend or issue a replacement ticket.

Retrieve the exact `GetCommandInvocation` result including `PluginName=observe`; use the [existing offline import and comparison commands](remote-observer.md#actual-ec2-deployment-pending-approval). An already authorized short-lived console session with existing CLI access may retrieve the result; do not create access keys or enable additional AWS facilities for this. With console output alone retain command details and mark authenticated importer acceptance pending. Do not fabricate a result wrapper. Remote-only comparison should be `missing_observer`; Windows VPN remains a separately authorized path.

## Stop and recovery

If Agent connectivity, isolation or data integrity cannot be verified, stop and retain the command record and ledger. To withdraw an unused grant, run `rm -f -- /run/statusmonitor-observer-armed` as the administrator. A missing marker after dispatch can indicate an uncertain result. Reconcile the original command ID and never re-arm to recover a missing receipt. Quarantine the specific policy before maintenance. No daemon needs stopping. Leave SSM, metadata settings and other firewall rules in place. A reboot invalidates the grant and may remove the UID rules. Review the two OUTPUT chains, reinstall only those rules with `sh /etc/statusmonitor-observer/imds-guard.sh install`, then repeat section 3. If a partial installation or a rule-order change is found, keep it disarmed and inspect before changing anything. During decommissioning, disable all dispatch paths before removing the exact two rules. Retain the UID until its rules are removed to prevent UID reuse.
