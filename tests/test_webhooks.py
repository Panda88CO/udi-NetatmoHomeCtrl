"""Unit tests for PG3 Shared OAuth, Webhook registration, HMAC verification, and Home+Control events."""

from __future__ import annotations

import copy
import hashlib
import hmac
import json
import logging
import unittest
from unittest.mock import patch

from tests.mock_udi import MockPolyglot, install_mock_udi_interface
from tests.test_api_oauth import SAMPLE_HOMESDATA, SAMPLE_HOMESTATUS, SAMPLE_SCENARIOS

install_mock_udi_interface()
from NetatmoOauthHomeCtrl import NetatmoOauthHomeCtrl  # noqa: E402
from udiNetatmoHomeCtrl import NetatmoController  # noqa: E402


class TestWebhooksAndSharedOAuth(unittest.TestCase):
    def setUp(self):
        self.poly = MockPolyglot()

    def _FakeApi(self, method, url, body=None):
        if url.startswith("/homesdata"):
            return copy.deepcopy(SAMPLE_HOMESDATA)
        if url.startswith("/homestatus"):
            return copy.deepcopy(SAMPLE_HOMESTATUS)
        if url.startswith("/getscenarios"):
            return copy.deepcopy(SAMPLE_SCENARIOS)
        if url.startswith("/getmeasure"):
            return {"status": "ok", "body": {"1730000100": [1250]}}
        return {"status": "ok"}

    def test_pg3_shared_oauth_credentials_and_log_redaction(self):
        cloud = NetatmoOauthHomeCtrl(self.poly, "read_magellan write_magellan")
        cloud.customNsHandler(
            "oauth", {"client_id": "client_id", "client_secret": "client_secret"}
        )
        self.assertIsNone(cloud.client_ID)
        self.assertIsNone(cloud.client_SECRET)

        logger = logging.getLogger("udi_NetatmoHomeCtrl_test")
        prev_level = logger.level
        logger.setLevel(logging.DEBUG)
        records = []

        class ListHandler(logging.Handler):
            def emit(self, record):
                records.append(self.format(record))

        handler = ListHandler()
        logger.addHandler(handler)
        try:
            cloud.customNsHandler(
                "oauth",
                {
                    "client_id": "shared_secret_cid_123",
                    "client_secret": "super_secret_val_456",
                    "redirect_uri": "https://my.isy.io/api/cloudlink/redirect",
                },
            )
            cloud.customParamsHandler({"TEMP_UNIT": "C"})
        finally:
            logger.removeHandler(handler)
            logger.setLevel(prev_level)

        self.assertEqual(cloud.client_ID, "shared_secret_cid_123")
        self.assertEqual(cloud.client_SECRET, "super_secret_val_456")
        self.assertNotIn("clientID", cloud.customParameters)
        self.assertNotIn("clientSecret", cloud.customParameters)
        combined_logs = "\n".join(records)
        self.assertNotIn("shared_secret_cid_123", combined_logs)
        self.assertNotIn("super_secret_val_456", combined_logs)

    def test_webhook_registration_paths_and_drop_with_app_control(self):
        cloud = NetatmoOauthHomeCtrl(self.poly, "read_magellan write_magellan")
        expected_url = (
            "https://my.isy.io/api/eisy/pg3/webhook/noresponse/00:21:b9:02:74:8c/17"
        )
        self.assertEqual(cloud.get_webhook_url(), expected_url)

        # Fallback to PUT /webhooks/v1/ then legacy /addwebhook with app_control
        fallback_calls = []

        def fake_fallbacks(method, url, body=None):
            fallback_calls.append((method, url))
            if url == "/webhooks/v1/" and method in ("GET", "POST", "PUT"):
                return None if method != "GET" else {"body": []}
            if "app_type=app_control" in url:
                return {"status": "ok"}
            return None

        with patch.object(cloud, "_callApi", side_effect=fake_fallbacks):
            self.assertTrue(cloud.add_webhook())
        self.assertTrue(any("app_type=app_control" in u for _, u in fallback_calls))

        # 1. drop_webhook stops after successful DELETE /webhooks/v1/ without calling legacy /dropwebhook
        drop_v1_calls = []
        with patch.object(
            cloud,
            "_callApi",
            side_effect=lambda m, u, body=None: (drop_v1_calls.append((m, u)) or {"status": "ok"}),
        ):
            self.assertTrue(cloud.drop_webhook())
        self.assertEqual(drop_v1_calls, [("DELETE", "/webhooks/v1/")])

        # 2. drop_webhook falls back to legacy /dropwebhook when DELETE /webhooks/v1/ returns None
        drop_calls = []
        with patch.object(
            cloud,
            "_callApi",
            side_effect=lambda m, u, body=None: drop_calls.append((m, u)) and None,
        ):
            self.assertTrue(cloud.drop_webhook())
        self.assertIn(("DELETE", "/webhooks/v1/"), drop_calls)
        self.assertIn(("POST", "/dropwebhook"), drop_calls)
        self.assertIn(("POST", "/dropwebhook?app_type=app_control"), drop_calls)

        # 3. _callApi handles HTTP 406 on /dropwebhook gracefully without ERROR logs
        import requests

        err_resp = type("Resp", (), {"status_code": 406})()
        http_406 = requests.exceptions.HTTPError("406 Not Acceptable", response=err_resp)
        resp_406 = type(
            "Resp",
            (),
            {
                "status_code": 406,
                "raise_for_status": lambda self: (_ for _ in ()).throw(http_406),
            },
        )()
        with patch("requests.post", return_value=resp_406):
            self.assertIsNone(cloud._callApi("POST", "/dropwebhook"))

    def test_oauth_handler_re_registers_webhook_after_auth(self):
        cloud = NetatmoOauthHomeCtrl(self.poly, "read_magellan write_magellan")
        cloud.customParamsHandler({})
        cloud.customNsHandler("oauth", {})
        with (
            patch("time.sleep"),
            patch.object(cloud, "drop_webhook", return_value=True) as mock_drop,
            patch.object(cloud, "add_webhook", return_value=True) as mock_add,
        ):
            cloud.oauthHandler({"access_token": "tok"})
        mock_drop.assert_called_once()
        mock_add.assert_called_once()

    def test_portal_loopback_webhook_test_timeout_and_hmac(self):
        with patch("time.sleep"):
            ctrl = NetatmoController(self.poly, "controller", "controller", "Netatmo Home")
            ctrl.customParamsHandler({"TEMP_UNIT": "C"})
            ctrl.myNetatmo.customNsHandler("oauth", {"client_secret": "hmac_secret_key"})
            ctrl.configDoneHandler()

        raw_body = json.dumps({"event": "webhook-test"})
        sig = hmac.new(
            b"hmac_secret_key", raw_body.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        self.assertTrue(
            ctrl._verify_webhook_signature(raw_body, {"X-Netatmo-Secret": sig})
        )
        self.assertFalse(
            ctrl._verify_webhook_signature(raw_body, {"X-Netatmo-Secret": "0" * 64})
        )

        # Invalid signature dropped before activate()
        ctrl.webhook_registered = True
        ctrl.webhook({"headers": {"X-Netatmo-Secret": "bad"}, "body": raw_body})
        self.assertEqual(ctrl.webhookSuccess, "Unknown")

        def simulate_signed_loopback(body_obj):
            body_str = json.dumps(body_obj)
            signed = hmac.new(
                b"hmac_secret_key", body_str.encode("utf-8"), hashlib.sha256
            ).hexdigest()
            ctrl.webhook({"headers": {"X-Netatmo-Secret": signed}, "body": body_str})

        with (
            patch.object(
                ctrl.myNetatmo,
                "get_webhooks",
                return_value={"body": [{"url": ctrl.myNetatmo.get_webhook_url()}]},
            ),
            patch.object(
                ctrl.myNetatmo, "testWebhook", side_effect=simulate_signed_loopback
            ),
        ):
            ctrl.webhook_test()
        self.assertEqual(ctrl.driver_values["GV30"]["value"], 2)
        self.assertEqual(ctrl.driver_values["GV29"]["value"], 1)

        ctrl.webhookSuccess = "Unknown"
        ctrl.webhookTimeout()
        self.assertEqual(ctrl.driver_values["GV30"]["value"], 3)

        with patch.object(
            ctrl.myNetatmo, "testWebhook", side_effect=RuntimeError("Portal 503")
        ):
            ctrl.webhook_test()
        self.assertEqual(ctrl.driver_values["GV30"]["value"], 4)

    def test_homectrl_webhook_remote_press_and_inline_device_updates(self):
        with patch("time.sleep"):
            ctrl = NetatmoController(self.poly, "controller", "controller", "Netatmo Home")
            ctrl.customParamsHandler({"TEMP_UNIT": "C", "Test Home": "1"})
            ctrl.myNetatmo.customNsHandler("nsdata", {})
            ctrl.configDoneHandler()

            with (
                patch.object(ctrl.myNetatmo, "_callApi", side_effect=self._FakeApi),
                patch.object(
                    ctrl.myNetatmo,
                    "testWebhook",
                    side_effect=lambda b: ctrl.webhook({"event": "webhook-test"}),
                ),
                patch.object(ctrl.myNetatmo, "add_webhook", return_value=True),
            ):
                ctrl.start()

            # 1. webhook_activation & webhook_deletion are ignored
            self.assertEqual(
                ctrl.myNetatmo.process_webhook_data({"push_type": "webhook_activation"}),
                {"updated_homes": set(), "pressed_modules": []},
            )
            self.assertEqual(
                ctrl.myNetatmo.process_webhook_data({"push_type": "webhook_deletion"}),
                {"updated_homes": set(), "pressed_modules": []},
            )

            # 2. Inline home_status event updates Light Switch immediately
            ctrl._handle_webhook_message(
                {
                    "home_id": "home_ctrl_1",
                    "push_type": "home_status",
                    "event_type": "status",
                    "time_stamp": 1730000888,
                    "data": {
                        "modules": [
                            {
                                "id": "64:62:66:ff:fe:61:99:01",
                                "reachable": True,
                                "on": False,
                                "brightness": 30,
                            }
                        ]
                    },
                }
            )
            lgt_node = self.poly.getNode("6266fffe619901")
            self.assertEqual(lgt_node.driver_values["GV0"]["value"], 0)
            self.assertEqual(lgt_node.driver_values["GV1"]["value"], 30)
            self.assertEqual(lgt_node.driver_values["GV3"]["value"], 1730000888)
            self.assertEqual(ctrl.driver_values["GV28"]["uom"], 151)

            # 3. Wireless remote (NLT) device_event triggers button_press (DON) and fetches /homestatus
            rem_node = self.poly.getNode("6266fffe618246")
            with patch.object(
                ctrl.myNetatmo, "_callApi", side_effect=self._FakeApi
            ) as spy_api:
                ctrl._handle_webhook_message(
                    {
                        "home_id": "home_ctrl_1",
                        "push_type": "device_event",
                        "event_type": "antizoom",
                        "module_id": "64:62:66:ff:fe:61:82:46",
                        "device_type": "NLT",
                    }
                )
                spy_api.assert_called_once_with("GET", "/homestatus?home_id=home_ctrl_1")
            self.assertIn(("DON", 2), rem_node.reported_cmds)
            ctrl.stopHandler()


if __name__ == "__main__":
    unittest.main()
