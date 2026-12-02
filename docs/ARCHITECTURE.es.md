# paiv — arquitectura y límites medidos

[English](ARCHITECTURE.md) · **Español** · [README en español](../README.es.md) · [README in English](../README.md)

Estado: implementado y probado en Linux X11. Las rutas de Windows y Wayland
están escritas y probadas parcialmente con pruebas unitarias, pero no se
ejecutaron en esta máquina.

paiv es un asistente de pantalla local que vive en la bandeja del sistema. No
guarda historial y solo se comunica con Ollama en `127.0.0.1`.

---

## 1. Entorno verificado

| Elemento | Valor medido |
|---|---|
| Sistema | Linux Mint 22.3 (base Ubuntu 24.04), X11 (`DISPLAY=:0`) |
| RAM / CPU | 14 GB, 16 hilos, GPU integrada AMD Radeon 680M |
| Python del sistema | 3.12.3; PySide6 6.12.1, mss 10.2.0, Pillow 13.0.0, pynput 1.8.2 |
| Ollama | 0.34.2 en `http://127.0.0.1:11434`, inferencia en CPU |
| Modelos usados | `qwen3-vl:4b-instruct`, `qwen3-vl:2b-instruct` |

PySide6 no ofrece ruedas para Python 3.15 y el intérprete 3.15 de Homebrew está
gestionado externamente (PEP 668). Por eso el asistente elige un intérprete
compatible (3.11–3.13) en lugar de asumir `sys.executable`.

---

## 2. Tecnologías

| Capa | Elección | Motivo |
|---|---|---|
| Interfaz | PySide6 / Qt 6 | Tarjetas sin marco, siempre encima, entrada de texto real, Markdown, bandeja y portapapeles; funciona en X11 y Windows. |
| Captura | mss | Captura rápida con geometría de monitores y regiones explícitas; sin daemon. |
| Imagen | Pillow | Recorte, reducción, codificación PNG/JPEG y control de tamaño. |
| Atajo global | pynput | Captura de teclas en X11 y hooks de bajo nivel en Windows. |
| Cliente Ollama | `urllib.request` de la biblioteca estándar | Tres endpoints; streaming NDJSON sin otra dependencia. |
| Asistente | solo biblioteca estándar | Funciona antes de crear el entorno o instalar Qt. |
| Empaquetado | PyInstaller onedir | Un paquete, dos ejecutables, sin Python para el usuario. |

Dependencias de ejecución: `PySide6`, `mss`, `Pillow`, `pynput`.

---

## 3. Proceso y ventanas

```text
  atajo global (pynput)                     ┌─────────────────────────────────┐
  icono de bandeja ────────┐                │ daemon (`paiv run` / `paivw`)   │
  `paiv toggle` ───────────┼── loopback ───>│ bucle de eventos Qt             │
                           │   IPC con token│  ├─ bandeja + menú              │
                           │                │  ├─ OverlayWindow (Qt.Tool)     │
                           │                │  ├─ TrayCoach (Qt.Tool, una vez)│
                           │                │  ├─ SettingsWindow (Qt.Tool)    │
                           │                │  ├─ RegionSelector (Qt.Tool)    │
                           │                │  └─ RequestWorker (hilo)        │
                           │                └──────────────┬──────────────────┘
                           │                               │
                     mostrar/ocultar              captura → codificación → stream
                                                                   │
                                                      Ollama 127.0.0.1:11434
```

- Un único daemon posee la aplicación Qt, el atajo, la bandeja y todas las
  ventanas. Una segunda invocación de `paiv` envía un comando por un socket local
  protegido con token; no arranca otro daemon.
- Todas las ventanas visibles usan `Qt.Tool` y no tienen entrada en la barra de
  tareas. El icono de bandeja es la única interfaz persistente. Verificado en
  Cinnamon/X11: al ocultar la tarjeta, `wmctrl -l` no mostraba ninguna ventana de
  paiv.
- La tarjeta se oculta antes de capturar para no fotografiarse a sí misma. La
  captura se hace tras una breve espera para el compositor.

### Conversación y presupuesto

`paiv/conversation.py` mantiene un objeto `Conversation` en memoria:

- El primer turno captura la pantalla y guarda los bytes codificados y el mensaje
  del usuario.
- Un seguimiento reutiliza esos bytes y añade el nuevo mensaje; se envía la lista
  completa a Ollama, pero no se vuelve a capturar.
