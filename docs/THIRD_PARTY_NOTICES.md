# Third-Party Notices / 제3자 오픈소스 고지

PaperDesk itself is licensed under the **MIT License** (see `LICENSE`).

PaperDesk bundles only the unmodified client-side web libraries under `web/vendor/` (so the PDF viewer and math renderer work offline on `127.0.0.1`) and, in Windows binary releases (`PaperDesk-<version>-win-x64.zip`), the native Win32/WebView2 launcher (`PaperDesk.exe`). No external executable binaries (such as Poppler, AI CLIs, or the optional local PDF extractor) are bundled in PaperDesk releases.

Version provenance for vendored web libraries is also recorded in `web/vendor/VERSIONS.md`.

---

## 1. pdfjs-dist (`6.5.438`)
- **License**: Apache License 2.0
- **Bundled path**: `web/vendor/pdfjs/`
- **Verbatim license**: `web/vendor/pdfjs/LICENSE`
- **Included subcomponent notices**:
  - **CMap data** (`web/vendor/pdfjs/cmaps/`): BSD-3-Clause (Adobe Systems Incorporated) — `web/vendor/pdfjs/cmaps/LICENSE`
  - **ICC profile** (`web/vendor/pdfjs/iccs/`): CC0 1.0 Universal — `web/vendor/pdfjs/iccs/LICENSE`
  - **Foxit standard fonts** (`web/vendor/pdfjs/standard_fonts/Foxit*.pfb`): BSD-3-Clause (PDFium Authors) — `web/vendor/pdfjs/standard_fonts/LICENSE_FOXIT`
  - **Liberation Sans fonts** (`web/vendor/pdfjs/standard_fonts/LiberationSans-*.ttf`): GNU General Public License v2 with Font Exception (Red Hat, Inc.) — `web/vendor/pdfjs/standard_fonts/LICENSE_LIBERATION` *(the Font Exception permits bundling/embedding the font without imposing GPL on the enclosing application)*
  - **WASM decoders & helpers** (`web/vendor/pdfjs/wasm/`):
    - JBIG2 (`jbig2.wasm`, `jbig2_nowasm_fallback.js`): BSD-3-Clause / Apache-2.0 — `web/vendor/pdfjs/wasm/LICENSE_JBIG2`, `web/vendor/pdfjs/wasm/LICENSE_PDFJS_JBIG2`
    - OpenJPEG (`openjpeg.wasm`, `openjpeg_nowasm_fallback.js`): BSD-2-Clause / BSD-3-Clause — `web/vendor/pdfjs/wasm/LICENSE_OPENJPEG`, `web/vendor/pdfjs/wasm/LICENSE_PDFJS_OPENJPEG`
    - QCMS (`qcms_bg.wasm`): MIT — `web/vendor/pdfjs/wasm/LICENSE_QCMS`, `web/vendor/pdfjs/wasm/LICENSE_PDFJS_QCMS`
    - QuickJS (`quickjs-eval.wasm`, `quickjs-eval.js`): MIT — `web/vendor/pdfjs/wasm/LICENSE_QUICKJS`, `web/vendor/pdfjs/wasm/LICENSE_PDFJS_QUICKJS`

---

## 2. KaTeX (`0.19.1`)
- **License**: MIT License (Khan Academy and other contributors)
- **Bundled path**: `web/vendor/katex/` (including `web/vendor/katex/fonts/`)
- **Verbatim license**: `web/vendor/katex/LICENSE`

---

## 3. Native Windows Desktop Host (`PaperDesk.exe`) — WebView2 SDK & Rust Crates

When distributed as the compiled Windows public release (`PaperDesk-<version>-win-x64.zip`), `PaperDesk.exe` is an app-owned native Win32 + WebView2 desktop host compiled in Rust (MIT-licensed source in `desktop-host/`, requiring no .NET Framework runtime). It relies on the end user's OS-installed Evergreen Microsoft Edge WebView2 Runtime (falling back cleanly to Edge/Chrome `--app` or the default browser if absent) and statically links the following components (verified from `desktop-host/Cargo.lock`):

- **Microsoft Edge WebView2 SDK (`WebView2LoaderStatic.lib`, via `webview2-com-sys 0.39.1`)**:
  - **License**: Microsoft WebView2 SDK License (proprietary redistributable loader license permitting redistribution of `WebView2LoaderStatic.lib` with applications; the Evergreen WebView2 Runtime itself is not bundled).
