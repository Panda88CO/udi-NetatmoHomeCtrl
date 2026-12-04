# Netatmo Home + Control Node Server (`udi-NetatmoHomeCtrl`)

Polyglot v3x (PG3x) node server for Legrand / BTicino / Netatmo **Home + Control** devices (Smart Gateways, Connected Outlets, Light Switches/Dimmers, and Wireless Remotes/Scenario Switches) with real-time **Netatmo Webhook** updates and **PG3 Shared OAuth2** authentication.

## Features
- **Controller Node (`CONTROLLER`)**:
  - Reports NodeServer connection state (`ST`), Last Update timestamp (`GV28`, `uom=151`), Webhook Connection Status (`GV29`), and Webhook Test status (`GV30`).
  - Supports **Force Update** (`UPDATE`) and **Test Connection** (`TESTCON`) commands, and sends a `DON`/`DOF` heartbeat on each `shortPoll`.
  - Dynamically loads the JSON profile (including home-specific scenario options) after PG3x completes initialization (`CONFIGDONE`).
- **Room Node (`CTRLROOM`)**:
  - Created for each room in enabled Netatmo homes that contains Home + Control devices.
  - Reports Room State (`ST`) and Last Update Time (`GV3`, Unix timestamp `uom=151`).
- **Gateway Subnode (`GATEWAY`)**:
  - Supports `NLG`, `NLGS`, and `NLE` gateways.
  - Reports Gateway State (`ST`), Wi-Fi Strength (`GV10` in dBm), and Last Update Time (`GV3`, `uom=151`).
  - Supports **Execute Scenario** (`SCENARIO`) for Home, Away, Wake Up, Sleep, and custom scenes.
- **Outlet Subnode (`POWER`)**:
  - Supports `NLP`, `NLPS`, `NLPM`, `NLPBS`, and `NLC` connected outlets and power modules.
  - Reports Outlet State (`ST`), Power State (`GV0`), Instant Power (`GV1` in Watts, `uom=73`), 30-minute Energy (`GV2` in kWh, `uom=33`), and Last Update Time (`GV3`, `uom=151`).
  - Supports **Set State** (`OUTLETCTRL`), **Turn On** (`DON`), **Turn Off** (`DOF`), and **Force Update** (`UPDATE`).
- **Light Switch / Dimmer Subnode (`LIGHT`)**:
  - Supports `NLF`, `NLFN`, `NLFE`, `NLM`, and `NLL` switches and dimmers.
  - Reports Light State (`ST`), Switch State (`GV0`), Brightness (`GV1` in %, `uom=51`), and Last Update Time (`GV3`, `uom=151`).
  - Supports **Set State** (`LIGHTCTRL`), **Set Brightness** (`BRIGHTCTRL`), **Turn On** (`DON`), **Turn Off** (`DOF`), and **Force Update** (`UPDATE`).
- **Wireless Remote / Scenario Switch Subnode (`REMOTE`)**:
  - Supports `NLT`, `NLIS`, and `NLIV` wireless remotes and switches.
  - Reports Remote State (`ST`), Battery Level (`GV0`), Battery Voltage (`GV2` in Volts, `uom=72`), and Last Update Time (`GV3`, `uom=151`).
  - Emits real-time **`DON`** events to IoX/ISY when physical button presses are received via Netatmo Webhooks.

## System Requirements
- **PG3x** 3.3.0 or greater (PG3 is not supported because OAuth2 and Webhooks require PG3x)
- **`udi_interface`** 3.3.10 or greater
- Active Universal Devices Portal (`https://my.isy.io`) license with **PG3 Remote Connection** enabled (for real-time webhook push events and wireless remote button presses)

---

## Quick Start Guide for New Users

