import base64
import binascii
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parent
WEB_ROOT = ROOT / "web"
XML_PATH = ROOT / "pantalla_actual.xml"
APPIUM_URL = os.environ.get("APPIUM_URL", "http://127.0.0.1:4723").rstrip("/")
HOST = os.environ.get("INSPECTOR_HOST", "127.0.0.1")
PORT = int(os.environ.get("INSPECTOR_PORT", "8000"))
REQUEST_TIMEOUT = 10
SESSION_TIMEOUT = int(os.environ.get("SESSION_TIMEOUT", "180"))
TAP_SETTLE_SECONDS = float(os.environ.get("TAP_SETTLE_SECONDS", "1.0"))
MAX_REQUEST_SIZE = 64 * 1024

DYNAMIC_VALUE = re.compile(
    r"(?i)([$€£]\s?\d|\d[\d.,]*\s?(?:cop|usd|eur|%|años?)\b|"
    r"\b\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?\b|"
    r"\b\d{4}-\d{2}-\d{2}\b|\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b)"
)
BOUNDS = re.compile(r"^\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]$")
W3C_STANDARD_CAPABILITIES = {
    "browserName",
    "browserVersion",
    "platformName",
    "acceptInsecureCerts",
    "pageLoadStrategy",
    "proxy",
    "setWindowRect",
    "timeouts",
    "unhandledPromptBehavior",
}
IOS_INTERACTIVE_TYPES = {
    "Button",
    "Cell",
    "Link",
    "Picker",
    "PickerWheel",
    "SearchField",
    "SecureTextField",
    "Slider",
    "Switch",
    "TextField",
    "TextView",
    "Toggle",
}


class InspectorError(Exception):
    pass


def _appium_request(path, method="GET", payload=None, timeout=REQUEST_TIMEOUT):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        APPIUM_URL + path,
        data=body,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read()
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise InspectorError(
            "Appium respondió HTTP {}: {}".format(error.code, detail[:500])
        )
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise InspectorError("No se pudo conectar con Appium: {}".format(error))

    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise InspectorError("Appium devolvió una respuesta JSON inválida: {}".format(error))


def parse_adb_devices(output):
    devices = []
    for line in output.splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices attached"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        device = {"udid": parts[0], "state": parts[1], "details": {}}
        for item in parts[2:]:
            if ":" in item:
                key, value = item.split(":", 1)
                device["details"][key] = value
        devices.append(device)
    return devices


def find_adb():
    configured = os.environ.get("ADB_PATH")
    if configured:
        return configured
    found = shutil.which("adb")
    if found:
        return found
    executable = "adb.exe" if os.name == "nt" else "adb"
    sdk_roots = [os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT")]
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        sdk_roots.append(os.path.join(local_app_data, "Android", "Sdk"))
    sdk_roots.append(str(Path.home() / "Library" / "Android" / "sdk"))
    sdk_roots.append(str(Path.home() / "Android" / "Sdk"))
    for sdk_root in filter(None, sdk_roots):
        candidate = Path(sdk_root) / "platform-tools" / executable
        if candidate.is_file():
            return str(candidate)
    return None


def get_android_devices():
    adb = find_adb()
    if not adb:
        raise InspectorError(
            "No se encontró adb. Instala Android Platform Tools, agrégalo al PATH "
            "o configura ADB_PATH."
        )
    try:
        result = subprocess.run(
            [adb, "devices", "-l"],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=REQUEST_TIMEOUT,
        )
    except OSError as error:
        raise InspectorError("No se pudo ejecutar adb: {}".format(error))
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.stdout or str(error)).strip()
        raise InspectorError("adb devices falló: {}".format(detail[:500]))
    except subprocess.TimeoutExpired:
        raise InspectorError("adb devices excedió el tiempo de espera.")
    return parse_adb_devices(result.stdout)


def get_sessions():
    response = _appium_request("/sessions")
    value = response.get("value", [])
    if isinstance(value, dict):
        sessions = value.get("sessions", [])
    elif isinstance(value, list):
        sessions = value
    else:
        sessions = []
    return [
        {
            "id": session.get("id"),
            "capabilities": session.get("capabilities", {}),
        }
        for session in sessions
        if isinstance(session, dict) and session.get("id")
    ]


def _xpath_literal(value):
    if "'" not in value:
        return "'{}'".format(value)
    if '"' not in value:
        return '"{}"'.format(value)
    return "concat({})".format(
        ", \"'\", ".join("'{}'".format(part) for part in value.split("'"))
    )


