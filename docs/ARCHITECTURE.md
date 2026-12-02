# paiv — architecture and measured constraints

**English** · [Español](ARCHITECTURE.es.md) · [README](../README.md) · [README en español](../README.es.md)

Status: implemented and tested on Linux X11. The Windows bundle is built and
smoke-tested in GitHub Actions and exercised under Wine; Wayland paths are
written and partially unit-tested but were not executed on this machine.

paiv is a local, tray-first AI screen assistant. It keeps no saved history and
talks only to Ollama on `127.0.0.1`.

---

## 1. Verified environment

| Item | Measured value |
|---|---|
| OS | Linux Mint 22.3 (Ubuntu 24.04 base), X11 (`DISPLAY=:0`) |
| RAM / CPU | 14 GB, 16 threads, AMD Radeon 680M iGPU |
| Python (system) | 3.12.3; PySide6 6.12.1, mss 10.2.0, Pillow 13.0.0, pynput 1.8.2 |
| Ollama | 0.34.2 at `http://127.0.0.1:11434`, CPU inference |
| Models used for verification | `qwen3-vl:4b-instruct`, `qwen3-vl:2b-instruct` |

PySide6 has no wheels for Python 3.15, and the Homebrew 3.15 interpreter here is
PEP 668 externally managed. The wizard therefore selects a compatible
interpreter (3.11–3.13) instead of assuming `sys.executable`.

---

## 2. Stack

| Layer | Choice | Why |
|---|---|---|
| UI | PySide6 / Qt 6 | Frameless always-on-top cards, real text input, Markdown, tray support, clipboard; works on X11 and Windows. |
| Capture | mss | Fast raw screen capture with monitor geometry and explicit regions; no daemon. |
| Image processing | Pillow | Downscale, PNG/JPEG encode, size guard. |
| Global hotkey | pynput | X11 grabs and Windows low-level hooks; no system-wide install. |
| Ollama client | stdlib `urllib.request` | Three endpoints; streaming NDJSON without another dependency. |
| Wizard | stdlib only | Works before any venv or GUI package exists. |
| Packaging | PyInstaller onedir | One bundle, two entry points, no Python install for users. |

Runtime dependencies: `PySide6`, `mss`, `Pillow`, `pynput`.

---

## 3. Process and windows

```
  global hotkey (pynput)                    ┌─────────────────────────────────┐
  tray icon ───────────────┐                │ daemon (`paiv run` / `paivw`)   │
  `paiv toggle` ───────────┼── loopback ───>│ Qt event loop                   │
                           │   token IPC    │  ├─ tray icon + menu            │
                           │                │  ├─ OverlayWindow (Qt.Tool)     │
                           │                │  ├─ TrayCoach (Qt.Tool, once)   │
                           │                │  ├─ SettingsWindow (Qt.Tool)    │
                           │                │  ├─ RegionSelector (Qt.Tool)    │
                           │                │  └─ RequestWorker (thread)      │
                           │                └──────────────┬──────────────────┘
                           │                               │
                     show/hide card                 capture → encode → stream
                                                           │
                                              Ollama 127.0.0.1:11434
```

- One daemon owns the Qt application, hotkey listener, tray icon and all
  windows. A second `paiv` invocation talks to it over a token-protected
  loopback socket instead of starting a second instance.
- Every user-facing window is created with `Qt.Tool` and without a taskbar
  entry. The tray icon is the only persistent UI. Verified on Cinnamon/X11:
  after hiding the overlay, `wmctrl -l` showed no paiv window, and a screenshot
  showed only the small eye icon in the panel.
- The overlay is hidden before capture so it cannot photograph itself. The
  current screen is captured after a short compositor delay.

### Conversation model

`paiv/conversation.py` holds an in-memory `Conversation`:

- The first turn captures the screen and stores the encoded image bytes plus the
  user message.
- A follow-up reuses those bytes and appends the new user message; the worker
  sends the full message list to Ollama but does not capture again.
- The image is part of the message list on every follow-up. Ollama may reuse its
  local prompt-prefix cache, which is why the measured follow-up was much faster.
- Hiding, Esc, the close button, **Clear**, quitting, or changing the model
  drops the conversation and image. Nothing is persisted.
