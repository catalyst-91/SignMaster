# Hardware and drivers

Some optional features talk to equipment beyond the screen: people counters, lighting desks, beacons
and building systems. They all go through one small driver interface in
`server/signmaster/drivers.py`, with a **simulated driver** for each kind. Every feature can then
be tried and tested without the hardware.

**Nothing in this file has been tried with physical equipment.** The simulated drivers are tested.
The Art-Net driver is tested against the published packet format with the network send replaced.
It has not been pointed at a real lighting node.

## What ships

| Kind | Simulated driver | Real driver included | How real equipment connects today |
|---|---|---|---|
| People counting | `SimPeopleCounter`: a believable day of counts (busy at lunch, quiet at night), seeded so tests repeat | None | The sensor or its software posts counts to `POST /api/v1/device/audience` with the player's device token. See below. |
| Lighting and sound cues | `SimDmx`: records the cue and the channel values it would set | `ArtNetDmx`: sends Art-Net (ArtDMX, port 6454) over UDP to a node or broadcast address | Admins send a test cue from `POST /api/v1/venue-systems/cue` with `"driver": "ArtNetDmx"` and the node's address |
| Building systems | `SimBuilding`: emits lift, fire-panel-test, door-held and HVAC-fault events | None | The building system (or an integration platform) posts events to `POST /api/v1/venue-systems/building-event` with an API key |
| Beacons and proximity | `SimBeacon`: a repeatable list of nearby beacons with signal strengths; **Beacons → Try it without hardware** (`POST /api/v1/beacons/simulate`) | None | A scanner (Raspberry Pi, ESP32, gateway) posts what it sees to `POST /api/v1/beacons/sighting` with an API key, or a player posts to `POST /api/v1/device/beacons`. No scanner has been tried; the bundled players don't scan for beacons themselves yet. |

`GET /api/v1/drivers` lists the drivers and whether each is simulated. The dashboard shows the same
list under **Settings → Building systems**. A simulated driver is always labelled "simulated" in
the dashboard and in API answers (`"simulated": true`). Simulated audience counts are labelled as
test data wherever they're shown.

## People counts: what is sent

```json
POST /api/v1/device/audience
Authorization: Device <device token>
{"people": 12, "near": 3, "dwell_s": 6.5}
```

- **`people`** is how many people passed in the last period, **`near`** how many came close, and
  **`dwell_s`** the average seconds they stayed.
- **Counts are added into 15-minute buckets** per player.
- **Any other field is ignored.** Images, faces, identifiers or tracking data are never stored,
  even if a sensor sends them.
- **Counts are deleted after 90 days** by the hourly job.

## Art-Net details

- **Packet format:** `ArtNetDmx` sends a standard ArtDMX packet:
  - the `Art-Net\0` header;
  - OpCode 0x5000;
  - protocol version 14;
  - a sequence number;
  - the universe, little-endian;
  - the data length, big-endian and padded to an even number;
  - the channel values from channel 1 upward.
- **Network:** it goes out over UDP from the server's network, so the server must be on the same
  network as the node, or able to route to it.
- **Who can send:** only an admin can send to real equipment, because the request names a network
  address. Anyone who can control displays can send to the simulated driver.

## Adding a real driver

1. Subclass `Driver`. Set `kind` and leave `simulated = False`.
2. Implement the methods your kind uses: `send(cue)` for lighting, `event(name, where)` for building
   systems, `nearby(player_id)` for beacons, `count(when)` for people counting.
3. Add it to `REGISTRY`.
4. Write a test that replaces the network or serial port the way `test_artnet_packet_format` does,
   and mark in this file what was tried with real equipment.

## Screen hardware

The players themselves (Windows, macOS, Linux, Android, Raspberry Pi, Tizen, webOS, BrightSign and
browsers) are covered by the install guides in `docs/install/` and by
[COMPATIBILITY.md](COMPATIBILITY.md), which says which were tried on real devices.

Two features use the operating system rather than a driver, and are tested on the CI machines (no
real screen):

- **Orientation:** the player rotates its own picture.
- **Launch on startup:**
  - Windows and macOS use the login item.
  - Linux uses an XDG autostart entry.
  - Android uses its boot receiver. The Android part is compiled in CI but hasn't been tried on a
    device.