- **Permissive Rust Crates statically linked into `PaperDesk.exe` (runtime dependencies)**:
  - `webview2-com` (`0.39.1`), `webview2-com-sys` (`0.39.1`), `zmij` (`1.0.23`): MIT
  - `windows` (`0.62.2`), `windows-core` (`0.62.2`), `windows-collections` (`0.3.2`), `windows-future` (`0.3.2`), `windows-link` (`0.2.1`), `windows-numerics` (`0.3.1`), `windows-result` (`0.4.1`), `windows-strings` (`0.5.1`), `windows-threading` (`0.2.1`): MIT OR Apache-2.0
  - `serde` (`1.0.229`), `serde_core` (`1.0.229`), `serde_json` (`1.0.154`), `itoa` (`1.0.18`), `thiserror` (`2.0.21`), `stable_deref_trait` (`1.2.1`): MIT OR Apache-2.0
  - `memchr` (`2.8.3`): Unlicense OR MIT
  - `url` (`2.5.8`), `form_urlencoded` (`1.2.2`), `percent-encoding` (`2.3.2`), `idna` (`1.1.0`), `idna_adapter` (`1.2.2`), `smallvec` (`1.16.4`), `utf8_iter` (`1.1.0`), `utf_types` (`1.0.0`): MIT OR Apache-2.0
  - `icu_collections`, `icu_locale_core`, `icu_normalizer`, `icu_normalizer_data`, `icu_properties`, `icu_properties_data`, `icu_provider` (`2.4.0`), `litemap` (`0.8.3`), `potential_utf` (`0.1.6`), `tinystr` (`0.8.5`), `writeable` (`0.6.4`), `yoke` (`0.8.4`), `zerofrom` (`0.1.8`), `zerotrie` (`0.2.5`), `zerovec` (`0.11.9`): Unicode-3.0
- **Build-time / proc-macro Rust Crates (not linked into runtime binary)**:
  - `winresource` (`0.1.34`), `webview2-com-macros` (`0.8.1`), `synstructure` (`0.14.0`): MIT
  - `displaydoc` (`0.2.7`), `proc-macro2` (`1.0.107`), `quote` (`1.0.47`), `serde_derive` (`1.0.229`), `syn` (`2.0.119`, `3.0.9`), `thiserror-impl` (`2.0.21`), `version_check` (`0.9.5`), `windows-implement` (`0.60.2`), `windows-interface` (`0.59.3`): MIT OR Apache-2.0
  - `unicode-ident` (`1.0.27`): (MIT OR Apache-2.0) AND Unicode-3.0
  - `yoke-derive` (`0.8.4`), `zerofrom-derive` (`0.1.8`), `zerovec-derive` (`0.11.7`): Unicode-3.0

---

## 4. Optional External Components (NOT Bundled in Releases)

PaperDesk release archives (`tools/release_manifest.json` and `tools/lab_dist_manifest.json`) explicitly exclude `extractor/` and all external binaries (`FORBIDDEN_SEGMENTS` in `tools/build_release.py` and `tools/build_lab_dist.py`). If a user chooses to install the optional local PDF figure/table/formula extractor separately in their own Python environment, PaperDesk invokes it strictly as an external subprocess. That optional external stack carries its own licenses:

- **PyMuPDF (`pymupdf`) / `pymupdf4llm` / `pymupdf_layout`**: Dual-licensed under **GNU Affero General Public License v3.0 (AGPL-3.0)** or an **Artifex Commercial License**. Not bundled with PaperDesk; users who install it separately are responsible for complying with its license terms.
- **MinerU (`mineru`)**: Licensed under the **MinerU Open Source License** (`LicenseRef-MinerU-Open-Source-License`, Apache-2.0 with additional terms). Supporting libraries include `mineru-llama-cpp` (MIT), `mineru-magika` / `mineru_vl_utils` / `onnx` (Apache-2.0), `onnxruntime` / `onnxruntime-directml` (MIT), `pypdf` (BSD-3-Clause), and `pypdfium2` (BSD-3-Clause / Apache-2.0). Not bundled with PaperDesk.
- **Poppler / AI CLIs / OpenBot**: Optional external tools installed and licensed independently by the user; never bundled in PaperDesk releases.

---

## 5. Runtime Requirements & Notices

- **Python Runtime (`3.12.x`)**: PaperDesk's backend (`server.py` / `runtime/paperdesk-runtime.pyz`) uses Python 3.12 standard library modules only (zero third-party `pip` packages) and requires a matching user-supplied Python 3.12 runtime on Windows.
- **.NET Runtime Notice**: The packaged native Windows desktop host (`PaperDesk.exe`) is pure Win32 + WebView2 COM in Rust and does **not** require .NET Framework or .NET SDK.