- A context budget ends a conversation after the configured follow-up turns or
  estimated text tokens. Defaults are `MAX_FOLLOWUPS = 6` and `MAX_TOKENS = 3_000`,
  with `TEXT_CHARS_PER_TOKEN = 4` as the estimator. The settings card writes
  `context.max_followups` (1–50) and `context.max_tokens` (250–50,000); legacy
  `context.max_chars` configs are converted at load time. The daemon passes the
  values into each new `Conversation`. The overlay then shows “context full”,
  disables Ask and presets, and leaves Clear, Copy and Select area available so
  the user can start fresh.

Only one request runs at a time. A retired worker is kept referenced until its
thread finishes so Qt does not destroy a running `QThread`.

---

## 4. Tray-first UI

The tray menu is built in `paiv/ui/tray.py`:

- Open paiv / Ask about a region… / Quick ask ▸ / Settings… / Start at login /
  Quit paiv.
- Left-click and double-click toggle the overlay. Right-click opens the menu.
- If `QSystemTrayIcon.isSystemTrayAvailable()` is false, startup logs
  `tray.unavailable` and the hotkey and CLI remain usable.

On first launch, after the tray is available, `TrayCoach` appears as a
non-activating `Qt.Tool` at the bottom-right. It explains the tray click
behavior, the configured hotkey, region capture and Settings. Dismissing it or
opening Settings writes `tray_coach_seen=true`; the card is not shown again.
Starting the overlay, Settings or the region selector also dismisses it. If no
tray is available, no coach is shown.

Settings (`paiv/ui/settings.py`) is a small frameless `Qt.Tool` card:

- Model combo (downloaded models, editable), hotkey field, capture-screen combo,
  two numeric context-budget fields, autostart checkbox.
- `normalize_shortcut` validates the hotkey before emitting `saved`.
- The daemon re-registers the hotkey; if that fails it restores the previous
  shortcut and reports the error without changing the saved config.
- Saving a new model drops the in-memory conversation. Other settings apply
  immediately.

Regions (`paiv/ui/region.py`) use a full-screen translucent `Qt.Tool` window.
The rubber-band rectangle is translated from local to global screen coordinates
and passed to mss. `MIN_REGION` is 8 px; Esc or right-click cancels. On Wayland
the tray item and overlay button are disabled/reported as unavailable.

Presets are fixed in `paiv/presets.py` (Explain, Summarise, Solve, Translate).
They fill the prompt; they do not submit automatically.

Markdown is rendered only when an answer finishes. During streaming the raw
text is appended to a `QTextBrowser`, keeping redraws cheap; Copy always uses
the raw answer text.

---

## 5. Measured performance

Test machine: 14 GB CPU-only laptop, 1920×1200 screen, Ollama 0.34.2.

| Case | Result |
|---|---|
| 2B, full screenshot, first request after daemon start | 33.3 s, 496 KB capture, 33.9 tok/s |
| 2B, follow-up on the same screenshot | **1.0 s**, 6 tokens, 0.67 s to first token, **no new capture** |
| 2B, 501×301 region, new image | 22.1 s, **29 KB** capture, 19.1 tok/s |
| 4B, new full screenshot (earlier runs) | roughly 40–55 s |

Ollama caches identical prompt prefixes. The follow-up is fast because the
image and prefix are unchanged; a *new* screenshot still pays the vision-encoder
cost. paiv does not promise that every follow-up will be this fast, especially
if the conversation grows.

Downscaling is not a large speed lever for Qwen3-VL: 1440 px and 960 px both
tokenize to roughly 1,100 image tokens. The 1600 px cap mainly saves memory and
socket bytes while preserving small UI text.

---

## 6. Privacy invariants

1. Only `127.0.0.1:11434` is contacted. Remote Ollama URLs are rejected before
   any request. Model downloads are performed by Ollama itself.
2. No persistence: no prompts, answers, screenshots or request timestamps are
   written to disk. Follow-up context lives only in the daemon's memory and is
   dropped on hide/clear/model change/quit.
3. Screenshots are in-memory bytes. On Wayland the helper's temporary file is
   owner-only and deleted immediately after reading.
4. Logs are built from a whitelist of fields (model, timings, byte counts, error
   types); request content cannot be logged. `paiv doctor` audits the log.
