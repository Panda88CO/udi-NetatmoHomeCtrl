#!/usr/bin/env python3
"""Netatmo Home + Control OAuth2 and REST/Webhook cloud client.

Copyright (C) 2023 Universal Devices

MIT License
"""

import time
import urllib.parse

from netatmo_core import NetatmoOAuthBase

try:
    from udi_interface import LOGGER

    logging = LOGGER
except ImportError:
    import logging

    logging.basicConfig(level=logging.DEBUG)


class NetatmoOauthHomeCtrl(NetatmoOAuthBase):
    """Implements Netatmo Home + Control API calls (inherits shared OAuth & Webhook base)."""

    def __init__(self, polyglot, scope):
        super().__init__(polyglot, scope, webhook_app_type="app_control")
        self.scopeList = [
            "read_magellan",
            "write_magellan",
            "read_smarther",
            "write_smarther",
            "read_mhs1",
            "write_mhs1",
            "read_thermostat",
            "write_thermostat",
        ]

        self.gateway_list = ["NLG", "NLGS", "NLE"]
        self.power_list = ["NLP", "NLPS", "NLPM", "NLPBS", "NLC"]
        self.lights_list = ["NLF", "NLFN", "NLFE", "NLM", "NLL"]
        self.remotes_list = ["NLT", "NLIS", "NLIV"]

        self.home_data = {}
        self.homes_w_ctrl = {}
        self.home_scenarios = {}

        self.dev_list = (
            self.power_list
            + self.lights_list
            + self.remotes_list
            + self.gateway_list
        )
        logging.debug("HomeCtrl dev_list: {}".format(self.dev_list))

    def main_module_enabled(self, node_name):
        logging.debug("main_module_enabled called {}".format(node_name))
        if node_name in self.customParameters:
            return int(self.customParameters[node_name]) == 1
        self.customParameters[node_name] = 1
        self.poly.Notices[
            "home_id"
        ] = "Check config to select which home/modules should be used (1 - used, 0 - not used) - then restart"
        return True

    def module_type(self, mod_type):
        if mod_type in self.gateway_list:
            return "GATEWAY"
        if mod_type in self.power_list:
            return "POWER"
        if mod_type in self.lights_list:
            return "LIGHTS"
        if mod_type in self.remotes_list:
            return "REMOTES"
        return "UNKNOWN"

    def get_homectrl_homes(self):
        home_dict = self.get_homes_info()
        logging.debug("get_homectrl_homes : {}".format(home_dict))
        self.homes_w_ctrl = {}
        for home_id, home in home_dict.items():
            found = False
            if isinstance(home, dict) and "modules" in home:
                for module in home["modules"]:
                    if isinstance(module, dict) and module.get("type") in self.dev_list:
                        found = True
                        break
                if found:
                    self.homes_w_ctrl[home_id] = home
                    self.update_home_data(home_id, home)
        logging.debug("homes_w_ctrl count: {}".format(len(self.homes_w_ctrl)))
        return self.homes_w_ctrl

    def get_homes_scenarios(self, home_id):
        logging.debug("get_homes_scenarios {}".format(home_id))
        if not home_id:
            return []
        home_id_str = urllib.parse.quote_plus(str(home_id))
        api_str = "/getscenarios?home_id=" + home_id_str
        res = self._callApi("GET", api_str)
        logging.debug("get_homes_scenarios result: {}".format(res))
        if isinstance(res, dict) and res.get("status") == "ok":
            scenarios = (
                res.get("body", {}).get("home", {}).get("scenarios", [])
            )
            if isinstance(scenarios, list):
                self.home_scenarios[str(home_id)] = list(scenarios)
                return list(scenarios)
        return []

    def get_energy_kwh(self, home_id, module_id, interval_min=60):
        logging.debug("get_energy_kwh {} {} {}".format(home_id, module_id, interval_min))
        try:
            time_now = int(time.time())
            time_start = time_now - 48 * interval_min * 60
            home_entry = self.home_data.get(home_id, {})
            mod_entry = home_entry.get("modules", {}).get(module_id, {})
            gateway_id = mod_entry.get("bridge")
            if not gateway_id:
                return None
            gateway_id_str = urllib.parse.quote_plus(str(gateway_id))
            module_id_str = urllib.parse.quote_plus(str(module_id))
            api_str = (
                "/getmeasure?device_id="
                + gateway_id_str
                + "&module_id="
                + module_id_str
                + "&type=sum_energy_elec&scale=30min&date_begin="
                + str(time_start)
                + "&date_end="
                + str(time_now)
            )
            temp = self._callApi("GET", api_str)
            logging.debug("get_energy_kwh result: {}".format(temp))
            if isinstance(temp, dict) and "body" in temp:
                body = temp["body"]
                if isinstance(body, dict) and len(body) > 0:
                    last_val = list(body.values())[-1]
                    if isinstance(last_val, list) and len(last_val) > 0:
                        val = last_val[0]
                        if val is not None:
                            kwh = round(float(val) / 1000.0, 2)
                            mod_entry["energy_kwh"] = kwh
                            return kwh
            return None
        except Exception as err:
            logging.error(f"Error getting energy kwh: {err}")
            return None

    def isControlDevice(self, home, module_address):
        logging.debug("isControlDevice {}".format(module_address))
        if isinstance(home, dict) and "modules" in home:
            for mod_info in home["modules"]:
                if isinstance(mod_info, dict) and mod_info.get("id") == module_address:
                    return mod_info.get("type") in self.dev_list
        return False

    def set_brightness(self, home_id, module_id, brightness_pct):
        logging.debug(
            "set_brightness {} {} {}".format(home_id, module_id, brightness_pct)
        )
        gateway_id = (
            self.home_data.get(home_id, {})
            .get("modules", {})
            .get(module_id, {})
            .get("bridge")
        )
        clamped = max(0, min(100, int(brightness_pct)))
        mod_data = {"id": str(module_id), "brightness": clamped}
        if gateway_id:
            mod_data["bridge"] = str(gateway_id)
        data = {
            "home": {
                "id": str(home_id),
                "modules": [mod_data],
            }
        }
        res = self._callApi("POST", "/setstate", data)
        logging.debug("set_brightness result: {}".format(res))
        return res

    def set_state(self, home_id, module_id, state):
        logging.debug("set_state {} {} {}".format(home_id, module_id, state))
        gateway_id = (
            self.home_data.get(home_id, {})
            .get("modules", {})
            .get(module_id, {})
            .get("bridge")
        )
        if isinstance(state, str):
            on_val = state.lower() in ("on", "true", "1")
        elif isinstance(state, bool):
            on_val = state
        else:
            on_val = bool(state)
        mod_data = {"id": str(module_id), "on": on_val}
        if gateway_id:
            mod_data["bridge"] = str(gateway_id)
        data = {
            "home": {
                "id": str(home_id),
                "modules": [mod_data],
            }
        }
        res = self._callApi("POST", "/setstate", data)
        logging.debug("set_state result: {}".format(res))
        return res

    def launch_scenario(self, home_id, module_id, scenario_id):
        logging.debug(
            "launch_scenario {} {} {}".format(home_id, module_id, scenario_id)
        )
        mod_data = {"id": str(module_id)}
        scenarios = self.home_scenarios.get(str(home_id), [])
        scenario_name = None

        try:
            scenario_int = int(scenario_id)
        except (ValueError, TypeError):
            scenario_int = None

        if scenario_int is not None:
            if 0 <= scenario_int < len(scenarios):
                scn = scenarios[scenario_int]
                if isinstance(scn, dict):
                    scenario_name = scn.get("type") or scn.get("id") or scn.get("name")
                else:
                    scenario_name = str(scn)
            else:
                fallback_map = {
                    0: "home",
                    1: "away",
                    2: "wake_up",
                    3: "bedtime",
                    4: "custom_1",
                    5: "custom_2",
                    6: "custom_3",
                    7: "custom_4",
                }
                scenario_name = fallback_map.get(scenario_int)
        elif isinstance(scenario_id, str) and scenario_id.strip():
            scenario_name = scenario_id.strip()

        if not scenario_name:
            logging.error(
                f"launch_scenario unable to resolve scenario_id={scenario_id} for home={home_id}"
            )
            return None

        mod_data["scenario"] = str(scenario_name)
        data = {
            "home": {
                "id": str(home_id),
                "modules": [mod_data],
            }
        }
        res = self._callApi("POST", "/setstate", data)
        logging.debug("launch_scenario result: {}".format(res))
        return res

    def get_home_status(self, home):
        status = {}
        logging.debug("get_home_status {}".format(home))
        try:
            if not home:
                return None
            if isinstance(home, dict):
                home_id = str(home.get("id", ""))
            else:
                home_id = str(home)
            if not home_id:
                return None

            home_id_str = urllib.parse.quote_plus(home_id)
            api_str = "/homestatus?home_id=" + home_id_str

            tmp = self._callApi("GET", api_str)
            logging.debug("get_home_status - tmp: {}".format(tmp))
            if not tmp or not isinstance(tmp, dict):
                return None

            meas_time = tmp.get("time_server", int(time.time()))
            if "errors" in tmp:
                status["error"] = tmp["errors"]
            elif "error" in tmp:
                status["error"] = tmp["error"]

            if "body" in tmp and isinstance(tmp["body"], dict) and "home" in tmp["body"]:
                home_body = tmp["body"]["home"]
                self.update_home_data(home_id, home_body)
                self.home_data[home_id]["meas_time"] = meas_time
                if "error" in status:
                    self.home_data[home_id]["error"] = status["error"]
                else:
                    self.home_data[home_id].pop("error", None)
                return self.home_data[home_id]

            return status if status else None
        except Exception as e:
            logging.error("Error get home status : {}".format(e))
            return None

    def update_home_data(self, home_id, h_data):
        logging.debug("update_home_data : {}".format(home_id))
        if not isinstance(h_data, dict):
            return
        if home_id not in self.home_data:
            self.home_data[home_id] = {}
        for item, val in h_data.items():
            if item in ("rooms", "modules", "schedules", "errors"):
                target = self.home_data[home_id].setdefault(item, {})
                if not isinstance(target, dict):
                    target = {}
                    self.home_data[home_id][item] = target
                if isinstance(val, list):
                    for list_item in val:
                        if isinstance(list_item, dict) and list_item.get("id") is not None:
                            item_id = str(list_item["id"])
                            existing = dict(target.get(item_id, {}))
                            existing.update(list_item)
                            target[item_id] = existing
                elif isinstance(val, dict):
                    for key, sub_val in val.items():
                        if isinstance(sub_val, dict) and isinstance(target.get(key), dict):
                            existing = dict(target[key])
                            existing.update(sub_val)
                            target[key] = existing
                        else:
                            target[key] = sub_val
            else:
                self.home_data[home_id][item] = val

    def _resolve_home_id(self, home_id=None, room_id=None, module_id=None):
        """Resolve owning Home+Control home_id from explicit ID, room_id, or module_id."""
        known_homes = {}
        if getattr(self, "homes_w_ctrl", None):
            known_homes.update(self.homes_w_ctrl)
        if getattr(self, "homes_list", None):
            for h_id, h_data in self.homes_list.items():
                known_homes.setdefault(h_id, h_data)

        if home_id and (home_id in known_homes or home_id in self.home_data):
            return home_id

        for h_id, h_data in known_homes.items():
            if not isinstance(h_data, dict):
                continue
            if room_id:
                rooms = h_data.get("rooms", [])
                room_iter = rooms.values() if isinstance(rooms, dict) else rooms
                for room in room_iter:
                    if isinstance(room, dict) and str(room.get("id")) == str(room_id):
                        return h_id
            if module_id:
                mods = h_data.get("modules", [])
                mod_iter = mods.values() if isinstance(mods, dict) else mods
                for mod in mod_iter:
                    if isinstance(mod, dict) and str(mod.get("id")) == str(module_id):
                        return h_id

        for h_id, status_data in self.home_data.items():
            if not isinstance(status_data, dict):
                continue
            if room_id and str(room_id) in status_data.get("rooms", {}):
                return h_id
            if module_id and str(module_id) in status_data.get("modules", {}):
                return h_id

        return home_id

    def process_webhook_data(self, payload) -> dict:
        """Process incoming Netatmo Home+Control webhook payload.

        Returns dict: {"updated_homes": set(), "pressed_modules": []}.
        """
        result = {"updated_homes": set(), "pressed_modules": []}
        if not isinstance(payload, dict):
            logging.warning(
                f"[WEBHOOK EVENT] Expected dict payload but received {type(payload)}"
            )
            return result

        push_type = payload.get("push_type") or payload.get("event_type")
        event_type = payload.get("event_type")
        if push_type == "webhook_activation":
            logging.info(
                "[WEBHOOK EVENT] Netatmo webhook activation handshake confirmed by Netatmo server!"
            )
            return result
        if push_type == "webhook_deletion":
            logging.warning(
                f"[WEBHOOK EVENT] Netatmo webhook deletion event received: {payload}"
            )
            return result

        nested_data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        home_id = payload.get("home_id") or nested_data.get("home_id")
        room_id = payload.get("room_id") or nested_data.get("room_id")
        module_id = (
            payload.get("module_id")
            or payload.get("device_id")
            or nested_data.get("module_id")
            or nested_data.get("device_id")
        )
        device_type = payload.get("device_type") or nested_data.get("device_type")
        event_ts = int(
            payload.get("time_stamp")
            or payload.get("ts")
            or payload.get("time_server")
            or nested_data.get("time_stamp")
            or int(time.time())
        )

        resolved_home = self._resolve_home_id(home_id, room_id, module_id)
        logging.info(
            f'[WEBHOOK EVENT] push_type="{push_type}", event_type="{event_type}", '
            f'home_id="{resolved_home}", room_id="{room_id}", '
            f'module_id="{module_id}", device_type="{device_type}"'
        )

        is_remote_module = False
        if resolved_home and module_id:
            mod_entry = (
                self.home_data.get(resolved_home, {})
                .get("modules", {})
                .get(str(module_id), {})
            )
            if mod_entry.get("type") in self.remotes_list:
                is_remote_module = True

        if (
            push_type == "device_event"
            or device_type in self.remotes_list
            or is_remote_module
            or event_type in ("button_press", "remote", "scenario", "antizoom")
        ):
            if module_id:
                result["pressed_modules"].append(str(module_id))

        if not resolved_home:
            known_homes = getattr(self, "homes_w_ctrl", None) or {}
            if known_homes:
                for h_id in list(known_homes.keys()):
                    if self.get_home_status(h_id) is not None:
                        result["updated_homes"].add(h_id)
            else:
                logging.warning(
                    "[WEBHOOK EVENT] Could not identify Home+Control home for webhook payload"
                )
            return result

        if resolved_home not in self.home_data:
            if self.get_home_status(resolved_home) is not None:
                result["updated_homes"].add(resolved_home)
            return result

        home_cache = self.home_data[resolved_home]
        inline_updated = False

        # Merge inline modules array from payload or payload['data']
        modules_payload = []
        if isinstance(payload.get("modules"), list):
            modules_payload.extend(payload["modules"])
        if isinstance(nested_data.get("modules"), list):
            modules_payload.extend(nested_data["modules"])
        for mod_patch in modules_payload:
            if isinstance(mod_patch, dict) and mod_patch.get("id") is not None:
                m_id = str(mod_patch["id"])
                mods_dict = home_cache.setdefault("modules", {})
                existing_mod = dict(mods_dict.get(m_id, {}))
                existing_mod.update(mod_patch)
                mods_dict[m_id] = existing_mod
                inline_updated = True
                if existing_mod.get("type") in self.remotes_list and m_id not in result["pressed_modules"]:
                    result["pressed_modules"].append(m_id)

        # Merge inline single-module state attributes if present
        if module_id is not None:
            m_id = str(module_id)
            mods_dict = home_cache.setdefault("modules", {})
            if m_id in mods_dict:
                existing_mod = dict(mods_dict[m_id])
                merged = {}
                for src in (payload, nested_data):
                    if not isinstance(src, dict):
                        continue
                    for key in (
                        "on",
                        "brightness",
                        "power",
                        "reachable",
                        "battery_state",
                        "battery_level",
                        "wifi_strength",
                    ):
                        if key in src and src[key] is not None:
                            merged[key] = src[key]
                if merged:
                    existing_mod.update(merged)
                    mods_dict[m_id] = existing_mod
                    inline_updated = True

        if inline_updated:
            home_cache["meas_time"] = event_ts
            result["updated_homes"].add(resolved_home)
            return result

        # Fallback to authoritative status refresh (e.g. stateless remote/scenario events)
        if self.get_home_status(resolved_home) is not None:
            result["updated_homes"].add(resolved_home)
        return result

    def get_last_update_time(self, home_id):
        if home_id in self.home_data and self.home_data[home_id].get("meas_time") is not None:
            return int(self.home_data[home_id]["meas_time"])
        return None

    def get_time_since_last_update_sec(self, home_id):
        timenow = int(time.time())
        last_ts = self.get_last_update_time(home_id)
        if last_ts is not None:
            return int(timenow - last_ts)
        return 0

    def get_brightness(self, home_id, module_id):
        return (
            self.home_data.get(home_id, {})
            .get("modules", {})
            .get(module_id, {})
            .get("brightness")
        )

    def get_state(self, home_id, module_id):
        return (
            self.home_data.get(home_id, {})
            .get("modules", {})
            .get(module_id, {})
            .get("on")
        )

    def get_power_used(self, home_id, module_id):
        return (
            self.home_data.get(home_id, {})
            .get("modules", {})
            .get(module_id, {})
            .get("power")
        )

    def get_power_kwh(self, home_id, module_id):
        return (
            self.home_data.get(home_id, {})
            .get("modules", {})
            .get(module_id, {})
            .get("energy_kwh")
        )

    def get_module_online(self, home_id, module_id):
        modules = self.home_data.get(home_id, {}).get("modules", {})
        mod = modules.get(module_id)
        if mod is None:
            return None
        if "reachable" in mod and mod["reachable"] is not None:
            return bool(mod["reachable"])
        live_keys = (
            "battery_state",
            "battery_level",
            "on",
            "brightness",
            "power",
            "wifi_strength",
            "firmware_revision",
        )
        if any(k in mod for k in live_keys):
            bridge_id = mod.get("bridge")
            if bridge_id and bridge_id in modules:
                return bool(modules[bridge_id].get("reachable", True))
            return True
        return False

    def get_battery_state(self, home_id, module_id):
        return (
            self.home_data.get(home_id, {})
            .get("modules", {})
            .get(module_id, {})
            .get("battery_state")
        )

    def get_battery_level(self, home_id, module_id):
        return (
            self.home_data.get(home_id, {})
            .get("modules", {})
            .get(module_id, {})
            .get("battery_level")
        )

    def get_wifi_strength(self, home_id, module_id):
        return (
            self.home_data.get(home_id, {})
            .get("modules", {})
            .get(module_id, {})
            .get("wifi_strength")
        )
