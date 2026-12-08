import base64
import unittest
from unittest.mock import patch

from app import InspectorError, _flow_type, _flow_video, analyze_xml, locate_at, normalize_capabilities, parse_adb_devices


class ParseAdbDevicesTests(unittest.TestCase):
    def test_parses_ready_and_unauthorized_devices(self):
        output = (
            "List of devices attached\n"
            "emulator-5554 device product:sdk_gphone64 model:Pixel_8\n"
            "R58M123 unauthorized usb:1-1\n"
        )

        self.assertEqual(
            parse_adb_devices(output),
            [
                {
                    "udid": "emulator-5554",
                    "state": "device",
                    "details": {"product": "sdk_gphone64", "model": "Pixel_8"},
                },
                {
                    "udid": "R58M123",
                    "state": "unauthorized",
                    "details": {"usb": "1-1"},
                },
            ],
        )


class AnalyzeXmlTests(unittest.TestCase):
    def test_prefers_accessibility_id_and_provides_anchored_xpath(self):
        xml = (
            '<hierarchy><android.widget.Button class="android.widget.Button" '
            'content-desc="Continuar" clickable="true" bounds="[0,10][100,50]" />'
            "</hierarchy>"
        )

        element = analyze_xml(xml)[0]

        self.assertEqual(element["strategy"], "Accessibility ID")
        self.assertEqual(element["value"], "Continuar")
        self.assertEqual(element["xpathAlternative"], "//android.widget.Button[@content-desc='Continuar']")
        self.assertEqual(element["bounds"]["centerX"], 50)
        self.assertIn("AppiumBy.ACCESSIBILITY_ID", element["pythonCode"])

    def test_avoids_dynamic_text_when_choosing_locator(self):
        xml = (
            '<hierarchy><android.widget.TextView class="android.widget.TextView" '
            'text="$ 25.000" clickable="true" bounds="[0,0][100,30]" /></hierarchy>'
        )

        element = analyze_xml(xml)[0]

        self.assertIsNone(element["strategy"])
        self.assertIsNone(element["pythonCode"])
        self.assertIsNone(element["xpathAlternative"])

    def test_uses_native_id_before_text(self):
        xml = (
            '<hierarchy><android.widget.Button class="android.widget.Button" '
            'text="Continuar" resource-id="com.example:id/continue" clickable="true" />'
            "</hierarchy>"
        )

        element = analyze_xml(xml)[0]

        self.assertEqual(element["strategy"], "ID nativo")
        self.assertEqual(element["value"], "com.example:id/continue")
        self.assertEqual(element["xpathAlternative"], "//android.widget.Button[@resource-id='com.example:id/continue']")

    def test_escapes_text_for_android_ui_automator_and_xpath(self):
        xml = (
            '<hierarchy><android.widget.Button class="android.widget.Button" '
            'text="O&apos;Reilly" clickable="true" /></hierarchy>'
        )

        element = analyze_xml(xml)[0]

        self.assertIn('.text("O\'Reilly")', element["value"])
        self.assertEqual(
            element["xpathAlternative"],
            '//android.widget.Button[@text="O\'Reilly"]',
        )


class AnalyzeIosXmlTests(unittest.TestCase):
    def test_ios_prefers_name_as_accessibility_id(self):
        xml = (
            '<AppiumAUT><XCUIElementTypeButton type="XCUIElementTypeButton" '
            'name="Continuar" label="Continuar" visible="true" x="10" y="20" '
            'width="100" height="40" /></AppiumAUT>'
        )

        element = analyze_xml(xml)[0]

        self.assertEqual(element["strategy"], "Accessibility ID")
        self.assertEqual(element["value"], "Continuar")
        self.assertEqual(element["xpathAlternative"], "//XCUIElementTypeButton[@name='Continuar']")
        self.assertEqual(element["bounds"]["centerX"], 60)
        self.assertEqual(element["bounds"]["centerY"], 40)

    def test_ios_falls_back_to_predicate_with_label(self):
        xml = (
            '<AppiumAUT><XCUIElementTypeButton type="XCUIElementTypeButton" '
            'label="Entrar" visible="true" /></AppiumAUT>'
        )

        element = analyze_xml(xml)[0]

        self.assertEqual(element["strategy"], "Predicate String")
        self.assertEqual(element["value"], 'type == "XCUIElementTypeButton" AND label == "Entrar"')
        self.assertIn("AppiumBy.IOS_PREDICATE", element["pythonCode"])


