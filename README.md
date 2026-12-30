# TinySAMCP

TinySAMCP is a local Linux service that connects a **tinySA** or **tinySA Ultra** over USB and lets an AI use it through the [Model Context Protocol](https://modelcontextprotocol.io). A small status page shows whether the analyzer is connected.

Read tools stay available. Write tools can change sweep, RBW, markers, trace settings, and pause or resume, but every write permission starts **off**. An AI cannot change a setting until you enable that permission on the status page.

## Credits

Inspired by **Coffee and Ham Radios** and **TheSmokinApe**. TinySApe Companion is by TheSmokinApe. The tinySA firmware and USB console commands are by Erik Kaashoek.

This project is independent. It is not TinySApe Companion, and it does not include that app's files.

## What you need

- Linux with Python 3.11 or newer
- A tinySA or tinySA Ultra, a USB data cable, and permission to open the serial port (often the `dialout` group)
- Firmware recent enough to answer `version`, `frequencies`, and `data` (V1.4302 or later is a safe baseline)
- Close tinySA-App, QtTinySA, or any other program that already has the USB port open

USB IDs used when listing ports:

- `0483:5740` — original tinySA, and Ultra firmware before V1.4273
- `1781:0A44` — tinySA Ultra firmware V1.4273 and later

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

Then open [http://127.0.0.1:8765/](http://127.0.0.1:8765/). With no radio attached the page reports **No tinySA is connected. Ready to connect.** The write-permission list starts with every write tool off.

The same process serves:

- the status page at `/`
- a JSON API under `/api/`
- MCP Streamable HTTP at `http://127.0.0.1:8765/mcp`

The service binds to localhost only.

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

`tinysamcp mcp` also runs on its own. The AI client starts it, and it opens the serial port itself. Do not also start `tinysamcp serve` unless you want the attach behavior above.

## MCP tools

| Tool | What it does |
| --- | --- |
| `connection_status` | Connected or not, plus serial ports |
| `list_serial_ports` | Serial ports, with likely tinySA devices marked |
| `connect` | Open the port, turn off leftover screen-push, identify the analyzer |
| `disconnect` | Close the port |
| `identify` | Firmware banner and tinySA vs tinySA Ultra |
| `read_device_info` | Model, firmware, `info`, battery, status |
| `read_sweep` | Current sweep text, without changing it |
| `read_trace_settings` | Trace unit and scale, without changing them |
| `read_rbw` | Current resolution bandwidth |
| `read_frequencies` | Frequencies of the last sweep |
| `read_trace` | Frequencies and levels (`which`: 0 temp, 1 stored, 2 live) |
| `read_status` | Sweep paused or running |
| `read_markers` | Marker readout |
| `read_battery` | Battery voltage |
| `list_device_commands` | Firmware `help` text |
| `set_sweep` | Set sweep start, stop, and optional point count (`sweep {start} {stop} [points]`) |
| `set_rbw` | Set RBW in kHz, or `auto` (`rbw auto\|value`) |
| `set_marker` | Set or move a marker (`marker {id} on\|off\|peak\|{freq}\|{index}`) |
| `set_trace_settings` | Set trace unit, scale, or reference level (`trace …`) |
| `pause_sweep` | Pause the sweep (`pause`) |
| `resume_sweep` | Resume the sweep (`resume`) |

`connect` does send `refresh off` so leftover remote-screen mode from other PC apps does not mix binary data into replies. That restores the console. It does not change the measurement.

Reading `data` or `trace` can restart the analyzer's current sweep, which is how the firmware console works. Settings stay as they were unless a permitted write tool changes them.

## Write permissions

The service starts read-only. Each write tool has its own permission, and every permission starts off:

- `set_sweep`
- `set_rbw`
- `set_marker`
- `set_trace_settings`
- `pause_sweep`
- `resume_sweep`

On the status page, turn one permission on, use **Enable all**, or use **Disable all**. The page shows which write tools are currently allowed. `connection_status` reports the same permission state. A disabled write tool returns an error and sends nothing to the radio. Restarting the service turns every write permission off again.

Permissions live in the running service, so the page, JSON API, and MCP share one state. There is no MCP tool that turns a permission on.

## Tests

Tests do not need a physical radio. A fake tinySA speaks the USB console on a pseudo-terminal.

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

The artifacts land in `dist/`:

- `tinysamcp_0.1.0_amd64.deb`
- `TinySAMCP-0.1.0-x86_64.AppImage`
- `TinySAMCP-0.1.0-x86_64.flatpak`

Install examples:

```bash
sudo apt install ./dist/tinysamcp_0.1.0_amd64.deb
chmod +x ./dist/TinySAMCP-0.1.0-x86_64.AppImage
./dist/TinySAMCP-0.1.0-x86_64.AppImage
flatpak install --user ./dist/TinySAMCP-0.1.0-x86_64.flatpak
flatpak run org.tinysamcp.TinySAMCP
```

The Flatpak grants serial device access. After install, run `tinysamcp` or launch TinySAMCP from the desktop. The AppImage build downloads a portable CPython and `appimagetool` if they are not already cached. The Flatpak build needs `flatpak`, `flatpak-builder`, and the Freedesktop 25.08 runtime and SDK.

## Release pipeline

`.github/workflows/ci.yml` runs the tests on every pull request and on `main`.

`.github/workflows/release.yml` builds the Debian package, AppImage, and Flatpak when a pull request review is submitted as **approved**, and again when `main` is updated. Approved pull requests get the three packages as workflow artifacts. A push to `main` also publishes those files on a GitHub Release named from the version in `pyproject.toml`.

On Debian or Ubuntu, add your user to `dialout` if the port is not readable:

```bash
sudo usermod -aG dialout "$USER"
```

Log out and back in after that change.

## What still needs a real tinySA

This repository's automated tests use the fake console. A live radio is still needed to confirm:

- USB enumeration of a real tinySA and a real tinySA Ultra
- Firmware banners and `info` text from current firmware
- Live `frequencies` / `data` reads during an actual sweep
- Keypad-open and "Command timeout" behavior
- Battery voltage and marker readouts on hardware
- Live write commands (`sweep`, `rbw`, `marker`, `trace`, `pause`, `resume`) against current firmware
