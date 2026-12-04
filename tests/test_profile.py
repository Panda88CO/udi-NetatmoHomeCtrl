"""Unit tests for static and dynamic profile schemas, naming, and UOM consistency."""

from __future__ import annotations

import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from tests.mock_udi import install_mock_udi_interface

install_mock_udi_interface()
import udiNetatmoLib as lib  # noqa: E402

ROOT_DIR = Path(__file__).resolve().parent.parent
PROFILE_DIR = ROOT_DIR / "profile"
UPPER_ALNUM_RE = re.compile(r"^[A-Z0-9]+$")


class TestProfileSchema(unittest.TestCase):
    def test_static_xml_ids_and_editors_are_uppercase_without_underscores(self):
        nodedef_root = ET.parse(PROFILE_DIR / "nodedef" / "nodedef.xml").getroot()
        editors_root = ET.parse(PROFILE_DIR / "editor" / "editors.xml").getroot()

        editor_ids = set()
        for ed in editors_root.findall(".//editor"):
            ed_id = ed.attrib.get("id", "")
            self.assertRegex(
                ed_id,
                UPPER_ALNUM_RE,
                f"Editor id '{ed_id}' must be uppercase alphanumeric",
            )
            editor_ids.add(ed_id)
            ranges = ed.findall("./range")
            self.assertEqual(
                len(ranges),
                1,
                f"Static editor '{ed_id}' must define exactly one single-UOM range",
            )
            for rng in ranges:
                nls = rng.attrib.get("nls")
                if nls is not None:
                    self.assertRegex(
                        nls,
                        UPPER_ALNUM_RE,
                        f"Editor nls '{nls}' must be uppercase alphanumeric",
                    )

        for nd in nodedef_root.findall(".//nodeDef"):
            nd_id = nd.attrib.get("id", "")
            nls = nd.attrib.get("nls", "")
            self.assertRegex(
                nd_id,
                UPPER_ALNUM_RE,
                f"nodeDef id '{nd_id}' must be uppercase alphanumeric",
            )
            self.assertRegex(
                nls,
                UPPER_ALNUM_RE,
                f"nodeDef nls '{nls}' must be uppercase alphanumeric",
            )
            for st in nd.findall("./sts/st"):
                st_id = st.attrib.get("id", "")
                st_ed = st.attrib.get("editor", "")
                self.assertRegex(st_id, UPPER_ALNUM_RE)
                self.assertRegex(st_ed, UPPER_ALNUM_RE)
                self.assertIn(
                    st_ed,
                    editor_ids,
                    f"State '{st_id}' references unknown editor '{st_ed}'",
                )
            for param in nd.findall(".//accepts/cmd/p"):
                p_id = param.attrib.get("id", "")
                p_ed = param.attrib.get("editor", "")
                self.assertRegex(p_id, UPPER_ALNUM_RE)
                self.assertRegex(p_ed, UPPER_ALNUM_RE)
                self.assertIn(
                    p_ed,
                    editor_ids,
                    f"Param '{p_id}' references unknown editor '{p_ed}'",
                )

    def test_dynamic_profile_payload_structure_and_single_uom_measurements(self):
        payload = lib._dynamic_profile_payload()
        self.assertIn("delete", payload)
        self.assertIn("editors", payload)
        self.assertIn("nodedefs", payload)

        editors_by_id = {e["id"]: e for e in payload["editors"]}
        for ed_id, ed in editors_by_id.items():
            self.assertRegex(ed_id, UPPER_ALNUM_RE)
            self.assertEqual(
                len(ed["ranges"]),
                1,
                f"Dynamic editor '{ed_id}' must define exactly one single-UOM range",
            )

        # Verify TTIMESTAMP and UNIXTIME use uom=151 only
        self.assertEqual(
            editors_by_id["TTIMESTAMP"]["ranges"],
            [{"uom": "151", "min": 0, "max": 2147483647, "prec": 0}],
        )
        self.assertEqual(
            editors_by_id["UNIXTIME"]["ranges"],
            [{"uom": "151", "min": 0, "max": 2147483647, "prec": 0}],
        )

        # Verify measurement editors use strictly a single UOM with no uom=25 fallback
        for meas_ed in (
            "BOOL",
            "WATTS",
            "ENERGYKWH",
            "BRIGHTNESS",
            "SETBRIGHTNESS",
            "BATVALUE",
            "WIFI",
            "TTIMESTAMP",
            "UNIXTIME",
        ):
            uoms = [r["uom"] for r in editors_by_id[meas_ed]["ranges"]]
            self.assertNotIn("25", uoms, f"{meas_ed} must not have uom=25 fallback")

        # Verify expected nodedefs and GV3 timestamps on all device/room nodes
        nodedefs_by_id = {n["id"]: n for n in payload["nodedefs"]}
        expected_nodedefs = {"CONTROLLER", "CTRLROOM", "GATEWAY", "POWER", "LIGHT", "REMOTE"}
        self.assertEqual(set(nodedefs_by_id.keys()), expected_nodedefs)

        for nd_id, nd in nodedefs_by_id.items():
            for prop in nd["properties"]:
                self.assertRegex(prop["id"], UPPER_ALNUM_RE)
                self.assertIn(prop["editor"], editors_by_id)
                self.assertTrue(prop.get("name"), f"Missing name for {nd_id}.{prop['id']}")

        for dev_nd in ("CTRLROOM", "GATEWAY", "POWER", "LIGHT", "REMOTE"):
            props = {p["id"]: p for p in nodedefs_by_id[dev_nd]["properties"]}
            self.assertEqual(props["GV3"]["editor"], "TTIMESTAMP")

        # Verify controller webhook drivers and TESTCON command
        ctrl_props = {p["id"]: p for p in nodedefs_by_id["CONTROLLER"]["properties"]}
        self.assertEqual(ctrl_props["GV28"]["editor"], "UNIXTIME")
        self.assertEqual(ctrl_props["GV29"]["editor"], "STREAMSYNC")
        self.assertEqual(ctrl_props["GV30"]["editor"], "TESTCON")
        ctrl_cmds = {c["id"] for c in nodedefs_by_id["CONTROLLER"]["cmds"]["accepts"]}
        self.assertIn("TESTCON", ctrl_cmds)

    def test_dynamic_homescenario_editor_customization(self):
        custom_scenarios = [
            {"id": "s1", "type": "home", "name": "Arrive Home"},
            {"id": "s2", "type": "away", "name": "Leave Home"},
            {"id": "s3", "type": "custom_1", "name": "Movie Night"},
        ]
        payload = lib._dynamic_profile_payload(custom_scenarios)
        editors_by_id = {e["id"]: e for e in payload["editors"]}
        scen_rng = editors_by_id["HOMESCENARIO"]["ranges"][0]
        self.assertEqual(scen_rng["uom"], "25")
        self.assertEqual(scen_rng["subset"], "0-2")
        self.assertEqual(
            scen_rng["names"],
            {"0": "Arrive Home", "1": "Leave Home", "2": "Movie Night"},
        )

    def test_driver_names_loaded_from_profile_and_dynamic_fallback(self):
        for nd_id, expected_st in (
            ("CONTROLLER", "NodeServer State"),
            ("CTRLROOM", "Room State"),
            ("GATEWAY", "Gateway State"),
            ("POWER", "Outlet State"),
            ("LIGHT", "Light State"),
            ("REMOTE", "Remote State"),
        ):
            static_names = lib.get_driver_names_from_profile(nd_id)
            dynamic_names = lib._load_driver_names_from_dynamic_profile(nd_id)
            self.assertEqual(static_names, dynamic_names)
            self.assertEqual(static_names.get("ST"), expected_st)
        ctrl_names = lib.get_driver_names_from_profile("CONTROLLER")
        self.assertEqual(ctrl_names.get("GV28"), "Last Update")
        self.assertEqual(ctrl_names.get("GV29"), "Connection Status")
        self.assertEqual(ctrl_names.get("GV30"), "Webhook Test")


if __name__ == "__main__":
    unittest.main()
