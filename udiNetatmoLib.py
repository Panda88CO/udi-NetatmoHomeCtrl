try:
    import udi_interface
    logging = udi_interface.LOGGER
    Custom = udi_interface.Custom
except ImportError:
    import logging
    logging.basicConfig(level=logging.INFO)

import copy
from pathlib import Path
import threading
import time
import xml.etree.ElementTree as ET

_PROFILE_LOCK = threading.Lock()

DEFAULT_SCENARIO_NAMES = {
    "0": "Home",
    "1": "Away",
    "2": "Wake Up",
    "3": "Sleep",
    "4": "Custom 1",
    "5": "Custom 2",
    "6": "Custom 3",
    "7": "Custom 4",
}


def _scenario_editor_range(scenarios=None) -> dict:
    """Build single-UOM HOMESCENARIO range from discovered scenarios or defaults."""
    if scenarios and isinstance(scenarios, (list, tuple)) and len(scenarios) > 0:
        names = {}
        for idx, scn in enumerate(scenarios):
            if isinstance(scn, dict):
                label = scn.get("name") or scn.get("type") or scn.get("id") or f"Scenario {idx + 1}"
            else:
                label = str(scn)
            names[str(idx)] = str(label).strip()
        subset = "0" if len(names) == 1 else f"0-{len(names) - 1}"
        return {"uom": "25", "subset": subset, "names": names}
    return {"uom": "25", "subset": "0-7", "names": dict(DEFAULT_SCENARIO_NAMES)}


def _profile_editors(scenarios=None) -> list:
    return [
        {
            "id": "STATUS",
            "ranges": [{"uom": "25", "subset": "0,1"}],
        },
        {
            "id": "BOOL",
            "ranges": [{"uom": "2", "subset": "0,1"}],
        },
        {
            "id": "CONNECT",
            "ranges": [
                {
                    "uom": "25",
                    "subset": "0-1,99",
                    "names": {"0": "Not Connected", "1": "Connected", "99": "Unknown"},
                }
            ],
        },
        {
            "id": "ONOFF",
            "ranges": [
                {
                    "uom": "25",
                    "subset": "0-1,99",
                    "names": {"0": "Off", "1": "On", "99": "Unknown"},
                }
            ],
        },
        {
            "id": "SETONOFF",
            "ranges": [
                {
                    "uom": "25",
                    "subset": "0-1",
                    "names": {"0": "Off", "1": "On"},
                }
            ],
        },
        {
            "id": "WATTS",
            "ranges": [{"uom": "73", "min": 0, "max": 20000, "prec": 0}],
        },
        {
            "id": "ENERGYKWH",
            "ranges": [{"uom": "33", "min": 0, "max": 10000, "prec": 2}],
        },
        {
            "id": "BRIGHTNESS",
            "ranges": [{"uom": "51", "min": 0, "max": 100, "prec": 0}],
        },
        {
            "id": "SETBRIGHTNESS",
            "ranges": [{"uom": "51", "min": 0, "max": 100, "prec": 0}],
        },
        {
            "id": "BATTERY",
            "ranges": [
                {
                    "uom": "25",
                    "subset": "0-5,99",
                    "names": {
                        "0": "Maximum",
                        "1": "Full",
                        "2": "High",
                        "3": "Medium",
                        "4": "Low",
                        "5": "Very Low",
                        "99": "Unknown",
                    },
                }
            ],
        },
        {
            "id": "BATVALUE",
            "ranges": [{"uom": "72", "min": 0, "max": 7, "prec": 2}],
        },
        {
            "id": "WIFI",
            "ranges": [{"uom": "131", "min": -174, "max": 174, "prec": 0}],
        },
        {
            "id": "HOMESCENARIO",
            "ranges": [_scenario_editor_range(scenarios)],
        },
        {
            "id": "TTIMESTAMP",
            "ranges": [{"uom": "151", "min": 0, "max": 2147483647, "prec": 0}],
        },
        {
            "id": "UNIXTIME",
            "ranges": [{"uom": "151", "min": 0, "max": 2147483647, "prec": 0}],
        },
        {
            "id": "STREAMSYNC",
            "ranges": [
                {
                    "uom": "25",
                    "subset": "0,1,98,99",
                    "names": {
                        "0": "Disconnected",
                        "1": "Connected",
                        "98": "Error",
                        "99": "Unknown",
                    },
                }
            ],
        },
        {
            "id": "TESTCON",
            "ranges": [
                {
                    "uom": "25",
                    "subset": "0,1,2,3,4,98,99",
                    "names": {
                        "0": "Idle",
                        "1": "Testing...",
                        "2": "Success",
                        "3": "Timeout",
                        "4": "Failure",
                        "98": "Error",
                        "99": "Unknown",
                    },
                }
            ],
        },
    ]