def _is_dynamic(value):
    return bool(DYNAMIC_VALUE.search(value))


def _get_bounds(element):
    match = BOUNDS.match(element.attrib.get("bounds", ""))
    if not match:
        return None
    left, top, right, bottom = (int(value) for value in match.groups())
    return {
        "left": left,
        "top": top,
        "right": right,
        "bottom": bottom,
        "centerX": (left + right) // 2,
        "centerY": (top + bottom) // 2,
    }


def _analyze_android(root, interactive_only=True):
    elements = []
    for element in root.iter():
        attrs = element.attrib
        class_name = attrs.get("class", "")
        short_class = class_name.rsplit(".", 1)[-1] if class_name else "Elemento"
        text = attrs.get("text", "").strip()
        accessibility_id = attrs.get("content-desc", "").strip()
        resource_id = attrs.get("resource-id", "").strip()
        is_input = any(
            input_type in short_class
            for input_type in ("EditText", "TextField", "AutoCompleteTextView")
        )
        is_interactive = (
            attrs.get("clickable") == "true"
            or attrs.get("focusable") == "true"
            or is_input
            or short_class
            in {
                "Button",
                "CheckBox",
                "RadioButton",
                "Switch",
                "ToggleButton",
                "Spinner",
            }
        )
        if (interactive_only and not is_interactive) or not (is_input or any(
            (accessibility_id, resource_id, text)
        )):
            continue

        stable_accessibility_id = (
            accessibility_id if not _is_dynamic(accessibility_id) else ""
        )
        stable_text = text if not _is_dynamic(text) else ""
        strategy = None
        value = None
        python_code = None

        if stable_accessibility_id:
            strategy = "Accessibility ID"
            value = stable_accessibility_id
            python_code = (
                "driver.find_element(AppiumBy.ACCESSIBILITY_ID, {!r})".format(value)
            )
        elif resource_id:
            strategy = "ID nativo"
            value = resource_id
            python_code = "driver.find_element(AppiumBy.ID, {!r})".format(value)
        elif stable_text:
            strategy = "UiAutomator"
            value = "new UiSelector().className({}).text({})".format(
                json.dumps(class_name), json.dumps(stable_text)
            )
            python_code = "driver.find_element(\n    AppiumBy.ANDROID_UIAUTOMATOR,\n    {!r}\n)".format(value)

        xpath = None
        if class_name and stable_accessibility_id:
            xpath = "//{}[@content-desc={}]".format(
                class_name, _xpath_literal(stable_accessibility_id)
            )
        elif class_name and resource_id:
            xpath = "//{}[@resource-id={}]".format(
                class_name, _xpath_literal(resource_id)
            )
        elif class_name and stable_text:
            xpath = "//{}[@text={}]".format(class_name, _xpath_literal(stable_text))

        if is_input and not (stable_accessibility_id or resource_id):
            strategy = "XPath relativo"
            value = xpath = "//{}".format(class_name)
            python_code = "driver.find_element(AppiumBy.XPATH, {!r})".format(xpath)

        if strategy is None and xpath:
            strategy = "XPath relativo"
            value = xpath
            python_code = "driver.find_element(AppiumBy.XPATH, {!r})".format(xpath)

        elements.append(
            {
                "name": stable_accessibility_id or stable_text or resource_id or short_class,
                "className": class_name,
                "isInput": is_input,
                "text": text,
                "strategy": strategy,
                "value": value,
                "pythonCode": python_code,
                "xpathAlternative": (
                    xpath if strategy and strategy != "XPath relativo" else None
                ),
                "bounds": _get_bounds(element),
            }
        )
    return elements


def _get_ios_bounds(attrs):
    try:
        x = int(float(attrs["x"]))
        y = int(float(attrs["y"]))
        width = int(float(attrs["width"]))
        height = int(float(attrs["height"]))
    except (KeyError, ValueError):
        return None
    return {
        "left": x,
        "top": y,
        "right": x + width,
        "bottom": y + height,
        "centerX": x + width // 2,
        "centerY": y + height // 2,
    }