class NormalizeCapabilitiesTests(unittest.TestCase):
    def test_prefixes_non_standard_keys_only(self):
        result = normalize_capabilities(
            {"platformName": "iOS", "automationName": "XCUITest", "lt:options": {"w3c": True}}
        )

        self.assertEqual(
            result,
            {
                "platformName": "iOS",
                "appium:automationName": "XCUITest",
                "lt:options": {"w3c": True},
            },
        )

    def test_accepts_prefixed_standard_keys(self):
        result = normalize_capabilities(
            {"appium:platformName": "Android", "appium:deviceName": "emulator-5554"}
        )

        self.assertEqual(
            result,
            {"platformName": "Android", "appium:deviceName": "emulator-5554"},
        )

    def test_rejects_invalid_platform_or_shape(self):
        with self.assertRaises(InspectorError):
            normalize_capabilities({"platformName": "Windows"})
        with self.assertRaises(InspectorError):
            normalize_capabilities([])


if __name__ == "__main__":
    unittest.main()


ANDROID_FLOW_XML = (
    '<hierarchy width="1000" height="2000">'
    '<android.widget.FrameLayout bounds="[0,0][1000,2000]">'
    '<android.widget.Button content-desc="Ingresar" clickable="true" bounds="[100,100][300,200]"/>'
    '</android.widget.FrameLayout></hierarchy>'
)


class LocateAtTests(unittest.TestCase):
    def test_returns_element_and_device_coordinates(self):
        hit = locate_at(ANDROID_FLOW_XML, 0.2, 0.075)
        self.assertEqual(hit["element"]["value"], "Ingresar")
        self.assertEqual((hit["x"], hit["y"]), (200, 150))

    def test_returns_none_outside_identifiable_elements(self):
        self.assertIsNone(locate_at(ANDROID_FLOW_XML, 0.9, 0.9)["element"])

    def test_ios_uses_application_size(self):
        xml = (
            '<AppiumAUT><XCUIElementTypeApplication type="XCUIElementTypeApplication" x="0" y="0" width="400" height="800">'
            '<XCUIElementTypeButton type="XCUIElementTypeButton" name="Entrar" x="0" y="0" width="200" height="100"/>'
            '</XCUIElementTypeApplication></AppiumAUT>'
        )
        hit = locate_at(xml, 0.25, 0.0625)
        self.assertEqual(hit["element"]["value"], "Entrar")
        self.assertEqual((hit["x"], hit["y"]), (100, 50))


