#!/usr/bin/env python3

"""
Polyglot v3 node server
Copyright (C) 2023 Universal Devices

MIT License
"""

import threading

try:
    import udi_interface

    logging = udi_interface.LOGGER
    Custom = udi_interface.Custom
except ImportError:
    import logging

    logging.basicConfig(level=logging.DEBUG)


class _HomeCtrlDeviceBase(udi_interface.Node):
    """Shared lifecycle and offline helpers for Netatmo Home+Control device nodes."""

    from udiNetatmoLib import (
        apply_profile_driver_names,
        battery2ISY,
        bool2ISY,
        con_state2ISY,
        node_queue,
        on_state2ISY,
        t_mode2ISY,
        update_ISY_data,
        wait_for_node_done,
    )

    def _init_node_lifecycle(self, polyglot, primary, address, name, myNetatmo, home, module_id, node_id, drivers):
        self.poly = polyglot
        self.myNetatmo = myNetatmo
        self.module_id = module_id
        self.home_id = home["id"]
        self._home = home
        self.primary = primary
        self.address = address
        self.name = name
        self.node = self
        self.n_queue = []
        self.id = node_id
        self.drivers = drivers
        self.apply_profile_driver_names()

        self.node_ready = False
        self.nodeDefineDone = False
        self._start_lock = threading.Lock()
        self._started = False

        self.poly.subscribe(self.poly.START, self.start, address)
        self.poly.subscribe(self.poly.ADDNODEDONE, self.node_queue)
        self.poly.addNode(self)
        self.wait_for_node_done()
        self.node = self.poly.getNode(address) or self
        logging.info("Start {} {} Node".format(self.name, self.id))
        self.n_queue = []
        self.start()

    def start(self):
        with self._start_lock:
            if self._started:
                return
            self._started = True
            logging.debug("Executing {} start".format(self.__class__.__name__))
            self.updateISYdrivers()
            self.nodeDefineDone = True
            self.node_ready = True

    def setOffline(self):
        if self.node is not None:
            self.node.setDriver("ST", 0)

    def updateEnergy(self):
        pass

    def update(self, command=None):
        self.myNetatmo.get_home_status(self.home_id)
        self.update_ISY_data()


class udiNetatmoPower(_HomeCtrlDeviceBase):
    def __init__(self, polyglot, primary, address, name, myNetatmo, home, module_id):
        super().__init__(polyglot, primary, address, name)
        logging.debug(
            "__init__ udiNetatmoPower {} {} {} {}".format(
                primary, address, name, module_id
            )
        )
        drivers = [
            {"driver": "ST", "value": 99, "uom": 25, "name": "Outlet State"},
            {"driver": "GV0", "value": 99, "uom": 25, "name": "Power State"},
            {"driver": "GV1", "value": 0, "uom": 73, "name": "Instant Power"},
            {"driver": "GV2", "value": 0, "uom": 33, "name": "30min Energy"},
            {"driver": "GV3", "value": 0, "uom": 151, "name": "Last Update Time"},
        ]
        self._init_node_lifecycle(
            polyglot, primary, address, name, myNetatmo, home, module_id, "POWER", drivers
        )

    def updateEnergy(self):
        kwh = self.myNetatmo.get_energy_kwh(self.home_id, self.module_id)
        if kwh is not None and self.node is not None:
            self.node.setDriver("GV2", round(kwh, 2), True, False, 33)

    def updateISYdrivers(self):
        logging.debug("updateISYdrivers Power {}".format(self.module_id))
        if self.node is None:
            return
        if self.myNetatmo.get_module_online(self.home_id, self.module_id):
            self.node.setDriver("ST", 1)
            valid_data = False

            on_state = self.myNetatmo.get_state(self.home_id, self.module_id)
            if on_state is not None:
                state_val = self.on_state2ISY(on_state)
                if state_val != 99:
                    self.node.setDriver("GV0", state_val)
                    valid_data = True

            p_used = self.myNetatmo.get_power_used(self.home_id, self.module_id)
            if p_used is not None:
                self.node.setDriver("GV1", int(p_used), True, False, 73)
                valid_data = True

            kwh = self.myNetatmo.get_power_kwh(self.home_id, self.module_id)
            if kwh is not None:
                self.node.setDriver("GV2", round(kwh, 2), True, False, 33)
                valid_data = True

            if valid_data:
                last_ts = self.myNetatmo.get_last_update_time(self.home_id)
                if last_ts is not None:
                    self.node.setDriver("GV3", int(last_ts), True, False, 151)
        else:
            self.node.setDriver("ST", 0)

    def _apply_power_state(self, on_off: int):
        res = self.myNetatmo.set_state(self.home_id, self.module_id, on_off == 1)
        if res and (not isinstance(res, dict) or res.get("status") != "error"):
            prev_state = self.myNetatmo.get_state(self.home_id, self.module_id)
            mods = self.myNetatmo.home_data.get(self.home_id, {}).get("modules", {})
            if self.module_id in mods:
                mods[self.module_id]["on"] = on_off == 1
            if self.node is not None:
                self.node.setDriver("GV0", on_off)
            if prev_state is None or bool(prev_state) != (on_off == 1):
                self.reportCmd("DON" if on_off == 1 else "DOF", 2)
        else:
            logging.error("outlet_control failed for {}".format(self.module_id))

    def outlet_control(self, command):
        logging.debug("outlet_control called {}".format(command))
        cmd = command or {}
        query = cmd.get("query") or {}
        val = cmd.get("value")
        if val is None:
            val = query.get("OSTATE.uom25", query.get("ostate.uom25", query.get("OSTATE", query.get(""))))
        try:
            on_off = int(val)
        except (ValueError, TypeError):
            logging.error("outlet_control invalid value: {}".format(command))
            return
        self._apply_power_state(1 if on_off == 1 else 0)

    def cmd_on(self, command=None):
        self._apply_power_state(1)

    def cmd_off(self, command=None):
        self._apply_power_state(0)

    commands = {
        "UPDATE": _HomeCtrlDeviceBase.update,
        "OUTLETCTRL": outlet_control,
        "DON": cmd_on,
        "DOF": cmd_off,
    }


