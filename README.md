# paiv — Python AI Vision

**English** · [Español](README.es.md) · [Architecture](docs/ARCHITECTURE.md) · [Arquitectura](docs/ARCHITECTURE.es.md)

Press a shortcut (or click the small tray icon), ask a question about what is
on your screen, and read the answer in a floating card. Everything runs on
your computer: **no account, no API key, no saved history.** Local models are
the default; paiv can also use Ollama's optional cloud models through your own
signed-in Ollama server.

paiv is a thin desktop layer over local vision models served by
[Ollama](https://ollama.com). Screenshots are captured in memory, sent only to
`127.0.0.1`, and retained only while the overlay stays open for follow-ups.

paiv is **tray-first**: it shows one small tray icon, not a normal application
window or taskbar button. A first-run coach points at the tray; the overlay,
settings card and region selector are tool windows that appear only while you
use them.

---

## What you need

- **Linux (X11)** or **Windows 10/11**. Wayland works with limitations (see
  [Wayland](#wayland)).
- **Ollama** installed and running.
- Either the **standalone build** (no Python needed) or **Python 3.11 – 3.13**
  for the source install.
- About **5 GB** of disk space for the app plus a 4B model.

Measured on a 14 GB, CPU-only laptop: the 4B model takes about **40–55 seconds**
for a new screenshot; the 2B model takes **25–35 seconds**. A follow-up about
the same screenshot answered in **about 1 second** here because Ollama reuses
the cached prompt prefix. Answers stream in, so the wait is visible.

---

## Install

### Option A — release installer (easiest)

Download the latest release from
<https://github.com/ttsimonerd/paiv/releases/latest>.

**Windows:** run `paiv-<version>-windows-x64-setup.exe`. It installs for the
current user only (no admin prompt) under `%LOCALAPPDATA%\Programs\paiv`, and
starts `paiv setup` so you can choose the model and shortcut. If the release
was signed, Windows shows a verified publisher. Without a configured
certificate it is unsigned and SmartScreen may show *Windows protected your PC*;
use **More info → Run anyway** only after checking the `*.sha256` file published
with the release. A portable `.zip` is published too if you prefer not to
install; it includes **Setup paiv.bat**, **Start paiv.bat** and
**Diagnose paiv.bat**, which keep their windows open so errors are readable.

**Linux (Debian/Ubuntu/Mint):** download `paiv_<version>_amd64.deb` and install
it with apt:

```sh
sudo apt install ./paiv_<version>_amd64.deb
paiv setup
```

The package installs under `/usr/lib/paiv`, adds **paiv** and **paiv Setup** to
the applications menu, and leaves configuration in your home directory. Remove
it with `sudo apt remove paiv`.

**Linux (portable):** download `paiv-<version>-linux-x86_64.tar.gz`, extract it,
and run the included installer:

```sh
tar -xzf paiv-<version>-linux-x86_64.tar.gz
cd paiv-<version>-linux-x86_64
./install.sh
paiv setup
```

`install.sh` needs no root. It installs to `~/.local/share/paiv` and links
`paiv` and `paivw` into `~/.local/bin`; if that directory is not on `PATH`, the
script prints the line to add to your shell profile.

Every asset has a matching `.sha256` file. These release paths are the easiest
installation method; the portable and source options below remain available.

### Option B — portable build (no Python)

If you downloaded the Windows `.zip`, extract the **whole** archive and
double-click `Setup paiv.bat` once. Then start it with `Start paiv.bat` (or
`paivw.exe`). `Diagnose paiv.bat` runs `paiv doctor` and leaves the window open.
The three `.bat` files are next to `paiv.exe` and `paivw.exe`.

If you have a built `dist/paiv/` folder on Linux, run once:

```sh
./dist/paiv/paiv setup
```

The packaged wizard skips the Python environment and hotkey-press steps,
saves the model choice, and prints the tray launcher (`dist/paiv/paivw`). Then
start paiv with:

```sh
./dist/paiv/paivw
```

Keep the whole `dist/paiv/` folder together; `paiv` and `paivw` share its
`_internal` directory. The portable Windows zip is self-contained in the same
way: do not move the executables away from `_internal`.

### Option C — from source

```sh
cd paiv
python3 -m paiv setup          # Linux
py -3.12 -m paiv setup        # Windows, from the repository root
```

On Windows you can also double-click `setup-windows.bat` in the repository
root. The command must be run from the checkout itself; otherwise Python
cannot find the `paiv` package. If `python` is Python 3.14 or newer, use
`py -3.12`, because PySide6 does not publish wheels for 3.14 yet.

The wizard checks this computer, verifies Ollama, picks a compatible Python,
creates a private environment (about 130 MB, one time), downloads the model you
choose, and asks you to press your shortcut to prove it works. It never uses
`sudo`, never runs `curl | sh`, and never installs anything system-wide.

When it finishes it prints the launcher path. Use that from now on:

- Linux: `~/.config/paiv/venv/bin/paiv`
- Windows: `%APPDATA%\paiv\venv\Scripts\paiv.cmd`

The commands below are written as `paiv`; use the full launcher path unless you
add its folder to your `PATH`.

Run `paiv setup` again at any time; it skips whatever is already installed.

---

## Updating paiv

paiv **does not auto-update**. To get a new version, download the latest release
and overwrite the existing installation. Your settings, model choice, and Ollama
models are **never touched** by an update — only the application files are
replaced.

### Windows

**Installer (`.exe`):** run the new `paiv-<version>-windows-x64-setup.exe`.
It installs over the existing one under `%LOCALAPPDATA%\Programs\paiv` without
asking for admin rights. Your config stays in `%APPDATA%\paiv\config.json`.
After the installer finishes, run `paiv setup` once if you want to verify the
new version (it skips everything already present).

**Portable (`.zip`):** extract the new archive to the same folder (or a new
folder) and replace the old files. Keep the whole folder together — `paiv.exe`
and `paivw.exe` must stay next to `_internal`. Your config is in
`%APPDATA%\paiv\config.json`, outside the portable folder, so it survives.

```powershell
# From the portable folder:
.\paiv.exe setup
```

### Linux (Debian/Ubuntu/Mint)

```sh
sudo apt install ./paiv_<version>_amd64.deb
paiv setup
```

`apt` upgrades the package in place; your config in `~/.config/paiv/` is
preserved. If `apt` refuses because the package is already installed, use:

```sh
sudo dpkg -i paiv_<version>_amd64.deb
paiv setup
```

### Linux (portable)

```sh
tar -xzf paiv-<version>-linux-x86_64.tar.gz
cd paiv-<version>-linux-x86_64
./install.sh
paiv setup
```

`install.sh` overwrites the existing `~/.local/share/paiv` bundle and links
in `~/.local/bin`. Your config in `~/.config/paiv/` is preserved.

### From source

```sh
cd paiv
git pull
python3 -m paiv setup
```

The wizard skips whatever is already installed and only updates what changed.

### After updating

1. Quit any running daemon: `paiv quit`
2. Re-run setup to verify: `paiv setup` (skips already-installed items)
3. Start paiv: `paiv` or `paivw`

**What is preserved across updates:**
- Settings: `~/.config/paiv/config.json` (Linux) / `%APPDATA%\paiv\config.json` (Windows)
- Ollama models (managed by Ollama, not paiv)
- Autostart configuration (you may need to re-enable if you changed install paths)

**What is replaced:**
- The application files (PyInstaller bundle, installer, or venv packages)

---

## Use it

1. **Open paiv**: press **Ctrl + Alt + Space**, left-click the tray icon, or run
   `paiv`. The floating card appears near the top of the screen.
2. Type an instruction, for example *“What does this error mean?”* or *“Solve
   the multiple-choice question on screen.”* The **Explain / Summarise / Solve
   / Translate** chips fill the prompt with a starting instruction; they do not
   submit it.
3. Press **Enter**. The overlay hides so it is not in its own screenshot, then
   comes back and streams the answer.
4. **Follow up** in the same card: after an answer, the prompt becomes “Ask a
   follow-up…”. The screenshot stays in memory, so the next question does not
   capture the screen again and is usually much faster. The answer and the
   follow-up turn remain visible. By default a conversation allows six
   follow-ups or about 3,000 estimated text tokens, whichever comes first; both
   limits can be changed in Settings. A small counter beside the prompt shows
   the remaining follow-ups and estimated tokens, and stays visible while you
   type; it turns amber when one follow-up or about 15% of the tokens remain.
   When the budget is used the card says **context full** and asks you to Clear
   or select a new area.
5. **Start over**: **Clear** drops the follow-up context and the screenshot.
   **Esc**, the close button, the tray toggle or the hotkey also hide the card
   and forget the conversation.
6. **Copy** puts the raw answer text on the clipboard. The finished answer is
   rendered as Markdown (lists, code blocks, links); streaming text stays plain
   so it remains responsive.

The card is draggable and always on top. It does not appear in the taskbar.
Closing it does not stop the background daemon.

### Region capture

Click **Select area** in the card, or choose **Ask about a region…** from the
tray menu. The screen dims; drag a rectangle and release. The card returns with
“Selected area W × H px”, and only that rectangle is sent to the model. Press
**Esc** or right-click while selecting to cancel.

Region capture is available on **X11 and Windows**. On Wayland paiv captures the
whole desktop instead and explains this if you try the region button.

### Tray menu and settings

On first launch paiv shows a one-time coach beside the tray icon. It explains
left-click, the hotkey, region capture and where Settings lives. **Got it**
records the preference so the coach does not return; **Open settings** goes
there directly.

Right-click the tray icon:

| Item | Action |
|---|---|
| **Open paiv** | Show or hide the card (left-click also toggles it). |
| **Ask about a region…** | Start the drag selector. |
| **Quick ask** | Fill the prompt with a preset. |
| **Settings…** | Open the small settings card. |
| **Start at login** | Toggle autostart. |
| **Quit paiv** | Stop the daemon. |

Settings can change the **model**, **hotkey**, **capture screen** (screen under
the cursor / primary / all screens), the **context budget** (follow-up turns
and estimated text tokens) and **autostart**. They apply immediately:
the hotkey is re-registered (and restored if registration fails), the new model
is used for the next request, and changing the model drops the current
follow-up because the screenshot belonged to the old model's conversation. The
tray menu is the only always-visible UI; there is no app icon in the taskbar.

If the desktop provides no system tray, paiv logs `tray.unavailable` and relies
on the hotkey and the CLI.

### Commands

| Command | What it does |
|---|---|
| `paiv` | show the card (starts the daemon if needed) |
| `paiv run` | run only the background daemon (used by autostart) |
| `paiv toggle` | show/hide the card (bind this on Wayland) |
| `paiv quit` | stop the daemon |
| `paiv setup` | install/repair/change models and shortcuts |
| `paiv config` | print settings, or change one |
| `paiv doctor` | check dependencies, Ollama, model, hotkey and privacy |
| `paiv autostart` | start paiv at login (`--remove` to undo) |

Change a setting from the CLI:

```sh
paiv config --model qwen3-vl:2b-instruct
paiv config --hotkey "ctrl+alt+k"
paiv config --monitor primary
paiv config --max-long-side 1200
```

CLI changes take effect after `paiv quit`, then `paiv`. Changes made in the
tray settings card apply without a restart.

Settings live in `~/.config/paiv/config.json`
(`%APPDATA%\paiv\config.json` on Windows) and contain only preferences — never
prompts, answers, screenshots or usage timestamps.

---

## Cloud models (optional)

paiv can also use Ollama's cloud models, for example `gemma4:31b-cloud`. They
run in Ollama's cloud but are still reached through your own local Ollama
server, so paiv keeps talking only to `127.0.0.1`.

1. Sign in on the machine that runs Ollama: `ollama signin`.
2. Check that the model answers: `ollama run gemma4:31b-cloud "hello"`.
3. Choose it in `paiv setup`, in the tray settings card, or with
   `paiv config --model gemma4:31b-cloud`.

Cloud models are not downloaded, so `ollama list` does not show them and paiv
does not run `ollama pull` for them. They need internet access, a current
Ollama and available cloud credits. If a request fails with an authorization
or “not found” error, run `ollama signin` again and confirm the tag with
`ollama run <tag>`.

---

## Wayland

Wayland does not let an application grab a global shortcut or read the screen
directly. On Wayland:

1. Bind a desktop keyboard shortcut to the launcher with `toggle`:
   `~/.config/paiv/venv/bin/paiv toggle`
   - GNOME: Settings → Keyboard → View and Customise Shortcuts → Custom → **+**
   - KDE: System Settings → Shortcuts → Custom → **Add Command…**
2. Install a screenshot helper: `grim` (sway/Hyprland), `gnome-screenshot`
   (GNOME) or `spectacle` (KDE).

paiv uses the helper to capture the **whole desktop** on Wayland; region capture
and the monitor-under-cursor selection are only available on X11 and Windows.
The helper's temporary file is created with owner-only permissions in paiv's
runtime directory and deleted immediately after it is read.

---

## Privacy

These are design invariants, not promises:

- The only network destination is **`http://127.0.0.1:11434`** (Ollama).
  Remote Ollama URLs are rejected by the config validator and the client.
  The model download in setup is performed by Ollama itself. If you choose an
  Ollama cloud model, Ollama's own process forwards the request to
  `ollama.com`; paiv still contacts only loopback.
- **No saved history.** While the card is open, follow-up questions reuse one
  in-memory screenshot and message list so you can ask again without a new
  capture. They are dropped when the card is hidden, cleared, the model changes,
  or paiv quits. Nothing is written to disk and nothing survives a restart.
- **No screenshots on disk.** Captures are in-memory bytes. On Wayland a
  helper's temp file is read and deleted immediately.
- **No content in logs.** Log lines are built from a whitelist of field names
  (model, timings, byte counts, error types). Prompts, answers and image data
  cannot be logged. `paiv doctor` audits the log file for this.
- **No accounts, telemetry, analytics or crash reporting.**
- Config contains settings only.

The log is at `~/.local/state/paiv/logs/paiv.log` on Linux
(`%LOCALAPPDATA%\paiv\logs\paiv.log` on Windows). It rotates at 512 KB.

---

## Autostart

```sh
paiv autostart          # start the daemon at login, hidden
paiv autostart --remove
```

Linux uses `~/.config/autostart/paiv.desktop`; Windows uses a small file in
the Startup folder. The source install starts the launcher created by setup.
A packaged build starts **`paivw`** with `run`, so login does not open a
console window.

---

## Standalone build

Packaging uses PyInstaller in **onedir** mode. Two executables share one bundle:

- `paiv` — console app for `setup`, `doctor`, `config`, `toggle`, `autostart`.
- `paivw` — windowed tray daemon, used for normal use and autostart.

Build from a source checkout with the project environment:

```sh
PYTHON=.venv/bin/python ./packaging/build.sh
./packaging/build-deb.sh
```

Output:

```text
dist/paiv/paiv       # setup and CLI
dist/paiv/paivw      # tray daemon
dist/paiv/_internal  # shared Qt/Python libraries
dist/paiv_0.1.4_amd64.deb
```

The Linux build was produced and run here (about **194 MB** on disk). The two
launchers were verified with `paiv --version`, a frozen `paiv setup`, the tray
daemon, region capture, follow-ups, the context budget, settings, autostart and
`paiv quit`.

On Windows, build with the same PyInstaller spec and Inno Setup 6:

```powershell
./packaging/build-windows.ps1 -Version 0.1.4
```

That produces `dist/paiv-0.1.4-windows-x64-setup.exe` and a portable
`dist/paiv-0.1.4-windows-x64.zip`. The `v*` GitHub Actions workflow builds both
platforms and publishes the assets automatically; Windows binaries are built on
a Windows runner, not cross-compiled here.

### Windows code signing

The release workflow signs `paiv.exe`, `paivw.exe`, and the Inno Setup installer
when these repository secrets are configured:

- `WINDOWS_CERTIFICATE` — base64-encoded PFX containing the code-signing
  certificate and its private key.
- `WINDOWS_CERTIFICATE_PASSWORD` — the PFX password.

Set them without putting the certificate in the repository:

```sh
base64 -w0 code-signing.pfx | gh secret set WINDOWS_CERTIFICATE
gh secret set WINDOWS_CERTIFICATE_PASSWORD
```

The workflow uses SHA-256 and a DigiCert RFC 3161 timestamp, and verifies every
signature with `signtool verify /pa`. Without the secrets it still builds an
unsigned installer. A trusted OV or EV certificate is required; this project
cannot supply one. SmartScreen is reputation-based, so an OV certificate may
still warn until downloads establish reputation; EV certificates generally get
reputation immediately. EV certificates on hardware tokens are not usable as a
PFX and need a cloud-signing service instead.

---

## Troubleshooting

Run this first:

```sh
~/.config/paiv/venv/bin/paiv doctor
```

For a standalone build use `dist/paiv/paiv doctor`.

| Problem | Fix |
|---|---|
| Shortcut does nothing | Another app or the desktop owns it. Run `paiv setup`, choose a different shortcut, and press it when asked. On Wayland bind `paiv toggle` in the desktop settings. |
| No tray icon | The desktop does not provide a system tray. Use the shortcut or `paiv toggle`; check the log for `tray.unavailable`. |
| Region button is unavailable | Wayland cannot crop a region from the desktop. Use the whole-screen capture or run an X11 session. |
| “Ollama isn't running” | Open the Ollama app or run `ollama serve`, then try again. |
| “The model isn't installed” | Run `paiv setup`, or `ollama pull <model>`. |
| Cloud-model errors | Run `ollama signin` on the machine that runs Ollama and check the tag with `ollama run <tag>`. Cloud models need internet, a current Ollama and available credits; `ollama pull` is not needed. |
| “Could not take a screenshot” on X11 | mss could not read the display; paiv retries with `gnome-screenshot`, `spectacle` or `grim`. Install one (`sudo apt install gnome-screenshot`), start paiv inside the graphical session, then try again. |
| `paiv: the global shortcut could not be registered` | Use `paiv toggle` from a terminal, or change the shortcut with `paiv config --hotkey ...` or the tray settings card. |
| A saved hotkey failed | The settings card reports the error and restores the previous working shortcut. |
| Follow-up answers seem unrelated | Hide and reopen the card, or press **Clear**, to start a fresh screenshot and conversation. Changing the model also clears it. |
| Wayland: “Screen capture failed” | Install `grim`, `gnome-screenshot` or `spectacle`; see [Wayland](#wayland). |
| The overlay appears in a screenshot | Wait a moment and retry. It hides before capture; a slow compositor can need longer. |
| Answers are slow | Expected on CPU-only machines. Choose the 2B model with `paiv config --model qwen3-vl:2b-instruct` or the settings card. A working GPU/Vulkan setup in Ollama can help; it was not verified on this project's test machine. |
| “Run `paiv setup` first” | The GUI packages are missing from this interpreter. Use the launcher path printed by setup, not a bare `python3`. |
| Windows setup closes immediately | Use 0.1.1 or newer. With an older portable zip, open Command Prompt in its folder and run `paiv.exe setup`, or use `Setup paiv.bat`, so the error stays visible. |
| Windows app opens a traceback or no tray icon appears | Run `Diagnose paiv.bat` (or `paiv.exe doctor` from Command Prompt) and check `%LOCALAPPDATA%\paiv\logs\paiv.log`. Upgrade to 0.1.1 or newer; 0.1.0 could close setup on a non-UTF-8 console. |
| `python -m paiv` says “No module named paiv” | Run it from the repository root, not from your home folder. On Windows use `py -3.12 -m paiv setup` or `setup-windows.bat`. |

Logs: `~/.local/state/paiv/logs/paiv.log`.

---

## Uninstall

```sh
paiv autostart --remove
paiv quit
rm -rf ~/.config/paiv
```

For the standalone build, delete its `dist/paiv/` folder as well.

If paiv was installed from the `.deb`, remove it with `sudo apt remove paiv`.
The portable tarball is removed by deleting `~/.local/share/paiv` and the two
links in `~/.local/bin`.

On Windows, first remove **paiv** from **Settings → Apps → Installed apps** (or
run the uninstaller in `%LOCALAPPDATA%\Programs\paiv`). Then delete
`%APPDATA%\paiv` if you want to remove the preferences. Models stay in Ollama;
remove them with `ollama rm qwen3-vl:4b-instruct` if you no longer want them.

---

## Technical overview

This section is for contributors and anyone reviewing the implementation. The
Spanish README is deliberately an installation-oriented guide; this section is
the technical entry point.

### Process and window model

One Qt daemon owns the tray icon, hotkey listener, IPC endpoint and all windows.
The overlay, settings card, region selector and first-run coach are
`Qt.Tool` windows with no taskbar buttons; only the tray icon is persistent. A
second `paiv` invocation sends a token-authenticated command over a loopback
socket instead of starting another daemon. IPC commands are `toggle`, `show`,
`hide`, `ping` and `quit`.

### Capture and inference pipeline

1. The overlay is hidden and the compositor is given ~160 ms to unmap it.
2. `mss` captures the monitor under the cursor, the primary monitor, all screens,
   or an explicit region selected by the drag selector.
3. Pillow crops/downscales to a 1600 px long side and encodes PNG or JPEG.
4. A `RequestWorker` thread streams NDJSON from Ollama's `/api/chat` over
   `urllib.request`; only text chunks cross the thread boundary.
5. The screenshot and message list live in `Conversation` for the lifetime of
   the card, then are dropped on hide, Clear, model change, error or quit.

Follow-ups reuse the same image and send the full message history; there is no
second capture. Ollama may reuse its local prompt-prefix cache. The budget is
`MAX_FOLLOWUPS = 6` and `MAX_TOKENS = 3_000` by default, with
`TEXT_CHARS_PER_TOKEN = 4` as the estimator; both limits are configurable in
Settings. Legacy `context.max_chars` values are migrated to `context.max_tokens`
at load time.

### Packaging and configuration

`packaging/paiv.spec` produces a PyInstaller onedir bundle with two launchers
sharing `_internal`: `paiv` (console: setup/CLI) and `paivw` (windowed tray
daemon). Frozen mode skips venv creation, treats bundled dependencies as the
environment, and writes `paivw run` into autostart. Preferences are an atomically
written JSON file at `~/.config/paiv/config.json` (or `%APPDATA%\paiv`); it stores
settings only, never prompts, answers, images or request timestamps.

### Release automation

`.github/workflows/release.yml` runs on tags matching `v*`. The Ubuntu 22.04 job
builds the onedir bundle and creates
`paiv-<version>-linux-x86_64.tar.gz` containing `paiv/`, `install.sh` and both
READMEs, plus the `paiv_<version>_amd64.deb` package. The Windows job runs the
same PyInstaller spec, compiles
`paiv-<version>-windows-x64-setup.exe` with Inno Setup 6, and creates a portable
zip with `Setup paiv.bat`, `Start paiv.bat` and `Diagnose paiv.bat`. The job runs
`packaging/smoke-windows.ps1` under a cp1252 console before publishing, so the
0.1.0 setup crash cannot ship unnoticed again. Every asset gets a SHA-256 file;
the final job creates or updates the GitHub release for the tag.

### Verification snapshot

- **368 tests** pass; UI tests run with `QT_QPA_PLATFORM=offscreen`.
- Linux X11 was exercised with synthetic XTEST input; the packaged Linux build
  was tested including frozen setup, tray, coach, region capture, follow-ups,
  Settings and autostart.
- The Windows bundle is smoke-tested on a Windows runner with `PYTHONIOENCODING=cp1252`;
  the 0.1.1 installer, `doctor`, `setup`, first-run setup from `paivw`, and tray
  daemon were exercised under Wine. The overlay and tray icon were not visually
  inspected on a physical Windows desktop. macOS is unsupported.

---

## Development

```sh
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -q
```

Tests do not need a display, a model or the network. UI tests run with
`QT_QPA_PLATFORM=offscreen`. The standalone build additionally needs
PyInstaller (`pip install pyinstaller`), which `packaging/build.sh` installs.

Design decisions and measured constraints are in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

### Known limitations

- **Windows** first-run setup, console output, installer, doctor, and tray
  daemon were exercised under Wine and in GitHub Actions; the overlay and tray
  were not visually inspected on a physical Windows desktop.
- **Wayland** capture uses external helpers and captures the whole desktop; the
  XDG portal Screenshot API is not implemented. Region capture is unavailable.
- **macOS** is not supported.
- **Follow-up context is memory-only and bounded.** It is intentionally not
  saved, so hiding the card, clearing it or changing the model starts a fresh
  conversation. By default a conversation ends at six follow-ups or roughly
  3,000 estimated text tokens; both limits are configurable in the settings card
  (1–50 turns, 250–50,000 tokens). The estimate assumes about four characters per
  token and excludes the screenshot's image tokens. Clear or Select area starts
  a new one. Ollama may keep a local prefix cache, but paiv does not rely on it
  for correctness.
- **Tray availability depends on the desktop.** On systems without a system
  tray, the hotkey and CLI remain available but there is no clickable icon.
- A cancelled request stops displaying immediately, but Ollama may keep
  generating in the background until the current response finishes.
- On a CPU-only machine a new screenshot takes tens of seconds; this is a
  hardware limit, not a spinner that forgot to stop.