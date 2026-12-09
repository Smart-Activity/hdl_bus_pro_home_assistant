# Home Assistant HDL Buspro

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)

Custom integration for controlling an HDL Buspro installation from Home Assistant.

> [!IMPORTANT]
> Before publishing this repository, replace `[YOUR NAME OR COMPANY]` in
> `NOTICE` with the name that should own the new modifications.

## Project status

This is an independent continuation based on
[`eyesoft/home_assistant_buspro`](https://github.com/eyesoft/home_assistant_buspro).
It starts at version `0.1.0`. The original MIT copyright notice is retained;
new modifications may be copyrighted by `[YOUR NAME OR COMPANY]`.

## Installation
### Manual installation

Copy `custom_components/buspro` into the `custom_components` directory of
your Home Assistant configuration.

### HACS

After uploading this project to GitHub, add your repository URL in HACS as a
custom repository with category **Integration**. Select **HDL Buspro** and
download it.

Restart Home Assistant.

Go to **Settings → Devices & services → Add integration → HDL Buspro**.
Enter the gateway ID, IP address and UDP port. Use **Reconfigure** on an
existing gateway entry to change its IP address or port while keeping its ID.
Use an IPv4 address or hostname in the host field and enter the UDP port
separately. A host pasted as a bare HTTP or HTTPS URL is normalized before
UDP setup. Home Assistant checks that the host resolves to IPv4 before saving
and rejects duplicate IP/UDP port pairs, including hostname aliases. This
check does not verify physical HDL traffic. Setup failures report the host
and port used for the connection.

## Migrating to multiple gateways

1. Install the updated integration and restart Home Assistant. An existing
   single-gateway entry is automatically assigned the ID `default`. The existing
   top-level `buspro:` host/port configuration also defaults to `default`.
2. If you have one gateway, you can leave your entity YAML and service calls
   as they are. Existing entity registry IDs are preserved on `default`.
3. Before adding a second gateway, add `gateway: default` to each existing
   Buspro YAML entity and to existing Buspro service calls.
4. Add the second gateway under **Devices & services** with its own address
   and ID, such as `draadloos`. Set `gateway: draadloos` on entities and in
   service calls for that gateway, then restart Home Assistant.

A gateway ID starts with a lowercase ASCII letter or digit and may also
contain underscores and hyphens. The ID is independent of the IP address.
Keep it stable once entities refer to it. Moving an entity from one gateway ID
to another changes its unique ID. If you already have multiple version-1
entries, the first migrated entry takes the available `default` ID and
subsequent entries receive generated IDs. Check each integration entry's
configuration before assigning your YAML entities.

Every light, cover, switch, sensor, binary sensor and climate entity accepts
`gateway` in its device settings. A climate entity's optional relay sensor
uses the same gateway. Use separate platform blocks when two gateways have
the same address key. Separate blocks also let Home Assistant set up one
gateway's entities while another block is waiting for its gateway.

If a YAML block names a gateway ID that is missing or disabled, Home Assistant
reports the enabled IDs and retries the block. Add or enable the gateway in
**Devices & services**, or correct the YAML ID and restart. For example,
`gateway: draadloos` requires an enabled gateway with that exact ID. An
existing single gateway that migrated to `default` should be referenced as
`gateway: default`.

```yaml
light:
  - platform: buspro
    devices:
      1.7.1:
        name: Woonkamer
        gateway: default
  - platform: buspro
    devices:
      1.7.1:
        name: Woonkamer draadloos
        gateway: draadloos

cover:
  - platform: buspro
    devices:
      1.40.1:
        name: Gordijn Woonkamer
        gateway: default

sensor:
  - platform: buspro
    devices:
      - address: "200.20"
        name: Gang temperatuur
        type: temperature
        gateway: draadloos
```

Gateways can use the same UDP port on different IP addresses. With multiple
gateways configured, incoming feedback is routed by the gateway's sender IP.
Each gateway must send or forward its HDL feedback from its configured IP
address. A single gateway still accepts broadcast feedback from other sender
IPs. Availability reflects the local UDP listener and entry lifecycle. UDP
setup does not probe whether a physical gateway is online.

## Configuration

#### Cover platform

Configure an HDL curtain using `<subnet>.<device>.<curtain number>`:

```yaml
cover:
  - platform: buspro
    devices:
      1.40.1:
        name: Gordijn Woonkamer
```

The entity sends operate code `E3 E0`. Open, close and stop use commands `1`,
`2` and `0`. If a curtain motor is wired in the opposite direction, swap the
two commands in YAML:

```yaml
      1.40.1:
        name: Gordijn Woonkamer
        open_command: 2
        close_command: 1
```

Restart Home Assistant completely after changing the YAML configuration. The
cover platform waits for the Buspro connection during startup and is retried
automatically if the gateway is not ready yet.

#### Light platform
   
To use your Buspro light in your installation, add the following to your configuration.yaml file: 

```yaml
light:
  - platform: buspro
    running_time: 3
    devices:
      1.89.1:
        name: Living Room Light
        running_time: 5
      1.89.2:
        name: Front Door Light
        dimmable: False
```
+ **running_time** _(int) (Optional)_: Default running time in seconds for all devices. Running time is 0 seconds if not set.
+ **devices** _(Required)_: A list of devices to set up
  + **X.X.X** _(Required)_: The address of the device on the format `<subnet ID>.<device ID>.<channel number>`
    + **name** _(string) (Required)_: The name of the device
    + **running_time** _(int) (Optional)_: The running time in seconds for the device. If omitted, the default running time for all devices is used.
    + **dimmable** _(boolean) (Optional)_: Is the device dimmable? Default is True. 

#### Switch platform

To use your Buspro switch in your installation, add the following to your configuration.yaml file: 

```yaml
switch:
  - platform: buspro
    devices:
      1.89.1:
        name: Living Room Switch
      1.89.2:
        name: Front Door Switch
```
+ **devices** _(Required)_: A list of devices to set up
  + **X.X.X** _(Required)_: The address of the device on the format `<subnet ID>.<device ID>.<channel number>`
    + **name** _(string) (Required)_: The name of the device

#### Sensor platform

To use your Buspro sensor in your installation, add the following to your configuration.yaml file: 

```yaml
sensor:
  - platform: buspro
    devices:
      - address: 1.74
        name: Living Room
        type: temperature
        unit_of_measurement: °C
        device_class: temperature
        device: dlp
      - address: 1.74
        name: Front Door
        type: illuminance
        unit_of_measurement: lux
```
+ **devices** _(Required)_: A list of devices to set up
  + **address** _(string) (Required)_: The address of the sensor device on the format `<subnet ID>.<device ID>`
  + **name** _(string) (Required)_: The name of the device
  + **type** _(string) (Required)_: Type of sensor to monitor. 
    + Available sensors: 
     + temperature
     + illuminance
  + **unit_of_measurement** _(string) (Optional)_: text to be displayed as unit of measurement
  + **device_class** _(string) (Optional)_: HASS device class e.g., "temperature" 
  (https://www.home-assistant.io/components/sensor/)
  + **device** _(string) (Optional)_: The type of sensor device:
    + dlp 

#### Binary sensor platform

To use your Buspro binary sensor in your installation, add the following to your configuration.yaml file: 

```yaml
binary_sensor:
  - platform: buspro
    devices:
      - address: 1.74
        name: Living Room
        type: motion
        device_class: motion
      - address: 1.74.100
        name: Front Door
        type: universal_switch
      - address: 1.75.3
        name: Kitchen switch
        type: single_channel
```
+ **devices** _(Required)_: A list of devices to set up
  + **address** _(string) (Required)_: The address of the sensor device on the format `<subnet ID>.<device ID>`. If 
  'type' = 'universal_switch' universal switch number must be appended to the address. 
  + **name** _(string) (Required)_: The name of the device
  + **type** _(string) (Required)_: Type of sensor to monitor. 
    + Available sensors: 
      + motion 
      + dry_contact_1 
      + dry_contact_2
      + universal_switch
      + single_channel
  + **device_class** _(string) (Optional)_: HASS device class e.g., "motion" 
  (https://www.home-assistant.io/components/binary_sensor/)

#### Climate platform

To use your Buspro panel climate control in your installation, add the following to your configuration.yaml file: 

```yaml
climate:
  - platform: buspro
    devices:
      - address: 1.74
        name: Living Room
        preset_modes: 
          - none
          - away
          - home
          - sleep
      - address: 1.74
        name: Front Door
```
+ **devices** _(Required)_: A list of devices to set up
  + **address** _(string) (Required)_: The address of the sensor device on the format `<subnet ID>.<device ID>`
  + **name** _(string) (Required)_: The name of the device
  + **preset_modes** _(list) (Optional)_: List of supported preset modes. Preset mode selection is disabled if not set. Possible values are shown in table below. Corresponding modes must be enabled in HDL (Floor Heating > Working Settings > Mode).
    
| HA preset mode | HDL mode |
|:--------------:|:--------:|
|      none      |  Normal  |
|      away      |   Away   |
|      home      |   Day    |
|     sleep      |  Night   |


---
## Services

All Buspro services accept `gateway` in their service data. Include it when
more than one gateway is configured. For example, use
`{"gateway": "draadloos", "address": [1, 74], "scene_address": [3, 5]}`
with `buspro.activate_scene`.


#### Sending an arbitrary message:
```
Domain: buspro
Service: send_message
Service Data: {"address": [1,74], "operate_code": [4,78], "payload": [1,100,0,3]}
```
#### Activating a scene:
```
Domain: buspro
Service: activate_scene
Service Data: {"address": [1,74], "scene_address": [3,5]}
```
#### Setting an universal switch:
```
Domain: buspro
Service: set_universal_switch
Service Data: {"address": [1,74], "switch_number": 100, "status": 1}
```


## Running tests

Use Python 3.14 and Home Assistant Core 2026.11.1 for the tested environment.

```shell
python -m pip install 'homeassistant==2026.11.1' pytest pytest-asyncio
python -m pytest -q
```