def _analyze_ios(root, interactive_only=True):
    elements = []
    for element in root.iter():
        attrs = element.attrib
        class_name = attrs.get("type") or element.tag
        if not class_name.startswith("XCUIElementType"):
            continue
        short_class = class_name[len("XCUIElementType"):]
        is_input = short_class in {"TextField", "SecureTextField", "TextView", "SearchField"}
        if (
            interactive_only and short_class not in IOS_INTERACTIVE_TYPES
        ) or attrs.get("visible") == "false":
            continue
        name = attrs.get("name", "").strip()
        label = attrs.get("label", "").strip()
        value_attr = attrs.get("value", "").strip()
        if not is_input and not any((name, label, value_attr)):
            continue

        stable_name = name if not _is_dynamic(name) else ""
        stable_label = label if not _is_dynamic(label) else ""
        strategy = None
        value = None
        python_code = None

        if stable_name:
            strategy = "Accessibility ID"
            value = stable_name
            python_code = "driver.find_element(AppiumBy.ACCESSIBILITY_ID, {!r})".format(value)
        elif stable_label:
            strategy = "Predicate String"
            value = "type == {} AND label == {}".format(
                json.dumps(class_name), json.dumps(stable_label)
            )
            python_code = "driver.find_element(AppiumBy.IOS_PREDICATE, {!r})".format(value)

        xpath = None
        if stable_name:
            xpath = "//{}[@name={}]".format(class_name, _xpath_literal(stable_name))
        elif stable_label:
            xpath = "//{}[@label={}]".format(class_name, _xpath_literal(stable_label))

        if is_input and not (stable_name or stable_label):
            strategy = "XPath relativo"
            value = xpath = "//{}".format(class_name)
            python_code = "driver.find_element(AppiumBy.XPATH, {!r})".format(xpath)

        elements.append(
            {
                "name": stable_name or stable_label or short_class,
                "className": class_name,
                "isInput": is_input,
                "text": label or value_attr,
                "strategy": strategy,
                "value": value,
                "pythonCode": python_code,
                "xpathAlternative": xpath,
                "bounds": _get_ios_bounds(attrs),
            }
        )
    return elements


def _parse_root(xml_source):
    try:
        root = ET.fromstring(xml_source)
    except ET.ParseError as error:
        raise InspectorError("El XML capturado no es válido: {}".format(error))
    is_ios = any(
        element.tag.startswith("XCUIElementType")
        or element.attrib.get("type", "").startswith("XCUIElementType")
        for element in root.iter()
    )
    return root, is_ios


def analyze_xml(xml_source, interactive_only=True):
    root, is_ios = _parse_root(xml_source)
    analyze = _analyze_ios if is_ios else _analyze_android
    return analyze(root, interactive_only)


def _screen_size(root, is_ios):
    # Los bounds de Android van en píxeles y los de iOS en puntos; el XML trae ambas medidas.
    candidates = [root] + (
        [e for e in root.iter() if e.attrib.get("type") == "XCUIElementTypeApplication"]
        if is_ios
        else []
    )
    for element in candidates:
        try:
            width = int(float(element.attrib["width"]))
            height = int(float(element.attrib["height"]))
        except (KeyError, ValueError):
            continue
        if width > 0 and height > 0:
            return width, height
    raise InspectorError("No se pudo determinar el tamaño de la pantalla desde el XML.")


def locate_at(xml_source, rel_x, rel_y, input_only=False):
    root, is_ios = _parse_root(xml_source)
    width, height = _screen_size(root, is_ios)
    x = int(rel_x * width)
    y = int(rel_y * height)
    analyze = _analyze_ios if is_ios else _analyze_android
    best = None
    best_area = None
    for element in analyze(root, False):
        if input_only and not element["isInput"]:
            continue
        bounds = element["bounds"]
        if not bounds:
            continue
        if not (bounds["left"] <= x < bounds["right"] and bounds["top"] <= y < bounds["bottom"]):
            continue
        area = (bounds["right"] - bounds["left"]) * (bounds["bottom"] - bounds["top"])
        # Los contenedores que cubren casi toda la pantalla no sirven como localizador de un clic.
        if area > 0.6 * width * height:
            continue
        # En empate gana el elemento más profundo (el último en el documento).
        if best is None or area <= best_area:
            best, best_area = element, area
    return {"element": best, "x": x, "y": y}


def normalize_capabilities(raw):
    if not isinstance(raw, dict) or not raw:
        raise InspectorError("Las capabilities deben ser un objeto JSON no vacío.")
    capabilities = {}
    for key, value in raw.items():
        key = key.strip()
        if not key:
            raise InspectorError("Hay una capability con nombre vacío.")
        bare_key = key[len("appium:"):] if key.startswith("appium:") else key
        if bare_key in W3C_STANDARD_CAPABILITIES:
            key = bare_key
        elif ":" not in key:
            key = "appium:" + key
        capabilities[key] = value
    platform = capabilities.get("platformName")
    if not isinstance(platform, str) or platform.lower() not in {"android", "ios"}:
        raise InspectorError("platformName debe ser Android o iOS.")
    return capabilities