### 1. Enable External Webhook Access (PG3 Remote Connection)
Netatmo delivers real-time switch, outlet, and wireless remote button-press events to your eISY/Polisy through the ISY Portal webhook endpoint:
1. Log in to [https://my.isy.io](https://my.isy.io).
2. Navigate to **Select Tool | PG3 | Remote connection**.
3. Ensure the remote connection is enabled and reads **"Current status: Connected"** (it may take up to a minute after enabling to take effect).

### 2. Configure & Authenticate in PG3x
1. Install and start the **Netatmo Home Control** node server from the PG3x Node Server Store.
2. Authentication uses **PG3 Managed OAuth2** automatically—no credential parameters are shown or needed. Simply click the **Authenticate** button at the top of the PG3x UI.
3. Sign in with your Netatmo / Legrand account and click **Accept** to grant Home + Control access (`read_magellan`, `write_magellan`, `read_smarther`, `write_smarther`, `read_mhs1`, `write_mhs1`).
4. Once redirected back to PG3x, the node server will automatically verify the webhook connection, register with Netatmo (`/webhooks/v1/`), fetch home scenarios, and discover your rooms and Home + Control devices.

### 3. Selecting Homes (Optional)
- After initial discovery, each Netatmo home with Home + Control devices is added as a custom parameter in PG3x Configuration with a default value of `1` (Enabled).
- To exclude a home, change its parameter value to `0`, click **Save Changes**, and **Restart** the node server.

*(Advanced users who prefer to use their own Netatmo Developer App may manually create `clientID` and `clientSecret` entries under Custom Configuration Parameters, restart, and click **Authenticate**; otherwise, leave those fields absent to use PG3 OAuth.)*

---

## Polling & Webhook Diagnostics
- **Connection Status (`GV29`)**: `1` (**Connected**) when webhook test and Netatmo registration succeed or webhook events arrive; `0` (**Disconnected**) when operating in polling fallback mode.
- **Webhook Test (`GV30`)**: Shows the result of the startup or on-demand **Test Connection** (`TESTCON`) portal loopback test (`0: Idle`, `1: Testing...`, `2: Success`, `3: Timeout`, `4: Failure`).
- **Last Update (`GV28`, `uom=151`)**: Unix timestamp of the most recent Netatmo data or webhook update on the Controller node.
- **Short Poll (`shortPoll`)**: Default is **300 seconds (5 minutes)**. Toggles the controller heartbeat (`DON`/`DOF`) and performs a safety-net status sync (`/homestatus`), while webhooks push instant switch/remote updates between polls.
- **Long Poll (`longPoll`)**: Default is **3600 seconds (60 minutes)**. Refreshes OAuth tokens, verifies/re-registers webhooks if disconnected, refreshes home topology (`/homesdata`), updates 30-minute energy readings (`/getmeasure`), and updates all room and device drivers.

## Release Notes
- **0.3.1**
  - Upgraded to `netatmo_core.py` shared OAuth2 + Webhook architecture (PG3 Shared OAuth, HTTP retries with timeouts, strict secret redaction, `/webhooks/v1/` + legacy fallback, ISY Portal loopback test `GV30`/`TESTCON`, HMAC-SHA256 `X-Netatmo-Secret` verification, and background webhook worker queue).
  - Real-time `device_event` and `home_status` webhook handling: wireless remote (`NLT`/`NLIS`/`NLIV`) presses trigger `DON` commands, and outlet/light changes update drivers immediately.
  - Enforced strict post-`CONFIGDONE` initialization order with dynamic JSON profile loading (`updateJsonProfile`), dynamic `HOMESCENARIO` options, uppercase alphanumeric profile IDs, single-UOM editors (no `uom=25` fallbacks on measurements), `GV3` (`uom=151`) timestamps, and change-only driver publishing (`force=False`).
  - Fixed `/setstate` JSON payloads, `update_home_data` module merging (preserving `bridge` and `energy_kwh`), `get_home_status` dict/string handling, `POWER`/`LIGHT` driver UOMs (`uom=73` Watts, `uom=33` kWh), and `GATEWAY` scenario index execution.
  - Added full unit test suite (`run_tests.py`).
- **0.1.8**
  - Initial PG3x OAuth2 release.

## License
MIT License
