# Remote Observer

Task 016B adds a one-shot, paired observation over stdin/stdout. The development acceptance runs entirely on one machine. There is no AWS client in the probe, inbound agent, periodic task, Dashboard integration or production database change. The Windows VPN trial remains pending until its DNS, effective routes and disconnect protection can be verified.

## Run the isolated study

Use the project Python environment, Docker Compose and the existing path-observer test image:

```powershell
python -m pytest -q tests/test_remote_observer.py
python -m scripts.verify_remote_observer
```

The default image is `sm-path-observer:task012`. If it is absent, build the repository's `deploy/path-observer.Dockerfile` separately before running the study. An image build may download dependencies. The study itself uses `pull_policy: never`. CI reuses its already-built `sm-path-ci` image via `SM_PATH_LAB_IMAGE`.

The runner checks that both Docker networks are internal. Each observer has its own network namespace; one HTTP fixture belongs to both networks. There are no published ports, host-network access, Docker socket, cloud credentials or production mounts. All three containers run as a non-root UID, read-only, with dropped capabilities, 0.5 CPU, 160 MiB RAM and bounded temporary storage per container. The ledger survives repeated process invocations inside each node. The runner removes its uniquely named project, including the disposable nodes, after the study. It uses the existing reserved RFC 1918 test pool (`SHADOW_TEST_POOL`).

| Case | Controlled input | Expected evidence |
| --- | --- | --- |
| Healthy | Same service and health path | Both nodes receive 200 |
| Slow success | Fixture waits 550 ms before responding | Both receive 200; each measured first-byte wait is at least 500 ms |
| Service error | Same fixture returns 503 | Both actually observe 503 |
| Timeout | Fixture waits longer than the 5 s HEAD budget | Both time out; HTTP status is null |
| Different paths | Only the lab-local node maps the same fixture name to its own empty loopback port | Local TCP failure and remote 200; cause remains unknown in the report |
| Missing or replayed receipt | Omit one result or resubmit the identical live ticket | Missing observer is explicit; replay returns the stored result |

These are real network transfers in a shared-host lab. The split-name mapping is an injected condition known to the experimenter. It does not enter the comparison as a diagnosed cause. WAN independence, AWS identity, VPN routing and real cross-machine clock quality require separate acceptance.

## Interface

The controller issues a `remote-observer-v1` ticket naming two distinct observer aliases, one target alias, its catalog digest, scope, UTC issue time and random correlation ID. The digest covers the exact target URL, alias, scope, HEAD method, system path and evidence contract. A ticket cannot introduce a URL or command. Changing a target requires an updated policy on each participating node. The ticket hash detects mix-ups; authorization and node identity come from the trusted dispatch channel.

| Entry point (`python -m reporting.remote_observer`) | Input and behavior |
| --- | --- |
| `plan --policy FILE --target ALIAS --local LOCAL --remote REMOTE` | Offline. Writes a compact ticket to stdout; valid for 60 seconds. |
| `node --policy FILE --observer ID --state DB` | One ticket on stdin, one bounded JSON result on stdout. Lab policy requires Docker. External policy additionally requires explicit `--allow-external`. |
| `import-ssm --ticket FILE --invocation FILE --command-id ID --instance-id ID --document-version N` | Offline. Checks the expected AWS dispatch identifiers, document, step, successful exit and remote receipt, then returns the observation. Use only files obtained from the intended authenticated session. |
| `compare --ticket FILE [--local FILE] [--remote FILE]` | Offline, including after expiry. Supply receipts from their respective dispatch slots. Missing files should be omitted. Invalid supplied receipts produce a nonzero exit. |

Each receipt binds the ticket digest, observer ID and `observer-path-v1` sample. Target alias, UTC interval, vantage, DNS responsibility/result, HEAD status, units, path and evidence quality stay separate. A public run uses the existing OS IPv4 resolver and pinned HTTPS HEAD with certificate verification. A non-public or ineligible answer skips the transfer. There is no redirect, proxy discovery, body download, retry or ICMP. Each node may perform at most one target lookup and one eligible HEAD per ticket. No external policy with real destinations ships enabled.

SQLite commits a reservation before network I/O, then commits the sanitized receipt. While the ticket is live a duplicate can recover a completed result; a conflicting or unfinished reservation cannot send another request. Limit: one in flight and up to six new tickets per node ledger in a rolling minute. A crash in the send/save gap leaves the outcome uncertain. Keep that ledger, record the missing result and do not replace it with a fresh ticket. Expired tickets cannot trigger a transfer. Old ledger rows are pruned on later valid submissions after 24 hours; retain private receipts separately for longer replay.

The comparison accepts the same ticket, target digest, two expected distinct identities and compatible time intervals. The permitted interval gap plus the two clock error bounds is 5,000 ms. Null clock bounds yield `clock_unverified`. The lab's zero relative clock error denotes two Linux containers using one kernel clock. For different machines, start with null. A non-null bound is an operator-supplied assumption requiring independently measured clock quality valid for that trial. The implementation does not measure NTP drift. HTTP success at both locations can coexist with very different latency; the per-side timings remain available. Missing data, unaligned observations, transport failures and HTTP errors remain distinct. No result confirms a root cause.

## Actual EC2 deployment, pending approval

