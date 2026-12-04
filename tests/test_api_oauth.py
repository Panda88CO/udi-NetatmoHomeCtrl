"""Unit tests for NetatmoOauthHomeCtrl OAuth and Home+Control API methods."""

from __future__ import annotations

import copy
import unittest
from unittest.mock import patch

from tests.mock_udi import MockPolyglot, install_mock_udi_interface

install_mock_udi_interface()
from NetatmoOauthHomeCtrl import NetatmoOauthHomeCtrl  # noqa: E402


SAMPLE_HOMESDATA = {
    "status": "ok",
    "body": {
        "homes": [
            {
                "id": "home_ctrl_1",
                "name": "Test Home",
                "rooms": [
                    {
                        "id": "34109759",
                        "name": "Office",
                        "type": "home_office",
                        "module_ids": [
                            "00:04:74:34:aa:00",
                            "64:62:66:ff:fe:61:83:52",
                            "64:62:66:ff:fe:61:82:46",
                            "64:62:66:ff:fe:61:99:01",
                        ],
                    },
                    {
                        "id": "3730945644",
                        "name": "Bathroom",
                        "type": "bathroom",
                    },
                ],
                "modules": [
                    {
                        "id": "00:04:74:34:aa:00",
                        "type": "NLG",
                        "name": "Smart Gateway",
                        "room_id": "34109759",
                        "modules_bridged": [
                            "64:62:66:ff:fe:61:83:52",
                            "64:62:66:ff:fe:61:82:46",
                            "64:62:66:ff:fe:61:99:01",
                        ],
                    },
                    {
                        "id": "64:62:66:ff:fe:61:83:52",
                        "type": "NLPM",
                        "name": "Mobile outlet 1",
                        "room_id": "34109759",
                        "bridge": "00:04:74:34:aa:00",
                    },
                    {
                        "id": "64:62:66:ff:fe:61:82:46",
                        "type": "NLT",
                        "name": "Home Away switch 1",
                        "room_id": "34109759",
                        "bridge": "00:04:74:34:aa:00",
                    },
                    {
                        "id": "64:62:66:ff:fe:61:99:01",
                        "type": "NLF",
                        "name": "Office Dimmer",
                        "room_id": "34109759",
                        "bridge": "00:04:74:34:aa:00",
                    },
                ],
            },
            {
                "id": "home_weather_2",
                "name": "Weather Only",
                "modules": [
                    {"id": "70:ee:50:99:99:99", "type": "NAMain", "name": "Weather"},
                ],
                "rooms": [],
            },
        ]
    },
}

SAMPLE_HOMESTATUS = {
    "status": "ok",
    "time_server": 1730000123,
    "body": {
        "home": {
            "id": "home_ctrl_1",
            "modules": [
                {
                    "id": "00:04:74:34:aa:00",
                    "type": "NLG",
                    "reachable": True,
                    "wifi_strength": -52,
                },
                {
                    "id": "64:62:66:ff:fe:61:83:52",
                    "type": "NLPM",
                    "reachable": True,
                    "on": True,
                    "power": 120,
                },
                {
                    "id": "64:62:66:ff:fe:61:82:46",
                    "type": "NLT",
                    "reachable": True,
                    "battery_state": "high",
                    "battery_level": 2950,
                },
                {
                    "id": "64:62:66:ff:fe:61:99:01",
                    "type": "NLF",
                    "reachable": True,
                    "on": True,
                    "brightness": 75,
                },
            ],
            "rooms": [
                {
                    "id": "34109759",
                    "reachable": True,
                }
            ],
        }
    },
}

SAMPLE_SCENARIOS = {
    "status": "ok",
    "body": {
        "home": {
            "id": "home_ctrl_1",
            "scenarios": [
                {"id": "sc_home", "type": "home", "name": "Home"},
                {"id": "sc_away", "type": "away", "name": "Away"},
                {"id": "sc_wake", "type": "wake_up", "name": "Wake Up"},
            ],
        }
    },
}


