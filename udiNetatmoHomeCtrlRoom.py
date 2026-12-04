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


from udiNetatmoHomeCtrlDevices import (
    udiNetatmoGateway,
    udiNetatmoLights,
    udiNetatmoPower,
    udiNetatmoRemote,
)


class udiNetatmoHomeCtrlRoom(udi_interface.Node):
    from udiNetatmoLib import (
        apply_profile_driver_names,
        bool2ISY,
        con_state2ISY,
        node_queue,
        prepare_node_adr,
        update_ISY_data,
        wait_for_node_done,
    )

    def __init__(self, polyglot, primary, address, name, myNetatmo, home, room_id):
        super().__init__(polyglot, primary, address, name)

        self.poly = polyglot
        self.myNetatmo = myNetatmo
        self._home = home
        self.home_id = home["id"]
        self.room_id = room_id
        self.node_ready = False
        self._start_lock = threading.Lock()
        self._started = False
        self.n_queue = []

        self.id = "CTRLROOM"
        self.drivers = [
            {"driver": "ST", "value": 99, "uom": 25, "name": "Room State"},
            {"driver": "GV3", "value": 0, "uom": 151, "name": "Last Update Time"},
        ]
        self.apply_profile_driver_names()

        self.primary = primary
        self.address = address
        self.name = name
        self.node = self

        self.poly.subscribe(self.poly.START, self.start, address)
        self.poly.subscribe(self.poly.ADDNODEDONE, self.node_queue)

        self.poly.addNode(self)
        self.wait_for_node_done()
        self.node = self.poly.getNode(address) or self
        logging.info("Start {} room Node".format(self.name))
        self.start()

    def start(self):
        with self._start_lock:
            if self._started:
                return
            self._started = True
            logging.debug("Executing udiNetatmoHomeCtrlRoom start")
            self.addNodes()
            self.updateISYdrivers()
            self.node_ready = True

    def stop(self):
        pass

    def setOffline(self):
        if self.node is not None:
            self.node.setDriver("ST", 0)

    def updateEnergy(self):
        pass

    def addNodes(self):
        """Discover and create device subnodes belonging to this room."""
        logging.debug("Adding devices to {} {}".format(self.name, self.room_id))
        modules = self._home.get("modules", [])
        for dev_info in modules:
            if not isinstance(dev_info, dict):
                continue
            if dev_info.get("room_id") != self.room_id:
                continue
            dev_id = dev_info.get("id")
            dev_type = dev_info.get("type")
            if not dev_id or dev_type not in self.myNetatmo.dev_list:
                continue

            dev_name = dev_info.get("name", dev_id)
            node_name = self.poly.getValidName(dev_name)
            node_adr = self.prepare_node_adr(dev_id, 14)
            node_address = self.poly.getValidAddress(node_adr)

            if dev_type in self.myNetatmo.power_list:
                logging.debug(
                    "adding power node : {} {} {}".format(
                        self.primary, node_address, node_name
                    )
                )
                udiNetatmoPower(
                    self.poly,
                    self.primary,
                    node_address,
                    node_name,
                    self.myNetatmo,
                    self._home,
                    dev_id,
                )
            elif dev_type in self.myNetatmo.lights_list:
                logging.debug(
                    "adding light node : {} {} {}".format(
                        self.primary, node_address, node_name
                    )
                )
                udiNetatmoLights(
                    self.poly,
                    self.primary,
                    node_address,
                    node_name,
                    self.myNetatmo,
                    self._home,
                    dev_id,
                )
            elif dev_type in self.myNetatmo.remotes_list:
                logging.debug(
                    "adding remote node : {} {} {}".format(
                        self.primary, node_address, node_name
                    )
                )
                udiNetatmoRemote(
                    self.poly,
                    self.primary,
                    node_address,
                    node_name,
                    self.myNetatmo,
                    self._home,
                    dev_id,
                )
            elif dev_type in self.myNetatmo.gateway_list:
                logging.debug(
                    "adding gateway node : {} {} {}".format(
                        self.primary, node_address, node_name
                    )
                )
                udiNetatmoGateway(
                    self.poly,
                    self.primary,
                    node_address,
                    node_name,
                    self.myNetatmo,
                    self._home,
                    dev_id,
                )

    def update(self, command=None):
        logging.debug("update room data {}".format(self.home_id))
        self.myNetatmo.get_home_status(self.home_id)
        self.update_ISY_data()

    def _is_room_online(self) -> bool:
        modules = self._home.get("modules", [])
        room_mod_ids = [
            m.get("id")
            for m in modules
            if isinstance(m, dict)
            and m.get("room_id") == self.room_id
            and m.get("type") in self.myNetatmo.dev_list
        ]
        for mod_id in room_mod_ids:
            if self.myNetatmo.get_module_online(self.home_id, mod_id):
                return True
        room_status = (
            self.myNetatmo.home_data.get(self.home_id, {})
            .get("rooms", {})
            .get(self.room_id, {})
        )
        return bool(room_status.get("reachable", False))

    def updateISYdrivers(self):
        logging.debug("updateISYdrivers Room {}".format(self.room_id))
        if self.node is None:
            return
        if self._is_room_online():
            self.node.setDriver("ST", 1)
            last_ts = self.myNetatmo.get_last_update_time(self.home_id)
            if last_ts is not None:
                self.node.setDriver("GV3", int(last_ts), True, False, 151)
        else:
            self.node.setDriver("ST", 0)

    commands = {
        "UPDATE": update,
    }