5. Config contains preferences only.
6. No accounts, telemetry, analytics or crash reporting.

The README's privacy wording distinguishes “no saved history” from the
intentional in-memory follow-up context.

---

## 7. Packaging

`packaging/paiv.spec` builds a PyInstaller onedir bundle with two entry points
sharing one `_internal` directory:

- `paiv` — console, for setup/CLI.
- `paivw` — windowed (`console=False`), for the tray daemon and autostart.

Frozen behavior:

- `paths.is_frozen()` reads `sys.frozen`.
- `paths.daemon_executable()` prefers the sibling `paivw`/`paivw.exe`.
- `setup` skips venv creation and the press-to-test step (it still records the
  shortcut as unverified).
- `autostart` writes `Exec="<paivw>" run`, not a Python interpreter command.
- `doctor` treats the bundled environment as valid instead of looking for
  `~/.config/paiv/venv`.
- `paiv` spawns `paivw run` detached when it needs to start the daemon.

Build:

```sh
PYTHON=.venv/bin/python ./packaging/build.sh
```

Output is `dist/paiv/paiv`, `dist/paiv/paivw` and `dist/paiv/_internal`.
The Linux build is about 194 MB and was exercised through setup, daemon
startup, tray icon, first-run coach, overlay, follow-ups, the context budget,
Markdown, region capture, settings, autostart and quit.

`packaging/build-deb.sh` turns the same onedir bundle into a Debian package. It
installs under `/usr/lib/paiv`, creates `/usr/bin/paiv` and `/usr/bin/paivw`
symlinks, adds two desktop entries and a 256 px icon, and leaves all settings in
the user's home. Its dependency list covers the system Qt/XCB libraries the
bundle expects. The release workflow publishes the `.deb` and its checksum
alongside the portable tarball.

On Windows, `packaging/build-windows.ps1` runs the same spec and Inno Setup 6 to
create a per-user installer under `%LOCALAPPDATA%\Programs\paiv`. The release
workflow (`.github/workflows/release.yml`) runs on `v*` tags: it publishes the
Linux tarball plus `install.sh`, the Debian package, the Windows `.exe`
installer, portable zips and SHA-256 checksums. The Windows zip also contains
`Setup paiv.bat`, `Start paiv.bat` and `Diagnose paiv.bat`. Windows binaries are
built on `windows-latest`, never cross-compiled from Linux, and smoke-tested
with a cp1252 console before the release is published.

When `WINDOWS_CERTIFICATE` (base64 PFX) and `WINDOWS_CERTIFICATE_PASSWORD`
repository secrets exist, the build decodes the PFX and signs both executables
before Inno Setup runs, then signs the installer. `packaging/sign-windows.ps1`
uses SHA-256 with a DigiCert RFC 3161 timestamp and verifies each signature with
`signtool verify /pa`. Without the secrets the same build is produced unsigned;
no certificate is stored in the repository. A trusted OV/EV certificate is
required, and SmartScreen reputation remains certificate- and reputation-based.

---

## 8. Project layout