- La imagen forma parte de los mensajes en cada seguimiento. Ollama puede
  reutilizar su caché local de prefijos, por eso el seguimiento medido fue mucho
  más rápido.
- Ocultar, Esc, cerrar, **Clear**, salir o cambiar de modelo descarta la
  conversación y la imagen. Nada se persiste.

Presupuesto:

- `MAX_FOLLOWUPS = 6` y `MAX_TOKENS = 3.000` por defecto.
- `TEXT_CHARS_PER_TOKEN = 4`: los tokens de texto se estiman a partir de los
  caracteres de los mensajes.
- El contador junto al campo muestra seguimientos y tokens restantes; se pone
  ámbar con un seguimiento restante o aproximadamente el 15 % de tokens.
- Al agotarse, la tarjeta muestra “context full”, desactiva Ask y las plantillas,
  y deja disponibles Clear, Copy y Select area.
- La configuración escribe `context.max_followups` y `context.max_tokens`. Los
  valores antiguos `context.max_chars` se convierten al cargar.

Solo hay una petición en curso. Un worker retirado se mantiene referenciado hasta
que su hilo termina, para que Qt no destruya un `QThread` en ejecución.

---

## 4. Interfaz de bandeja

El menú se construye en `paiv/ui/tray.py`:

- Open paiv / Ask about a region… / Quick ask ▸ / Settings… / Start at login /
  Quit paiv.
- El clic izquierdo y el doble clic alternan la tarjeta; el clic derecho abre el
  menú.
- Si `QSystemTrayIcon.isSystemTrayAvailable()` es falso, el arranque registra
  `tray.unavailable`; el atajo y la CLI siguen funcionando.

La primera vez, tras arrancar la bandeja, `TrayCoach` aparece en la esquina
inferior derecha. Es una ventana `Qt.Tool` que no roba el foco y explica el clic
en la bandeja, el atajo, la captura de región y los ajustes. Al cerrarla o abrir
Settings se guarda `tray_coach_seen=true`; no vuelve a mostrarse.

Settings (`paiv/ui/settings.py`) es una tarjeta `Qt.Tool` pequeña:

- modelo descargado (editable), atajo, pantalla de captura, límites de contexto y
  casilla de inicio automático;
- `normalize_shortcut` valida el atajo antes de emitir `saved`;
- el daemon vuelve a registrar el atajo; si falla, restaura el anterior y muestra
  el error sin cambiar la configuración guardada;
- cambiar el modelo descarta la conversación en memoria; el resto se aplica al
  guardar.

La captura de región (`paiv/ui/region.py`) usa una ventana `Qt.Tool` translúcida
a pantalla completa. El rectángulo se traduce de coordenadas locales a globales y
se pasa a mss. `MIN_REGION` es 8 px; Esc o el clic derecho cancelan. En Wayland
la opción no está disponible.

Las plantillas están fijas en `paiv/presets.py` (Explain, Summarise, Solve,
Translate) y solo rellenan el campo. Markdown se renderiza al terminar la
respuesta; durante el streaming se muestra texto plano y Copy usa el texto
original.

---

## 5. Rendimiento medido

Equipo: portátil de 14 GB sin GPU, pantalla 1920×1200, Ollama 0.34.2.

| Caso | Resultado |
|---|---|
| 2B, captura completa, primera petición tras arrancar | 33,3 s, captura de 496 KB, 33,9 tok/s |
| 2B, seguimiento sobre la misma captura | **1,0 s**, 6 tokens, 0,67 s hasta el primer token, **sin nueva captura** |
| 2B, región de 501×301, imagen nueva | 22,1 s, captura de **29 KB**, 19,1 tok/s |
| 4B, captura completa nueva (mediciones anteriores) | aproximadamente 40–55 s |

Ollama cachea prefijos idénticos. El seguimiento es rápido porque la imagen y el
prefijo no cambian; una captura nueva sigue pagando el codificador de visión.
paiv no promete que todos los seguimientos sean así de rápidos.

Reducir la imagen no acelera mucho Qwen3-VL: 1440 px y 960 px producen
aproximadamente 1.100 tokens de imagen. El límite de 1600 px ahorra memoria y
bytes sin perder texto pequeño de la interfaz.

---

## 6. Privacidad

1. Solo se contacta `127.0.0.1:11434`. Las URL remotas se rechazan antes de
   cualquier petición. La descarga del modelo la hace Ollama.
2. No hay persistencia: ni instrucciones, ni respuestas, ni capturas, ni fechas
   de uso. El contexto de seguimiento vive solo en memoria y se descarta al
   ocultar, borrar, cambiar de modelo o salir.
