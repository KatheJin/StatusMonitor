# First EC2 observation and the Windows paired-trial gate

## Retained result · 2026-12-07 UTC

An operator approved one remote HTTPS HEAD to their public repository page on a third-party hosting platform. There was no Windows public observation. The target, exact dispatch identifiers, invocation and raw evidence stay in the operator's private archive.

| Offline check | Result |
| --- | --- |
| Policy, ticket and SSM parameters | The external target catalog digest matched. The parameter envelope held one matching ticket. |
| Dispatch and receipt | The saved command reference matched the invocation. The dedicated document, numeric version 1, step, successful exit (0), empty stderr and ticket-bound remote identity checked out. |
| Observation | HEAD 200, `http_ok`, quality `observed`. The OS IPv4 lookup resolved in 2.714 ms. |
| Transfer timings | TCP 2.889 ms, TLS 34.236 ms, first-byte wait 762.720 ms, curl elapsed 799.965 ms. The pinned transfer's own DNS field is null. |
| SSM execution | Reported duration 1.181 s. It measures the SSM step. Curl elapsed and the separate OS lookup measure different intervals. |
| Reproduction | The offline importer reproduced the retained remote JSON. The comparator reproduced the comparison JSON with only the remote slot present, `missing_observer`, `root_cause=unknown`, remote clock bound null. |

These checks establish consistency among seven retained files. The command and ticket IDs also matched the operator's independent trial notes. The retained invocation supplied the instance identity for replay. No new AWS attestation was obtained. One observed response gives no availability rate, fault-localization accuracy, paired path result or general production security verdict.

**Operator acceptance record.** An existing Tokyo t3.micro ran Ubuntu 24.04.5, Python 3.12.3 and the pinned application `4a7b94e1d5661179dbf80deacd23632bfe60d904`. Installing the Python venv support included Ubuntu Python package revision updates. The installed release used approximately 38 MiB. The dedicated locked account had zero effective capabilities and no-new-privileges. IPv4 metadata TCP denial and subsequent SSM connectivity were exercised. The IPv6 rule was present, with no route to exercise packet rejection. A private loopback fixture returned the expected 200 and 503. The administrator confirmed consumption of the single-use grant, a successful guard check and a persisted ledger receipt.

