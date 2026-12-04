# PaperDesk Mobile Reading (Opt-in, Local-First, Read-Only)

PaperDesk supports optional, local-first mobile reading via QR code or a manual one-time pairing code so you can read paper summaries and PDFs in a mobile browser or home-screen web shortcut while keeping the desktop administrative server strictly loopback-only.

> **Important:** Mobile reading is a **mobile browser / home-screen web experience**, not an App Store or Play Store native app. It is **OFF by default** and never exposes your desktop server or outbound user paper data.

## Security Boundary

- **Desktop admin server stays strictly loopback-only (`127.0.0.1`)**: It is never rebound to `0.0.0.0` or a LAN interface. Its CSRF token (`X-PaperDesk-Token`), AI chat, note/summary editing, configuration, filesystem paths, inbox ingestion, and task management are **never** exposed to mobile clients.
- **Separate origin & narrowly scoped read-only listener**: Mobile reading runs on a dedicated listener/origin serving only read-only library metadata, paper summaries, extracted summary figures, covers, and PDF streams (`/m/api/library`, `/m/api/papers/<id>`, `/m/pdf/<id>`, `/m/cover/<id>`, `/figures/...`).
- **Local QR generation & zero query secrets**: QR codes are rendered locally as SVG with zero third-party QR services. Pairing codes are placed only in the URL fragment (`#c=...`), which is never sent over HTTP, never written to server logs, and never leaked in `Referer` headers (`Referrer-Policy: no-referrer`). The mobile page immediately scrubs the fragment before submitting the claim via `POST`.
- **Short-lived, single-use pairing with explicit PC approval**:
  1. Enable Mobile Reading from the desktop sidebar (`모바일 읽기 (QR)`).
  2. Generate a short-lived (2-minute) single-use QR code + 8-character alternative pairing code (`XXXX-XXXX`).
  3. Scan the QR code or open `/pair` and type the alternative pairing code manually.
  4. Verify the 6-digit confirmation code shown on both screens and explicitly click **연결 승인 (Approve)** on the PC.
  5. Only after PC approval is a per-device `HttpOnly; SameSite=Strict` (`Secure` on HTTPS) session cookie issued with an explicit expiry (1h / 8h / 24h).
- **Instant revocation & session isolation**: Each paired device has an isolated session that can be individually or globally revoked from the PC at any time, or logged out from the mobile device. Stopping Mobile Reading shuts down the separate listener and invalidates active pairings and sessions.

## Transport & TLS Prerequisites (HTTPS Only for Network Data)

PaperDesk **blocks plaintext HTTP on non-loopback network addresses** and **never instructs users to click through or bypass browser certificate warnings**.

Choose one of the two trustworthy encrypted paths when accessing from a phone:

### Option A (Recommended): Loopback-Only + Local Trusted HTTPS Proxy over Private Tailnet

Keep PaperDesk's mobile listener bound strictly to `127.0.0.1` (default port `8766`) and front it with a private encrypted tailnet HTTPS proxy that provides automatically trusted TLS certificates:

1. **Prerequisite**: Both your PC and phone are signed into the same private Tailscale tailnet with HTTPS enabled in your tailnet settings.
2. In your own terminal (PaperDesk does not provision tunnels or modify firewall/router settings automatically), map your tailnet HTTPS endpoint to the loopback mobile listener:
   ```text
   tailscale serve --https=443 http://127.0.0.1:8766
   ```
3. In PaperDesk Desktop → **모바일 읽기 (QR)**:
   - Transport mode: **루프백 전용 (Loopback-only)**
   - Local HTTPS Proxy Public URL: `https://<your-pc>.<your-tailnet>.ts.net`
   - Port: `8766`
   - Click **모바일 읽기 시작**, generate a QR/pairing code, and approve your phone on PC.

### Option B: Direct HTTPS with Device-Trusted TLS Certificate

If you want to bind the mobile listener directly to a private interface IP (e.g., Tailscale IP or private LAN IP):

1. **Prerequisite**: Obtain a TLS certificate and private key whose issuing CA is **already trusted by your mobile device** (so the browser shows zero certificate warnings):
   - A `tailscale cert <your-pc>.<your-tailnet>.ts.net` certificate (trusted automatically by mobile browsers), **or**
   - A locally issued CA certificate (e.g., created with `mkcert`) where you have explicitly installed and enabled trust for your local root CA profile on your phone (iOS: install profile + Settings → General → About → Certificate Trust Settings; Android: Settings → Security → Encryption & credentials → Install a certificate → CA certificate).
2. In PaperDesk Desktop → **모바일 읽기 (QR)**:
   - Transport mode: **직접 HTTPS**
   - Bind Host, HTTPS Port, `tlsCertPath`, and `tlsKeyPath`
   - Click **모바일 읽기 시작**.

### Safe Fallback (No Device Trust / No HTTPS Available)

If you do not have a trusted HTTPS certificate or private tailnet HTTPS proxy set up yet:
- Keep Mobile Reading in **Loopback-only (`127.0.0.1`)** mode (no LAN exposure; useful for local preview or USB port forwarding such as `adb reverse`), **or**
- Leave Mobile Reading **OFF** (the default) and read on Desktop PaperDesk.
- **Never** bypass TLS certificate warnings in a mobile browser.

## Home-Screen Web Shortcut (Not an App Store App)

Once paired in your mobile browser:
- **iOS Safari**: Tap **Share** → **Add to Home Screen**.
- **Android Chrome**: Tap **Menu (⋮)** → **Add to Home screen** / **Install app**.

This opens the mobile web view in standalone browser framing without claiming to be a native App Store / Play Store application. Authenticated paper content is served with `Cache-Control: no-store` so revocation and session expiry take effect immediately.
