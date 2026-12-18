"""Constants for the Sunny Portal ennexOS integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "sunnyportal_ennexos"

# SMA ID (Keycloak) and Sunny Portal powered by ennexOS web API, as used by the portal web app.
# Login approach from JordyThery/ha-sunnyportal-battery and MauroDruwel/SMA-ennexOS-cloud (both MIT).
CLIENT_ID = "SPpbeOS"
AUTH_BASE = "https://login.sma.energy/auth/realms/SMA"
AUTH_URL = f"{AUTH_BASE}/protocol/openid-connect/auth"
TOKEN_URL = f"{AUTH_BASE}/protocol/openid-connect/token"
REDIRECT_URI = "https://ennexos.sunnyportal.com/dashboard/initialize"
API_BASE = "https://uiapi.sunnyportal.com/api/v1"
PORTAL_ORIGIN = "https://ennexos.sunnyportal.com"

CONF_PLANT_ID = "plant_id"
CONF_PLANT_NAME = "plant_name"

SCAN_INTERVAL = timedelta(minutes=5)
# Look-back window for the 5-minute measurement series; the portal lags 10-15 minutes.
SERIES_LOOKBACK = timedelta(minutes=60)
