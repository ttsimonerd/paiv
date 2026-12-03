# paiv — Visión de pantalla con IA local

[English](README.md) · **Español** · [Arquitectura](docs/ARCHITECTURE.es.md) · [Architecture](docs/ARCHITECTURE.md)

paiv es un asistente de pantalla que vive en la **bandeja del sistema**. Pulsas
un atajo, haces una pregunta sobre lo que se ve en pantalla y recibes la respuesta
en una tarjeta flotante. Todo ocurre en tu ordenador: **sin cuenta, sin clave de
API y sin historial guardado**. Los modelos locales son lo habitual; paiv también
puede usar los modelos en la nube de Ollama a través de tu propio servidor Ollama
con sesión iniciada.

Usa modelos de visión locales servidos por [Ollama](https://ollama.com). Las
capturas se mantienen en memoria, se envían solo a `127.0.0.1` y se descartan al
ocultar la tarjeta.

paiv no abre una ventana de aplicación normal ni añade un icono a la barra de
tareas. Solo verás un pequeño icono en la bandeja; la tarjeta, los ajustes y el
selector de región aparecen únicamente mientras los usas.

---

## Requisitos

- **Linux con X11** o **Windows 10/11**. En Wayland funciona con limitaciones
  (ver [Wayland](#wayland)).
- **Ollama** instalado y en ejecución.
- El **paquete independiente** (no necesita Python) o **Python 3.11 – 3.13** para
  instalar desde el código.
- Unos **5 GB** de espacio para la aplicación y un modelo 4B.

En un portátil sin GPU con 14 GB de RAM, el modelo 4B tarda aproximadamente
**40–55 segundos** en una captura nueva; el 2B tarda **25–35 segundos**. Una
pregunta de seguimiento sobre la misma captura puede responder en **alrededor de
1 segundo**, porque Ollama reutiliza la caché del prefijo. Las respuestas se
muestran en streaming.

---

## Instalación

### 1. Instala y arranca Ollama

Descárgalo desde <https://ollama.com/download> y abre la aplicación, o ejecuta:

```sh
ollama serve
```

Comprueba que responde:

```sh
ollama --version
```

### 2. Opción rápida — descarga desde GitHub Releases

Descarga la última versión desde
<https://github.com/ttsimonerd/paiv/releases/latest>.

**Windows:** ejecuta `paiv-<version>-windows-x64-setup.exe`. Se instala solo
para tu usuario (sin pedir administrador) en
`%LOCALAPPDATA%\Programs\paiv` y abre `paiv setup` para elegir el modelo y el
atajo. Si la versión está firmada, Windows muestra un editor verificado. Sin un
certificado configurado no está firmada y SmartScreen puede mostrar *Windows
protegió tu PC*; usa **Más información → Ejecutar de todos modos** solo después
de comprobar el archivo `*.sha256` publicado con la versión. También hay un `.zip`
portátil si prefieres no instalar; incluye **Setup paiv.bat**, **Start paiv.bat**
y **Diagnose paiv.bat**, que mantienen la ventana abierta para que puedas leer
cualquier error.

**Linux (Debian/Ubuntu/Mint):** descarga `paiv_<version>_amd64.deb` e instálalo
con apt:

```sh
sudo apt install ./paiv_<version>_amd64.deb
paiv setup
```

El paquete instala en `/usr/lib/paiv`, añade **paiv** y **paiv Setup** al menú de
aplicaciones y deja la configuración en tu carpeta personal. Se elimina con
`sudo apt remove paiv`.

**Linux (portátil):** descarga `paiv-<version>-linux-x86_64.tar.gz`, extráelo y
ejecuta el instalador incluido:

```sh
tar -xzf paiv-<version>-linux-x86_64.tar.gz
cd paiv-<version>-linux-x86_64
./install.sh
paiv setup
```

`install.sh` no necesita root. Instala en `~/.local/share/paiv` y enlaza `paiv`
y `paivw` en `~/.local/bin`; si esa carpeta no está en `PATH`, el script imprime
la línea que debes añadir a tu perfil de shell.

Cada archivo tiene su `.sha256` correspondiente. Estas versiones son la forma
más sencilla de instalar; las opciones portátil y desde el código siguen
disponibles.

### 3. Opción portátil (sin Python)

Si descargaste el `.zip` de Windows, extrae **todo** el archivo y haz doble clic
en `Setup paiv.bat` una vez. Después usa `Start paiv.bat` (o `paivw.exe`).
`Diagnose paiv.bat` ejecuta `paiv doctor` y deja la ventana abierta. Los tres
archivos `.bat` están junto a `paiv.exe` y `paivw.exe`.

Si tienes una carpeta `dist/paiv/` en Linux, ejecuta una vez:

```sh
./dist/paiv/paiv setup
```

El asistente del paquete comprueba Ollama, elige el modelo, guarda la
configuración y muestra el lanzador de bandeja. Después arranca paiv con:

```sh
./dist/paiv/paivw
```

Mantén juntos `paiv`, `paivw` y la carpeta `_internal`; comparten las librerías.
En Windows el ejecutable de bandeja es `paivw.exe`.

### 4. Opción desde el código

```sh
cd paiv
python3 -m paiv setup          # Linux
py -3.12 -m paiv setup        # Windows, desde la raíz del repositorio
```

En Windows también puedes hacer doble clic en `setup-windows.bat`, en la raíz
del repositorio. Ejecuta el comando desde la carpeta del código; si lo ejecutas
desde otra carpeta, Python no encuentra el paquete `paiv`. Si `python` es 3.14
o posterior, usa `py -3.12`, porque PySide6 todavía no publica paquetes para
3.14.

El asistente:

- comprueba el sistema y Ollama;
- elige un intérprete de Python compatible;
- crea un entorno privado (unos 130 MB, solo la primera vez);
- descarga el modelo que elijas;
- te pide pulsar el atajo para comprobarlo.

No usa `sudo`, no ejecuta `curl | sh` y no instala nada en todo el sistema.

Al terminar te indica el lanzador que debes usar:

- Linux: `~/.config/paiv/venv/bin/paiv`
- Windows: `%APPDATA%\paiv\venv\Scripts\paiv.cmd`

En los ejemplos siguientes se usa `paiv`; utiliza la ruta completa salvo que
añadas esa carpeta al `PATH`. Puedes volver a ejecutar `paiv setup` cuando
quieras: omite lo que ya esté instalado.

---

## Primera puesta en marcha

Al arrancar por primera vez aparece una **guía de bandeja** en la esquina
inferior derecha. Explica:

1. que el icono del ojo vive en la bandeja;
2. que un clic izquierdo abre la tarjeta y uno derecho abre el menú;
3. el atajo de teclado;
4. cómo capturar una región y dónde están los ajustes.

Pulsa **Got it** para cerrarla. No vuelve a aparecer. Si quieres abrir los
ajustes desde la guía, usa **Open settings**.

El icono de paiv debe quedar en la bandeja del sistema. No aparece como una
ventana normal en la barra de tareas.

---

## Uso diario

1. **Abre paiv** con el atajo **Ctrl + Alt + Space**, con un clic izquierdo en el
   icono de la bandeja o ejecutando `paiv`.
2. Escribe una instrucción, por ejemplo *“¿Qué significa este error?”* o
   *“Resuelve la pregunta de la pantalla”*. Los botones **Explain / Summarise /
   Solve / Translate** rellenan la instrucción; no la envían solos.
3. Pulsa **Enter**. La tarjeta se oculta para no salir en su propia captura,
   vuelve a aparecer y muestra la respuesta en streaming.
4. **Pregunta de seguimiento:** cuando termina una respuesta, el campo cambia a
   “Ask a follow-up…”. La captura sigue en memoria, así que no se hace otra
   captura y suele ser mucho más rápido.
5. **Empieza de nuevo:** **Clear** borra la conversación y la captura. **Esc**,
   el botón de cerrar, el atajo o el icono de la bandeja también ocultan la
   tarjeta y olvidan el contexto.

La tarjeta se puede arrastrar y siempre queda encima. **Copy** copia el texto
original de la respuesta; las respuestas terminadas se muestran con formato
Markdown (listas, bloques de código y enlaces).

### Contador de contexto

Junto al campo de texto aparece un contador como:

```text
2 left · 1.244 tok
```

Indica las preguntas de seguimiento y los **tokens de texto estimados** que
quedan. Se mantiene visible mientras escribes. El contador se pone **ámbar**
cuando queda una sola pregunta o aproximadamente el 15 % de los tokens.

Por defecto una conversación admite **6 seguimientos o unos 3.000 tokens
estimados**, lo que ocurra primero. Ambos límites se cambian en **Settings**. La
estimación usa unos 4 caracteres por token y no incluye los tokens de la imagen.
Al agotarse el presupuesto, la tarjeta muestra **context full** y pide pulsar
**Clear** o seleccionar otra área.

### Captura de una región

Pulsa **Select area** en la tarjeta o elige **Ask about a region…** en el menú de
la bandeja. La pantalla se oscurece; arrastra un rectángulo y suéltalo. La tarjeta
vuelve con el tamaño seleccionado y solo se envía esa región al modelo.

Pulsa **Esc** o haz clic derecho mientras seleccionas para cancelar.

La captura de región funciona en **X11 y Windows**. En Wayland paiv captura todo
el escritorio y lo explica si intentas usar la región.

### Menú de la bandeja

Haz clic derecho en el icono:

| Opción | Acción |
|---|---|
| **Open paiv** | Muestra u oculta la tarjeta. El clic izquierdo también alterna. |
| **Ask about a region…** | Inicia el selector de región. |
| **Quick ask** | Rellena la instrucción con una plantilla. |
| **Settings…** | Abre la tarjeta de ajustes. |
| **Start at login** | Activa o desactiva el inicio automático. |
| **Quit paiv** | Detiene el proceso en segundo plano. |

### Ajustes

Desde **Settings** puedes cambiar:

- **Model** — modelo de visión instalado en Ollama;
- **Hotkey** — atajo global;
- **Capture** — pantalla bajo el cursor, principal o todas;
- **Context budget** — número de seguimientos (1–50) y tokens estimados
  (250–50.000);
- **Start paiv at login** — inicio automático.

Los cambios se aplican al guardar. Si el nuevo atajo no se puede registrar, paiv
restaura el anterior y muestra el error. Cambiar de modelo descarta la
conversación actual, porque la captura pertenece al contexto del modelo anterior.

### Comandos

| Comando | Qué hace |
|---|---|
| `paiv` | Muestra la tarjeta; arranca el daemon si hace falta. |
| `paiv run` | Ejecuta solo el proceso en segundo plano. |
| `paiv toggle` | Muestra u oculta la tarjeta (útil en Wayland). |
| `paiv quit` | Detiene el daemon. |
| `paiv setup` | Instala, repara o cambia modelos y atajos. |
| `paiv config` | Muestra o cambia ajustes. |
| `paiv doctor` | Comprueba dependencias, Ollama, modelo, atajo y privacidad. |
| `paiv autostart` | Activa el inicio automático; `--remove` lo desactiva. |

Cambios desde la terminal:

```sh
paiv config --model qwen3-vl:2b-instruct
paiv config --hotkey "ctrl+alt+k"
paiv config --monitor primary
paiv config --max-long-side 1200
```

Reinicia con `paiv quit` y `paiv` para aplicar cambios hechos por CLI. Los cambios
hechos en la tarjeta de ajustes se aplican sin reiniciar.

La configuración está en `~/.config/paiv/config.json`
(`%APPDATA%\paiv\config.json` en Windows). Solo contiene preferencias; nunca
instrucciones, respuestas, capturas ni fechas de uso.

---

## Modelos en la nube (opcional)

paiv también puede usar los modelos en la nube de Ollama, por ejemplo
`gemma4:31b-cloud`. Se ejecutan en la nube de Ollama, pero se accede a ellos a
través de tu propio servidor Ollama local, así que paiv solo habla con
`127.0.0.1`.

1. Inicia sesión en la máquina que ejecuta Ollama: `ollama signin`.
2. Comprueba que el modelo responde: `ollama run gemma4:31b-cloud "hola"`.
3. Elígelo en `paiv setup`, en la tarjeta de ajustes o con
   `paiv config --model gemma4:31b-cloud`.

Los modelos en la nube no se descargan, así que no aparecen en `ollama list` y
paiv no ejecuta `ollama pull` para ellos. Necesitan internet, una versión
reciente de Ollama y créditos disponibles. Si una petición falla con un error de
autorización o de “no encontrado”, ejecuta `ollama signin` de nuevo y confirma
la etiqueta con `ollama run <etiqueta>`.

---

## Wayland

Wayland no permite que una aplicación capture un atajo global ni lea la pantalla
directamente. En Wayland:

1. Asigna un atajo del escritorio al lanzador con `toggle`:
   `~/.config/paiv/venv/bin/paiv toggle`
   - GNOME: Ajustes → Teclado → Ver y personalizar atajos → Personalizado → **+**
   - KDE: Preferencias del sistema → Atajos → Personalizado → **Añadir comando…**
2. Instala una herramienta de captura: `grim` (sway/Hyprland),
   `gnome-screenshot` (GNOME) o `spectacle` (KDE).

paiv usa esa herramienta para capturar **todo el escritorio** en Wayland. La
captura de región y la selección de pantalla bajo el cursor solo están
disponibles en X11 y Windows. El archivo temporal de la herramienta se crea con
permisos del usuario en el directorio de ejecución de paiv y se borra
inmediatamente después de leerlo.

---

## Privacidad

Son invariantes de diseño, no promesas:

- El único destino de red es **`http://127.0.0.1:11434`** (Ollama). Las URL
  remotas se rechazan en la validación y en el cliente. La descarga del modelo
  la realiza Ollama. Si eliges un modelo en la nube, el propio proceso de Ollama
  reenvía la petición a `ollama.com`; paiv sigue contactando solo con la
  dirección local.
- **No hay historial guardado.** Mientras la tarjeta está abierta, las preguntas
  de seguimiento reutilizan una captura y una lista de mensajes en memoria. Se
  descartan al ocultar, borrar, cambiar de modelo o salir. Nada se escribe en
  disco y nada sobrevive a un reinicio.
- **No se guardan capturas en disco.** En Wayland, el archivo temporal de la
  herramienta se lee y se elimina de inmediato.
- **Los registros no contienen contenido.** Solo incluyen modelo, tiempos,
  tamaños y tipos de error. `paiv doctor` audita el archivo de registro.
- **Sin cuentas, telemetría, analítica ni informes de fallos.**
- La configuración solo contiene ajustes.

El registro está en `~/.local/state/paiv/logs/paiv.log` en Linux
(`%LOCALAPPDATA%\paiv\logs\paiv.log` en Windows) y rota a los 512 KB.

---

## Inicio automático

```sh
paiv autostart          # arranca al iniciar sesión, sin ventana
paiv autostart --remove
```

Linux usa `~/.config/autostart/paiv.desktop`; Windows usa un archivo en la
carpeta de Inicio. La instalación desde el código arranca el lanzador creado por
el asistente. El paquete independiente arranca **`paivw run`**, sin consola.

---

## Empaquetado independiente

El empaquetado usa PyInstaller en modo **onedir**. Dos ejecutables comparten un
solo paquete:

- `paiv` — aplicación de consola para `setup`, `doctor`, `config`, `toggle` y
  `autostart`;
- `paivw` — daemon de bandeja sin consola, usado al iniciar sesión.

Para construir desde el código, con el entorno del proyecto:

```sh
PYTHON=.venv/bin/python ./packaging/build.sh
./packaging/build-deb.sh
```

Resultado:

```text
dist/paiv/paiv
dist/paiv/paivw
dist/paiv/_internal
dist/paiv_0.1.4_amd64.deb
```

La compilación de Linux se probó aquí (unos **194 MB**). En Windows se usa el
mismo spec de PyInstaller y Inno Setup 6:

```powershell
./packaging/build-windows.ps1 -Version 0.1.4
```

Genera `dist/paiv-0.1.4-windows-x64-setup.exe` y el `.zip` portátil. El flujo de
GitHub Actions con etiquetas `v*` compila ambas plataformas y publica los
archivos automáticamente; el `.exe` se compila en un runner Windows, no aquí.

### Firma de código en Windows

El flujo firma `paiv.exe`, `paivw.exe` y el instalador de Inno Setup si existen
estos secretos del repositorio:

- `WINDOWS_CERTIFICATE` — PFX codificado en base64 con el certificado y su clave
  privada.
- `WINDOWS_CERTIFICATE_PASSWORD` — contraseña del PFX.

Configúralos sin subir el certificado al repositorio:

```sh
base64 -w0 code-signing.pfx | gh secret set WINDOWS_CERTIFICATE
gh secret set WINDOWS_CERTIFICATE_PASSWORD
```

El flujo usa SHA-256, sella la hora con DigiCert (RFC 3161) y comprueba cada
firma con `signtool verify /pa`. Sin los secretos se genera un instalador sin
firmar. Hace falta un certificado OV o EV de confianza; el proyecto no puede
proporcionarlo. SmartScreen se basa en reputación: un certificado OV puede
seguir mostrando aviso hasta acumular descargas, mientras que un EV suele
ganar reputación de inmediato. Los certificados EV en token físico no se pueden
usar como PFX y requieren un servicio de firma en la nube.

---

## Solución de problemas

Primero ejecuta:

```sh
~/.config/paiv/venv/bin/paiv doctor
```

En el paquete independiente usa `dist/paiv/paiv doctor`.

| Problema | Solución |
|---|---|
| El atajo no hace nada | Otro programa o el escritorio lo ocupa. Ejecuta `paiv setup`, elige otro atajo y pruébalo. En Wayland asigna `paiv toggle` en los ajustes del escritorio. |
| No aparece el icono de bandeja | El escritorio no ofrece bandeja del sistema. Usa el atajo o `paiv toggle`; revisa `tray.unavailable` en el registro. |
| La captura de región no está disponible | Wayland no permite recortar una región. Usa la captura completa o inicia una sesión X11. |
| “Ollama isn't running” | Abre Ollama o ejecuta `ollama serve`. |
| “The model isn't installed” | Ejecuta `paiv setup` o `ollama pull <modelo>`. |
| Errores con un modelo en la nube | Ejecuta `ollama signin` en la máquina que ejecuta Ollama y comprueba la etiqueta con `ollama run <etiqueta>`. Necesita internet, Ollama actualizado y créditos; `ollama pull` no hace falta. |
| “Could not take a screenshot” en X11 | mss no pudo leer la pantalla; paiv reintenta con `gnome-screenshot`, `spectacle` o `grim`. Instala uno (`sudo apt install gnome-screenshot`), asegúrate de que paiv se inicia dentro de la sesión gráfica y vuelve a intentarlo. |
| El atajo guardado falla | La tarjeta de ajustes muestra el error y restaura el atajo anterior. |
| Las respuestas de seguimiento no tienen relación | Oculta y abre la tarjeta, o pulsa **Clear**, para empezar con una captura nueva. Cambiar de modelo también borra el contexto. |
| Wayland: “Screen capture failed” | Instala `grim`, `gnome-screenshot` o `spectacle`. |
| La tarjeta aparece en la captura | Espera un momento y reintenta; un compositor lento puede necesitar más tiempo. |
| Las respuestas son lentas | Es normal sin GPU. Usa el modelo 2B desde **Settings** o con `paiv config --model qwen3-vl:2b-instruct`. La aceleración por GPU no se verificó en este equipo. |
| “Run `paiv setup` first” | Faltan los paquetes de interfaz en ese intérprete. Usa la ruta del lanzador que imprimió el asistente. |

Registro: `~/.local/state/paiv/logs/paiv.log`.

---

## Desinstalación

```sh
paiv autostart --remove
paiv quit
rm -rf ~/.config/paiv
```

En el paquete independiente, borra también su carpeta `dist/paiv/`.

Si instalaste el `.deb`, desinstálalo con `sudo apt remove paiv`. El paquete
portátil se elimina borrando `~/.local/share/paiv` y los dos enlaces de
`~/.local/bin`.

En Windows desinstala **paiv** desde **Configuración → Aplicaciones → Aplicaciones
instaladas** (o ejecuta el desinstalador en `%LOCALAPPDATA%\Programs\paiv`).
Después borra `%APPDATA%\paiv` si quieres eliminar también las preferencias. Los
modelos siguen en Ollama; puedes borrarlos con
`ollama rm qwen3-vl:4b-instruct`.

---

## Limitaciones conocidas

- **Windows** está escrito contra APIs documentadas, pero no se ejecutó en una
  máquina Windows. GitHub Actions genera el instalador `.exe`; ese binario aún
  necesita una prueba de extremo a extremo en Windows.
- **Wayland** captura todo el escritorio mediante herramientas externas; la API
  de portal XDG no está implementada y la captura de región no está disponible.
- **macOS** no es compatible.
- **El contexto de seguimiento es solo memoria.** Se borra al ocultar, limpiar o
  cambiar de modelo. Los límites son 6 seguimientos / 3.000 tokens estimados por
  defecto y se configuran en **Settings**.
- **La bandeja depende del escritorio.** Sin bandeja quedan el atajo y la CLI,
  pero no hay icono donde hacer clic.
- Una petición cancelada deja de mostrarse, pero Ollama puede seguir generando
  hasta terminar la respuesta actual.
- Sin GPU, una captura nueva tarda decenas de segundos; es una limitación del
  hardware.

---

## Documentación técnica

- [README técnico en inglés](README.md)
- [Arquitectura en español](docs/ARCHITECTURE.es.md)
- [Architecture in English](docs/ARCHITECTURE.md)

Para desarrollo:

```sh
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -q
```

Las pruebas de interfaz usan `QT_QPA_PLATFORM=offscreen`.