def _dynamic_profile_payload(scenarios=None) -> dict:
    return {
        "delete": {
            "editors": ["*"],
            "nodedefs": ["*"],
            "linkdefs": ["*"],
        },
        "editors": _profile_editors(scenarios),
        "nodedefs": [
            {
                "id": "CONTROLLER",
                "name": "Netatmo Home Control",
                "icon": "GenericCtl",
                "properties": [
                    {"id": "ST", "editor": "CONNECT", "name": "NodeServer State"},
                    {"id": "GV28", "editor": "UNIXTIME", "name": "Last Update"},
                    {"id": "GV29", "editor": "STREAMSYNC", "name": "Connection Status"},
                    {"id": "GV30", "editor": "TESTCON", "name": "Webhook Test"},
                ],
                "cmds": {
                    "sends": [
                        {"id": "DON"},
                        {"id": "DOF"},
                    ],
                    "accepts": [
                        {"id": "UPDATE", "name": "Force Update"},
                        {"id": "TESTCON", "name": "Test Connection"},
                    ],
                },
                "links": {"ctl": [], "rsp": []},
            },
            {
                "id": "CTRLROOM",
                "name": "Room",
                "icon": "GenericCtl",
                "properties": [
                    {"id": "ST", "editor": "CONNECT", "name": "Room State"},
                    {"id": "GV3", "editor": "TTIMESTAMP", "name": "Last Update Time"},
                ],
                "cmds": {
                    "sends": [],
                    "accepts": [
                        {"id": "UPDATE", "name": "Force Update"},
                    ],
                },
                "links": {"ctl": [], "rsp": []},
            },
            {
                "id": "GATEWAY",
                "name": "Gateway",
                "icon": "GenericCtl",
                "properties": [
                    {"id": "ST", "editor": "CONNECT", "name": "Gateway State"},
                    {"id": "GV10", "editor": "WIFI", "name": "Wi-Fi Strength"},
                    {"id": "GV3", "editor": "TTIMESTAMP", "name": "Last Update Time"},
                ],
                "cmds": {
                    "sends": [],
                    "accepts": [
                        {"id": "UPDATE", "name": "Force Update"},
                        {
                            "id": "SCENARIO",
                            "name": "Execute Scenario",
                            "parameters": [
                                {"id": "SCEN", "name": "Scenario", "editor": "HOMESCENARIO", "init": "0"},
                            ],
                        },
                    ],
                },
                "links": {"ctl": [], "rsp": []},
            },
            {
                "id": "POWER",
                "name": "Outlet",
                "icon": "Switch",
                "properties": [
                    {"id": "ST", "editor": "CONNECT", "name": "Outlet State"},
                    {"id": "GV0", "editor": "ONOFF", "name": "Power State"},
                    {"id": "GV1", "editor": "WATTS", "name": "Instant Power"},
                    {"id": "GV2", "editor": "ENERGYKWH", "name": "30min Energy"},
                    {"id": "GV3", "editor": "TTIMESTAMP", "name": "Last Update Time"},
                ],
                "cmds": {
                    "sends": [
                        {"id": "DON"},
                        {"id": "DOF"},
                    ],
                    "accepts": [
                        {"id": "UPDATE", "name": "Force Update"},
                        {
                            "id": "OUTLETCTRL",
                            "name": "Set State",
                            "parameters": [
                                {"id": "OSTATE", "name": "State", "editor": "SETONOFF", "init": "GV0"},
                            ],
                        },
                        {"id": "DON", "name": "Turn On"},
                        {"id": "DOF", "name": "Turn Off"},
                    ],
                },
                "links": {"ctl": [], "rsp": []},
            },
            {
                "id": "LIGHT",
                "name": "Light Switch",
                "icon": "Switch",
                "properties": [
                    {"id": "ST", "editor": "CONNECT", "name": "Light State"},
                    {"id": "GV0", "editor": "ONOFF", "name": "Switch State"},
                    {"id": "GV1", "editor": "BRIGHTNESS", "name": "Brightness"},
                    {"id": "GV3", "editor": "TTIMESTAMP", "name": "Last Update Time"},
                ],
                "cmds": {
                    "sends": [
                        {"id": "DON"},
                        {"id": "DOF"},
                    ],
                    "accepts": [
                        {"id": "UPDATE", "name": "Force Update"},
                        {
                            "id": "LIGHTCTRL",
                            "name": "Set State",
                            "parameters": [
                                {"id": "LSTATE", "name": "State", "editor": "SETONOFF", "init": "GV0"},
                            ],
                        },
                        {
                            "id": "BRIGHTCTRL",
                            "name": "Set Brightness",
                            "parameters": [
                                {"id": "LBRIGHT", "name": "Brightness", "editor": "SETBRIGHTNESS", "init": "GV1"},
                            ],
                        },
                        {"id": "DON", "name": "Turn On"},
                        {"id": "DOF", "name": "Turn Off"},
                    ],
                },
                "links": {"ctl": [], "rsp": []},
            },
            {
                "id": "REMOTE",
                "name": "Remote",
                "icon": "GenericCtl",
                "properties": [
                    {"id": "ST", "editor": "CONNECT", "name": "Remote State"},
                    {"id": "GV0", "editor": "BATTERY", "name": "Battery Level"},
                    {"id": "GV2", "editor": "BATVALUE", "name": "Battery Voltage"},
                    {"id": "GV3", "editor": "TTIMESTAMP", "name": "Last Update Time"},
                ],
                "cmds": {
                    "sends": [
                        {"id": "DON"},
                        {"id": "DOF"},
                    ],
                    "accepts": [
                        {"id": "UPDATE", "name": "Force Update"},
                    ],
                },
                "links": {"ctl": [], "rsp": []},
            },
        ],
        "linkdefs": [],
    }


