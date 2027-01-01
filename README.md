# TinySAMCP

TinySAMCP is a local Linux service that connects a selected USB analyzer and lets an AI use it through the [Model Context Protocol](https://modelcontextprotocol.io). A small status page shows whether the analyzer is connected.

The device selector chooses the firmware TinySAMCP expects:

- tinySA / tinySA Ultra
- tinySA (EasySA)
- NanoVNA (Factory Firmware)
- NanoVNA (DipStick / DipStick Lite)
- NanoVNA (NanoVNApe)
- RigExpert (Default Firmware)
- RigExpert (MATCHDAY Firmware)

tinySA and tinySA Ultra keep the same read and write tools as before. EasySA is a separate selection for a tinySA running EasySA or EasySA Lite. The two RigExpert selections stay separate. The choice is stored in the running service and shown in connection status. Connect uses that profile. USB ID alone is not enough: tinySA and many NanoVNA units can share the STM32 CDC ID `0483:5740`, and RigExpert HID units share `0483:A1DE`. TinySAMCP reads the firmware banner. If a different listed device answers, the connection is refused and the reply names the device that answered. A NanoVNA is not treated as a tinySA. An EasySA banner is not treated as stock tinySA firmware. A MATCH answering the MATCHDAY selection is not treated as a serial AA-series analyzer, and the other way around.

`capture_screenshot` is a read. On tinySA, EasySA, and the listed NanoVNA firmwares it sends `capture` and turns the binary reply into a PNG the page and an MCP client can use. RigExpert Default Firmware sends `screenshot` only when AntScope2 can build an image: HID models with a nonzero screen, and serial AA-230 ZOOM or AA-55 ZOOM. MATCHDAY, models AntScope2 marks 0×0, and other serial models are refused and nothing is sent. Screenshot capture does not use the AA-55 packed protocol.

Read tools stay available. Write tools can change settings, but every write permission starts **off**. An AI cannot change a setting until you enable that permission on the status page. On a NanoVNA profile, a write also runs only when the firmware command is confirmed. Otherwise the tool refuses it and sends nothing.

## Credits

Inspired by **Coffee and Ham Radios** and **TheSmokinApe**. TinySApe Companion is by TheSmokinApe. The tinySA firmware and USB console commands are by Erik Kaashoek.

EasySA and EasySA Lite are by OE4JHW ([EasySA](https://github.com/AlpineRadioWaves/EasySA)). They replace the tinySA screens and keep the USB console.

NanoVNA support uses public console behavior from:

- factory NanoVNA firmware by edy555 / ttrftech
- NanoVNA-D by DiSlord, the base for the custom NanoVNA firmwares below
- DipStick and DipStick Lite by HamRadioDude ([NanoVNA-DipStick](https://github.com/HamRadioDude/NanoVNA-DipStick)). DipStick Lite is the 2.8 inch NanoVNA-H build.
- NanoVNApe by TheSmokinApe / Coffee and Ham Radios ([NanoVNApe for NanoVNA-H4](https://github.com/CoffeeAndHamRadios/NanoVNApe-for-NanoVNA-H4))

RigExpert Default Firmware uses the communication API in [AntScope2](https://github.com/rigexpert/AntScope2): serial COM text commands and USB HID report 7. RigExpert (MATCHDAY Firmware) uses only the MATCH identity reads documented by [MATCHDAY](https://github.com/ur8us/rigexpert-matchday): `VER` and `FULLINFO`. MATCHDAY is a MATCH firmware updater. It does not document the measurement commands, so that selection does not send them.

This project is independent. It does not include firmware binaries, companion HTML, or manuals from those projects.

## What you need

- Linux with Python 3.11 or newer
- The selected analyzer, a USB data cable, and permission to open the serial port (often the `dialout` group)
- For tinySA: firmware recent enough to answer `version`, `frequencies`, and `data` (V1.4302 or later is a safe baseline)
- For EasySA: EasySA on a tinySA Ultra, or EasySA Lite on a tinySA Basic. Choose **tinySA (EasySA)**. Stock tinySA firmware uses **tinySA / tinySA Ultra**.
- For DipStick Lite: set **PC link** to **USB**. With PC link on the serial port, some Lite builds can freeze when no computer is attached.
- For RigExpert (Default Firmware): an analyzer that answers the AntScope2 COM or HID text commands. Serial units use 38400 baud, or 115200 when the banner is an AA-230 ZOOM. HID units use `0483:A1DE`.
- For RigExpert (MATCHDAY Firmware): a MATCH that answers HID `VER` and `FULLINFO`. MATCH U is refused on that selection.
- Close tinySA-App, NanoVNA-Saver, QtTinySA, AntScope, FlashTool, MATCHDAY, or any other program that already has the USB port open

USB IDs used when listing ports:

- `0483:5740` — original tinySA, older Ultra firmware, and many NanoVNA units
- `1781:0A44` — tinySA Ultra firmware V1.4273 and later
- `0483:A1DE` — RigExpert HID application
- `0483:A1DA` — RigExpert HID bootloader

The port list can only mark a likely analyzer. The banner check happens at connect.

## Install from a checkout

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
```

## Run the status page

```bash
.venv/bin/tinysamcp
```

or:

```bash
.venv/bin/tinysamcp serve --host 127.0.0.1 --port 8765
```

Then open [http://127.0.0.1:8765/](http://127.0.0.1:8765/). Choose the device, then connect. With no radio attached the page reports that no device is connected and names the selected device. As soon as a device is selected, the page lists that firmware's console commands and the write permissions that exist on it. tinySA / tinySA Ultra keeps the tinySA list. NanoVNA (Factory Firmware) lists the factory console until a radio answers. If that selection later identifies stock NanoVNA-D, the list follows the NanoVNA-D console, including `refresh off` and `sweep` with points. DipStick / DipStick Lite and NanoVNApe list the NanoVNA-D console. The write-permission list starts with every write tool off. A tinySA-only write such as RBW is not shown as a NanoVNA permission.

Logging starts **off**. The same page turns logging on, chooses a file, remote syslog, or both, and can enable full logging. There is no MCP tool that turns logging on.

tinySA (EasySA) lists the EasySA console commands TinySAMCP sends. The write-permission list starts with every write tool off: Set sweep, Set RBW, Set marker, Set trace settings, Pause sweep, and Resume sweep.

The same process serves:

- the status page at `/`
- a JSON API under `/api/`
- MCP Streamable HTTP at `http://127.0.0.1:8765/mcp`

The service binds to localhost only.

## Configuration page

These screenshots are from the running status page with no radio connected. The page works without a physical analyzer attached.

![Color theme with no radio connected](docs/images/config-page-color.png)

Color theme, no radio connected. tinySA / tinySA Ultra is selected.

![Device selector set to NanoVNA Factory Firmware](docs/images/config-page-device-factory.png)

Device selection. NanoVNA (Factory Firmware) is selected and still not connected.

![NanoVNA Factory Firmware write permissions off](docs/images/config-page-writes.png)

NanoVNA (Factory Firmware) is selected. Write permissions start off. Enable all and Disable all are on this card. The list includes Reset, Set frequency, and Set DAC.

![NanoVNA Factory Firmware writes after Enable all](docs/images/config-page-writes-enable-all.png)

NanoVNA (Factory Firmware) is selected. Enable all turns those write permissions on.

![NanoVNA Factory Firmware writes after Disable all](docs/images/config-page-writes-disable-all.png)

NanoVNA (Factory Firmware) is selected. Disable all turns those write permissions off again.

![Grayscale theme with no radio connected](docs/images/config-page-grayscale.png)

Grayscale theme, no radio connected. tinySA / tinySA Ultra is selected.

![Grayscale theme with Factory Firmware selected](docs/images/config-page-grayscale-device.png)

Grayscale theme with NanoVNA (Factory Firmware) selected.

![Grayscale NanoVNA Factory Firmware write permissions off](docs/images/config-page-grayscale-writes.png)

Grayscale theme. NanoVNA (Factory Firmware) is selected. Write permissions are off, with Enable all and Disable all. The list includes Reset, Set frequency, and Set DAC.

## Logging

Logging is off when the service starts. Restarting the service turns it off again. Change it only on the status page:

- **Enable logging** — master switch. Off by default. While it is off, TinySAMCP writes no log file and sends no syslog messages.
- **Full logging mode** — records every AI tool request in full, every command sent to the device, and every reply received from the device. Use this while testing experimental device features: the log is enough to reconstruct what the AI asked, what the server sent, and what the device returned.
- **Write to a file** — append JSON lines to the log file path. The default path is `tinysamcp.log` in the process working directory.
- **Remote syslog** — send the same records to a syslog host. Defaults: host `127.0.0.1`, port `514`, UDP. TCP is also available.
- **Apply logging** — stores the settings in the running service. The page, JSON API, and MCP share that state.

When logging is on and full mode is off, each record names the AI tool or the device command without the full payloads. Full mode stores the complete tool name and arguments, the bytes sent, and the bytes received.

There is no MCP tool that enables logging or changes these settings. `GET` and `POST /api/logging` exist so the page can read and apply them.

## Connect an MCP client

### While the status page is running

Point a client that supports Streamable HTTP at:

```
http://127.0.0.1:8765/mcp
```

Or register the stdio command. If the page is already running, `tinysamcp mcp` attaches to that service so the page and the AI share one USB connection:

```json
{
  "mcpServers": {
    "tinysamcp": {
      "command": "/absolute/path/to/.venv/bin/tinysamcp",
      "args": ["mcp"]
    }
  }
}
```

Typical places for that block: Cursor `.cursor/mcp.json`, Claude Desktop `claude_desktop_config.json`. VS Code uses `"servers"` and `"type": "stdio"` instead of `"mcpServers"`.

Use absolute paths. Restart the client after editing its config.

### Without the page

`tinysamcp mcp` also runs on its own. The AI client starts it, and it opens the serial port itself. The selected device starts as tinySA / tinySA Ultra. Choose another firmware on the page when the page is running. Do not also start `tinysamcp serve` unless you want the attach behavior above.

## MCP tools

| Tool | What it does |
| --- | --- |
| `connection_status` | Connected or not, selected device, serial ports, write permissions |
| `list_serial_ports` | Serial ports, with likely analyzers marked |
| `connect` | Open the port, identify the selected firmware from version and info text |
| `disconnect` | Close the port |
| `identify` | Firmware banner, checked against the selected device |
| `read_device_info` | Model, firmware, `info`, battery, and status when the firmware has it |
| `read_sweep` | Current sweep text, without changing it |
| `read_trace_settings` | Trace settings text, without changing them |
| `read_rbw` | Current resolution bandwidth on tinySA. NanoVNA profiles report that the device does not support it |
| `read_frequencies` | Frequencies of the last sweep |
| `read_trace` | tinySA frequencies and levels, NanoVNA S11/S21 magnitude, or RigExpert Default Firmware R/X. `which` 1 reads S21 with `FDB`. MATCHDAY reports that the selection does not support it |
| `read_status` | Sweep paused or running on tinySA. NanoVNA profiles report that the device does not support it |
| `read_markers` | Marker readout |
| `read_battery` | Battery voltage |
| `list_device_commands` | Firmware `help` text |
| `set_sweep` | Set sweep start and stop. Point count is sent only when that firmware's `sweep` command accepts it. RigExpert Default Firmware sends `FQ` and `SW` in Hz |
| `set_rbw` | tinySA only (`rbw auto\|value`) |
| `set_marker` | tinySA marker command, or NanoVNA `marker` on, off, or point index |
| `set_trace_settings` | tinySA only (`trace …`) |
| `pause_sweep` | Pause the sweep (`pause`). RigExpert Default Firmware sends `off` |
| `resume_sweep` | Resume the sweep (`resume`) |
| NanoVNA write tools | One tool per confirmed text write on the selected firmware. The tool name is the firmware command. Each needs its own permission. |

## USB console commands

tinySA, EasySA, and NanoVNA consoles use the prompt `ch> `. RigExpert has no `ch> ` prompt.

| Profile | Identify | Sweep read | Commands TinySAMCP sends |
| --- | --- | --- | --- |
| tinySA / tinySA Ultra | `version`, plus `info` | `sweep`, `frequencies`, `data 0`/`1`/`2` | Existing tinySA reads and permitted writes. Connect sends `refresh off`. |
| tinySA (EasySA) | `version` (`EasySA4_…` or `EasySA-Lite_…`), plus `info` | `sweep`, `frequencies`, `data 0`/`1`/`2` | EasySA reads and permitted writes confirmed in the EasySA command table: `sweep`, `rbw`, `marker`, `trace`, `pause`, `resume`. Connect sends `refresh off`. `status` answers `Paused` or `Resumed`. |
| NanoVNA (Factory Firmware) | `version` and `info` | `sweep`, `frequencies`, `data 0` (S11), `data 1` (S21) | Factory firmware has no `refresh`, `rbw`, or `status`. `sweep` writes start and stop. Stock NanoVNA-D, identified by DiSlord / NanoVNA-D in `info` and no custom edition line, is accepted here and uses the NanoVNA-D console, including `refresh off` and `sweep` with points. |
| NanoVNA (DipStick / DipStick Lite) | `version` and `info` (`Dude Tested` / `DipStick`) | same NanoVNA-D reads | Does not send `scan`. |
| NanoVNA (NanoVNApe) | `version` and `info` (`NanoVNApe … by TheSmokinApe`) | same NanoVNA-D reads | `version` stays the NanoVNA-D number. The NanoVNApe line is in `info`. |
| RigExpert (Default Firmware) | `VER`, plus `FULLINFO` on HID | `FRX` for R/X, `FDB` for S21 | AntScope2 COM and HID text commands: `VER`, `FULLINFO` on HID, `FQ`, `SW`, `FRX`, `FDB`, and `off`. `FQ` and `SW` are hertz. FRX and FDB frequencies are MHz. Experimental serial AA-55 firmware above 125 uses packed 14-character R/X lines. |
| RigExpert (MATCHDAY Firmware) | HID `VER` and `FULLINFO` | none | MATCH identity only. MATCHDAY does not send measurement or sweep commands. |

On NanoVNA, `read_trace` with `which` 0 or 2 returns S11. `which` 1 returns S21. TinySAMCP does not send `data 2` on these profiles, because that index is calibration data.

Reads do not send `scan`. On some DipStick Lite builds, one `scan` command over USB has frozen the on-screen Tune and Antenna Check readings. The read path uses `frequencies` and `data` instead.

If a tool has no confirmed command on the selected device, it says that this device does not support it and sends nothing. That includes `read_rbw`, `set_rbw`, `read_status`, and `set_trace_settings` on the NanoVNA profiles. EasySA keeps those tools, because the EasySA handlers answer `rbw`, `status`, and `trace`.

RigExpert Default Firmware leaves out commands that AntScope2 uses outside a measurement read: `RESET`, `BOOTLOADER`, and `REBOOT` (firmware update or license restart), `cals`, `calt`, `calrl`, and `CALFIVEKOHM` (calibration), `FLASHH` and `FLASHFRX` (stored measurements with no confirmed text table), `EFRX` (user-data mode), `ping` (keepalive), license blobs, and the BLE binary protocol. MATCHDAY leaves out `FQ`, `SW`, `FRX`, `FDB`, and `off` because that updater does not send them, and it leaves out `RESET` and bootloader commands 1, 3, 4, 5, and 6 because those only start or carry a firmware flash. MATCHDAY also rejects MATCH U prefixes 1801 and 1811.

The AA-55 packed serial protocol is experimental. After `VER`, AntScope2 uses it when the name contains AA-55 and the three firmware characters are a number above 125. Each measurement line is 14 hex characters. TinySAMCP decodes R and X with the same steps as AntScope2 `AA55BTPacket`, checks the CRC AntScope2 checks, and computes frequency from the sweep start, span, and point index. `FRX` n returns n+1 points. The step is the span divided by n, so the last point is the sweep stop. A bad line sends `z` and the expected point, as AntScope2 does. Older RigExpert firmware, including AA-55 firmware 125 and below, stays on the text `FRX` and `FDB` replies. The packed path reads R/X only. AntScope2 serial does not parse packed `FDB` or S21, so TinySAMCP does not invent that parser. MATCHDAY does not use this protocol. The packed path still needs a real AA-55. Screenshot capture does not use the packed protocol. AntScope2 turns the screenshot button off when AA-55 firmware is above 125, and TinySAMCP refuses that screenshot and sends nothing.

EasySA commands left out of TinySAMCP include `measure` (the handler prints that measure is not in EasySA), `scanraw` (binary), `sd_read` (binary), `touchcal` and `touchtest` (they wait for a touch), `refresh on` / `refresh rle`, `ui`, and `jog`. Other spectrum writes such as `attenuate`, `mode`, and `output` exist in the EasySA table and stay outside this tool set, the same way the stock tinySA selection does not send them. Those MCP tool names stay callable so an AI still gets that refusal. The page lists the selected firmware's console commands and the writes that exist on that firmware. A NanoVNA selection does not show the tinySA tool list. NanoVNA `set_marker` accepts on, off, or a point index. Peak and frequency moves are tinySA commands.

`connect` on tinySA, and on NanoVNA-D, DipStick, and NanoVNApe, sends `refresh off` so leftover remote-screen mode does not mix binary data into replies. Factory NanoVNA firmware has no `refresh` command, so connect does not send it there.

Reading `data` can restart or sample the current sweep, which is how these consoles work. Settings stay as they were unless a permitted write tool changes them.

## Write permissions

The service starts read-only. Each write tool has its own permission, and every permission starts off:

- `set_sweep`
- `set_rbw`
- `set_marker`
- `set_trace_settings`
- `pause_sweep`
- `resume_sweep`
- each confirmed NanoVNA text write shown for the selected firmware, named after that firmware command

Factory Firmware writes include `freq`, `offset`, `dac`, `bandwidth`, `port`, `gain`, `power`, `sample`, `scan`, `cal`, `save`, `recall`, `trace`, `edelay`, `transform`, `threshold`, `color`, `vbat_offset`, `saveconfig`, `clearconfig`, and `reset`. DipStick and NanoVNApe writes follow the NanoVNA-D console for that board. A command one board does not register stays off the list until that board is identified. Factory Firmware does not show NanoVNA-D-only writes such as `refresh`, `sd_delete`, or `time`.

`scan` is a write with its own permission. Reads still use `frequencies` and `data`, not `scan`. Destructive writes `reset`, `clearconfig`, and `sd_delete` stay off until enabled. `clearconfig` is sent only with the key `1234`.

Commands left out because the text console cannot use them, or the default build does not register them, include `scan_bin`, `sd_read`, `touchcal`, `touchtest`, and `usart`. Screen capture uses `capture` and returns a PNG. The NanoRFE NanoVNA V2 binary register protocol is not used.

On the status page, turn one permission on, use **Enable all**, or use **Disable all**. The page shows which write tools are currently allowed. `connection_status` reports the same permission state. A disabled write tool returns an error and sends nothing to the radio. Restarting the service turns every write permission off again.

Permissions live in the running service, so the page, JSON API, and MCP share one state. There is no MCP tool that turns a permission on. Logging is also controlled only from the page.

On DipStick Lite, `pause` is a confirmed command, but a PC `pause` has also left some Lite builds with frozen on-screen readings until the sweep starts again. Prefer leaving the sweep running unless you need it paused.

## Tests

Tests do not need a physical radio. Fake consoles speak the USB banners and a short sweep for tinySA, EasySA, and each NanoVNA profile. A fake RigExpert COM port answers `VER`, `FQ`, `SW`, `FRX`, `FDB`, and `off`. A fake MATCH HID port answers `VER` and `FULLINFO`.

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
```

## Linux packages

Build the packages from a checkout:

```bash
packaging/debian/build-deb.sh
packaging/appimage/build-appimage.sh
packaging/flatpak/build-flatpak.sh
```

The packaging scripts read the version from `pyproject.toml`. The artifacts land in `dist/` with that version in the filename, for example `tinysamcp_<version>_amd64.deb`, `TinySAMCP-<version>-x86_64.AppImage`, and `TinySAMCP-<version>-x86_64.flatpak`.

Install examples:

```bash
sudo apt install ./dist/tinysamcp_<version>_amd64.deb
chmod +x ./dist/TinySAMCP-<version>-x86_64.AppImage
./dist/TinySAMCP-<version>-x86_64.AppImage
flatpak install --user ./dist/TinySAMCP-<version>-x86_64.flatpak
flatpak run org.tinysamcp.TinySAMCP
```

The Flatpak grants serial device access. After install, run `tinysamcp` or launch TinySAMCP from the desktop. The AppImage build downloads a portable CPython and `appimagetool` if they are not already cached. The Flatpak build needs `flatpak`, `flatpak-builder`, and the Freedesktop 25.08 runtime and SDK.

## Release pipeline

`.github/workflows/ci.yml` runs the tests on every pull request and on `main`. Pull request CI does not change the version.

The checked-in version stays at the last released number. After tests pass on a push to `main`, CI increments the patch version, commits that bump back to `main`, and starts the release workflow. The next `main` update therefore publishes `0.1.1`. Each later `main` update publishes the next patch: `0.1.2`, then `0.1.3`, and so on. The bump commit is marked so it does not increment the version again.

`.github/workflows/release.yml` builds the Debian package, AppImage, and Flatpak when a pull request review is submitted as **approved**. Approved pull requests get the three packages as workflow artifacts and keep the current checked-in version. After a `main` bump, the same workflow reads `pyproject.toml` and publishes a GitHub Release tagged `v` plus that incremented version.

On Debian or Ubuntu, add your user to `dialout` if the port is not readable:

```bash
sudo usermod -aG dialout "$USER"
```

Log out and back in after that change.

## What still needs a real unit

This repository's automated tests use fake consoles. A live radio is still needed to confirm:

- USB enumeration of a real tinySA, tinySA Ultra, EasySA, EasySA Lite, and each NanoVNA unit
- Firmware banners and `info` text from current tinySA, EasySA, EasySA Lite, factory NanoVNA, stock NanoVNA-D, DipStick, DipStick Lite, and NanoVNApe firmware
- Live `frequencies` / `data` reads during an actual sweep
- Keypad-open and "Command timeout" behavior on tinySA
- Battery voltage and marker readouts on hardware, including the EasySA marker line (`id index frequency level`)
- Live write commands against current firmware, including EasySA RBW limits (0.2 to 850 kHz on EasySA, 0.2 to 600 kHz on EasySA Lite) and marker ids 1 to 8 on EasySA
- That EasySA `status` returns `Paused` or `Resumed`
- DipStick Lite with PC link set to USB, and that `frequencies` plus `data` leaves the on-screen readings updating
- That a mismatched selector choice is refused on real hardware, including stock tinySA versus EasySA
- USB enumeration, `VER` banners, and HID `FULLINFO` from a real RigExpert, including MATCH
- Live `FRX` and `FDB` rows, and that reply frequencies are MHz on that unit
- COM baud 38400, and 115200 on AA-230 ZOOM
- A real AA-55 whose firmware is newer than 125. The packed serial read is experimental and has been checked only against a fake that builds the AntScope2 lines
- That `FQ`, `SW`, and `off` change a real analyzer only after the matching write permission is on
- A live `capture` from a real tinySA, tinySA Ultra, EasySA, factory NanoVNA, DipStick, DipStick Lite, and NanoVNApe, including RGB565 byte order and, on Ultra, EasySA, and DipStick, an RLE8 reply when `capture` is sent with an argument
- Portrait DipStick rotation after the firmware reads the panel in landscape
- A live RigExpert `screenshot` on HID models AntScope2 can image, and on serial AA-230 ZOOM and AA-55 ZOOM, including Stick serial prefixes that choose the pixel layout
- That MATCHDAY, 0×0 models, and other serial RigExpert models refuse the screenshot and send nothing