```
paiv/
├── .github/workflows/
│   └── release.yml              # v* builds, signing, release upload
├── packaging/
│   ├── entry.py                 # frozen entry point → cli.main
│   ├── paiv.spec                # two EXEs, one onedir COLLECT
│   ├── build.sh                 # PYTHON=... ./packaging/build.sh
│   ├── build-windows.ps1        # PyInstaller + Inno Setup
│   ├── sign-windows.ps1         # optional Authenticode signing/verify
│   ├── build-deb.sh             # Debian package from the onedir bundle
│   ├── install-linux.sh         # user-local release installer
│   ├── linux/                   # desktop entries + 256 px icon
│   └── windows/paiv.iss         # per-user installer definition
├── paiv/
│   ├── cli.py                   # commands, daemon spawn, frozen paths
│   ├── paths.py                 # config/runtime/log/venv + frozen helpers
│   ├── config.py                # validated, atomic JSON preferences
│   ├── logging_setup.py         # rotating log with a content whitelist
│   ├── platform.py              # OS/session/RAM/monitor detection
│   ├── hotkey.py                # parse/normalize/register shortcuts
│   ├── ipc.py                   # single instance, token loopback IPC
│   ├── capture.py               # mss monitors/regions; Wayland helper fallback
│   ├── imaging.py               # crop/downscale/encode/size guard
│   ├── ollama_client.py         # /api/tags, streaming /api/chat, /api/pull
│   ├── conversation.py          # in-memory multi-turn messages
│   ├── presets.py               # fixed prompt presets
│   ├── models.py                # curated model catalog
│   ├── autostart.py             # .desktop / Startup shortcut; frozen launcher
│   ├── doctor.py                # diagnostics, including log-content audit
│   ├── wizard/                  # stdlib-only setup flow
│   └── ui/
│       ├── app.py               # daemon, tray, settings, region, follow-ups
│       ├── coach.py             # one-time tray orientation card
│       ├── window.py            # overlay states, chips, Markdown, retry
│       ├── worker.py            # capture/stream QThread
│       ├── tray.py              # tray icon and menu
│       ├── settings.py          # model/hotkey/monitor/autostart card
│       ├── region.py            # drag selector, global coordinates
│       ├── icon.py              # programmatic eye icon
│       └── theme.py             # palette, QSS, sizing
└── tests/                       # unit + offscreen UI tests
```

---

## 9. UX states

```
idle/tray
  └─ open ─> waiting ─> capturing ─> processing (streaming) ─> done
                                               │                 │
                                               └─ error ─> retry │
                                                                 └─ follow-up ─> processing
```

- **waiting**: prompt focused, preset chips, region button, Clear disabled.
- **capturing**: overlay hidden; status says capturing.
- **processing**: answer area visible, elapsed seconds, Ask/presets disabled.
- **done**: Markdown rendered, stats, prompt cleared and focused, and a
  prompt-side counter showing remaining follow-ups and estimated text tokens.
  The counter stays visible while the user types, turns amber on the last
  follow-up or near 15% of the token budget, and is hidden while a request is
  running or the context is full.
- **context full**: prompt read-only, Ask/presets disabled, Clear and Select area
  still available.
- **error**: message plus Retry; the prompt is editable again.
- Hide/Esc/close: drop conversation and image.
- Region: card hides, selector appears, then the card returns with the selected
  size and a focused prompt.

---

## 10. Verification status

| Area | Status |
|---|---|
| Linux X11 hotkey, overlay, streaming | verified with synthetic XTEST input |
| Tray icon visible, no taskbar window | verified visually on Cinnamon/X11 |
| Follow-up without re-capture, Markdown | verified against live Ollama |
| Context budget and visible full state | verified with six live follow-ups |
| Budget edited in Settings | token field rendered and token budget enforced live |
| Remaining budget counter | verified live beside the prompt while typing: 2 left / 1,244 tok |
| Low-budget highlight | rendered amber at 1 left / 700 tok; state covered by tests |
| First-run tray coach, dismissed once | verified live; preference persisted |
| Region drag and crop | verified; 501×301 region, 29 KB capture |
| Settings open/save, config write | verified live |
| Frozen setup, doctor, autostart, quit | verified on the Linux build |
| Debian package | built, inspected, validated, and its extracted binary ran |
| Windows code and packaging | built and smoke-tested in GitHub Actions; installer, setup, doctor and tray daemon exercised under Wine; overlay/tray not visually checked on physical Windows |
| Windows Authenticode signing | pipeline implemented; signing path not exercised without a certificate |
| Wayland capture/hotkey/region | designed, **not executed**; region deliberately unavailable |
| Physical keyboard | not tested; XTEST only |
| GPU offload | not verified; CPU inference used |

---

## 11. Known limitations

- Follow-up context is memory-only and intentionally dropped on hide/clear/model
  change.
- Region capture depends on X11/Windows absolute screen coordinates; Wayland is
  whole-desktop only.
- Tray availability depends on the desktop shell; there is no fallback icon
  window (by design, to avoid a taskbar entry).
- A cancelled request stops displaying immediately, but Ollama may continue
  generating until the current response finishes.
- Windows console/setup/installer paths are verified under Wine and on a Windows CI runner, but the overlay and tray icon have not been visually inspected on a physical Windows desktop. macOS is unsupported.
- PyInstaller bundles are large (about 194 MB on Linux) because they include Qt.