def _load_driver_names_from_profile_dir(profile_dir: Path, nodedef_id: str) -> dict:
    """Parse driver names from a static profile directory (nodedef + NLS files) if present."""
    names = {}
    target_id = str(nodedef_id or "").strip().upper()
    if not target_id or not profile_dir.is_dir():
        return names

    nls_prefix = None
    nodedef_dir = profile_dir / "nodedef"
    if nodedef_dir.is_dir():
        for xml_file in nodedef_dir.glob("*.xml"):
            try:
                root = ET.parse(xml_file).getroot()
                for nd in root.findall(".//nodeDef"):
                    nd_id = (nd.attrib.get("id") or "").strip().upper()
                    if nd_id == target_id:
                        nls_prefix = (nd.attrib.get("nls") or "").strip().upper()
                        break
            except Exception as err:
                logging.debug("Failed to read nodedef file {}: {}".format(xml_file, err))

    nls_dir = profile_dir / "nls"
    if nls_dir.is_dir():
        for nls_file in nls_dir.glob("*.txt"):
            try:
                for line in nls_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, val = [part.strip() for part in line.split("=", 1)]
                    parts = [p.strip().upper() for p in key.split("-")]
                    if len(parts) >= 4 and parts[0] == "ST" and parts[-1] == "NAME":
                        if nls_prefix and parts[1] == nls_prefix:
                            names[parts[2]] = val
                        elif parts[1] == target_id:
                            names.setdefault(parts[2], val)
                    elif len(parts) >= 4 and parts[0] == "ND" and parts[1] == target_id and parts[-1] == "NAME":
                        names[parts[2]] = val
            except Exception as err:
                logging.debug("Failed to read NLS file {}: {}".format(nls_file, err))
    return names


def _load_driver_names_from_dynamic_profile(nodedef_id: str, scenarios=None) -> dict:
    """Extract driver human-readable names from the dynamic profile generated in code."""
    target_id = str(nodedef_id or "").strip().upper()
    payload = _dynamic_profile_payload(scenarios)
    for nd in payload.get("nodedefs", []):
        if str(nd.get("id", "")).strip().upper() == target_id:
            return {
                prop["id"]: prop.get("name", prop["id"])
                for prop in nd.get("properties", [])
                if "id" in prop
            }
    return {}


def get_driver_names_from_profile(nodedef_id: str, scenarios=None) -> dict:
    """Retrieve driver names from the profile directory or dynamic profile generated in code."""
    profile_dir = Path(__file__).resolve().parent / "profile"
    if profile_dir.is_dir():
        names = _load_driver_names_from_profile_dir(profile_dir, nodedef_id)
        if names:
            return names
    return _load_driver_names_from_dynamic_profile(nodedef_id, scenarios)


