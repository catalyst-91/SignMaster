# Variable message signs (VMS)

Groundwork so SIGNMASTER can later drive variable message signs: portable trailer boards, overhead
gantry signs, and venue or car park boards. It is **off by default** and talks to no hardware yet.
This page explains what is in place and how to adopt a real sign.

## Why it fits

A VMS is just another kind of screen: a few lines of text instead of a full layout. Schedules,
emergency messages, sites, groups, approvals and the audit log already exist, so a sign driver only
has to turn "show these pages" into the sign's own protocol.

## What exists now

| Piece | Where | What it does |
|---|---|---|
| Sign profiles | `server/signmaster/vms/model.py` | Rows, characters per line, matrix type (character, line, full), colour, page limits. Four example profiles |
| Messages | same | Pages of lines with justification, page on/off time, flashing, priority, duration, beacons |
| Fit check | `check_fit()` | Lists everything that stops a message showing as written (too many lines/pages/characters, non-ASCII on character signs, pages too short) |
| MULTI | `server/signmaster/vms/multi.py` | Encodes and parses NTCIP 1203 MULTI, the markup most VMS controllers accept |
| Driver interface | `server/signmaster/vms/drivers.py` | `VmsDriver` with `profile()`, `show()`, `blank()`, `status()`; a registry; a `virtual` sign for tests and previews |
| API | `server/signmaster/api/vms.py` | `GET /api/v1/vms/profiles`, `GET /api/v1/vms/drivers`, `POST /api/v1/vms/preview`, mounted only when enabled |
| Tests | `server/tests/test_vms_and_cloud.py` | MULTI round trips, fit checks, the driver registry and API gating |

Turn the API on with `SIGNMASTER_VMS_ENABLED=true`. Preview a message without any hardware:

```bash
curl -b cookies.txt http://localhost:8080/api/v1/vms/preview -H 'content-type: application/json' \
  -d '{"profile":"trailer-3x8","message":{"pages":[{"lines":["EVENT","PARKING"]},{"lines":["TURN","LEFT"],"flash":true}]}}'
# → "multi": "[pt30o0][jl3]EVENT[nl]PARKING[np][pt30o0][jl3][fl]TURN[nl]LEFT[/fl]", "fits": true
```

## Adopting a real sign

1. **Write a driver.** Subclass `VmsDriver`, give it a `kind` and `label`, and register it:

   ```python
   from signmaster.vms import VmsDriver, register_driver

   @register_driver
   class Ntcip1203Driver(VmsDriver):
       kind = "ntcip1203"
       label = "NTCIP 1203 (SNMP)"
       def profile(self): ...   # read vmsSignHeightPixels, vmsCharacterWidthPixels etc. from the sign
       def show(self, message): self.validate(message); ...  # write MULTI to dmsMessageMultiString, activate
       def blank(self): ...
       def status(self): ...    # dmsStatus, brightness, pixel / lamp faults
   ```

   Likely drivers, in order of usefulness:
   - **NTCIP 1203 over SNMP**: the common standard for road agency and many portable signs.
   - **Vendor cloud APIs** for trailer fleets that are managed online rather than reached directly.
   - **Vendor serial or TCP protocols** for venue and car park boards.

2. **Store signs.** Add a `VmsSign` table (name, site, driver kind, encrypted config, profile) with an
   Alembic migration, and pages in the dashboard to add, test and blank a sign. Driver configs hold
   credentials, so encrypt them with `secretbox` like the integration tokens.

3. **Connect to scheduling.** Let schedules and playlists target a sign with a VMS message as the
   content, resolved by the existing schedule engine. A background job pushes the active message
   and polls `status()` into player health alerts.

4. **Connect to emergencies.** Map emergency presets to a short VMS form (for example
   `EVACUATE / USE EXIT B`) so one broadcast reaches screens and signs together.

5. **Studio.** A text-only editor that previews the message on the chosen profile, page by page,
   using `/vms/preview`.

## Safety

Messages on road signs can affect drivers. Before a real driver ships:

- Keep publishing behind the existing approval workflow for VMS targets.
- Never show a message that fails `check_fit()`; drivers call `validate()` before sending.
- Respect sign-side priority, so a road authority's message is never overwritten.
- Follow the local road authority's rules for message wording, page timing and flashing.