def _create_session(payload):
    capabilities = normalize_capabilities(payload.get("capabilities"))

    response = _appium_request(
        "/session",
        method="POST",
        payload={"capabilities": {"alwaysMatch": capabilities, "firstMatch": [{}]}},
        timeout=SESSION_TIMEOUT,
    )
    value = response.get("value", {})
    session_id = response.get("sessionId") or (
        value.get("sessionId") if isinstance(value, dict) else None
    )
    if not session_id:
        raise InspectorError("Appium no devolvió el identificador de sesión.")
    return {"id": session_id}


def _known_session(session_id):
    safe_id = urllib.parse.quote(session_id, safe="")
    sessions = get_sessions()
    if not any(session["id"] == session_id for session in sessions):
        raise InspectorError("La sesión de Appium ya no está activa.")
    return safe_id


def _capture(session_id):
    safe_id = _known_session(session_id)
    response = _appium_request("/session/{}/source".format(safe_id))
    value = response.get("value")
    if not isinstance(value, str) or not value:
        raise InspectorError("Appium no devolvió el XML de la pantalla.")
    elements = analyze_xml(value)
    XML_PATH.write_text(value, encoding="utf-8")
    return {"xml": value, "elements": elements, "message": "XML capturado"}


def _perform_tap(safe_id, x, y, timeout=10):
    _appium_request(
        "/session/{}/actions".format(safe_id),
        method="POST",
        payload={
            "actions": [
                {
                    "type": "pointer",
                    "id": "inspector-touch",
                    "parameters": {"pointerType": "touch"},
                    "actions": [
                        {"type": "pointerMove", "duration": 0, "x": x, "y": y},
                        {"type": "pointerDown", "button": 0},
                        {"type": "pause", "duration": 100},
                        {"type": "pointerUp", "button": 0},
                    ],
                }
            ]
        },
        timeout=timeout,
    )


def _tap(session_id, payload):
    safe_id = _known_session(session_id)
    try:
        x = int(payload["x"])
        y = int(payload["y"])
    except (KeyError, TypeError, ValueError):
        raise InspectorError("Las coordenadas del toque no son válidas.")
    if x < 0 or y < 0 or x > 10000 or y > 10000:
        raise InspectorError("Las coordenadas del toque están fuera de rango.")

    _perform_tap(safe_id, x, y)
    return _capture(session_id)


def _source(safe_id):
    response = _appium_request("/session/{}/source".format(safe_id))
    value = response.get("value")
    if not isinstance(value, str) or not value:
        raise InspectorError("Appium no devolvió el XML de la pantalla.")
    return value


def _screenshot(safe_id):
    response = _appium_request("/session/{}/screenshot".format(safe_id))
    value = response.get("value")
    if not isinstance(value, str) or not value:
        raise InspectorError("Appium no devolvió la captura de pantalla.")
    return value


def _flow_screen(session_id):
    safe_id = _known_session(session_id)
    return {"screenshot": _screenshot(safe_id)}


def _flow_video(session_id, stop=False):
    safe_id = _known_session(session_id)
    command = "stop_recording_screen" if stop else "start_recording_screen"
    response = _appium_request(
        "/session/{}/appium/{}".format(safe_id, command),
        method="POST",
        payload={} if stop else {"options": {"timeLimit": "180"}},
        timeout=120,
    )
    if not stop:
        return None
    value = response.get("value")
    if not isinstance(value, str) or not value:
        raise InspectorError("Appium no devolvió un video. Puede haber terminado el límite de grabación.")
    try:
        video = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise InspectorError("Appium devolvió un video con codificación inválida.")
    if not video:
        raise InspectorError("Appium devolvió un video vacío.")
    return video


