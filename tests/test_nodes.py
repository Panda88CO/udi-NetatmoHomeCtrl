"""Unit tests for NetatmoController, udiNetatmoHomeCtrlRoom, and Home+Control device nodes."""

from __future__ import annotations

import ast
import copy
from pathlib import Path
import unittest
from unittest.mock import patch

from tests.mock_udi import MockPolyglot, install_mock_udi_interface
from tests.test_api_oauth import SAMPLE_HOMESDATA, SAMPLE_HOMESTATUS, SAMPLE_SCENARIOS

install_mock_udi_interface()
from udiNetatmoHomeCtrl import NetatmoController  # noqa: E402
from udiNetatmoHomeCtrlDevices import (  # noqa: E402
    udiNetatmoGateway,
    udiNetatmoLights,
    udiNetatmoPower,
    udiNetatmoRemote,
)
from udiNetatmoHomeCtrlRoom import udiNetatmoHomeCtrlRoom  # noqa: E402


class TestNodesAndLifecycle(unittest.TestCase):
    def setUp(self):
        self.stale_db_nodes = [
            {"address": "controller", "primaryNode": "controller", "name": "Netatmo Home"},
            {"address": "room9999999999", "primaryNode": "room9999999999", "name": "Old Room"},
            {"address": "646266fffe9999", "primaryNode": "room34109759", "name": "Orphan Device"},
        ]
        self.poly = MockPolyglot(db_nodes=self.stale_db_nodes)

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

    def test_dynamic_profile_and_nodes_loaded_only_after_configdone(self):
        with patch("time.sleep"):
            ctrl = NetatmoController(self.poly, "controller", "controller", "Netatmo Home")

            self.assertEqual(len(self.poly.json_profiles), 0)
            self.assertEqual(self.poly.nodes(), [])
            self.assertEqual(self.poly.lifecycle_events, [])
            self.assertEqual(ctrl.id, "CONTROLLER")
            self.assertEqual(ctrl.drivers[0]["name"], "NodeServer State")
            self.assertFalse(ctrl._ensure_controller_node())
            ctrl.addNodes()
            self.assertEqual(self.poly.lifecycle_events, [])

            ctrl.configDoneHandler()
            # Repeating update_dynamic_profile must skip even when updateJsonProfile mutated payload in place
            ctrl.update_dynamic_profile(ctrl.discovered_scenarios)

        self.assertTrue(ctrl.configDone)
        self.assertEqual(len(self.poly.json_profiles), 1)
        published_payload, options = self.poly.json_profiles[0]
        self.assertEqual(options, {"waitResponse": True})
        self.assertEqual(
            [nd["id"] for nd in published_payload["nodedefs"]],
            ["CONTROLLER", "CTRLROOM", "GATEWAY", "POWER", "LIGHT", "REMOTE"],
        )
        self.assertIsNotNone(self.poly.getNode("controller"))
        self.assertEqual(
            self.poly.lifecycle_events,
            [
                ("setCustomParamsDoc", None),
                (
                    "updateJsonProfile",
                    ["CONTROLLER", "CTRLROOM", "GATEWAY", "POWER", "LIGHT", "REMOTE"],
                ),
                ("addNode", "controller"),
            ],
        )

    def test_full_startup_node_discovery_driver_updates_and_db_cleanup(self):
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

            room_node = self.poly.getNode("room34109759")
            gw_node = self.poly.getNode("00047434aa00")
            pwr_node = self.poly.getNode("646266fffe6183")
            # Note: prepare_node_adr("64:62:66:ff:fe:61:83:52", 14) -> last 14 chars of "646266fffe618352" = "6266fffe618352"
            pwr_node = self.poly.getNode("6266fffe618352")
            rem_node = self.poly.getNode("6266fffe618246")
            lgt_node = self.poly.getNode("6266fffe619901")

            self.assertIsInstance(room_node, udiNetatmoHomeCtrlRoom)
            self.assertIsInstance(gw_node, udiNetatmoGateway)
            self.assertIsInstance(pwr_node, udiNetatmoPower)
            self.assertIsInstance(rem_node, udiNetatmoRemote)
            self.assertIsInstance(lgt_node, udiNetatmoLights)

            # Verify stale cleanup
            self.assertIn("room9999999999", self.poly.deleted_nodes)
            self.assertIn("646266fffe9999", self.poly.deleted_nodes)
            self.assertNotIn("controller", self.poly.deleted_nodes)

            # Verify drivers
            self.assertEqual(ctrl.driver_values["GV30"]["value"], 2)
            self.assertEqual(ctrl.driver_values["GV29"]["value"], 1)
            self.assertEqual(room_node.driver_values["ST"]["value"], 1)
            self.assertEqual(room_node.driver_values["GV3"]["value"], 1730000123)
            self.assertEqual(room_node.driver_values["GV3"]["uom"], 151)

            self.assertEqual(gw_node.driver_values["ST"]["value"], 1)
            self.assertEqual(gw_node.driver_values["GV10"]["value"], -52)
            self.assertEqual(gw_node.driver_values["GV10"]["uom"], 131)

            self.assertEqual(pwr_node.driver_values["ST"]["value"], 1)
            self.assertEqual(pwr_node.driver_values["GV0"]["value"], 1)
            self.assertEqual(pwr_node.driver_values["GV1"]["value"], 120)
            self.assertEqual(pwr_node.driver_values["GV1"]["uom"], 73)

            self.assertEqual(lgt_node.driver_values["ST"]["value"], 1)
            self.assertEqual(lgt_node.driver_values["GV0"]["value"], 1)
            self.assertEqual(lgt_node.driver_values["GV1"]["value"], 75)
            self.assertEqual(lgt_node.driver_values["GV1"]["uom"], 51)

            self.assertEqual(rem_node.driver_values["ST"]["value"], 1)
            self.assertEqual(rem_node.driver_values["GV0"]["value"], 2)  # high -> 2
            self.assertEqual(rem_node.driver_values["GV2"]["value"], 2.95)
            self.assertEqual(rem_node.driver_values["GV2"]["uom"], 72)

            # Verify dynamic profile updated with discovered scenarios
            last_profile, _ = self.poly.json_profiles[-1]
            editors_map = {e["id"]: e for e in last_profile["editors"]}
            self.assertEqual(editors_map["HOMESCENARIO"]["ranges"][0]["subset"], "0-2")

            ctrl.stopHandler()
            self.assertTrue(self.poly.stopped)
            self.assertEqual(ctrl.driver_values["ST"]["value"], 0)
            self.assertEqual(ctrl.driver_values["GV29"]["value"], 0)
            self.assertEqual(pwr_node.driver_values["ST"]["value"], 0)
            self.assertEqual(lgt_node.driver_values["ST"]["value"], 0)
            self.assertEqual(rem_node.driver_values["ST"]["value"], 0)
            self.assertEqual(gw_node.driver_values["ST"]["value"], 0)

    def test_device_commands_outlet_light_brightness_and_scenario(self):
        with patch("time.sleep"):
            ctrl = NetatmoController(self.poly, "controller", "controller", "Netatmo Home")
            ctrl.customParamsHandler({"TEMP_UNIT": "C"})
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

            gw_node = self.poly.getNode("00047434aa00")
            pwr_node = self.poly.getNode("6266fffe618352")
            lgt_node = self.poly.getNode("6266fffe619901")

            with patch.object(
                ctrl.myNetatmo, "set_state", return_value={"status": "ok"}
            ) as mock_set_state:
                pwr_node.outlet_control(
                    {"cmd": "OUTLETCTRL", "query": {"OSTATE.uom25": "0"}}
                )
                mock_set_state.assert_called_once_with(
                    "home_ctrl_1", "64:62:66:ff:fe:61:83:52", False
                )
                self.assertEqual(pwr_node.driver_values["GV0"]["value"], 0)
                self.assertEqual(pwr_node.reported_cmds[-1], ("DOF", 2))

                lgt_node.cmd_off()
                self.assertEqual(lgt_node.driver_values["GV0"]["value"], 0)

            with patch.object(
                ctrl.myNetatmo, "set_brightness", return_value={"status": "ok"}
            ) as mock_bright:
                lgt_node.brightness_control(
                    {"cmd": "BRIGHTCTRL", "query": {"LBRIGHT.uom51": "40"}}
                )
                mock_bright.assert_called_once_with(
                    "home_ctrl_1", "64:62:66:ff:fe:61:99:01", 40
                )
                self.assertEqual(lgt_node.driver_values["GV1"]["value"], 40)

            with (
                patch.object(
                    ctrl.myNetatmo, "launch_scenario", return_value={"status": "ok"}
                ) as mock_scen,
                patch.object(ctrl.myNetatmo, "_callApi", side_effect=self._FakeApi),
            ):
                gw_node.execute_scenario(
                    {"cmd": "SCENARIO", "query": {"SCEN.uom25": "1"}}
                )
                mock_scen.assert_called_once_with(
                    "home_ctrl_1", "00:04:74:34:aa:00", 1
                )

            ctrl.stopHandler()

    def test_offline_preserves_last_valid_drivers_and_change_only_publish(self):
        with patch("time.sleep"):
            ctrl = NetatmoController(self.poly, "controller", "controller", "Netatmo Home")
            ctrl.customParamsHandler({"TEMP_UNIT": "C"})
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

            pwr_node = self.poly.getNode("6266fffe618352")
            lgt_node = self.poly.getNode("6266fffe619901")

            # Repeat updates with identical data must publish zero changes
            ctrl.driver_publish_log.clear()
            pwr_node.driver_publish_log.clear()
            lgt_node.driver_publish_log.clear()
            ctrl.updateISYdrivers()
            pwr_node.updateISYdrivers()
            lgt_node.updateISYdrivers()
            self.assertEqual(ctrl.driver_publish_log, [])
            self.assertEqual(pwr_node.driver_publish_log, [])
            self.assertEqual(lgt_node.driver_publish_log, [])

            # Mark power outlet unreachable: ST -> 0 while GV0/GV1/GV3 stay intact
            ctrl.myNetatmo.home_data["home_ctrl_1"]["modules"][
                "64:62:66:ff:fe:61:83:52"
            ]["reachable"] = False
            pwr_node.updateISYdrivers()
            self.assertEqual(pwr_node.driver_values["ST"]["value"], 0)
            self.assertEqual(pwr_node.driver_values["GV0"]["value"], 1)
            self.assertEqual(pwr_node.driver_values["GV1"]["value"], 120)
            self.assertEqual(pwr_node.driver_values["GV3"]["value"], 1730000123)
            self.assertEqual(pwr_node.driver_values["GV3"]["uom"], 151)

            # Empty/invalid payload must NOT bump GV3 or GV28 timestamps
            prev_gv28 = ctrl.driver_values["GV28"]["value"]
            with patch.object(ctrl.myNetatmo, "get_home_status", return_value=None):
                ctrl.update()
            self.assertEqual(ctrl.driver_values["GV28"]["value"], prev_gv28)

            # Wireless remote (NLT) omitting 'reachable' but with live battery fields and reachable bridge stays online
            rem_node = self.poly.getNode("6266fffe618246")
            ctrl.myNetatmo.home_data["home_ctrl_1"]["modules"]["64:62:66:ff:fe:61:82:46"] = {
                "id": "64:62:66:ff:fe:61:82:46",
                "type": "NLT",
                "bridge": "00:04:74:34:aa:00",
                "battery_state": "very_low",
                "battery_level": 2400,
                "firmware_revision": 42,
            }
            rem_node.updateISYdrivers()
            self.assertEqual(rem_node.driver_values["ST"]["value"], 1)
            self.assertEqual(rem_node.driver_values["GV0"]["value"], 5)  # very_low -> 5
            self.assertEqual(rem_node.driver_values["GV2"]["value"], 2.4)
            self.assertEqual(rem_node.driver_values["GV3"]["uom"], 151)

            # Explicit reachable=False still marks remote offline
            ctrl.myNetatmo.home_data["home_ctrl_1"]["modules"]["64:62:66:ff:fe:61:82:46"]["reachable"] = False
            rem_node.updateISYdrivers()
            self.assertEqual(rem_node.driver_values["ST"]["value"], 0)
            ctrl.stopHandler()

        # Static AST verification: ensure no setDriver call passes force=True
        root = Path(__file__).resolve().parent.parent
        for py_name in (
            "netatmo_core.py",
            "udiNetatmoHomeCtrl.py",
            "udiNetatmoHomeCtrlRoom.py",
            "udiNetatmoHomeCtrlDevices.py",
            "udiNetatmoLib.py",
        ):
            tree = ast.parse((root / py_name).read_text(encoding="utf-8"), filename=py_name)
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "setDriver"
                ):
                    if len(node.args) >= 4:
                        self.assertFalse(
                            isinstance(node.args[3], ast.Constant)
                            and node.args[3].value is True,
                            f"{py_name}:{node.lineno} passes force=True positionally to setDriver",
                        )
                    for kw in node.keywords:
                        if kw.arg == "force":
                            self.assertFalse(
                                isinstance(kw.value, ast.Constant)
                                and kw.value.value is True,
                                f"{py_name}:{node.lineno} passes force=True keyword to setDriver",
                            )

    def test_start_callback_during_addnode_race_regression(self):
        orig_add_node = self.poly.addNode

        def add_node_and_fire_start(node, conn_status=None, rename=False):
            res = orig_add_node(node, conn_status=conn_status, rename=rename)
            if node.address != "controller":
                for event, callback, addr in list(self.poly.subscriptions):
                    if event == self.poly.START and addr == node.address:
                        callback()
            return res

        with patch("time.sleep"), patch.object(
            self.poly, "addNode", side_effect=add_node_and_fire_start
        ):
            ctrl = NetatmoController(self.poly, "controller", "controller", "Netatmo Home")
            ctrl.customParamsHandler({"TEMP_UNIT": "C"})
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

        pwr_node = self.poly.getNode("6266fffe618352")
        self.assertIsNotNone(pwr_node)
        self.assertEqual(pwr_node.driver_values["ST"]["value"], 1)
        ctrl.stopHandler()


if __name__ == "__main__":
    unittest.main()
