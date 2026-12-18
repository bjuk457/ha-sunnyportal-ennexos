# Sunny Portal ennexOS for Home Assistant

Read-only Home Assistant integration for SMA plants in **Sunny Portal powered by ennexOS** (ennexos.sunnyportal.com). You sign in with your SMA ID. Every 5 minutes it reads what the portal offers for your plant and turns it into sensors:

- **Energy balance (live):** PV power, grid import and feed-in, consumption, direct consumption, battery charging and discharging, battery state of charge, self-sufficiency and self-consumption rate.
- **EV charger (live):** charging power, energy of the current session, charge status, status codes, last contact.
- **All measurement channels** the portal lists for the plant and its devices (inverter, Sunny Home Manager, battery inverter, EV charger, smart plugs …): AC and DC power, currents, voltages, frequency, insulation resistance, battery voltage, current, temperature and state of charge, consumer power. Channels the integration does not know yet are added too, with their raw channel name.
- **Energy today:** PV yield, grid import and feed-in, consumption as the portal reports it, total consumption (PV + import − feed-in − battery charged + battery discharged, because the portal's own consumption channel can contain only the grid import), battery charged and discharged, EV charger energy. These are daily counters and can be used in the Energy dashboard.

- **History:** daily energy back to the plant's first day (up to 10 years) is imported once as long-term statistics (`sunnyportal_ennexos:…`, kWh per day) and topped up every night. Home Assistant keeps long-term statistics without a time limit, so you can compare years in a statistics graph.

Every portal device becomes a device in Home Assistant; entity IDs start with `sensor.sunny_portal_`.

## Requirements
- An SMA plant in Sunny Portal powered by ennexOS (not Sunny Portal Classic)
- Your SMA ID (e-mail and password). Two-factor sign-in is not supported.

## Installation
Add `https://github.com/bjuk457/ha-sunnyportal-ennexos` as a custom repository (category: integration) in the Marketplace or HACS, install **Sunny Portal ennexOS** and restart Home Assistant. Or copy `custom_components/sunnyportal_ennexos` into your `config/custom_components` folder.

Then go to **Settings › Devices & services › Add integration › Sunny Portal ennexOS** and sign in. If your SMA ID has several plants, choose one. New devices in the portal show up after reloading the integration.

## Good to know
- This uses the same web API as the Sunny Portal website. SMA does not publish it; a change on SMA's side can break the integration until it is updated.
- The measurement channels lag 10–15 minutes behind (the portal stores 5-minute values). The live values (energy balance, EV charger) are only seconds old.
- Your password is stored in the Home Assistant config entry, like other cloud integrations do. Diagnostics hide it, the e-mail, serial numbers and IP addresses.
- Network use per poll: SMA ID sign-in when the token expires, three to four reads from `uiapi.sunnyportal.com`.

## Credits
The SMA ID sign-in is adapted from [JordyThery/ha-sunnyportal-battery](https://github.com/JordyThery/ha-sunnyportal-battery), which builds on [MauroDruwel/SMA-ennexOS-cloud](https://github.com/MauroDruwel/SMA-ennexOS-cloud). Both MIT.

---

## Deutsch (kurz)
Liest alle 5 Minuten die Werte Ihrer Anlage aus dem Sunny Portal (ennexOS) in Home Assistant: Energiefluss live, Wallbox (SMA EV Charger), alle Messkanäle der Geräte und die Tagesenergie. Die Tageswerte der Vergangenheit (bis zu 10 Jahre) werden einmal als Langzeitstatistik übernommen und jede Nacht ergänzt. Nur lesend, Anmeldung mit der SMA ID. Inoffizielle Schnittstelle: Änderungen bei SMA können die Integration stören.
