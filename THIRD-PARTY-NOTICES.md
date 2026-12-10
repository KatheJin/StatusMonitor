# Status Monitor Desktop third-party notices

The MIT license in LICENSE covers the project's own code, original application mark, and original documentation and runbook text. Other copyright holders retain their rights. Keep the original notices with redistributed copies. References in the runbooks identify their authors and sources.

| Shipped component | Terms and accompanying material |
| --- | --- |
| CPython 3.14.11 Windows x64 embeddable distribution | See runtime/LICENSE.txt for the Python license, bundled library notices and additional Windows binary conditions. The package includes SQLite, OpenSSL, libffi, libtommath, compressed standard library and Microsoft runtime DLLs. |
| Microsoft Distributable Code in the Windows Python build | By using or further distributing that code you agree to the additional Windows binary conditions in runtime/LICENSE.txt. Preserve Microsoft notices, use the code only on Microsoft platforms, refrain from suggesting Microsoft endorsement, and never distribute it in malicious, deceptive or unlawful programs. Pass these terms on to distributors and end users. |
| Microsoft.Web.WebView2 1.0.3537.50 | Core and WinForms assemblies and the x64 loader from the hash-verified SDK. The complete Microsoft copyright, three redistribution conditions and disclaimer are in notices/WebView2.txt. The Evergreen browser and .NET Framework are system prerequisites. |
| React, React DOM and scheduler | MIT. Exact npm versions and license files are in the notices archive. |
| Lucide React icons | ISC and MIT notices for Lucide and Feather-derived work accompany the package in notices/lucide-react.txt. The application mark is generated from desktop/brand.py. Windows supplies the display fonts. |
| Python libraries, including the read-only MCP SDK | The archive includes wheel-files.json with exact versions, declared licenses, classifiers, paths and source links. Each wheel's original notices remain under runtime/site/*.dist-info. pywin32 supplies only the selected Windows bindings. |
| certifi 2026.7.22 | Its Python files and Mozilla-derived CA bundle are supplied in source form, unmodified, in runtime/site/certifi with its MPL-2.0 notice. Recipients may obtain the corresponding complete source distribution from the exact-version index. [Source](https://pypi.org/project/certifi/2026.7.22/#files) · [MPL-2.0](https://www.mozilla.org/MPL/2.0/) |
| cryptography, pydantic-core, rpds-py, cffi and other native extensions | Preserve the upstream binary and its notices. The cryptography wheel includes a separate OpenSSL build. The accompanying native-components.zip inventories the exact source distributions, upstream Cargo lockfiles and corresponding crate license texts, including workspace notices. It includes the licenses of the OpenSSL versions reported by both shipped implementations. Some entries cover build-only, test or non-Windows targets. |
| WiX 3.14.1, compiler, Node, npm, Vite and test tools | Used to produce or test the distribution. The build does not redistribute their toolchains. Windows Installer services the resulting MSI. |

The release's Third-Party-Notices.zip collects the full texts, wheel and frontend inventories and CPython notices for offline reading. The per-file SHA256SUMS.txt inside the portable folder enumerates the shipped code, binaries and assets. The separate sums beside the downloads identify the release files. Preserve notices supplied within packages, including any NOTICE and additional license files for bundled components.

The research corpus follows its [separate OONI data notice](https://github.com/KatheJin/StatusMonitor/blob/main/demo/public_network/data/NOTICE.md). The desktop build takes its local knowledge from the curated knowledge directory. OONI measurements, frozen experimental inputs and private user histories are outside the distribution.

[Python Windows binary terms](https://github.com/python/cpython/blob/v3.14.11/PC/crtlicense.txt) · [Microsoft redistribution terms](https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files) · [WebView2 deployment](https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution)