def _flow_tap(session_id, payload):
    safe_id = _known_session(session_id)
    try:
        rel_x = float(payload["x"])
        rel_y = float(payload["y"])
    except (KeyError, TypeError, ValueError):
        raise InspectorError("Las coordenadas del clic no son válidas.")
    if not (0 <= rel_x < 1 and 0 <= rel_y < 1):
        raise InspectorError("El clic quedó fuera de la pantalla.")

    # El XML se consulta justo antes del toque para que el localizador corresponda a lo que hay en pantalla.
    hit = locate_at(_source(safe_id), rel_x, rel_y)
    element = hit["element"]
    if element is None:
        raise InspectorError(
            "No hay un elemento con atributos identificables en ese punto; no se ejecutó el toque."
        )

    _perform_tap(safe_id, hit["x"], hit["y"], timeout=30)
    time.sleep(TAP_SETTLE_SECONDS)
    return {
        "step": {
            "name": element["name"],
            "className": element["className"],
            "strategy": element["strategy"],
            "value": element["value"],
            "pythonCode": element["pythonCode"],
            "xpathAlternative": element["xpathAlternative"],
        },
        "screenshot": _screenshot(safe_id),
    }


def _flow_field(safe_id, payload):
    try:
        x, y = float(payload["x"]), float(payload["y"])
    except (KeyError, TypeError, ValueError):
        raise InspectorError("Las coordenadas del campo no son válidas.")
    if not (0 <= x < 1 and 0 <= y < 1):
        raise InspectorError("El campo quedó fuera de la pantalla.")
    element = locate_at(_source(safe_id), x, y, input_only=True)["element"]
    if element is None:
        raise InspectorError("No hay un campo de texto en ese punto. Selecciona el interior del campo.")
    return element


def _flow_type(session_id, payload):
    text = payload.get("text")
    clear = payload.get("clear", True)
    if not isinstance(text, str) or not text or len(text) > 10000:
        raise InspectorError("Ingresa un texto de entre 1 y 10000 caracteres.")
    if not isinstance(clear, bool):
        raise InspectorError("La opción de reemplazar texto debe ser booleana.")
    safe_id = _known_session(session_id)
    element = _flow_field(safe_id, payload)
    strategies = {
        "Accessibility ID": "accessibility id",
        "ID nativo": "id",
        "UiAutomator": "-android uiautomator",
        "Predicate String": "-ios predicate string",
        "XPath relativo": "xpath",
    }
    matches = _appium_request(
        "/session/{}/elements".format(safe_id), method="POST",
        payload={"using": strategies[element["strategy"]], "value": element["value"]},
    ).get("value")
    if not isinstance(matches, list) or len(matches) != 1:
        raise InspectorError("El localizador no identifica un único campo. No se envió el texto.")
    element_id = matches[0].get("element-6066-11e4-a52e-4f735466cecf") or matches[0].get("ELEMENT")
    if not isinstance(element_id, str) or not element_id:
        raise InspectorError("Appium no devolvió el identificador del campo.")
    path = "/session/{}/element/{}".format(safe_id, urllib.parse.quote(element_id, safe=""))
    if clear:
        _appium_request(path + "/clear", method="POST", payload={})
    _appium_request(path + "/value", method="POST", payload={"text": text})
    time.sleep(TAP_SETTLE_SECONDS)
    screenshot = None
    warning = None
    try:
        screenshot = _screenshot(safe_id)
    except InspectorError as error:
        warning = "Texto enviado y paso grabado, pero no se pudo actualizar la pantalla: {}".format(error)
    return {
        "step": {
            "name": element["name"], "className": element["className"],
            "strategy": element["strategy"], "value": element["value"],
            "pythonCode": element["pythonCode"], "action": "type", "clear": clear,
        },
        "screenshot": screenshot,
        "warning": warning,
    }