The operator recorded one private, active, default document version. Its AWS-reported SHA-256 matched the [reviewed guarded document](ec2-observer-console.md#5-review-the-ssm-document-and-caller-before-any-public-run). The MFA-gated caller used a 900-second assumed-role session. The simulator allowed the intended document/instance pair and rejected the tested generic shell document, other instance, document update, session start and cross-region result access. The operator exercised the allowed send and result-read paths. Simulator denials and actual invocations are separate evidence. Region-limited `GetCommandInvocation` still has resource `*`, with potential access to other command outputs in that region. No long-lived access key or AWS MCP integration was used. At the time of the pilot an administrator login cache remained on the workstation. A CLI profile selects credentials and does not isolate processes running as the same Windows user.

**Operator closeout.** The operator subsequently signed out of the AWS CLI administrator login and stopped the EC2 instance. Previously issued temporary credentials may remain valid until expiry. This is an operator record; the offline audit did not inspect login caches, query AWS or independently attest revocation or instance state.

**Repeat the audit offline.** Supply the original directory privately. This command reads only the named policy, ticket, parameters, command ID, invocation, remote receipt and comparison. It prints a minimized summary and exits nonzero on a mismatch. An independently retained instance ID can be supplied via `--expected-instance-id`. The tool checks the first remote-only pilot contract, including the null clock bound, rather than accepting a paired or different-version run as this pilot.

```powershell
python -m reporting.paired_preflight audit --trial "$privateTrial"
```

## Windows evidence before requesting a paired run

Run these commands on the operator workstation. They read proxy flags, active routing tables, candidate tunnel adapters and configured resolver routes. They issue no DNS query, ping, HEAD or AWS request. Keep any saved output in a private directory. An optional candidate destination must be an already known numeric public IPv4. Without one the destination path remains unknown. Record the candidate privately alongside the capture. Raw adapter names, gateway addresses and resolver addresses are omitted from the projection. [Windows route selection](https://learn.microsoft.com/en-us/powershell/module/nettcpip/find-netroute)

```powershell
python -m reporting.paired_preflight inspect --path system
# Optional, only with an independently obtained numeric candidate:
python -m reporting.paired_preflight inspect --path system --destination-ip "$candidateIPv4"
```

The Python collectors use the system Windows PowerShell 5.1 executable. Their small environment allowlist excludes profiles, proxy configuration variables and credentials. A fixed launcher checks the five execution-policy scopes and invokes one of three repository files by path with named arguments. It chooses Process-only `RemoteSigned` for local files when permitted. Explicit `Restricted` is refused, `AllSigned` still requires a signature, and incompatible Group Policy or unreadable policy prevents collection. File zone markers remain effective. No persistent policy setting changes. Existing long-running collectors pick up Python changes on their next normal start. [PowerShell policy scopes](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_execution_policies?view=powershell-5.1)

Check `failure_reasons` and each resolver route's optional `reason`. `script_execution_denied` indicates a policy/signature or execution denial, `policy_unavailable` means the launcher could not verify policy, `script_timeout` means the bounded subprocess timed out, `system_interface_unavailable` means the local provider could not supply the observation, and `data_parse_failed` means the returned data was invalid. An empty failure map can coexist with a missing individual resolver route. Without a destination argument a successful inventory reports `destination_route.quality=not_supplied`. A count of zero represents an observed empty set; a null count remains unknown.

* Check the UTC capture interval, destination-specific selected interface and whether it matches an up tunnel candidate. A preferred default route can differ from a more-specific destination route. A candidate interface, a matching index or a connected profile alone cannot authenticate the VPN or guarantee its egress.
* Resolver inventory covers at most six distinct configured addresses on connected interfaces. `truncated`, ambiguous selection, unavailable adapters and missing records remain explicit. Configuration and a route to a resolver cannot identify the effective resolver of a particular query, including NRPT, encrypted DNS, VPN filtering or a loopback DNS stub and its upstream. [Windows DNS configuration inventory](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclientserveraddress)
* Independently verify the intended VPN connection, disabled split tunneling, DNS protection and Network Lock applicable to these actual child processes. Keep settings stable for the trial. A preflight on yesterday's address cannot prove where a freshly resolved address will go. If full-tunnel fail-closed protection for DNS and the selected transfer cannot be established, withhold **both** sends. A future address-pinned dispatch guard would need to check the actual resolved address before curl and address subsequent route changes.
* `inspect --path http` and `--path socks5h` document the requested path and its incompatibility with this paired ticket. The 8770 local Dashboard already supports explicitly approved loopback proxies and proxy-side target resolution. A system-path ticket requires OS resolution and a direct, pinned HEAD. Do not substitute a proxy result or fall back to direct. A proxy-paired experiment needs a separately reviewed path-aware contract and approval.
* Port 8770 remains the local operator interface. Its GETs read configuration/history; its active-test POST can generate traffic to its own configured targets. A Dashboard run is not a participant in this ticket. Keep cloud login, the private archive and all send/arm actions outside the browser. No changes to existing services are needed to use the offline commands.

## One ticket, two independently authorized slots

The following is a control procedure for a future authorized trial. `prepare` and `reserve` only write private local files. Neither command grants permission, sends anything, creates a cloud session or starts an observer.

1. Before issuing a ticket, obtain separate approval for the exact target/path, both vantages and one lookup plus at most one HEAD **per side**. Reconcile any earlier uncertain sends. Have the administrator verify the pinned document/instance, guard and single-use EC2 grant for this new trial through the approved procedure. Have both operators/terminals ready. The previous grant was consumed.
2. Use the approved single-target external policy and a **new** named directory under an existing private parent outside Git. The helper creates the owner-private trial and refuses an existing directory. It writes a single compact `ticket.json`, wraps the same text in `parameters.json` for SSM, and records the original ticket digest in `prepared.sha256` as the last preparation step. Both slots must match it. No policy, evidence or ledger is copied from the completed pilot.

```powershell
python -m reporting.paired_preflight prepare --policy "$policyFile" --trial "$newTrial"
if ($LASTEXITCODE -ne 0) { throw 'Stop this trial' }
```

3. At a coordinated start, each terminal chooses its own slot. The two reservations may run concurrently. Both check the policy, parameter envelope, identities and UTC before and after recording intent. The deployed node requires **age < 48 s** at transfer start to fit its remaining budget in the **60 s** ticket. Queue time counts. Reserve immediately before a separately authorized dispatch, never ahead of a long manual setup.

```powershell
# Set $side to local in one terminal and remote in the other.
python -m reporting.paired_preflight reserve --policy "$policyFile" --trial "$newTrial" --side "$side"
if ($LASTEXITCODE -ne 0) { throw 'Do not dispatch this slot' }
```

4. After all path gates pass and only within a separate live authorization, the Windows node would consume that ticket on stdin with its durable, private node ledger. The restricted remote caller would send that exact parameter file once, to the pinned document and instance with CLI retry attempts limited to one. The local slot reservation is a cooperative operator safeguard. An intent file records a possible dispatch, not an HTTP attempt, a successful send or an AWS-side idempotency key. Never delete an intent, create another folder or re-arm to repeat an uncertain trial. Keep a profile session away from ordinary Dashboard processes; if process-level credential isolation is required, use a separately isolated operator identity or stop.
5. On a crash, timeout, duplicate, loss of acknowledgement, expired grant or failed validation, retain the original files. Only reconcile/read the original invocation through the authorized channel. Import from an authenticated command result. Compare whichever valid receipts were actually acquired, including after expiry. A missing slot stays `missing_observer`. A supplied invalid receipt is an error. Neither case justifies imputing an HTTP result.

## Clock evidence and interpretation

For a future timed comparison, collect independent UTC error evidence for **each** observer covering its sampling interval. Record reference identity and trust, boot/session, synchronization status, resolution, UTC plus monotonic capture times, oscillator uncertainty/holdover and any suspend or clock step. Start with available local telemetry (for example Windows Time service status and, where installed, local chrony tracking). A synchronization flag, a single offset estimate, or SSM response latency alone gives no defensible bound. [Windows Time tools](https://learn.microsoft.com/en-us/windows-server/networking/windows-time-service/windows-time-service-tools-and-settings) · [chrony tracking fields](https://chrony-project.org/doc/4.6/chronyc.html)

One possible separately authorized calibration brackets a trusted reference timestamp with local send and receive timestamps. If the reference instant is known to lie inside that exchange, its stated uncertainty is bounded and the local clock did not step, a conservative absolute bound is the larger absolute difference between the reference stamp and either local endpoint, plus reference uncertainty, timestamping uncertainty and worst-case drift through the observation. Keep units in milliseconds. Verify bounds before and after the trial. Reject stale calibration, unbounded drift, time steps, suspend or inconsistent brackets. Do not assume symmetric network delay. Additional time-server traffic needs separate approval.

The installed guard requires a **null remote bound**. Under the current contract even two valid receipts therefore yield `clock_unverified`. Keep measured bounds in a separate evidence record. Producing a time-aligned verdict would require a reviewed mechanism binding both measured bounds to the actual receipt intervals and identities. Do not edit a receipt, inject an assumed zero, change the 5,000 ms threshold or relax the guard. With valid bounds the existing comparator requires interval gap + both error bounds ≤ 5,000 ms. A path difference would still leave root cause unknown.