class udiNetatmoRemote(_HomeCtrlDeviceBase):
    def __init__(self, polyglot, primary, address, name, myNetatmo, home, module_id):
        super().__init__(polyglot, primary, address, name)
        logging.debug(
            "__init__ udiNetatmoRemote {} {} {} {}".format(
                primary, address, name, module_id
            )
        )
        drivers = [
            {"driver": "ST", "value": 99, "uom": 25, "name": "Remote State"},
            {"driver": "GV0", "value": 99, "uom": 25, "name": "Battery Level"},
            {"driver": "GV2", "value": 0, "uom": 72, "name": "Battery Voltage"},
            {"driver": "GV3", "value": 0, "uom": 151, "name": "Last Update Time"},
        ]
        self._init_node_lifecycle(
            polyglot, primary, address, name, myNetatmo, home, module_id, "REMOTE", drivers
        )

    def updateISYdrivers(self):
        logging.debug("updateISYdrivers Remote {}".format(self.module_id))
        if self.node is None:
            return
        if self.myNetatmo.get_module_online(self.home_id, self.module_id):
            self.node.setDriver("ST", 1)
            valid_data = False

            bat_level = self.myNetatmo.get_battery_level(self.home_id, self.module_id)
            if bat_level is not None:
                self.node.setDriver("GV2", round(bat_level / 1000, 2), True, False, 72)
                valid_data = True

            bat_state = self.myNetatmo.get_battery_state(self.home_id, self.module_id)
            if bat_state is not None:
                bat_val = self.battery2ISY(bat_state)
                if bat_val != 99:
                    self.node.setDriver("GV0", bat_val)
                    valid_data = True

            if valid_data:
                last_ts = self.myNetatmo.get_last_update_time(self.home_id)
                if last_ts is not None:
                    self.node.setDriver("GV3", int(last_ts), True, False, 151)
        else:
            self.node.setDriver("ST", 0)

    def button_press(self, cmd="DON"):
        logging.info(f"Remote {self.name} button pressed ({cmd})")
        if self.node is not None:
            self.reportCmd(cmd, 2)

    commands = {
        "UPDATE": _HomeCtrlDeviceBase.update,
    }


class udiNetatmoGateway(_HomeCtrlDeviceBase):
    def __init__(self, polyglot, primary, address, name, myNetatmo, home, module_id):
        super().__init__(polyglot, primary, address, name)
        logging.debug(
            "__init__ udiNetatmoGateway {} {} {} {}".format(
                primary, address, name, module_id
            )
        )
        drivers = [
            {"driver": "ST", "value": 99, "uom": 25, "name": "Gateway State"},
            {"driver": "GV10", "value": 0, "uom": 131, "name": "Wi-Fi Strength"},
            {"driver": "GV3", "value": 0, "uom": 151, "name": "Last Update Time"},
        ]
        self._init_node_lifecycle(
            polyglot, primary, address, name, myNetatmo, home, module_id, "GATEWAY", drivers
        )

    def updateISYdrivers(self):
        logging.debug("updateISYdrivers Gateway {}".format(self.module_id))
        if self.node is None:
            return
        if self.myNetatmo.get_module_online(self.home_id, self.module_id):
            self.node.setDriver("ST", 1)
            valid_data = False

            wifi = self.myNetatmo.get_wifi_strength(self.home_id, self.module_id)
            if wifi is not None:
                self.node.setDriver("GV10", int(wifi), True, False, 131)
                valid_data = True

            if valid_data:
                last_ts = self.myNetatmo.get_last_update_time(self.home_id)
                if last_ts is not None:
                    self.node.setDriver("GV3", int(last_ts), True, False, 151)
        else:
            self.node.setDriver("ST", 0)

    def execute_scenario(self, command):
        logging.debug("execute_scenario called {}".format(command))
        cmd = command or {}
        query = cmd.get("query") or {}
        val = cmd.get("value")
        if val is None:
            val = query.get("SCEN.uom25", query.get("scen.uom25", query.get("SCEN", query.get(""))))
        try:
            indx = int(val)
        except (ValueError, TypeError):
            logging.error("execute_scenario invalid scenario index: {}".format(command))
            return
        res = self.myNetatmo.launch_scenario(self.home_id, self.module_id, indx)
        if res and (not isinstance(res, dict) or res.get("status") != "error"):
            self.update()
        else:
            logging.error("execute_scenario failed for {}".format(self.module_id))

    commands = {
        "UPDATE": _HomeCtrlDeviceBase.update,
        "SCENARIO": execute_scenario,
    }