class InspectorHandler(BaseHTTPRequestHandler):
    server_version = "AppiumLocatorInspector/1.0"

    def _send_json(self, status, payload):
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def _read_json(self):
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise InspectorError("La solicitud debe usar Content-Type application/json.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise InspectorError("El tamaño de la solicitud no es válido.")
        if length < 0 or length > MAX_REQUEST_SIZE:
            raise InspectorError("La solicitud excede el tamaño permitido.")
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise InspectorError("El cuerpo JSON no es válido: {}".format(error))
        if not isinstance(payload, dict):
            raise InspectorError("El cuerpo debe ser un objeto JSON.")
        return payload

    def _has_same_origin(self):
        origin = self.headers.get("Origin")
        if not origin:
            return True
        return origin.rstrip("/") == "http://" + self.headers.get("Host", "")

    def do_GET(self):
        if self.path == "/":
            try:
                content = (WEB_ROOT / "index.html").read_bytes()
            except OSError as error:
                self._send_json(500, {"error": "No se pudo leer la web: {}".format(error)})
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return
        if self.path == "/api/status":
            appium = {"connected": False, "error": None}
            try:
                response = _appium_request("/status")
                appium["connected"] = True
                appium["ready"] = response.get("value", {}).get("ready")
            except InspectorError as error:
                appium["error"] = str(error)
            try:
                devices = get_android_devices()
                adb = {"available": True, "devices": devices, "error": None}
            except InspectorError as error:
                adb = {"available": False, "devices": [], "error": str(error)}
            self._send_json(200, {"appium": appium, "adb": adb})
            return
        if self.path == "/api/sessions":
            try:
                self._send_json(200, {"sessions": get_sessions()})
            except InspectorError as error:
                self._send_json(503, {"error": str(error)})
            return
        self._send_json(404, {"error": "Ruta no encontrada."})

    def do_POST(self):
        try:
            if not self._has_same_origin():
                self._send_json(403, {"error": "Solicitud de otro origen rechazada."})
                return
            payload = self._read_json()
            if self.path == "/api/sessions":
                self._send_json(201, {"session": _create_session(payload)})
                return
            if self.path == "/api/capture":
                session_id = payload.get("sessionId", "")
                if not isinstance(session_id, str) or not session_id:
                    raise InspectorError("Selecciona una sesión de Appium.")
                self._send_json(200, _capture(session_id))
                return
            if self.path == "/api/flow/screen":
                session_id = payload.get("sessionId", "")
                if not isinstance(session_id, str) or not session_id:
                    raise InspectorError("Selecciona una sesión de Appium.")
                self._send_json(200, _flow_screen(session_id))
                return
            if self.path in {"/api/flow/video/start", "/api/flow/video/stop"}:
                session_id = payload.get("sessionId", "")
                if not isinstance(session_id, str) or not session_id:
                    raise InspectorError("Selecciona una sesión de Appium.")
                stop = self.path.endswith("/stop")
                video = _flow_video(session_id, stop=stop)
                if stop:
                    self.send_response(200)
                    self.send_header("Content-Type", "video/mp4")
                    self.send_header("Content-Disposition", 'attachment; filename="flujo-e2e.mp4"')
                    self.send_header("Content-Length", str(len(video)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(video)
                else:
                    self._send_json(200, {"message": "Video iniciado."})
                return
            if self.path == "/api/flow/tap":
                session_id = payload.get("sessionId", "")
                if not isinstance(session_id, str) or not session_id:
                    raise InspectorError("Selecciona una sesión de Appium.")
                self._send_json(200, _flow_tap(session_id, payload))
                return
            if self.path in {"/api/flow/field", "/api/flow/type"}:
                session_id = payload.get("sessionId", "")
                if not isinstance(session_id, str) or not session_id:
                    raise InspectorError("Selecciona una sesión de Appium.")
                if self.path == "/api/flow/field":
                    field = _flow_field(_known_session(session_id), payload)
                    self._send_json(200, {"field": field["name"]})
                else:
                    self._send_json(200, _flow_type(session_id, payload))
                return
            if self.path == "/api/tap":
                session_id = payload.get("sessionId", "")
                if not isinstance(session_id, str) or not session_id:
                    raise InspectorError("Selecciona una sesión de Appium.")
                self._send_json(200, _tap(session_id, payload))
                return
            raise InspectorError("Ruta no encontrada.")
        except InspectorError as error:
            status = 404 if str(error) == "Ruta no encontrada." else 400
            self._send_json(status, {"error": str(error)})

    def do_DELETE(self):
        if not self._has_same_origin():
            self._send_json(403, {"error": "Solicitud de otro origen rechazada."})
            return
        prefix = "/api/sessions/"
        if not self.path.startswith(prefix):
            self._send_json(404, {"error": "Ruta no encontrada."})
            return
        session_id = urllib.parse.unquote(self.path[len(prefix):])
        try:
            safe_id = _known_session(session_id)
            _appium_request("/session/{}".format(safe_id), method="DELETE")
            self._send_json(200, {"message": "Sesión cerrada."})
        except InspectorError as error:
            self._send_json(400, {"error": str(error)})

    def log_message(self, format_string, *args):
        print("{} - {}".format(self.address_string(), format_string % args))


def main():
    server = ThreadingHTTPServer((HOST, PORT), InspectorHandler)
    print("Inspector web listo en http://{}:{}".format(HOST, PORT))
    print("Servidor Appium configurado.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nCerrando inspector web...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
