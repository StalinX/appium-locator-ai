<p align="center">
  <img src="sprt.png" alt="Logo de SpectraQA" width="220">
</p>

# SpectraQA — Appium Locator Inspector

**Creado por el Ing. Stalin Patricio Riofrio Terrazas**, magíster en Ciberseguridad.

7 años de experiencia en QA funcional y automatización de pruebas, más 1 año dirigiendo equipos de alto rendimiento.

Inspector web local para **Android e iOS**: consulta Appium y ADB, crea sesiones con las capabilities que tú ingreses, captura el XML de pantalla y genera localizadores por las reglas de [REGLAS_LOCALIZADORES.md](REGLAS_LOCALIZADORES.md). No envía el XML a servicios externos ni usa IA en esta etapa.

## 1. Qué debes tener instalado previamente

| Componente | macOS | Windows | Para qué sirve |
| --- | --- | --- | --- |
| [Python](https://www.python.org/downloads/) 3.9 o posterior | Sí, comando `python3` | Sí, habilita **Add Python to PATH** en el instalador | Ejecutar la web |
| [Node.js y npm](https://nodejs.org/) | Sí | Sí | Instalar y ejecutar Appium |
| Appium Server 2 | Sí | Sí | Conectar con el dispositivo |
| Navegador actualizado | Sí | Sí | Usar la herramienta y descargar videos |
| JDK 17 y Android SDK | Para Android | Para Android | Ejecutar UiAutomator2 y las herramientas Android |
| [Android Studio](https://developer.android.com/studio) | Recomendado para Android | Recomendado para Android | Instalar el SDK y crear emuladores |
| Xcode completo y herramientas de línea de comandos | Solo para iOS | No disponible | Ejecutar XCUITest/WebDriverAgent |

Para una instalación nueva con Appium 2 puedes usar Node.js 22. Si ya tienes Appium funcionando con tu automatización, conserva las versiones compatibles de tu entorno en vez de reinstalarlas.

**La web usa únicamente la biblioteca estándar de Python:** no necesita `pip install`, entorno virtual, npm en la carpeta del proyecto ni Appium Inspector de escritorio. Node.js, Java y el SDK son requisitos de Appium/Android, no del servidor web. El paquete `Appium-Python-Client` solo se necesita si vas a ejecutar los ejemplos Python generados, no para usar la web.

### Compatibilidad

- **Android:** la web y Appium pueden ejecutarse en macOS o Windows.
- **iOS:** Appium debe ejecutarse en un **Mac**, con Xcode y WebDriverAgent configurados. Instalar la web en Windows no permite automatizar iOS localmente.
- La herramienta contempla Windows, pero aún no se ha validado en un equipo Windows real. iOS tampoco se ha probado con un dispositivo real en este proyecto.
- LambdaTest y la integración con IA están fuera de esta versión.

## 2. Preparar Appium y el dispositivo (una sola vez)

### Appium para Android, tanto en macOS como en Windows

Si todavía no tienes Appium, ejecuta en Terminal o PowerShell:

```text
npm install -g appium@2
appium driver install uiautomator2@4
appium --version
appium driver list --installed
```

Estos comandos mantienen Appium en la versión mayor 2 y UiAutomator2 en la 4, compatibles entre sí. No instales el driver más reciente sin comprobar su compatibilidad con tu versión de Appium. Si el driver ya aparece instalado, no repitas su instalación.

En Android Studio:

1. Abre **SDK Manager** e instala la plataforma Android que necesites.
2. En **SDK Tools**, instala **Android SDK Platform-Tools**, **Android SDK Build-Tools** y, si usarás emulador, **Android Emulator**.
3. En **Device Manager**, crea un dispositivo virtual con una imagen compatible con la arquitectura de tu equipo e inícialo. Espera a que termine de arrancar.
4. Como alternativa, conecta un Android físico por USB, habilita **Opciones de desarrollador → Depuración USB** y acepta la autorización de la computadora. En Windows puede ser necesario instalar el driver USB del fabricante.

Configura `JAVA_HOME` apuntando a tu JDK 17 y `ANDROID_HOME` a la ruta del SDK indicada por Android Studio. Agrega `platform-tools` al `PATH`. Ejemplos para la terminal actual:

**macOS (Terminal):**

```bash
export JAVA_HOME=$(/usr/libexec/java_home -v 17)
export ANDROID_HOME="$HOME/Library/Android/sdk"
export PATH="$JAVA_HOME/bin:$ANDROID_HOME/platform-tools:$PATH"
java -version
adb devices -l
```

**Windows (PowerShell):**

```powershell
# Sustituye esta ruta por la carpeta real de tu JDK 17.
$env:JAVA_HOME = "C:\Program Files\Java\jdk-17"
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
$env:Path = "$env:JAVA_HOME\bin;$env:ANDROID_HOME\platform-tools;$env:Path"
java -version
adb devices -l
```

Estos ajustes no son permanentes. En macOS puedes añadirlos a tu configuración de shell; en Windows, a **Variables de entorno** del usuario. Si no los guardas, repítelos en la terminal donde iniciarás Appium.

`adb devices -l` debe mostrar el dispositivo en estado **device**, no `offline` ni `unauthorized`. Comprueba además que responde:

```bash
adb -s emulator-5554 shell getprop ro.build.version.release
```

Sustituye `emulator-5554` por el identificador de tu dispositivo. Debe devolver la versión de Android sin quedarse esperando.

### Preparación adicional para iOS (solo macOS)

1. Instala Xcode completo, ábrelo y completa la instalación de componentes y la aceptación de su licencia.
2. Selecciona la instalación de Xcode en **Settings → Locations → Command Line Tools**.
3. Instala un runtime de iOS y abre un simulador desde Xcode, o conecta y autoriza tu iPhone.
4. Instala un driver XCUITest compatible con Appium 2; para una instalación nueva puedes usar:

   ```bash
   appium driver install xcuitest@9
   xcodebuild -version
   xcrun simctl list devices booted
   ```

5. Para un iPhone físico debes configurar también firma, equipo de desarrollo, modo desarrollador y WebDriverAgent según la [documentación de XCUITest](https://appium.github.io/appium-xcuitest-driver/). Esto debe funcionar en Appium antes de crear la sesión desde esta web.
6. La grabación de video de iOS puede requerir **FFmpeg** en el Mac que ejecuta Appium, según el driver.

## 3. Descargar o copiar la herramienta

Copia o descomprime el proyecto en una carpeta donde tengas permiso de escritura. Mantén juntos:

- `app.py`
- `web/index.html`
- `iniciar.sh` y `iniciar.bat`
- `REGLAS_LOCALIZADORES.md` y este `README.md`

Puedes incluir `test_app.py` para ejecutar las pruebas. **No copies `venv/` de otra computadora**; no hace falta para esta web. No distribuyas `pantalla_actual.xml`, capturas ni capabilities que contengan información sensible. El archivo XML se genera al capturar.

## 4. Ejecutar en macOS

**Terminal 1: iniciar Appium** (con el dispositivo ya encendido y el entorno configurado):

```bash
appium
```

Déjala abierta. Appium debe escuchar en `http://127.0.0.1:4723`.

**Terminal 2: iniciar la herramienta:**

```bash
cd "/ruta/donde/copiaste/appium-locator-ai"
python3 --version
python3 app.py
```

También puedes usar `bash iniciar.sh` desde esa carpeta.

Abre **http://127.0.0.1:8000** en el navegador. Mantén ambas terminales abiertas.

## 5. Ejecutar en Windows

**PowerShell 1: iniciar Appium** (con el dispositivo ya encendido y el entorno configurado):

```powershell
appium
```

Si PowerShell bloquea `appium.ps1`, usa `appium.cmd` sin cambiar la política de ejecución.

**PowerShell 2: iniciar la herramienta:**

```powershell
cd "C:\ruta\donde\copiaste\appium-locator-ai"
py -3 --version
.\iniciar.bat
```

También puedes hacer doble clic en `iniciar.bat`, o ejecutar `py -3 app.py`. Si instalaste Python sin el lanzador `py`, usa `python app.py` y verifica antes `python --version`.

Abre **http://127.0.0.1:8000** en el navegador. Mantén ambas terminales abiertas.

### Comprobar y detener los servicios

Abre **http://127.0.0.1:4723/status** en el navegador: debe responder con un JSON de Appium. Esto confirma que el servidor responde, **no** que exista una sesión conectada.

Para detener la web, pulsa **Ctrl+C** en su terminal. Appium se detiene por separado con **Ctrl+C** en la suya. Antes de cerrar, termina el flujo, descarga el video si lo grabaste y cierra la sesión desde la web si ya no la necesitas.

Después de modificar el código Python debes reiniciar la web; después recarga el navegador con **Cmd+Shift+R** en macOS o **Ctrl+Shift+R** en Windows.

## 6. Configuración opcional

La configuración predeterminada usa Appium local en el puerto 4723 y la web en el 8000:

| Variable | Uso | Por defecto |
| --- | --- | --- |
| `APPIUM_URL` | URL del servidor Appium | `http://127.0.0.1:4723` |
| `ADB_PATH` | Ruta completa a `adb` | autodetección |
| `INSPECTOR_PORT` | Puerto de la web | `8000` |
| `SESSION_TIMEOUT` | Segundos de espera al crear sesión | `180` |
| `TAP_SETTLE_SECONDS` | Espera tras acciones del flujo antes de actualizar la captura | `1.0` |

La herramienta busca `adb` en `PATH`, `ANDROID_HOME`, `ANDROID_SDK_ROOT` y las ubicaciones habituales del SDK; `ADB_PATH` permite indicar su ruta explícita. Esto no reemplaza la configuración del SDK que necesita Appium.

**macOS:**

```bash
ADB_PATH="$HOME/Library/Android/sdk/platform-tools/adb" INSPECTOR_PORT=8001 python3 app.py
```

**Windows (PowerShell):**

```powershell
$env:ADB_PATH = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
$env:INSPECTOR_PORT = "8001"
py -3 app.py
```

Con estos ejemplos, abre `http://127.0.0.1:8001`. Si Appium usa otro puerto o una ruta base distinta, configura `APPIUM_URL` con la URL completa antes de iniciar la web.

## Uso

1. Revisa que **Appium local** y **Dispositivos Android (ADB)** estén disponibles.
2. Selecciona una sesión activa, o abre **Iniciar una sesión (Android o iOS)**: elige la plataforma, pulsa **Cargar plantilla**, ajusta las capabilities (JSON) y pulsa **Iniciar sesión**. Las claves no estándar W3C reciben el prefijo `appium:` automáticamente.
3. Navega en el dispositivo y pulsa **Capturar XML**. El XML se guarda en `pantalla_actual.xml`.
4. Selecciona un elemento para ver el localizador, el código Python y el XPath alternativo. **Tocar elemento en dispositivo** hace tap en el centro del elemento y recaptura.

Ejemplo mínimo de capabilities Android para una aplicación **ya instalada** (sustituye identificador, package y activity):

```json
{
  "platformName": "Android",
  "appium:automationName": "UiAutomator2",
  "appium:udid": "emulator-5554",
  "appium:deviceName": "emulator-5554",
  "appium:appPackage": "com.ejemplo.app",
  "appium:appActivity": "com.ejemplo.app.MainActivity",
  "appium:noReset": true
}
```

Para instalar un APK agrega `appium:app` con su ruta absoluta **en la computadora que ejecuta Appium**. En JSON para Windows usa `/` (`C:/apps/app.apk`) o escapa las barras (`C:\\apps\\app.apk`). No reutilices rutas `/Users/...` de macOS en Windows. Para iOS usa la plantilla **iOS** de la web y ajusta `udid`, `deviceName`, `platformVersion` y `bundleId` o `app`.

No uses `noReset: true` junto con `fullReset: true`. La clave correcta es `appium:fullReset`, no `appium:appium.fullReset`.

Prioridad Android: Accessibility ID (`content-desc`), ID (`resource-id`), UiAutomator, XPath. Prioridad iOS: Accessibility ID (`name`), Predicate String (`type` + `label`). Los valores dinámicos (montos, fechas, correos) se descartan.

Las capabilities se envían solo a tu servidor Appium y no se guardan. No compartas `pantalla_actual.xml` ni capabilities con credenciales: pueden contener datos sensibles.

## Pruebas

```bash
python3 -m unittest -v
```

En Windows también puedes ejecutar `py -3 -m unittest -v`.

## Grabar flujo E2E

En la pestaña **Grabar flujo E2E**: con una sesión activa pulsa *Iniciar grabación*, haz clic sobre la captura en el orden de tu flujo (cada clic se ejecuta en el dispositivo) y solo se guardan los localizadores de los elementos tocados. Al terminar, *Terminar flujo* genera el código Python. Si en el punto del clic no hay un elemento identificable, no se ejecuta el toque.

Para escribir, cambia **Acción** a **Seleccionar campo para escribir**, pulsa el interior del campo en la captura, ingresa el texto en el formulario y pulsa **Enviar texto y grabar paso**. Por defecto reemplaza el contenido; desmarca la opción para agregar texto. Después vuelve a **Hacer clic** para continuar navegando.

Funciona con campos nativos Android e iOS. Si el campo no tiene identificador, usa un XPath por tipo sin índices y solo envía texto si identifica un único elemento; ante ambigüedad muestra un error. El texto se envía únicamente a tu Appium, no se incluye en los pasos ni en el código generado: el ejemplo Python lo solicita con `getpass` al ejecutarlo. La captura del dispositivo puede mostrar lo escrito; usa datos de prueba y no compartas capturas con información sensible.

Variable opcional: `TAP_SETTLE_SECONDS` (por defecto 1.0) espera tras cada toque antes de refrescar la captura.

### Video opcional (macOS y Windows)

Antes de iniciar el flujo, marca **Grabar video del flujo** (desmarcado por defecto). Al pulsar **Iniciar grabación** se inicia también la grabación de pantalla mediante Appium. Pulsa **Terminar flujo** y después **Descargar video MP4**: el navegador lo guarda en Descargas o en la ubicación que elijas según su configuración. Puedes terminar incluso sin pasos.

La grabación está limitada a **180 segundos**; termina y descarga antes de ese límite. Requiere que el dispositivo y el driver de Appium soporten `start_recording_screen` y `stop_recording_screen`. En iOS, Appium debe ejecutarse en macOS y puede requerir FFmpeg instalado allí, según el driver. No necesitas instalar paquetes Python adicionales.

El video se mantiene temporalmente en memoria, no se guarda automáticamente en la carpeta del proyecto ni se sube a terceros. Descárgalo antes de recargar o cerrar la pestaña. Puede contener datos bancarios o texto introducido: usa datos de prueba. Mientras graba, no cambies ni cierres la sesión. Si recuperar el video falla, los pasos y el código se conservan; puedes pulsar **Terminar flujo** para reintentar, aunque Appium no garantiza recuperar una grabación ya consumida o una sesión cerrada.

## Solución de problemas

| Problema | Qué revisar |
| --- | --- |
| `python`, `python3`, `py`, `npm` o `appium` no se reconoce | Instala el componente y comprueba su `PATH`. Abre una terminal nueva después de instalarlo. En Windows prueba `appium.cmd` si el problema es el script de PowerShell. |
| Appium no responde | Verifica que su terminal siga abierta y que `/status` responda en el puerto configurado. No basta con abrir la web. |
| No hay sesiones / no aparece XML | Crea una sesión desde las capabilities; detectar Appium o un dispositivo no crea una sesión automáticamente. |
| No se encontró `adb` | Instala Platform-Tools y revisa `PATH`, `ANDROID_HOME` o `ADB_PATH`. |
| Dispositivo `unauthorized` | Desbloquea el Android y acepta la autorización de depuración USB. |
| Dispositivo `offline` o `adbExecTimeout` | Comprueba `adb shell getprop` como se indica arriba. Reinicia el emulador, usando **Cold Boot Now** en Device Manager si hace falta. Si responde pero es lento, puedes añadir `"appium:adbExecTimeout": 60000`; aumentar el tiempo no arregla un dispositivo congelado. |
| No se encuentra Java, SDK o driver Appium | Revisa `JAVA_HOME`, `ANDROID_HOME` y `appium driver list --installed` en la terminal donde inicias Appium. |
| No se puede instalar o abrir la aplicación | Revisa la ruta del APK/IPA, el dispositivo, la versión y los identificadores de la aplicación en las capabilities. Usa el error de la terminal de Appium para el diagnóstico. |
| Puerto 8000 ocupado | Detén la instancia anterior o configura `INSPECTOR_PORT` con otro puerto disponible. |
| El video no está disponible | Revisa que el driver soporte grabación, las dependencias de iOS y el límite de 180 segundos. El flujo puede usarse con la casilla de video desmarcada. |
| Error de permisos al capturar XML | Ejecuta el proyecto desde una carpeta con permiso de escritura: se guarda `pantalla_actual.xml` allí. |

No expongas los puertos de esta herramienta ni de Appium a Internet. La web es una herramienta local sin autenticación; utiliza datos de prueba.
