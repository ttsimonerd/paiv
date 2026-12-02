paiv portable for Windows
=========================

1. Install Ollama from https://ollama.com/download/windows and start it.
   Leave its tray icon running.

2. Double-click "Setup paiv.bat".
   The setup window stays open so you can read any error.

3. Double-click "Start paiv.bat".
   The eye icon appears in the notification area. Press Ctrl+Alt+Space or
   left-click the eye to open the card.

If setup fails or the app does not start:

- Double-click "Diagnose paiv.bat". It prints the checks and leaves the
  window open.
- Log file: %LOCALAPPDATA%\paiv\logs\paiv.log
- Settings: %APPDATA%\paiv\config.json
- Run "Setup paiv.bat" again after fixing Ollama or Python problems; it is
  safe to re-run.

This folder is self-contained. Do not move paiv.exe, paivw.exe or _internal
away from each other.
