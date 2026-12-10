# Status Monitor Desktop 0.3.2 Beta candidate

Status Monitor helps you investigate a slow or failing connection on Windows. It records what answered on each selected path and offers a next check. The first launch is quiet. Local history, explanations and troubleshooting guides work offline.

**Windows 11 x64.** The app uses Windows PowerShell, .NET Framework and WebView2 Evergreen. Allow at least 320 MiB free on the install, temporary and local data drives. The downloads are unsigned. If Windows or your organization blocks the file, keep the protection enabled and contact your administrator.

**Choose one download under Assets.**

- **StatusMonitor-Setup-x64.exe** installs for your Windows account. Start the app from the Start menu. Keep the setup for repair.
- **StatusMonitor-Portable-x64.zip** extracts once. Open StatusMonitor.exe and keep its folders together.
- **SHA256SUMS.txt** lists the checksums. **Third-Party-Notices.zip** provides the third-party terms and inventories. **build-source.json** identifies the exact build and source commit.

By downloading and using the Windows distribution, you agree to the conditions for the Microsoft Distributable Code in CPython's Windows binary. Those conditions, and each component's other applicable terms, accompany both editions. [Third-party terms](../THIRD-PARTY-NOTICES.md)

Choose **Diagnostics → Loopback demo → Start test** to try it offline. Open **History** to review a saved report, export it to a new local JSON file or read the next suggested check. Loopback measurements cover this computer. Checking the internet requires a separate choice and approval.

The installer supports repair, upgrade from 0.3.1 and uninstall with data retention by default. Close the app and any connected MCP client before maintenance. Use **Status Monitor Maintenance** for backups and restores. Backups and exports can contain private network details. Restoring clears sharing grants and keeps restored reports read-only for AI requests.

**Beta limits.** The Windows Server runner exercises the packaged application and Windows Installer with loopback traffic. Real VPN routing, an operator's proxy, paid OpenAI requests and a paired Windows–EC2 observation have separate field-acceptance requirements. A saved observation can narrow the area to investigate. It cannot establish root cause on its own. The [desktop guide](windows-desktop.md) covers missing measurements, optional features and recovery.

**New in 0.3.2.** Test an approved HTTPS site, compare a user-managed SSH or guarded SSM node, and revisit each measurement in History. Settings includes backup, restore and maintenance. Repeated public tests require fresh approval and a one-minute interval. Windows uses a new indigo identity. [Remote node setup](self-hosted-node.md) · [Qualification and field limits](desktop-032.md)