class udiNetatmoLights(_HomeCtrlDeviceBase):
    def __init__(self, polyglot, primary, address, name, myNetatmo, home, module_id):
        super().__init__(polyglot, primary, address, name)
        logging.debug(
            "__init__ udiNetatmoLights {} {} {} {}".format(
                primary, address, name, module_id
            )
        )
        drivers = [
            {"driver": "ST", "value": 99, "uom": 25, "name": "Light State"},
            {"driver": "GV0", "value": 99, "uom": 25, "name": "Switch State"},
            {"driver": "GV1", "value": 0, "uom": 51, "name": "Brightness"},
            {"driver": "GV3", "value": 0, "uom": 151, "name": "Last Update Time"},
        ]
        self._init_node_lifecycle(
            polyglot, primary, address, name, myNetatmo, home, module_id, "LIGHT", drivers
        )

    def updateEnergy(self):
        self.myNetatmo.get_energy_kwh(self.home_id, self.module_id)

    def updateISYdrivers(self):
        logging.debug("updateISYdrivers Light {}".format(self.module_id))
        if self.node is None:
            return
        if self.myNetatmo.get_module_online(self.home_id, self.module_id):
            self.node.setDriver("ST", 1)
            valid_data = False

            on_state = self.myNetatmo.get_state(self.home_id, self.module_id)
            if on_state is not None:
                state_val = self.on_state2ISY(on_state)
                if state_val != 99:
                    self.node.setDriver("GV0", state_val)
                    valid_data = True

            brightness = self.myNetatmo.get_brightness(self.home_id, self.module_id)
            if brightness is not None:
                self.node.setDriver("GV1", int(brightness), True, False, 51)
                valid_data = True

            if valid_data:
                last_ts = self.myNetatmo.get_last_update_time(self.home_id)
                if last_ts is not None:
                    self.node.setDriver("GV3", int(last_ts), True, False, 151)
        else:
            self.node.setDriver("ST", 0)

    def brightness_control(self, command):
        logging.debug("brightness_control called {}".format(command))
        cmd = command or {}
        query = cmd.get("query") or {}
        val = cmd.get("value")
        if val is None:
            val = query.get(
                "LBRIGHT.uom51",
                query.get(
                    "Lbrightness.uom51",
                    query.get("LBRIGHT", query.get("Lbrightness", query.get(""))),
                ),
            )
        try:
            brightness = max(0, min(100, int(val)))
        except (ValueError, TypeError):
            logging.error("brightness_control invalid value: {}".format(command))
            return
        res = self.myNetatmo.set_brightness(self.home_id, self.module_id, brightness)
        if res and (not isinstance(res, dict) or res.get("status") != "error"):
            mods = self.myNetatmo.home_data.get(self.home_id, {}).get("modules", {})
            if self.module_id in mods:
                mods[self.module_id]["brightness"] = brightness
            if self.node is not None:
                self.node.setDriver("GV1", brightness, True, False, 51)
        else:
            logging.error("brightness_control failed for {}".format(self.module_id))

    def _apply_light_state(self, on_off: int):
        res = self.myNetatmo.set_state(self.home_id, self.module_id, on_off == 1)
        if res and (not isinstance(res, dict) or res.get("status") != "error"):
            prev_state = self.myNetatmo.get_state(self.home_id, self.module_id)
            mods = self.myNetatmo.home_data.get(self.home_id, {}).get("modules", {})
            if self.module_id in mods:
                mods[self.module_id]["on"] = on_off == 1
            if self.node is not None:
                self.node.setDriver("GV0", on_off)
            if prev_state is None or bool(prev_state) != (on_off == 1):
                self.reportCmd("DON" if on_off == 1 else "DOF", 2)
        else:
            logging.error("light_control failed for {}".format(self.module_id))

    def light_control(self, command):
        logging.debug("light_control called {}".format(command))
        cmd = command or {}
        query = cmd.get("query") or {}
        val = cmd.get("value")
        if val is None:
            val = query.get(
                "LSTATE.uom25",
                query.get(
                    "Lstate.uom25",
                    query.get("LSTATE", query.get("Lstate", query.get(""))),
                ),
            )
        try:
            on_off = int(val)
        except (ValueError, TypeError):
            logging.error("light_control invalid value: {}".format(command))
            return
        self._apply_light_state(1 if on_off == 1 else 0)

    def cmd_on(self, command=None):
        self._apply_light_state(1)

    def cmd_off(self, command=None):
        self._apply_light_state(0)

    commands = {
        "UPDATE": _HomeCtrlDeviceBase.update,
        "BRIGHTCTRL": brightness_control,
        "LIGHTCTRL": light_control,
        "DON": cmd_on,
        "DOF": cmd_off,
    }