3. Las capturas son bytes en memoria. En Wayland el archivo temporal de la
   herramienta tiene permisos del usuario y se elimina al leerlo.
4. Los registros usan una lista blanca de campos (modelo, tiempos, tamaños y
   tipos de error); no pueden contener el contenido de una petición.
5. La configuración solo contiene preferencias.
6. Sin cuentas, telemetría, analítica ni informes de fallos.

---

## 7. Empaquetado

`packaging/paiv.spec` genera un paquete PyInstaller onedir con dos ejecutables que
comparten `_internal`:

- `paiv` — consola, para setup/CLI;
- `paivw` — sin consola (`console=False`), para la bandeja y el inicio automático.

Comportamiento en modo congelado:

- `paths.is_frozen()` lee `sys.frozen`.
- `paths.daemon_executable()` prefiere `paivw`/`paivw.exe` junto al ejecutable.
- `setup` omite la creación del entorno y la prueba de pulsación del atajo.
- `autostart` escribe `Exec="<paivw>" run`, no un comando de Python.
- `doctor` considera válido el entorno incluido en el paquete.
- `paiv` lanza `paivw run` en segundo plano cuando necesita arrancar el daemon.

Construcción:

```sh
PYTHON=.venv/bin/python ./packaging/build.sh
```

Resultado: `dist/paiv/paiv`, `dist/paiv/paivw` y `dist/paiv/_internal`. La
compilación de Linux ocupa unos 194 MB y se probó con setup, bandeja, guía
inicial, tarjeta, seguimientos, presupuesto de contexto, Markdown, región,
ajustes, autostart y salida.

`packaging/build-deb.sh` convierte el mismo paquete onedir en un `.deb`. Instala
en `/usr/lib/paiv`, crea los enlaces `/usr/bin/paiv` y `/usr/bin/paivw`, añade
dos entradas de menú y un icono de 256 px, y deja toda la configuración en la
carpeta del usuario. Las dependencias cubren las bibliotecas Qt/XCB del sistema
que necesita el paquete. El flujo de release publica el `.deb` y su checksum
junto al tar.gz portátil.

En Windows, `packaging/build-windows.ps1` compila el mismo spec y usa Inno Setup
6 para crear un instalador por usuario en `%LOCALAPPDATA%\Programs\paiv`. El
flujo `.github/workflows/release.yml` se activa con etiquetas `v*`: construye el
tar.gz de Linux con `install.sh`, el paquete `.deb`, el instalador `.exe` y el
`.zip` de Windows, y publica todo con sumas SHA-256 en la release de GitHub.

Si existen los secretos `WINDOWS_CERTIFICATE` (PFX en base64) y
`WINDOWS_CERTIFICATE_PASSWORD`, el build firma ambos ejecutables antes de Inno
Setup y después firma el instalador. `packaging/sign-windows.ps1` usa SHA-256,
sello de tiempo DigiCert (RFC 3161) y verifica cada firma con `signtool verify
/pa`. Sin los secretos se genera el mismo build sin firmar; el certificado no se
guarda en el repositorio. Hace falta un certificado OV/EV de confianza y la
reputación de SmartScreen depende del certificado y de las descargas.

---

## 8. Estructura del proyecto