1. **Inventory and cost approval.** Select one already-running Linux EC2 instance. Record account/profile, region, instance ID, owner, current cost, SSM managed-node status and existing outbound access. Confirm a current SSM Agent supporting `interpolationType: ENV_VAR` (3.3.2746.0 or newer), Python 3.12, curl and `runuser`. Software installation, modifying IAM and registering the document require the owner's separate approval. Stop if additional NAT gateways, interface endpoints, public IPv4 addresses or inbound rules would be needed. Run Command has no additional charge on EC2. Instance time, networking, public addresses and optional logging can still be billed. [Agent requirements](https://docs.aws.amazon.com/systems-manager/latest/userguide/documents-schemas-features.html) · [Systems Manager pricing](https://aws.amazon.com/systems-manager/pricing/) · [VPC pricing](https://aws.amazon.com/vpc/pricing/)
2. **Choose the target and permissions.** Approve one operator-owned HTTPS hostname, port 443 and reviewed health path for the EC2 egress vantage. Allow one system IPv4 lookup and at most one HEAD. The resolver can observe the hostname. The target can observe the instance's egress IP, TLS handshake and ordinary HEAD metadata; OS trust services may have their own traffic. Do not copy production archives to EC2. The first trial can be remote-only while Windows VPN acceptance is pending.
3. **Install a pinned release.** Through an existing approved management channel, place the reviewed commit and its Python environment under root-owned `/opt/statusmonitor-observer`. Install the project's dependencies into `.venv`. Provision a dedicated unprivileged `sm-observer` user. Keep code and `/etc/statusmonitor-observer/policy.json` administrator-owned, readable by the probe, and make only `/var/lib/statusmonitor-observer` writable by that UID (0700). Verify the probe UID cannot access instance metadata credentials or sensitive files; a clean environment alone cannot enforce this. The SSM Agent handles AWS authentication. The measurement process requires no AWS credentials, listening port or database connection.
4. **Review the allowlist and SSM document.** Example policy shape uses a documentation-only name: `{"version":"remote-observer-v1","scope":"external","clock_error_ms":null,"targets":{"owned-health":"https://health.example/health"}}`. Replace it with the approved target on the node and controller. For the deployed EC2 pilot, review [the guarded command document](../deploy/remote-observer/ssm-guarded.json) and [its release hashes and registration instructions](ec2-observer-console.md#5-review-the-ssm-document-and-caller-before-any-public-run). Register that guarded version as `StatusMonitor-ObserveOnce` only after authorization. Pin its reviewed numeric version and record its hash and source commit. Limit the operator's short-lived IAM session to sending that document to the one approved instance and reading the result. Restrict the region and document publishers; a document ARN alone does not pin safe content across versions. Do not grant the caller document mutation or arbitrary shell documents. No Run Command output bucket or logging integration is required. [Run Command access controls](https://docs.aws.amazon.com/systems-manager/latest/userguide/run-command-setting-up.html)
5. **One supervised invocation.** In a protected directory outside Git, set `$profile`, `$region`, `$instance`, and `$docVersion` to the reviewed values. The following PowerShell commands are for the future authorized trial. Only run the send command once. If the send acknowledgement is lost, reconcile the AWS command history before taking further action.

```powershell
$ticket = python -m reporting.remote_observer plan --policy policy.json --target owned-health --local windows-local --remote ec2-observer
if ($LASTEXITCODE -ne 0) { throw 'Ticket generation failed' }
[IO.File]::WriteAllText("$PWD/ticket.json", $ticket)
[IO.File]::WriteAllText("$PWD/parameters.json", (@{Ticket=@($ticket)} | ConvertTo-Json -Compress))
$env:AWS_MAX_ATTEMPTS = '1'
$commandId = aws ssm send-command --profile $profile --region $region --instance-ids $instance --document-name StatusMonitor-ObserveOnce --document-version $docVersion --parameters file://parameters.json --timeout-seconds 30 --query Command.CommandId --output text
if ($LASTEXITCODE -ne 0 -or !$commandId) { throw 'Uncertain dispatch; do not resend' }
```

6. **Collect, verify and stop.** Poll only `get-command-invocation` for this command ID, instance and step. An initially missing result can reflect eventual consistency. A timeout, failed command or missing output is unscored. Do not issue another send. After success:

```powershell
$inv = aws ssm get-command-invocation --profile $profile --region $region --instance-id $instance --command-id $commandId --plugin-name observe --output json
if ($LASTEXITCODE -ne 0) { throw 'Receipt unavailable' }
[IO.File]::WriteAllText("$PWD/invocation.json", ($inv -join "`n"))
$remote = python -m reporting.remote_observer import-ssm --ticket ticket.json --invocation invocation.json --instance-id $instance --command-id $commandId --document-version $docVersion
if ($LASTEXITCODE -ne 0) { throw 'Receipt rejected' }
[IO.File]::WriteAllText("$PWD/remote.json", $remote)
python -m reporting.remote_observer compare --ticket ticket.json --remote remote.json
```

For a paired trial, the two explicitly authorized dispatches must start concurrently with the **same** ticket. Require Windows Network Lock, DNS protection and effective route acceptance before sending a live local request. Store receipts and invocation metadata privately. Do not substitute an earlier 8770 run or a fabricated local observation. A local JSON file cannot authenticate its author; retain the AWS session's account/region and independently obtained command and instance identifiers. The first EC2 pilot must verify document interpolation, actual IAM denials, absence of credentials in the probe, cleanup and real SSM timing. Ending the one-shot process stops probing. To revoke future access, withdraw the operator's narrow send permission through the owner-approved process. [Invocation API](https://docs.aws.amazon.com/systems-manager/latest/APIReference/API_GetCommandInvocation.html)