def apply_profile_driver_names(self, nodedef_id: str = None) -> None:
    """Synchronize driver['name'] fields on self.drivers from profile definitions."""
    target_id = (nodedef_id or getattr(self, "id", "") or "").strip()
    drivers = getattr(self, "drivers", None)
    if not target_id or not isinstance(drivers, list):
        return
    profile_names = get_driver_names_from_profile(target_id)
    for drv in drivers:
        if isinstance(drv, dict) and drv.get("driver"):
            label = profile_names.get(drv["driver"])
            if label:
                drv["name"] = label


def update_dynamic_profile(self, scenarios=None, force: bool = False) -> bool:
    """Publish dynamic JSON profile via updateJsonProfile after PG3x initialization."""
    if not getattr(self, "configDone", False):
        logging.info("Deferring dynamic profile load until PG3x completes initialization (CONFIGDONE)")
        return False

    with _PROFILE_LOCK:
        payload = _dynamic_profile_payload(scenarios)
        last_payload = getattr(self, "_last_published_profile", None)
        if not force and last_payload == payload:
            logging.debug("Dynamic profile already up to date; skipping")
            return True

        updater = getattr(self.poly, "updateJsonProfile", None)
        if callable(updater):
            try:
                updater(copy.deepcopy(payload), {"waitResponse": True})
                self._last_published_profile = payload
                logging.info("Dynamic JSON profile updated successfully")
                return True
            except TypeError:
                try:
                    updater(copy.deepcopy(payload))
                    self._last_published_profile = payload
                    logging.info("Dynamic JSON profile updated successfully")
                    return True
                except Exception as err:
                    logging.error("Dynamic profile update failed: {}".format(err))
            except Exception as err:
                logging.error("Dynamic profile update failed: {}".format(err))
        else:
            logging.warning("updateJsonProfile not available; falling back to static updateProfile()")
            self.poly.updateProfile()
            self._last_published_profile = payload
        return False


def node_queue(self, data):
    if isinstance(data, dict) and data.get("address") == getattr(self, "address", None):
        self.n_queue.append(data["address"])


def wait_for_node_done(self):
    while len(self.n_queue) == 0:
        time.sleep(0.1)
    self.n_queue.pop()


def prepare_node_adr(self, dev_adr, length):
    dev_adr = str(dev_adr).replace(":", "")
    return dev_adr[-length:]


def heartbeat(self):
    logging.debug("heartbeat: " + str(self.hb))
    if self.node is not None:
        self.node.setDriver("ST", 1)
    if self.hb == 0:
        self.reportCmd("DON", 2)
        self.hb = 1
    else:
        self.reportCmd("DOF", 2)
        self.hb = 0


def update_ISY_data(self):
    logging.info("update_ISY_data executing:")
    nodes = self.poly.nodes()
    for nde in nodes:
        if nde.address != "controller":
            logging.debug("updating node {} data".format(nde))
            nde.updateISYdrivers()


def on_state2ISY(self, state):
    if state is None:
        return 99
    if state:
        return 1
    return 0


def rfstate2ISY(self, rf_state):
    if rf_state is None:
        return 99
    low_val = str(rf_state).lower()
    if low_val == "full":
        return 0
    if low_val == "medium":
        return 1
    if low_val == "low":
        return 2
    logging.error("Unsupported RF state {}".format(rf_state))
    return 99


def t_mode2ISY(self, mode):
    if mode in ("schedule", "home"):
        return 0
    if mode == "away":
        return 1
    if mode == "hg":
        return 2
    if mode == "manual":
        return 3
    return 99


def battery2ISY(self, batlvl):
    mapping = {
        "max": 0,
        "full": 1,
        "high": 2,
        "medium": 3,
        "low": 4,
        "very low": 5,
        "very_low": 5,
    }
    return mapping.get(str(batlvl).lower() if batlvl is not None else "", 99)


def con_state2ISY(self, state):
    if state is None:
        return 99
    if state is False:
        return 0
    return 1


def convert_temp_unit(self, tempStr):
    if str(tempStr).capitalize()[:1] == "F":
        return 1
    return 0


def bool2ISY(self, data):
    return 1 if data else 0
