# Status Monitor for Windows

## 0.4.2 candidate · Five-minute offline review

Use an isolated Windows 11 user profile or disposable VM with WebView2. A separate portable folder still shares the signed-in user's application data. Keep the daily account and its history untouched. Verify the portable archive against the candidate SHA-256 list before extracting to a new local directory. The installer can upgrade an existing installation. Reserve it for a separate disposable environment.

1. **Minute 1.** Open the portable app and check the native caption, resize, minimize, restore and maximize. Continuous monitoring opens idle. **Start continuous monitoring** leads to a review of references, interval, duration and rolling hourly budget. Leave consent unchecked and cancel.
2. **Minute 2.** Choose **Run offline rehearsal**. Check elapsed time, current readings and the shared timeline. Minimize and restore. Use **Stop monitoring** or wait for the 60-second limit. A rehearsal stays on the computer and gives no evidence about its internet connection.
3. **Minute 3.** In **Report history**, select the saved session. Compare its full duration with the last 15 minutes. Hover over any lane, drag, or use the arrow keys with Shift. Escape clears the selection. Zoom into a selection and return to **Full session**. Longer sessions use retained minute summaries. Missing data stays unknown.
4. **Minute 4.** Change an hour filter. Confirm exports are disabled until **Analyze** or a preset applies. Reopen the full session. Save summary CSV, the static chart report and samples CSV to new local files. Samples require retained raw rows and a window of at most one hour. UI times are local. Export timestamps use UTC. Review targets and times before sharing any export.
5. **Minute 5.** Review the six symptoms in **Quick checks**. Follow a setup or history link without authorizing any connections. Find one-time tests, local monitoring, remote tests and troubleshooting in **Advanced tools**. Change language and check the compact window. Close and reopen to confirm the rehearsal remains visible and monitoring stays idle.

For anomaly examples use the [synthetic review](task-025.md). A clean rehearsal can legitimately have no marked events. A public measurement always requires separate approval.

## 0.4.1 candidate · Windows 11 x64