```text
paiv/
├── .github/workflows/
│   └── release.yml              # builds v*, firma y publica la release
├── packaging/
│   ├── entry.py                 # punto de entrada congelado → cli.main
│   ├── paiv.spec                # dos EXE, un COLLECT onedir
│   ├── build.sh                 # PYTHON=... ./packaging/build.sh
│   ├── build-windows.ps1        # PyInstaller + Inno Setup
│   ├── sign-windows.ps1         # firma/verificación Authenticode opcional
│   ├── build-deb.sh             # paquete Debian desde el bundle onedir
│   ├── install-linux.sh         # instalador local para la release Linux
│   ├── linux/                   # entradas de escritorio + icono 256 px
│   └── windows/paiv.iss         # definición del instalador por usuario
├── paiv/
│   ├── cli.py                   # comandos, arranque del daemon, rutas congeladas
│   ├── paths.py                 # configuración/runtime/log/venv y helpers frozen
│   ├── config.py                # preferencias JSON validadas y atómicas
│   ├── logging_setup.py         # registro rotativo con lista blanca de campos
│   ├── platform.py              # detección de SO/sesión/RAM/monitores
│   ├── hotkey.py                # analizar, normalizar y registrar atajos
│   ├── ipc.py                   # instancia única e IPC local con token
│   ├── capture.py               # monitores/regiones mss; fallback Wayland
│   ├── imaging.py               # recorte/reducción/codificación
│   ├── ollama_client.py         # /api/tags, /api/chat en streaming, /api/pull
│   ├── conversation.py          # mensajes multirregistro en memoria
│   ├── presets.py               # plantillas fijas
│   ├── models.py                # catálogo de modelos
│   ├── autostart.py             # .desktop / acceso de Inicio; lanzador frozen
│   ├── doctor.py                # diagnóstico y auditoría del registro
│   ├── wizard/                  # flujo de instalación con biblioteca estándar
│   └── ui/
│       ├── app.py               # daemon, bandeja, ajustes, región, seguimientos
│       ├── coach.py             # guía inicial de bandeja
│       ├── window.py            # estados de la tarjeta, chips, Markdown, reintento
│       ├── worker.py            # hilo QThread de captura/streaming
│       ├── tray.py              # icono y menú de bandeja
│       ├── settings.py          # modelo/atajo/pantalla/presupuesto/autostart
│       ├── region.py            # selector de arrastre y coordenadas globales
│       ├── icon.py              # icono de ojo programático
│       └── theme.py             # paleta, QSS y tamaños
└── tests/                       # pruebas unitarias y de interfaz offscreen
```

---

## 9. Estados de la interfaz

```text
inactivo/bandeja
  └─ abrir ─> esperando ─> capturando ─> procesando (streaming) ─> terminado
                                                  │                    │
                                                  └─ error ─> reintento │
                                                                        └─ seguimiento ─> procesando
```

- **esperando**: campo enfocado, plantillas, botón de región y Clear desactivado.
- **capturando**: tarjeta oculta; el estado indica la captura.
- **procesando**: área de respuesta visible, segundos transcurridos, Ask y
  plantillas desactivados.
- **terminado**: Markdown renderizado, estadísticas, campo limpio y enfocado, y
  contador de seguimientos/tokens junto al campo. El contador se oculta durante
  una petición o cuando el contexto está lleno.
- **contexto lleno**: campo de solo lectura, Ask y plantillas desactivados; Clear
  y Select area siguen disponibles.
- **error**: mensaje y botón Retry; el campo vuelve a ser editable.
- Ocultar/Esc/cerrar: descarta conversación e imagen.
- Región: la tarjeta se oculta, aparece el selector y luego vuelve con el tamaño
  seleccionado y el campo enfocado.

---

## 10. Verificación y límites

| Área | Estado |
|---|---|
| Atajo, tarjeta y streaming en Linux X11 | verificado con entrada sintética XTEST |
| Icono de bandeja y ausencia de ventana en la barra | verificado visualmente en Cinnamon/X11 |
| Guía inicial y preferencia guardada | verificado en vivo |
| Seguimiento sin nueva captura y Markdown | verificado con Ollama real |
| Presupuesto de contexto y estado lleno | verificado con seguimientos reales |
| Contador de seguimientos y tokens | verificado en vivo y renderizado ámbar con presupuesto bajo |
| Captura de región | verificada; región de 501×301, captura de 29 KB |
| Ajustes y escritura de configuración | verificados en vivo |
| Setup, doctor, autostart y salida del paquete Linux | verificados |
| Paquete Debian | construido, inspeccionado, validado y su binario extraído se ejecutó |
| Código y paquete de Windows | instalador generado por GitHub Actions; **no ejecutado** |
| Firma Authenticode de Windows | flujo implementado; no probado sin certificado |
| Wayland | diseñado, **no ejecutado**; región no disponible |
| Teclado físico | no probado; se usó XTEST |
| GPU | no verificada; se usó CPU |

Limitaciones:

- El contexto de seguimiento es solo memoria y se descarta al ocultar, limpiar o
  cambiar de modelo.
- La estimación de tokens usa caracteres, no el tokenizador exacto del modelo, y
  no incluye la imagen.
- La captura de región depende de coordenadas absolutas de X11/Windows; Wayland
  solo captura el escritorio completo.
- La bandeja depende del escritorio; no hay ventana alternativa para no crear una
  entrada en la barra de tareas.
- Una petición cancelada deja de mostrarse, pero Ollama puede seguir generando.
- Windows y macOS no están verificados; macOS no es compatible.
- Los paquetes PyInstaller son grandes (unos 194 MB en Linux) por incluir Qt.