class FlowTypeTests(unittest.TestCase):
    XML = (
        '<hierarchy width="400" height="800">'
        '<node class="android.widget.EditText" bounds="[10,100][390,160]"/>'
        '</hierarchy>'
    )

    def test_selects_anonymous_input_instead_of_child_label(self):
        xml = self.XML.replace(
            '/></hierarchy>',
            '><node class="android.widget.TextView" text="Usuario" '
            'bounds="[20,110][100,150]"/></node></hierarchy>',
        )
        field = locate_at(xml, .1, .15, input_only=True)["element"]
        self.assertTrue(field["isInput"])
        self.assertEqual(field["value"], "//android.widget.EditText")

    def test_ios_anonymous_secure_field_does_not_use_entered_value(self):
        field = analyze_xml(
            '<XCUIElementTypeSecureTextField type="XCUIElementTypeSecureTextField" value="secreto"/>'
        )[0]
        self.assertEqual(field["value"], "//XCUIElementTypeSecureTextField")
        self.assertNotIn("secreto", field["pythonCode"])

    @patch("app.time.sleep")
    @patch("app._screenshot", return_value="imagen")
    @patch("app._source", return_value=XML)
    @patch("app._known_session", return_value="session")
    @patch("app._appium_request")
    def test_sends_unicode_text_and_records_without_sensitive_value(self, request, *_):
        request.return_value = {"value": [{"element-6066-11e4-a52e-4f735466cecf": "field"}]}
        result = _flow_type("session", {"x": .5, "y": .15, "text": "contraseña🔒"})
        self.assertEqual([call.args[0] for call in request.call_args_list], [
            "/session/session/elements", "/session/session/element/field/clear",
            "/session/session/element/field/value",
        ])
        self.assertEqual(request.call_args.kwargs["payload"], {"text": "contraseña🔒"})
        self.assertEqual(result["step"]["action"], "type")
        self.assertTrue(result["step"]["clear"])
        self.assertNotIn("contraseña", str(result))

    @patch("app.time.sleep")
    @patch("app._screenshot", return_value="imagen")
    @patch("app._source", return_value=XML)
    @patch("app._known_session", return_value="session")
    @patch("app._appium_request")
    def test_append_does_not_clear(self, request, *_):
        request.return_value = {"value": [{"ELEMENT": "field"}]}
        _flow_type("session", {"x": .5, "y": .15, "text": "abc", "clear": False})
        self.assertEqual(request.call_count, 2)
        self.assertTrue(request.call_args.args[0].endswith("/value"))

    @patch("app.time.sleep")
    @patch("app._screenshot", side_effect=InspectorError("Sin captura"))
    @patch("app._source", return_value=XML)
    @patch("app._known_session", return_value="session")
    @patch("app._appium_request")
    def test_screenshot_failure_preserves_completed_typing_step(self, request, *_):
        request.return_value = {"value": [{"ELEMENT": "field"}]}
        result = _flow_type("session", {"x": .5, "y": .15, "text": "abc"})
        self.assertEqual(result["step"]["action"], "type")
        self.assertIsNone(result["screenshot"])
        self.assertIn("Texto enviado y paso grabado", result["warning"])

    @patch("app._source", return_value=XML)
    @patch("app._known_session", return_value="session")
    @patch("app._appium_request")
    def test_ambiguous_field_never_receives_text(self, request, *_):
        request.return_value = {"value": [{"ELEMENT": "one"}, {"ELEMENT": "two"}]}
        with self.assertRaisesRegex(InspectorError, "único campo"):
            _flow_type("session", {"x": .5, "y": .15, "text": "abc"})
        self.assertEqual(request.call_count, 1)

    @patch("app._source", return_value=XML)
    @patch("app._known_session", return_value="session")
    @patch("app._appium_request")
    def test_rejects_non_input_and_invalid_text(self, request, *_):
        for payload in [
            {"x": .5, "y": .9, "text": "abc"},
            {"x": .5, "y": .15, "text": ""},
            {"x": .5, "y": .15, "text": 123},
            {"x": .5, "y": .15, "text": "abc", "clear": "yes"},
        ]:
            with self.subTest(payload=payload), self.assertRaises(InspectorError):
                _flow_type("session", payload)
        request.assert_not_called()


class FlowVideoTests(unittest.TestCase):
    @patch("app._known_session", return_value="session")
    @patch("app._appium_request", return_value={"value": ""})
    def test_start_limits_duration_and_does_not_upload(self, request, _):
        _flow_video("session")
        request.assert_called_once_with(
            "/session/session/appium/start_recording_screen",
            method="POST", payload={"options": {"timeLimit": "180"}}, timeout=120,
        )

    @patch("app._known_session", return_value="session")
    @patch("app._appium_request")
    def test_stop_returns_original_video_bytes(self, request, _):
        video = b"\x00\x00\x00\x18ftypmp42\x00video"
        request.return_value = {"value": base64.b64encode(video).decode("ascii")}
        self.assertEqual(_flow_video("session", stop=True), video)
        request.assert_called_once_with(
            "/session/session/appium/stop_recording_screen",
            method="POST", payload={}, timeout=120,
        )

    @patch("app._known_session", return_value="session")
    @patch("app._appium_request")
    def test_stop_rejects_empty_or_invalid_video(self, request, _):
        for value in ["", None, {}, "not base64!"]:
            with self.subTest(value=value):
                request.return_value = {"value": value}
                with self.assertRaises(InspectorError):
                    _flow_video("session", stop=True)

    @patch("app._known_session", return_value="session")
    @patch("app._appium_request", side_effect=InspectorError("Driver no soportado"))
    def test_unsupported_recording_is_reported(self, *_):
        with self.assertRaisesRegex(InspectorError, "Driver no soportado"):
            _flow_video("session")