The [public 0.3.6 beta](https://github.com/KatheJin/StatusMonitor/releases/tag/v0.3.6-beta.1) is unchanged. The instructions in this section apply only to the 0.4.1 candidate. The multilingual 0.3.6 guide below documents the published version.

### Monitor a connection

1. On **Overview**, choose **Review targets**. Choose two permitted public IPv4 references operated independently. Different /24s are required, but this alone cannot establish independence. Optionally add one public IPv4 target and a short non-identifying connection label. Keep account information and personal names out of labels and URLs.
2. Review the gateway, public addresses, interval, duration and rolling limit before consenting. A private IPv4 gateway is discovered locally. The default is one echo each second to that gateway, one every two seconds per reference and local counters every ten seconds. This permits up to 7,200 operations in a rolling hour including the gateway. For sensitive work, use **Monitoring → Other modes and local checks → This PC only** or choose **Run offline rehearsal**. The latter is a one-minute loopback test with three identical destinations. It cannot assess the Internet.
3. **Duration** defaults to running until stopped. Select a finite time if needed. **Advanced settings** allows one to five seconds per public echo and five, ten or fifteen seconds for counters. Optional DNS resolution and optional direct HTTPS HEAD use a separate once-per-minute lane. A DNS operation counts once and its optional HEAD counts separately. These are application operations. DNS retries, protocol packets and redirects have different semantics. The client does not follow redirects. No rate is a guarantee of uninterrupted sampling.
4. Select **Authorize and start**. Minimize to continue. **Stop monitoring** revokes the session. Closing the window during monitoring asks for confirmation. No background service or startup task is installed. A shutdown or crash preserves committed batches. Reopen **Full report and history** to inspect the last session. An interrupted session cannot resume sending. Existing eligible single-target and PC reports support explicit AI preview after interruption. Multi-target evidence stays local.
5. A missing route pauses probes while host readings continue. Recovery requires the original gateway, adapter, network identity and direct route. Changed or ambiguous routes, explicit proxies or a power transition block public work until a new review. Endpoint checks are snapshots and cannot prove an unchanged upstream path. A clock jump can end the session. Monotonic lanes skip missed deadlines and never build a backlog. No setting configures Windows routing or inspects private application logs.

### Read the result

Stopping opens the latest saved session summary on Overview. Expand the evidence for counterexamples and limitations. **Full report and history** starts on the retained session, with quick choices for 15 minutes, one hour, today and seven days. Custom dates and connection filters allow a second period for comparison. Expand technical details for counts and interval bounds. Move the pointer over a chart or use arrow keys on its control. Each point represents an interval maximum. Independent maxima can occur at different times.

The Windows caption owns resizing, minimize, maximize, restore and close. Minimize to reduce rendering while recording. Restore to refresh the display. There is no tray process. See [interpretation and acceptance](task-024.md) for severity rules, performance limits and comparison sources.

If the dashboard cannot refresh monitoring status, the status becomes unknown. The dashboard explains that current readings are unavailable and hides old readings and the recap while it retries. Insufficient comparable evidence is a separate result of a successful read. A failed timeline refresh clears its previous diagnosis and graph. Fresh readings replace the warning after recovery. A failed refresh alone does not establish a network outage.

Once Start is acknowledged, you can request Stop even if the first status read fails. Stop also remains available if you return to Overview while the status is unreadable. A Stop acknowledgement means the request was received. Wait for confirmation that monitoring is inactive before starting again. If the request fails, select Stop again. Refreshing status never repeats a command.

To exercise both failures offline, run `node live-recovery-offline.mjs "<local Chromium executable>"` from `web/` with the existing frontend dependencies. The disposable browser uses synthetic responses in all three languages. It checks first-read failures, automatic and manual retries, returning to Overview, delayed replies and keyboard access. It verifies each Stop request at a test bridge. It never starts a monitor or requests a grant.

### Investigate a call or a recurring delay

- Record the local time of the symptom and the affected participants. In **Full report and history** select the surrounding window, including a normal interval. Compare gateway, independent references and optional target. Inspect the PC measurements that overlap the event. CPU and link activity can coincide with a problem without causing it. A normal gateway with two affected references suggests a shared path beyond that gateway. One affected destination with healthy controls suggests investigating that destination and path. Mixed, missing or silent references weaken these leads.
- Compare **7 days · 19–20** with **7 days · other hours**. For weekend late mornings, choose **Weekends** and hours 11 to 12. The end hour is exclusive. A smaller end hour crosses midnight. Select a second period or connection for an independent view. Combined windows require matching target settings, cadence, label and local route fingerprint. Use the same settings when comparing providers. A change in these statistics cannot prove ISP congestion or predict the benefit of switching.
- Filters use the PC's current local zone and the start of each session-relative minute. The date range is half-open. Exact edge slices require retained raw data. The interface counts excluded partial minutes and displays intervals outside matching sessions. Coverage counts valid observations against scheduled slots within selected sessions. Exported timestamps are UTC. Evidence shown in the comparison panel is a snapshot. Refresh or reapply the selection for later measurements.
- RTT statistics use replies only. Jitter is the median absolute difference of consecutive reply RTTs. Each target learns its own median from up to 120 non-spike replies after ten initial observations. The spike margin is the greatest of 8 ms, half the median and six median absolute deviations. Prior matching sessions can seed a new baseline for up to seven days. A sustained step is excluded from training. A cold start during a fault, drift or a permanently changed route can bias the baseline.
- Timeouts and unreachable outcomes count as missing echo replies. A permission error, absent route, skipped slot or unknown result does not count as an echo loss. Twenty or more valid attempts with no reply in a selection make that target unsuitable for ICMP comparison. HTTPS success is conditional on an attempted HEAD. DNS resolution and endpoint availability are separate. Generic ICMP never measures actual Zoom audio or game packet loss.
- Event bounds run from the last observed normal reading to the first anomaly and from the last anomaly to the next observed normal reading. A gap leaves a bound unknown. Flagged seconds estimate the union of affected slots across the monitored paths, including unavailable routes. Overlapping paths count once. Event lists keep the most recent 100 intervals of each kind per role. Overlapping PC samples use their preceding counter interval within each minute. The charts show bucket maxima in milliseconds.
- Save **Report with charts** for a self-contained HTML handoff or **CSV** for tables. **Samples CSV** exports retained rows for selections of at most one hour. The exports include public destinations, measurements and times. Review them before sharing. Private labels, raw adapter identifiers and session IDs are omitted. Save to a new local file outside the app store. No AI, external service or application log is required. Additional evidence such as authorized route traces, application QoS or game logs can be aligned by UTC outside the product. No such data is read automatically.

### Retention and reproducible checks

Monitoring uses a separate per-user SQLite database. The shared ceiling is 96 MiB and 512 sessions. Temporary transaction journals and the browser profile use additional space. Monitoring is excluded from logical test backups. Older binaries lack the new retention rules and should not be used to manage candidate history. Use the candidate's monitoring controls to clear all sessions only when intended.

| Tier | Maximum retention |
| --- | --- |
| Quality raw measurements | Six hours |
| Affected minute plus the preceding and following minute | Seven days |
| Per-target minute distributions and host summaries | Thirty days |
| Earlier single-stream monitoring | Seven days or 75,000 records |

Capacity pressure can evict data earlier. Cleanup reuses SQLite pages so the file can stay at its high-water mark. Raw evidence and trends are separate from the session start time. A long-running session can retain its recent data even if it began before the horizon.

Run `python -m pytest -q tests/test_quality_lifetime.py tests/test_quality_lanes.py tests/test_quality_stats.py tests/test_quality_store.py tests/test_desktop_monitor.py` for controlled scenarios. Run `python -B -m scripts.measure_quality_store` for a seeded, disposable 32-day SQLite growth experiment. It replays 60 raw size templates and shifts minute summaries, with four one-second ICMP roles, five-second PC samples and a four-second fault each hour. It exercises real page allocation, cleanup and queries. It does not simulate a month of physical disk writes or live Internet traffic.

The Windows job prints `QUALITY_TREE` from the packaged native executable. It samples the window, engine and WebView2 descendants by PID and creation time. CPU uses adjacent matched processes and logical CPU capacity. Short-lived children between samples can be missed. Summed working sets can count shared pages more than once. The private tree growth and series database growth are separate from total read/write counters. Loopback echo payload and WebView resource transfer sizes cover the measured application exchanges only. They exclude network headers, browser background traffic and engine pipe messages. Refresh latency runs from the live request through two animation frames. No comparison with another product or resource advantage follows from this experiment.

### Measurement boundaries

The multi-target clock starts after counter initialization and worker creation. The first stop request closes the interval immediately, even when an in-flight operation or a database flush takes longer. A finite grant still expires relative to the original authorization. Setup and drain time are reported separately. A crash can recover only committed data, with no automatic restart. Windows shutdown can interrupt the final batch.

**Missing** counts scheduled slots with no row. **Unavailable** counts recorded slots without a usable result, such as permission restrictions or a missing route. Both lower coverage. Neither contributes to ICMP non-replies. A gap interrupts a streak. The Windows rehearsal logs per-lane slot boundaries, monotonic start error and skipped slots. A late wake, an overrun or the minimum spacing rule can create real gaps. No probe is sent to make up for one.

Run `python -m pytest -q tests/test_quality_boundaries.py` to replay the two original CI durations with controlled setup, drain and wake-up delays. The original aggregate counts cannot identify which slots were absent. Use the new per-lane evidence to distinguish the mechanisms.

### Development measurements

With the seeded workload above, the SQLite file reached 4,276,224 bytes on day one, 16,232,448 on day seven, 52,891,648 on day thirty and 52,989,952 on day thirty-two. The last thirty days contained 43,200 minute blocks and all 720 injected incidents. One local 30-day query took 6.09 seconds. These results depend on symptom density, interface count, compressibility and available capacity.

The first [Windows process-tree checkpoint](https://github.com/KatheJin/StatusMonitor/actions/runs/49149354715/job/151192421820) at `56786fa` observed nine processes. Over 25.87 seconds on four logical processors, the matched tree used 0.547 CPU seconds (0.53% of capacity) and peaked at 452,456,448 bytes summed working set. The SQLite file reused space. The tree wrote 2,595,431 bytes of process I/O. The 27.13-second rehearsal observed all 84 due echoes, 5,376 bytes of echo payload, 7,703 bytes reported for live HTTP responses, 13.8 ms P95 absolute start error and 40 ms P95 request-to-refresh time. These are short loopback measurements from that checkpoint. They exclude the cost of real gateway and path checks and cannot establish long-term overhead.

## 0.3.6 · Windows 11 x64

[简体中文](#中文使用指南) · [日本語](#日本語ガイド) · [English](#english-guide) · [Screenshots and qualification](https://github.com/KatheJin/StatusMonitor/blob/main/docs/beta-checklist.md)

```powershell
Get-FileHash .\StatusMonitor-Setup-x64.exe -Algorithm SHA256
Get-FileHash .\StatusMonitor-Portable-x64.zip -Algorithm SHA256
```

## 中文使用指南

1. **安装或升级**。在下载目录中运行上面与文件对应的命令，对照同一版本的 SHA256SUMS.txt。需要 Windows 11 x64、WebView2 Evergreen 和至少 320 MiB 可用空间。程序未签名。若 Windows 或单位策略阻止运行，请停止操作并联系管理员。关闭旧版窗口、发送程序和 MCP 客户端后在原目录升级。也可以完整解压便携包，打开 StatusMonitor.exe。两个版本共用同一 Windows 账户的数据。
2. **先离线试用**。进入「持续监测」，选择「离线回环」和「60 秒网络体检」。只看 CPU、可用内存、磁盘和网卡时选「仅本机」。监测默认关闭，关闭软件会停止采集。要做单次检测，请在网络检测页面选择「检查指定网站」。
3. **排查偶发卡顿**。如已获准访问该网站，选择「指定公网网站」，填写 HTTPS 地址，核对间隔、时长和操作上限再授权。每轮最多一次系统 DNS 查询、一次 ICMP 回显和一次直连 HTTPS HEAD，不跟随重定向。检测到显式代理、虚拟默认路径或路径变化时，可能拒绝或停止监测。浏览器、VPN 或分流代理的路径可能不同。
4. **读懂结果**。在监测记录中选最近 15 分钟、1 小时、24 小时或故障时段，先看 HTTPS 成功与失败次数，再对照曲线、基线、资源压力及空档。ICMP 全部未答仍可能正常访问网站。缺测不代表断网，同时发生也不能证明因果。
5. **处理数据**。本机规则和知识检索免费离线可用。可选 AI 请求可能收费，预览时请区分本地参考资料与实际发送内容。校验失败时使用本地结论。只向可信 MCP 客户端分享选定报告，撤销无法追回已读内容。导出和备份可能含私密信息。逻辑备份不含持续监测记录、密钥和授权。换目录时选择保留数据卸载，再重新安装。

**运行方式**。窗口通过受保护的回环接口连接内置引擎。单次检测和持续监测分别存入当前用户的 SQLite 文件。监测数据按七天、75,000 条、512 个会话和 96 MiB 上限清理，可能更早淘汰。无需另行部署服务器、Docker 或 PostgreSQL。

## 日本語ガイド

1. **インストールと更新**。ダウンロード先で上記の該当するコマンドを実行し、同じ版の SHA256SUMS.txt と照合します。Windows 11 x64、WebView2 Evergreen、320 MiB 以上の空き容量が必要です。署名はありません。組織の制限や警告で実行できない場合は保護を解除せず、管理者に相談してください。更新時はアプリ、送信処理、MCP クライアントを終了し、元のフォルダーを使います。ポータブル版はすべて展開して StatusMonitor.exe を開きます。両版とも同じ Windows アカウントのデータを使います。
2. **まず端末で試す**。「継続監視」で「ローカルテスト」を選び、「60秒ネットワーク診断」を実行します。CPU、空きメモリ、ディスク、ネットワークアダプターだけを調べる場合は「端末のみ」を選びます。起動直後は監視が停止しており、終了時に計測も止まります。単発の診断には「指定したサイトを確認」を使います。
3. **断続的な遅延を調べる**。測定が許可されたサイトに対して「指定の公開サイト」を選び、HTTPS の宛先、間隔、期間、上限を確認して開始します。各回の上限はシステム DNS、ICMP、直接接続の HTTPS HEAD が各 1 回です。リダイレクトは追跡しません。明示プロキシ、仮想経路、経路変更を検出すると監視を開始できない、または停止する場合があります。ブラウザーや VPN の経路と一致する保証はありません。
4. **結果を読む**。監視履歴で直近の 15 分、1 時間、24 時間または障害時間帯を選びます。HTTPS の成功数と失敗数を確認し、過去の傾向や端末の負荷と比べます。ICMP に応答がなくてもサイトが利用できる場合があります。欠測から切断を、同時発生から因果関係を断定することはできません。
5. **データを守る**。判定と資料検索はオフラインで利用できます。任意の有料 AI 送信では、端末内の参考資料と送信内容を区別して確認してください。検証に失敗した場合は端末内の判定を表示します。MCP で共有するのは信頼できる相手に必要な記録だけにしてください。解除前に読まれた情報は回収できません。出力やバックアップは非公開で保管してください。論理バックアップには監視履歴、鍵、共有許可が含まれません。移動時はデータを残してアンインストールし、再インストールします。

**仕組み**。画面と内蔵エンジンは保護されたループバック経由で通信します。単発の診断と継続監視はユーザーごとに別々の SQLite ファイルに保存します。監視履歴は 7 日、75,000 件、512 セッション、96 MiB を上限として古い記録から削除されます。サーバー、Docker、PostgreSQL の導入は不要です。

## English guide

1. **Install or update.** In the download folder run the matching PowerShell command above. Compare with SHA256SUMS.txt from the same build. Allow at least 320 MiB free and check for WebView2 Evergreen. Keep Windows protection enabled for these unsigned programs. Close the window, sender and MCP clients before upgrading in place. Alternatively, extract the whole portable archive and open StatusMonitor.exe. Both forms share this account's desktop data.
2. **Start offline.** Choose Monitoring → Offline loopback → 60-second checkup. Choose This PC only to record CPU, free memory, disk and physical network interfaces without probes. Monitoring starts off and stops on exit. For one observation choose Diagnostics → Check a website.
3. **Investigate an intermittent issue.** Choose Public website for a site you may test. Confirm the HTTPS destination, interval, duration and operation cap. Each round permits one system DNS lookup, one echo and one direct HTTPS HEAD without following redirects. Explicit proxies, virtual routes or a path change can block or end a session. A browser, VPN or split tunnel can use a different path.
4. **Read the result.** Open a session and select its last 15 minutes, hour, day or incident interval. Check HTTPS outcomes first. Compare the trend with earlier measurements, resource pressure and gaps. ICMP can go unanswered while HTTPS succeeds. A gap cannot prove an outage. Overlap cannot prove a cause.
5. **Keep data private.** Rules and guidance work offline. Compare local references with what the optional paid preview actually sends. Use local findings if validation fails. Share individual reports only with trusted MCP clients. Revocation affects future reads. Protect exports and backups. The logical backup excludes monitoring sessions, credentials and grants. To move folders, uninstall while keeping data and reinstall.

**How it works.** A protected loopback interface connects the window to the bundled engine. One-time checks and monitoring use separate per-user SQLite files. Monitoring retains up to seven days, 75,000 points, 512 sessions and a 96 MiB database. Capacity can shorten retention. No external server, Docker or PostgreSQL is required.

## Monitoring and recovery

Open Monitoring to run a 60-second offline check, select this PC only, authorize the private gateway, or specify a public HTTPS site. Review the destination, interval, duration and operation ceiling first. Network measurements use a direct path. Stop before changing networks. No service or scheduled startup is installed. Review [storage, path limits, timelines and report evidence](https://github.com/KatheJin/StatusMonitor/blob/main/docs/desktop-035.md) before starting. Keep the window running for continuous measurements.

Upgrade using Setup in the existing directory with the window and other desktop readers closed. Retain data for a rollback or relocation. The one-shot backup does not include monitoring series, credentials or grants. Versions before 0.3.5 cannot manage the series archive. Use a compatible version to inspect or clear it. A retained interrupted session never resumes automatically. If a store is unreadable, keep it and stop maintenance. Do not replace the database, grant new permissions or resend uncertain AI requests. The installer remains per-user and unsigned.

The Windows 11 x64 release candidate is unsigned. The operator will announce the first public Beta on the [Releases page](https://github.com/KatheJin/StatusMonitor/releases). Choose **StatusMonitor-Setup-x64.exe** for per-user installation. For portable use, extract **StatusMonitor-Portable-x64.zip** once and open **StatusMonitor.exe**. Keep the extracted folder together. Both forms use Windows PowerShell, .NET Framework and the installed WebView2 Evergreen Runtime. If your organization manages WebView2 or blocks unsigned programs, contact its administrator.

Compare the download with SHA256SUMS.txt from the same build. In PowerShell, run `Get-FileHash .\StatusMonitor-Setup-x64.exe -Algorithm SHA256`. By using the included Microsoft Distributable Code, you agree to its additional Windows binary conditions in runtime/LICENSE.txt. See the accompanying THIRD-PARTY-NOTICES.md.

## 0.3.4 RC and the 0.3.3 operator trial

On December 12, 2026 the operator reported successful offline, default public, repeated public and specified-website checks on Windows 11 with 0.3.3. The same operator confirmed a real OpenAI request and an embedded SDK session. See the [bounded report contract and receipt estimates](https://github.com/KatheJin/StatusMonitor/blob/main/docs/network-product-ai.md). Those results belong to 0.3.3. The operator later confirmed 0.3.4 Codex access and revocation. The 0.3.4 paid response failed validation safely. A 0.3.5 V3 report passed with historical counts. Retrieved knowledge stayed local in that trial.

In **Troubleshooting**, select a completed local test. The summary and **Review local checks** work without a key. Select **Preview one request** to compare the projected observations, all retrieved references and the subset in the proposed request. Expand the evidence to check the time, aliases, missing observations, limitations and published sources. Local timestamps and report IDs are excluded from the model payload. After approval the report, supporting and contrary references, citations and expandable plan appear with the receipt. Simulations have a separate label. If validation fails use the local findings. Reopening the same preview reads the receipt. Changing language changes the request and requires fresh consent. Switching back to the original language retrieves that language's receipt for the same inputs. Never resend an unresolved call to obtain a translation.

## 0.3.3 field checkpoint

For the historical 0.3.3 checks see the [field qualification guide](https://github.com/KatheJin/StatusMonitor/blob/main/docs/desktop-033.md). Setup opens a welcome page, lets you choose a writable folder on a local fixed drive and shows Windows Installer activity. An in-place upgrade uses the registered folder. Choosing another folder opens the keep-data migration instructions before Setup changes the installation. The desktop data stays in the Windows account. On the completion page, select **Open Status Monitor** and choose **Finish** to launch. Leave the box clear to close Setup without launching. At the same version Setup offers launch or exit. To move, create a backup in Settings and close the app. Select **Open uninstall options…**, leave **Also delete private desktop data** unchecked and confirm uninstall. Reopen Setup, select the destination and verify the history on first launch. If the new install fails, reinstall the previous version or retry the new installer. This per-user package does not provide an elevated machine-wide installation under Program Files. Use a writable private location on C: or D:. Windows protects the system directories.

## Using the desktop workspace

Overview shows the timestamp and measured stage results of the latest recorded test. A fresh workspace labels unmeasured stages explicitly. The fixed navigation and status bar stay visible while the work area scrolls. The first launch starts no test. Diagnostics lets you select a scope, see its destinations and decide whether to run it. The loopback demo sends local ICMP and two local HTTP HEAD requests. Success establishes that the fixtures answered on this computer. Gateway and internet reachability require other observations. History lists this device's twenty most recent runs. Open one to see its conclusion and next check, expand stages or technical evidence, or export the selected report to a new JSON file in a writable local folder through the native Save dialog. Existing files are preserved. Exports can include local addresses and interface information.

Troubleshooting uses the selected report for deterministic findings, local runbooks, offline simulation and optional OpenAI assistance. Independent reference displays explicitly imported observations with their own timestamps. Settings controls display language, key enrollment and report-level sharing. Navigation, language changes, file import, previews and reading an existing report are passive. Keyboard users can tab to controls, press Enter on buttons, and expand details with Space. Narrow windows retain accessible names for icon-only navigation.

| Diagnostic mode | Approved scope |
| --- | --- |
| Loopback demo | Local counters, route and local fixture requests. No WAN measurement. |
| Local gateway | Up to three ICMP echoes to the unique private default gateway, with both HTTP checks on loopback. |
| Default internet path | OS lookup of one.one.one.one and dns.google and up to one HTTPS HEAD per destination. The ordinary gateway step may send up to three echoes. |
| Selected VPN | Read local tunnel candidates, choose an up interface, then authorize. The Windows collector checks the actual destination route and candidate source for each address, binds the socket, and verifies its identity. OS DNS alone cannot prove tunnel use. A missing route, source or peer remains unconfirmed. No fallback to another interface. |
| Local proxy path | Select HTTP CONNECT or SOCKS5H and an explicit numeric port on 127.0.0.1. The proxy resolves the two approved public names. The evidence identifies the local proxy peer and delegation uncertainty. No direct retry. |
| Loopback proxy demo | Compare direct, HTTP and SOCKS5H paths to local fixtures without using a configured external proxy. |

Changing the selected mode, VPN interface, proxy scheme or port clears consent. Each internet, VPN or external proxy run requires fresh consent. Wait for the one-minute cooldown before starting another. Preserve missing DNS, route, socket and clock evidence in exported or translated reports. The app leaves OS networking configuration to the operator.

## Optional integrations

**OpenAI BYOK.** In Settings choose Configure key or Replace key. The native masked field protects the key with Windows current-user DPAPI in the app's Credentials directory. Remove key deletes that credential without deleting past decisions or receipts. A successful save checks local storage only. The first service request requires a separate explicit approval. In Troubleshooting select a completed report and a supported model, preview exact minimized bytes, recipient, budget and estimate, then authorize once. The independent sender re-reads the same report, verifies its ticket and claims its private journal entry before sending. It validates the selected checks and the report against the same input, preserves provenance and uncertainty, and records the result for later review. Select the same report and model, then open its preview to read its saved receipt. Uncertain dispatch is retained without retry. Model failure leaves the local guidance available. OpenAI-compatible and Ollama offer local preview/simulation only. A real model call requires a key, network access and separate cost approval.

The normal UI's offline simulation never reads the key. For isolated acceptance the EXE also supports `--simulate-ai`, with a fixed in-memory HTTP transport in a separate sender process, no key reads and a separate **Simulation** ledger. Records in that ledger are marked simulated and never count as external requests. Same-user software is within the Windows trust boundary.

**Independent node.** Choose Import historical observation to pick the retained pilot directory. Import paired receipts asks for its trial directory and matching policy JSON. Both pickers are native, and imported paths pass through a private parent pipe. Existing Ticket, raw receipt, expiry and time-alignment checks are reused. Historical observations are kept separate from the current Windows run. The historical import action reads existing files. The separate 0.3.2 live workflow requires per-run approval. The 021A command-line selections remain available.

### Connecting a local MCP client

Save one or two completed reports in **Settings → Advanced settings and MCP**. Expand **Client stdio configuration**. Copy the generated Codex TOML into the active local configuration (replace the existing server entry once), or copy the JSON for a compatible stdio host. For a graphical editor use the absolute bundled Python executable, the runtime directory as working directory and four separate arguments without leading or trailing spaces `-I`, `-B`, `-m`, `desktop.mcp`. Do not wrap these in a shell or pass a key, report ID or directory. Recopy the path after moving. Keep the configuration private.

On the same Windows account run the generated PowerShell check. Inspect `$LASTEXITCODE`. Code 0 with `preflight_ok` verifies startup through the SDK import only. Connect the client and request `list_network_runs`. For each of two listed IDs call `read_network_run` with `view` set to `assessment` and then `evidence`. Match aliases within each report only. Compare observer, time, mode, response and missing data before comparing outcomes. An offline test cannot establish public reachability. Revoke one grant and try the previous ID again. Expect `run_unavailable` while a different grant remains, and `sharing_disabled` after full revocation. A remote model client may transmit results externally. Use synthetic reports unless you explicitly authorize disclosure.

If initialization closes early, temporarily add a fifth argument `--diagnose` in the affected client. Collect **only** the prefixed status names and exit code. Never paste paths, environment values, logs, frames or reports. Remove the flag afterward.

| Stage or exit | What to check |
| --- | --- |
| No marker | Check which configuration and local environment actually started the process. Verify the absolute executable, four separate arguments, working directory, client policy, startup timeout and stderr capture. Missing logs alone do not identify a cause. |
| 2 | Check arguments or save a valid sharing scope. Expired and removed reports cannot authorize startup. |
| 3 | Check the packaged runtime and Windows profile. The shell resolves Local AppData for the process token. Setting an environment variable cannot grant another account access. |
| 4 | Activity Guard could not open its objects or maintenance holds the gate. Finish maintenance before reconnecting. |
| 5 | Check for an active write, unavailable history or denied profile access. The server retries transient contention twice and fails closed. Keep file permissions, sandbox and guard intact. |
| 6 | Verify the packaged SDK and runtime files against the distribution. |
| 7 or premature EOF | Use newline-delimited UTF-8 JSON-RPC over pipes, at most 8,192 bytes including the newline. No BOM, headers or prompts. Check for `first_line_received` and `tools_requested`. EOF before input, oversized, incomplete and non-UTF-8 frames have distinct markers. |

The [Codex MCP configuration](https://developers.openai.com/codex/mcp/) and [stdio transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) describe these settings. An SDK session or a raw initialize exchange cannot verify the actual Codex desktop launcher. The packaged SDK client is an alternative. The hosted test harness uses only disposable data and must not run against the installed profile.

**Read-only MCP.** Sharing starts disabled. In Settings select up to eight saved reports, save the sharing scope, and copy the displayed stdio configuration into your MCP client. The shipped interpreter starts the SDK, with a fixed desktop archive. Clients can call `list_network_runs` and `read_network_run` for minimized assessments, evidence or local advice. Each call rechecks the grant. Stop sharing blocks further reads, including from connected clients. Already disclosed results may be retained or forwarded to model services by the client. MCP supplies no command, path input, active test, paid operation or write tool. The main window can be closed while a separately launched stdio client reads an existing grant.

## Website checks and data management in 0.3.2

Use **Diagnostics → Check a website** for a local measurement of a public HTTPS name and optional path. The start button approves one connection. Use **Remote tests** to compare the local measurement with a selected owner-managed node. Add or edit that node in Settings. The cooldown remains sixty seconds; a new approval can start another run without restarting the app. See [self-hosted nodes and fixed SSM deployments](https://github.com/KatheJin/StatusMonitor/blob/main/docs/self-hosted-node.md). The history row and exported report retain both observations, their actual times, missing stages and alignment verdict. Historical imports remain separate. Node settings are private to this PC and excluded from logical backups.

Use **Settings → Data management** for backup, restore, maintenance and removal. Backup and restore close the window after confirmation and reuse the private-store and activity guards. Restoring merges history and revokes sharing. For an installed copy, Maintenance offers keep-data removal by default and explicit deletion with confirmation. The portable copy supports backup and restore and can be removed by deleting its extracted program folder after closing it.

## Data, process ownership and backup

The app uses **StatusMonitor Desktop Alpha** under the current user's Local AppData. It keeps History/network.db (application ID 0x534D4E44, schema version 1), the AI/runs.db dispatch journal, a distinct Simulation ledger, Credentials/openai.dpapi and its WebView profile separate from all 8770/8766, formal monitoring and research storage. Existing 021A archives acquire additive preference and sharing tables; the initial sharing table is empty. Startup retains at most twenty runs and the database's 32 MiB limit. A new test requires 32 MiB free. The approval journal retains up to 256 distinct tickets and fails closed when full. Protected directories and files are created only for this product. The app validates existing ACLs, archive identity and integrity, and preserves unreadable or incompatible archives. An interrupted run is marked on the next start.

## Install, upgrade or remove the desktop app

Choose the setup executable from the approved release and verify its SHA-256. Run StatusMonitor-Setup-x64.exe, choose English, Chinese or Japanese and select an empty folder on a fixed local drive under your control. If another account can change that folder, use the default location in your Windows profile. Setup registers this account's Start menu entries and can add a desktop shortcut. The prerequisites are Windows 11 x64, at least 320 MiB free on the working drives and an existing WebView2 Runtime. An absent runtime stops setup with an explanation. The portable ZIP remains independently usable. These test builds are unsigned. Keep Windows reputation and organization policies enabled.

Desktop 0.3.x releases use a fixed MSI upgrade family, a product identity per version and a recorded Git source revision. Opening the same setup shows that the version is already installed. A higher version can update the existing folder in one MSI transaction. Moving to another drive or folder uses the keep-data steps above. Close the desktop, running checks, sender and MCP sessions first. Windows Installer removes the previous version inside the installation transaction; an interrupted transaction can restore program files and registration. Setup rejects downgrades, unexpected data schema and occupied files. Leave a hot SQLite journal in place and reopen with the compatible version for recovery. Both forms of the app share only the same Windows user's dedicated desktop store.

Open **Status Monitor Maintenance** in Start for backup or restore. On a new profile, launch and close the desktop app once to create its private databases. Select a new local .smbackup file for backup. It is readable JSON containing private evidence. Store it privately. A SHA-256 of the canonical content detects accidental changes. It does not authenticate the backup creator. Restore merges up to 20 reports, the language setting and bounded accounting summaries in a single SQLite transaction. A colliding report with different contents, an unsupported archive or excess capacity stops the entire restore. Existing rows retain their contents. Every restored report is blocked from new AI sends. Restore clears all MCP sharing, including grants made after backup.

| Desktop data | Backup / restore behavior |
| --- | --- |
| Network history and language | Stored as logical records. Restored into the current desktop profile. |
| Continuous monitoring | Excluded. Retain desktop data during maintenance. Restoring a logical backup cannot reconstruct monitoring sessions. |
| Real and simulated AI requests | Export time, origin, state, request count, estimated cost and opaque accounting identity. Restored receipts are read-only. Live tickets, pending/uncertain sends and their full receipts stay in the existing journal. |
| API key | Current-user DPAPI storage stays on the original PC. Configure a fresh key on another PC. |
| Report sharing | Grant lists are excluded. Re-select reports explicitly after restore. |
| WebView cache | Recreated locally on first use. |

If the history database is damaged, close the app and its clients. Keep the entire History directory, including any rollback journal, together in a private recovery location. Leave AI, Simulation and Credentials in place. With the History directory safely preserved, launch and close the compatible application once to create a fresh archive, then restore a verified logical backup. Keep the original directory for recovery of evidence recorded after the backup. A newer schema requires a compatible executable. Do not replace a live request journal with a saved copy.

Use Windows Installed apps or the Start maintenance shortcut for uninstall. **Keep data** is the default. Explicit deletion needs a second confirmation and verifies the fixed private desktop root, owner, allowed top-level directories and redirections. An unresolved real dispatch blocks destructive removal. Keep the data and the accounting record in that case. Exported backups stay where you saved them. The application has no service or startup registration.

### Build and distribution review

Run `python desktop/installer/build.py PORTABLE_OUTPUT NEW_DISTRIBUTION` after the portable build. WiX 3.14.1 is hash-pinned and runs at build time. The offline WinForms launcher embeds one compressed per-user MSI. Windows supplies the installer engine. NSIS and Inno Setup were considered; the selected MSI transaction includes removal of the old version and restoration of its registration. The test-only older product and deferred-failure MSI are created only with an explicit option on Actions and excluded from distribution. The hosted runner exercises normal install, an injected transaction failure after file installation, repair, upgrade, backup, restore and both uninstall choices. The space rejection uses the real volume with an unattainable space requirement. A physical power interruption and a genuinely full disk on a clean standard-user Windows 11 machine remain separate release checks.

The distribution includes source and version metadata, independent SHA-256 values and third-party notices. CPython embeds its runtime license and bundled notices. The pinned Python wheels retain their distribution metadata and available license files. The frontend ships React, React DOM, scheduler and Lucide notices. The Microsoft WebView2 SDK notice accompanies its redistributable assemblies and loader. The Evergreen browser is a prerequisite. WiX build tools are excluded. The separate OONI research notice applies to the research corpus, which is outside the package allowlist. Project-owned code is MIT licensed. The third-party notices archive includes upstream terms and corresponding-source information. The [candidate review](https://github.com/KatheJin/StatusMonitor/blob/main/docs/beta-checklist.md) lists the release steps and acceptance limits.

[Windows Installer rollback](https://learn.microsoft.com/windows/win32/msi/rollback-installation) · [WiX licensing](https://docs.firegiant.com/wix/#source-code-license) · [WebView2 deployment](https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution) · [OONI notice](https://github.com/KatheJin/StatusMonitor/blob/main/demo/public_network/data/NOTICE.md)

A per-user mutex protects a single window. The engine binds a free loopback socket before reporting readiness. The window keeps its WebView2 user-data folder exclusive and handles the browser process exit notification during normal shutdown. Only the trusted window adds its per-launch capability header. Native actions accept a fixed vocabulary. Each sender is an engine descendant. Windows Job Object ownership applies only to the app's child processes. A separate MCP client owns its stdio child. The desktop never claims the development ports.

## Build, evidence and distribution

The Windows workflow builds the locked React application, compiles a per-monitor-DPI-aware WinForms/WebView2 executable and includes the official CPython 3.14.11 embeddable runtime, pinned wheels, fixed PowerShell scripts and local runbooks. The original multi-resolution application mark is generated from desktop/brand.py and compiled into the EXE. The SDK uses the selected Windows stdio bindings. The window itself does not import MCP. The build copies third-party licenses and excludes credentials, private databases, OONI research material and raw experiment archives. The MIT grant and separate third-party notices accompany the package. Evaluation builds are available for 30 days from CI.

Build using the versions in the workflow. In web run `npm ci`, `npm run typecheck` and `npx --no-install vite build --config vite.desktop.mjs`. At the repository root run `python desktop/build.py NEW_OUTPUT_DIRECTORY`. The output contains the portable folder, ZIP, SHA-256 and build report. A rebuild may differ byte-for-byte due to ZIP and compiler timestamps.

The isolated Windows job opens the extracted native EXE under a restricted application PATH and drives it with Windows UI Automation. PrintWindow captures real window contents. A second browser test exercises the packaged engine after the window closes. An independent development 8770 instance has disposable history. Measurements include automation startup, WebView2 subprocesses and shared-page double counting; CPU seconds are cumulative. The screenshot artifact includes first launch, overview, loopback results, history, troubleshooting with a simulated receipt, independent reference, settings and the compact window. The installation transaction job also captures the installed overview, remote tests, Settings and the setup wizard. The 021A merge build used 16.3 MiB compressed, 36.5 MiB extracted, 12.7 s to controls, 2.4 s to reopen and 400.9/435.7 MiB aggregate working set. Compare the new acceptance.json and build.json from the same merge. Real VPN/proxy paths, live V3 with monitoring and retrieved guidance together, clean physically offline Windows 11 and moving between monitors with different DPI still require operator acceptance. The runner has developer tools and connectivity.

[021A baseline](https://github.com/KatheJin/StatusMonitor/actions/runs/48340243681) · [Desktop build](https://github.com/KatheJin/StatusMonitor/blob/main/.github/workflows/desktop.yml) · [Product AI contract](https://github.com/KatheJin/StatusMonitor/blob/main/docs/network-product-ai.md) · [Diagnostic rules and read-only MCP](https://github.com/KatheJin/StatusMonitor/blob/main/docs/active-network-diagnostics.md) · [Reference protocol](https://github.com/KatheJin/StatusMonitor/blob/main/docs/remote-observer.md)

## Candidate · Review and share a saved monitoring selection

Open a closed multi-target session in History. Use one session, all days and all hours, then select an interval and choose **Check selected evidence**. The panel covers the gateway and two reference roles. A timeout is a valid observation. Missing slots and unavailable measurements have separate counts. Incident buttons show scheduled slots. Summary-only retention can exclude edge minutes. A missing pair does not establish normal service.

**Share this selection with local MCP** is optional and off by default. Choose roles, finest interval, fields and expiry. Minute access uses only complete session-aligned blocks. One-second access can include incident times. Check the preview's UTC bounds, temporary alias, allowed fields and expiry before confirming. Repeat for another window only if intended. Check or revoke all history windows from Settings under **Monitoring history · Local MCP**. Clearing history or restoring a backup invalidates these grants. An unrelated recording can continue. If the archive is busy, try again later. Preview again if the selected evidence changed, was removed or the database was replaced. Grants from the earlier whole-file prototype require a new preview. No service runs by default.

### Connect a local history client

In Report history, select a closed session and a range. A new form selects only the gateway, 60-second blocks and five minutes. For exact shared rounds, select the gateway and both references and choose one second. Enable latency only if needed. Allow comparison separately for each participating range. Preview starts the expiry clock. Confirm within 90 seconds or cancel the preview. Cancel leaves existing grants alone.

1. After confirming, open Settings → Monitoring history · Local MCP. Check the grant and its timestamps. This view does not inspect external client connections.
2. Copy either the Codex TOML table `[mcp_servers.status-monitor-history]` or the JSON entry `mcpServers["status-monitor-history"]`. Use the local client's stdio settings under the same Windows user. Replace a previous entry of the same name. Copy again after moving the app. Copying does not register, launch or grant access to a client.
3. Reconnect, run `list_sessions` and use only a returned alias. The bundled interpreter receives the separate arguments `-I`, `-B`, `-m`, `desktop.mcp` and `--history`. One-time reports use a different grant, server and tool list. Keep `--check` and `--diagnose` exclusive to that report interface.
4. Revoke all monitoring history access in Settings when finished. Verify the next read is denied, then disconnect and remove the entry if no longer needed. Any local client that can launch the service under the same Windows account may read a granted range. It can retain or forward results to a model. Revocation cannot recall delivered data. Same-user file access is outside this protocol boundary.

If a client reports only a generic startup error, check the path and grants first. With initialized storage and no active grant, `sharing_disabled` (exit 2) precedes the handshake. Grant and reconnect. For `history_unavailable` (exit 5), check that Report history can open the archive, finish any maintenance and retry. Do not change access permissions. Monitoring and analysis work offline with sharing disabled and no model key.

The list reports shared bounds in Unix seconds. Queries use integer seconds from the visible start, including the left edge and excluding the right. Summary accepts up to one day. History pages scan up to 480 seconds and incident pages up to 900. Add `scanned[0]` to each page-relative detail offset. Pass `next` as `cursor` with unchanged arguments to the same process until absent. Check for gaps and overlaps across all pages. A final continuation can still have `complete=false`. Narrow a truncated interval before interpreting events. A minute summary alone does not establish individual rounds in the shared view. For baselines use previously granted, comparable windows and hours on full UTC dates preceding the focus date. No tool accepts a path, command, address or database query.

### Compare saved hours and review an incident

From the same selection, open **Compare with previous days**. Choose a role, local time or UTC, 7 or 30 days, the target hour and a different control hour. Use **Select matching sessions** to check the newest 32 eligible candidates, or choose individual sessions. The picker marks different settings, overlapping sessions and records outside the chosen hours. Review the selection before calculating. These controls never grant MCP access. The selection's start date and later dates are excluded. Switch between median, P95, valid observations per planned slot, monitored time per hour and no reply. **Review** in the table reopens the contributing session and hour. Check monitored seconds as well as coverage. A minute of observations can cover all its planned slots while leaving most of the hour unobserved.

Select **No reply rate** to see ICMP timeouts plus unreachable results divided by valid observations. A trend needs at least 30 monitored minutes and 80% valid scheduled observations. All valid observations can be unanswered (100%). A thin bar at zero means no missed replies among valid observations. The dash means no record, × means no valid observations and ? means insufficient evidence. A one-minute segment with 30 unanswered attempts keeps its 30/30 count in the table. Missing and unavailable slots stay separate. Choosing **Review** in the main comparison selects the source session in the history picker and shows the reviewed subrange in local time. The optional second panel keeps its own selection. ICMP silence cannot determine application loss or outage duration.

Latency needs at least three replies accounting for half or more of valid observations as well. The cards, daily differences and typical level describe latency. **Partial coverage** can bias any result. For example, a slow first 20 minutes can dominate a 30-minute sample while the full hour has a normal median. Check observed duration and the gap before interpreting a rise. If a query fails, no last-known value is shown. Check access or try a narrower selection later.

Local and UTC comparisons end before the selected start date in their respective calendars. In Japan, 19:00 corresponds to 10:00 UTC on the same date and 00:00 to 15:00 UTC on the previous date. Compare absolute intervals and overlapping dates only. The read-only MCP baseline uses UTC.

The table retains shorter segments with a reason for exclusion. Check time gaps and missing scheduled slots separately. A missing latency bar can reflect many non-replies. A typical level needs three qualifying target dates. A daily rise of 20 ms or more is a descriptive flag. Repetition alone cannot establish periodicity, cause or responsibility. For **Another session**, choose an earlier matching session. Explicit side-by-side mode permits a different path or later session without a historical difference.

In **Review incidents**, choose a scheduled event to open the timeline or compare before, during and after. Adjust the margin and check for clipping. Triple peaks require aligned samples of at least 150 ms. A dash means the evidence is unavailable. A summary can retain timed non-replies after individual RTT observations expire.

Allow comparisons separately for each shared window, including the focus. The history tools use UTC. Include latency statistics on every window for a daily baseline. See [offline checks and limits](task-026bcd.md) before assessing an isolated candidate.
