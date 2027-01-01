# <img src="docs/images/desktop/mark.png" width="32" height="32" alt=""> Status Monitor

English · [简体中文](README.zh-CN.md) · [日本語](README.ja-JP.md)

**Find out what happened during a dropped call, a lag spike or a slow evening.** Record the router and two internet destinations side by side. Revisit the exact time of a problem, see what still worked and export the observations. The Windows app works on its own. You can also let an external AI investigate the windows you choose.

**Version guide** · This branch previews **0.5.0**. Direct Codex connection, the one-minute shortcut and the screens below belong to the candidate. The public download still provides **0.4.2 Public Beta 2**.

![Candidate timeline with two matching gaps in replies while the router continues to respond](docs/images/desktop/050-review-en-US.png)

*Rendered from the candidate UI with synthetic data and a simulated connection. Each internet destination missed 10 of 30 checks, in the same ten rounds. The router answered all 60. The slowest successful internet reply took only 12 ms. Looking at delay alone would miss the problem.*

## Download for Windows 11 x64

**[0.4.2 Public Beta 2](https://github.com/KatheJin/StatusMonitor/releases/tag/v0.4.2-beta.2)** · Unsigned · English, 日本語, 简体中文

| | Installer · recommended | Portable |
| --- | --- | --- |
| English | **[Download installer (.exe)](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/StatusMonitor-Setup-x64.exe)** | [Download ZIP](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/StatusMonitor-Portable-x64.zip) |
| 日本語 | **[インストーラーをダウンロード](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/StatusMonitor-Setup-x64.exe)** | [ポータブル版をダウンロード](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/StatusMonitor-Portable-x64.zip) |
| 简体中文 | **[下载安装程序](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/StatusMonitor-Setup-x64.exe)** | [下载便携版](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/StatusMonitor-Portable-x64.zip) |

[SHA-256 checksums](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/SHA256SUMS.txt) · [Build details](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/build-source.json) · [Third-party notices](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/Third-Party-Notices.zip) · [Previous beta](https://github.com/KatheJin/StatusMonitor/releases/tag/v0.3.6-beta.1)

Check the SHA-256 of your download before opening it. Both packages are unsigned. Keep Windows protections enabled and stop if the hash differs or Windows blocks the app. Both editions need the WebView2 Evergreen Runtime. The desktop app includes Python and runs without Docker, a database server or an API key.

Run Setup as your normal Windows user, or extract the **entire ZIP** into a new folder and open `StatusMonitor.exe`. Both use the same local history for that Windows user. Export important sessions before upgrading, close the desktop and its readers, and keep the installed location for an in-place upgrade. The built-in logical backup excludes monitoring sessions. [Windows guide and recovery](docs/windows-desktop.md)

## A first investigation in 0.5.0

| Your question | Start here | Read the result |
| --- | --- | --- |
| Is my network responding now? | **Check network for 1 minute** | Compare replies, coverage and delay across all three lanes. The check stops automatically. |
| Why did a call freeze? | **Start continuous monitoring** before the call. Minimize the app. | In **Report history**, select the session. Click the event or drag over the timeline. Compare the same rounds before and after it. |
| Is this worse every evening? | Record several evenings and quieter periods on the same network. | Compare like destinations and hours. Check missing time before generalizing. |
| Is only one site affected? | **Quick checks** → website symptom | Look at name resolution, connection setup and the website response separately. |

**Try an offline demo** keeps the exercise on this PC. A real standard check sends probes to your router and two public destinations (1.1.1.1 and 8.8.8.8). Use only where permitted. Closing the desktop stops its monitoring. Export an HTML report with charts, a summary CSV, or retained individual readings for a selection of up to one hour. Times in the UI are local. Exports use UTC.

## Ask Codex, optionally

1. Open the intended copy and choose **Connect AI**. The app saves the existing configuration and manages its own local MCP entry. Open a new Codex chat after a change.
2. For a completed session choose **Report history → Ask AI to analyze**. Review the selection and access time first. Access can last up to 24 hours. With Codex connected this action can start analysis using your subscription allowance. Custom sharing lets you limit the fields and time range.
3. For a fresh check, approve the request locally, or allow **one** check to start within five minutes and minimize the app. Use **Stop sharing** to withdraw history access. Stop monitoring separately to end a live check. Disconnecting removes the managed entry.

> “During yesterday evening’s call, did both destinations stop responding at the same time? What did the router do?”

> “Check my network for one minute and compare it with the shared recording. What is still uncertain?”

![Candidate settings for the registered copy, active connection and one-time permission](docs/images/desktop/050-settings.png)

*Illustrative connection state in the built UI. Configuration, a connected client, permission to read history and a completed answer are separate states.*

The **Model Context Protocol (MCP)** server runs locally over standard input and output. Codex chooses tools and writes the answer. Status Monitor checks permissions, performs measurements and computes the statistics. The external model and its subscription are supplied by the client. Other compatible clients can use the advanced setup. Individual third-party applications may handle approval and reload differently.

## Architecture

```mermaid
flowchart LR
  U["Windows user"] --> W["WinForms + WebView2<br/>React and TypeScript"]
  W -->|local commands| E["Python desktop engine"]
  E -->|scheduled observations| D[("Per-user SQLite")]
  D --> R["Window statistics and matched rounds"]
  R -->|private loopback API| W
  U -->|questions| C["External agent<br/>e.g. Codex"]
  C <-->|MCP over stdio| M["Local tool server"]
  M -->|recheck grants and window| R
  M <-->|authenticated named pipe| E
  E -->|user-approved test| T["Router and reference destinations"]
```

The app installs no service or startup task. A **separate HTTP monitoring stack** uses FastAPI, a scheduled worker, PostgreSQL, Prometheus and Grafana. Its optional anomaly experiments remain separate from desktop diagnosis. [Server setup, API and operations](SERVER.md) · [Controlled study](docs/ml-controlled-study.md) · [Server runbook](docs/windows-runtime.md)

## Data boundaries and limits

- **History** stays on the PC by default. The usual retention windows are six hours for ordinary detailed readings, seven days for incident detail and thirty days for minute summaries. Storage pressure can shorten them. Sharing does not extend retention.
- **Coverage** counts usable outcomes, including timeouts. Unrecorded or unavailable measurements remain unknown. Minute totals cannot prove which rounds matched. An unanswered probe does not establish a website outage, an application failure or a provider fault. A quiet minute cannot establish lasting improvement.
- **Sharing** allows same-user clients to read the selected evidence. An external client may send it to its provider or keep a copy. Revocation blocks future reads. It cannot recall prior answers. Check destinations and timestamps before sharing exports. [Permissions and troubleshooting](docs/windows-desktop.md)
- **Other options** include local guidance for individual reports, a separately approved request with your own provider key and a separately configured [remote observation node](docs/self-hosted-node.md). Core monitoring requires none of them.

## Develop and verify

Use Python 3.12 in a fresh virtual environment and Node.js 24 for source work. Run from the repository root. The focused tests use disposable records.

```shell
python -m pip install -r requirements-dev.txt
python -m pytest -q tests/test_assistant.py tests/test_assistant_evidence.py tests/test_assistant_background.py tests/test_quality_review.py
npm ci --prefix web
npm --prefix web run typecheck
npm --prefix web test
```

The [desktop workflow](.github/workflows/desktop.yml) builds the x64 application with embedded Python, compiles the native launcher and wraps the MSI in an offline installer. Hosted Windows machines exercise standard-user installation and recovery. [Monitoring design](docs/task-025.md) · [Evidence and comparison](docs/task-026bcd.md) · [Test workflows](.github/workflows/test.yml)

Future work includes broader client compatibility checks, more long-session performance measurements and a reviewed signing and distribution process. [Report an issue](https://github.com/KatheJin/StatusMonitor/issues/new) with the version, language and reproduction steps. Remove personal paths, addresses, tokens and private history first.

[MIT license](LICENSE) · [Third-party notices](THIRD-PARTY-NOTICES.md)