class TestNetatmoHomeCtrlApi(unittest.TestCase):
    def setUp(self):
        self.poly = MockPolyglot()
        with patch("time.sleep"):
            self.cloud = NetatmoOauthHomeCtrl(
                self.poly,
                "read_magellan write_magellan read_smarther write_smarther read_mhs1 write_mhs1",
            )

    def test_custom_params_handler_accepts_overrides_and_cleans_placeholders(self):
        self.cloud.customParamsHandler(
            {
                "ClientID": "my_client_id",
                "ClientSecret": "my_client_secret",
                "TEMP_UNIT": "Fahrenheit",
            }
        )
        self.assertTrue(self.cloud.customParamsDone())
        self.assertEqual(self.cloud.client_ID, "my_client_id")
        self.assertEqual(self.cloud.client_SECRET, "my_client_secret")
        self.assertEqual(self.cloud.temp_unit, "F")
        self.assertNotIn("client", self.poly.Notices)

        # Placeholders and legacy WEBHOOK_URL are deleted
        self.cloud.customParamsHandler(
            {
                "clientID": "enter client_id",
                "clientSecret": "Enter clientSecret",
                "TEMP_UNIT": "C",
                "WEBHOOK_URL": "https://legacy.example.com/hook",
            }
        )
        self.assertIsNone(self.cloud.client_ID)
        self.assertIsNone(self.cloud.client_SECRET)
        self.assertNotIn("clientID", self.cloud.customParameters)
        self.assertNotIn("clientSecret", self.cloud.customParameters)
        self.assertNotIn("WEBHOOK_URL", self.cloud.customParameters)

    def test_call_api_retries_transient_errors_and_handles_409(self):
        import requests

        resp_503 = type("Resp", (), {"status_code": 503})()
        resp_200 = type(
            "Resp",
            (),
            {
                "status_code": 200,
                "raise_for_status": lambda self: None,
                "json": lambda self: {"status": "ok"},
            },
        )()
        with patch("time.sleep"), patch(
            "requests.get", side_effect=[resp_503, resp_200]
        ) as mock_get:
            res = self.cloud._callApi("GET", "/homesdata")
        self.assertEqual(res, {"status": "ok"})
        self.assertEqual(mock_get.call_count, 2)

        # HTTP 409 returns structured already_registered response
        err_resp = type("Resp", (), {"status_code": 409})()
        http_409 = requests.exceptions.HTTPError("409 Conflict", response=err_resp)
        resp_409 = type(
            "Resp",
            (),
            {
                "status_code": 409,
                "raise_for_status": lambda self: (_ for _ in ()).throw(http_409),
            },
        )()
        with patch("requests.post", return_value=resp_409):
            res_409 = self.cloud._callApi("POST", "/webhooks/v1/", body={"url": "https://x"})
        self.assertEqual(res_409["code"], 409)
        self.assertEqual(res_409["status"], "ok")

    def test_get_homectrl_homes_and_status_preserves_bridge_and_getters(self):
        with patch.object(
            self.cloud, "_callApi", return_value=copy.deepcopy(SAMPLE_HOMESDATA)
        ):
            homes = self.cloud.get_homectrl_homes()
        self.assertIn("home_ctrl_1", homes)
        self.assertNotIn("home_weather_2", homes)

        # Accepts both dict and string home_id, and merges module dicts to preserve 'bridge'
        with patch.object(
            self.cloud, "_callApi", return_value=copy.deepcopy(SAMPLE_HOMESTATUS)
        ):
            status = self.cloud.get_home_status("home_ctrl_1")
        self.assertIsNotNone(status)
        self.assertEqual(self.cloud.get_last_update_time("home_ctrl_1"), 1730000123)
        self.assertEqual(
            self.cloud.home_data["home_ctrl_1"]["modules"]["64:62:66:ff:fe:61:83:52"]["bridge"],
            "00:04:74:34:aa:00",
        )
        self.assertTrue(
            self.cloud.get_module_online("home_ctrl_1", "64:62:66:ff:fe:61:83:52")
        )
        self.assertTrue(self.cloud.get_state("home_ctrl_1", "64:62:66:ff:fe:61:83:52"))
        self.assertEqual(
            self.cloud.get_power_used("home_ctrl_1", "64:62:66:ff:fe:61:83:52"), 120
        )
        self.assertEqual(
            self.cloud.get_brightness("home_ctrl_1", "64:62:66:ff:fe:61:99:01"), 75
        )
        self.assertEqual(
            self.cloud.get_battery_state("home_ctrl_1", "64:62:66:ff:fe:61:82:46"),
            "high",
        )
        self.assertEqual(
            self.cloud.get_battery_level("home_ctrl_1", "64:62:66:ff:fe:61:82:46"),
            2950,
        )
        self.assertEqual(
            self.cloud.get_wifi_strength("home_ctrl_1", "00:04:74:34:aa:00"), -52
        )

    def test_set_state_set_brightness_launch_scenario_and_get_energy_kwh(self):
        with patch.object(
            self.cloud, "_callApi", return_value=copy.deepcopy(SAMPLE_HOMESDATA)
        ):
            self.cloud.get_homectrl_homes()
        with patch.object(
            self.cloud, "_callApi", return_value=copy.deepcopy(SAMPLE_SCENARIOS)
        ):
            scens = self.cloud.get_homes_scenarios("home_ctrl_1")
        self.assertEqual(len(scens), 3)

        calls = []

        def fake_api(method, url, body=None):
            calls.append((method, url, body))
            if url.startswith("/getmeasure"):
                return {"status": "ok", "body": {"1730000100": [1450]}}
            return {"status": "ok"}

        with patch.object(self.cloud, "_callApi", side_effect=fake_api):
            self.cloud.set_state("home_ctrl_1", "64:62:66:ff:fe:61:83:52", True)
            self.cloud.set_brightness("home_ctrl_1", "64:62:66:ff:fe:61:99:01", 80)
            self.cloud.launch_scenario("home_ctrl_1", "00:04:74:34:aa:00", 1)
            kwh = self.cloud.get_energy_kwh("home_ctrl_1", "64:62:66:ff:fe:61:83:52")

        self.assertEqual(
            calls[0],
            (
                "POST",
                "/setstate",
                {
                    "home": {
                        "id": "home_ctrl_1",
                        "modules": [
                            {
                                "id": "64:62:66:ff:fe:61:83:52",
                                "on": True,
                                "bridge": "00:04:74:34:aa:00",
                            }
                        ],
                    }
                },
            ),
        )
        self.assertEqual(
            calls[1],
            (
                "POST",
                "/setstate",
                {
                    "home": {
                        "id": "home_ctrl_1",
                        "modules": [
                            {
                                "id": "64:62:66:ff:fe:61:99:01",
                                "brightness": 80,
                                "bridge": "00:04:74:34:aa:00",
                            }
                        ],
                    }
                },
            ),
        )
        self.assertEqual(
            calls[2],
            (
                "POST",
                "/setstate",
                {
                    "home": {
                        "id": "home_ctrl_1",
                        "modules": [
                            {
                                "id": "00:04:74:34:aa:00",
                                "scenario": "away",
                            }
                        ],
                    }
                },
            ),
        )
        self.assertEqual(kwh, 1.45)
        self.assertEqual(
            self.cloud.get_power_kwh("home_ctrl_1", "64:62:66:ff:fe:61:83:52"), 1.45
        )


if __name__ == "__main__":
    unittest.main()
