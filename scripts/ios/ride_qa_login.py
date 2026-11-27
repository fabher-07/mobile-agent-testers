#!/usr/bin/env python3
"""Authenticate and classify a RIDE QA account before Claude starts.

This is the only step with RIDE_QA_EMAIL / RIDE_QA_PASSWORD. The email/password
are never printed, never written to a file and never put in a child argv: they
are sent to the QA Supabase auth endpoint and to type.py on stdin. The UI is
only a session/screen indicator; role and operational status come from the QA
account row (users.user_type, users.terms_accepted, drivers.status).

The script writes only non-secret state to $GITHUB_ENV:
  RIDE_QA_AUTHENTICATED=1|0
  RIDE_QA_OPERATIONAL=1|0
  RIDE_QA_ROLE_STATE=<passenger|driver|driver_pending|...>

Claude starts in the next step without these environment variables.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TYPE = ROOT / "scripts/ios/type.py"
QA_HOST = "quphxcglplwpwtcxwztm.supabase.co"
SECRET_KEYS = (
    "RIDE_QA_EMAIL", "RIDE_QA_PASSWORD",
    "RIDE_QA_SUPABASE_URL", "RIDE_QA_SUPABASE_ANON_KEY",
)

UDID = os.environ.get("UDID", "")
APP_ID = os.environ.get("APP_ID", "")
ROLE = os.environ.get("RIDE_QA_ROLE", "")
EMAIL = os.environ.get("RIDE_QA_EMAIL", "")
PASSWORD = os.environ.get("RIDE_QA_PASSWORD", "")

POST_LOGIN_STATES = (
    "passenger_home", "driver_home", "terms", "identity",
    "suspended", "banned", "deleted",
)
LOGIN_ERROR = "CORREO O CONTRASEÑA INCORRECTOS"
LOGIN_TIMEOUT = float(os.environ.get("RIDE_QA_LOGIN_TIMEOUT", "45"))


def fail(message):
    print("RIDE QA login stopped: " + message, file=sys.stderr)
    sys.exit(1)


def child_env():
    env = {key: value for key, value in os.environ.items() if key not in SECRET_KEYS}
    env["TYPE_NO_FALLBACK"] = "1"
    return env


def run_axe(*args, timeout=20):
    try:
        return subprocess.run(
            ["axe", *args, "--udid", UDID],
            env=child_env(), capture_output=True, text=True, timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def tree():
    result = run_axe("describe-ui")
    if result is None or result.returncode != 0:
        return []
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else [data]


def walk(node, out):
    if isinstance(node, list):
        for child in node:
            walk(child, out)
        return
    if not isinstance(node, dict):
        return
    label = (node.get("AXLabel") or node.get("title") or "").strip()
    kind = (node.get("type") or node.get("role_description") or "").strip()
    frame = node.get("frame") or {}
    if label and frame:
        out.append((label, kind, frame))
    walk(node.get("children") or [], out)


def labels():
    out = []
    walk(tree(), out)
    return out


def matches(actual, wanted):
    actual, wanted = actual.casefold(), wanted.casefold()
    return actual == wanted or wanted in actual


def text_of(current):
    return " ".join(label.casefold() for label, _, _ in current)


def find(wanted, kind=None):
    for label, node_kind, frame in labels():
        if not matches(label, wanted):
            continue
        if kind and kind.casefold() not in node_kind.casefold():
            continue
        return frame
    return None


def wait(wanted, seconds=30, kind=None):
    deadline = time.time() + seconds
    while time.time() < deadline:
        frame = find(wanted, kind=kind)
        if frame:
            return frame
        time.sleep(1)
    return None


def tap(frame):
    x = float(frame.get("x", 0)) + float(frame.get("width", 0)) / 2
    y = float(frame.get("y", 0)) + float(frame.get("height", 0)) / 2
    result = run_axe("tap", "-x", str(x), "-y", str(y))
    if result is None or result.returncode != 0:
        fail("could not tap the login screen")
    time.sleep(0.5)


def clear_clipboard():
    try:
        subprocess.run(
            ["xcrun", "simctl", "pbcopy", UDID],
            input="", text=True, env=child_env(), capture_output=True, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def type_secret(value):
    # No value in argv: type.py gets it on stdin. The child does not inherit
    # RIDE_QA_EMAIL/RIDE_QA_PASSWORD.
    result = subprocess.run(
        [sys.executable, str(TYPE)],
        input=value, text=True, env=child_env(), capture_output=True, timeout=30,
    )
    if result.returncode != 0:
        fail("the simulator text helper failed")
    clear_clipboard()


def device_value(name):
    return os.environ.get(name, "")


def app_pid():
    result = subprocess.run(
        ["xcrun", "simctl", "spawn", UDID, "launchctl", "list"],
        env=child_env(), capture_output=True, text=True, timeout=15,
    )
    if result.returncode != 0:
        return ""
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0].isdigit() and APP_ID in parts[2]:
            return parts[0]
    return ""


def check_app():
    expected_udid = device_value("RIDE_QA_UDID")
    expected_container = device_value("RIDE_QA_APP_CONTAINER")
    expected_pid = device_value("RIDE_QA_APP_PID")
    if not expected_udid or not expected_container or not expected_pid:
        fail("prepare step did not record the simulator/app identity; authentication test not started")
    if UDID != expected_udid:
        fail("simulator UDID changed before authentication; authentication test not started")
    result = subprocess.run(
        ["xcrun", "simctl", "get_app_container", UDID, APP_ID, "data"],
        env=child_env(), capture_output=True, text=True, timeout=15,
    )
    if result.returncode != 0 or result.stdout.strip() != expected_container:
        fail("RIDE installation changed before authentication; authentication test not started")
    if app_pid() != expected_pid:
        fail("RIDE process changed before authentication; authentication test not started")


def http_json(url, headers, body=None, timeout=20):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    method = "POST" if body is not None else "GET"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def validate_qa_url(raw):
    """Return the canonical QA base URL or stop without sending credentials."""
    try:
        parsed = urllib.parse.urlsplit(raw)
    except ValueError:
        fail("QA Supabase URL is invalid; authentication test not started")
    if parsed.scheme != "https":
        fail("QA Supabase URL must use HTTPS; authentication test not started")
    if parsed.netloc != QA_HOST:
        fail("QA Supabase host is not the exact QA host; authentication test not started")
    if parsed.hostname != QA_HOST:
        fail("QA Supabase host is not the exact QA host; authentication test not started")
    try:
        if parsed.port is not None:
            fail("QA Supabase URL must not use a custom port; authentication test not started")
    except ValueError:
        fail("QA Supabase URL has an invalid port; authentication test not started")
    if parsed.username or parsed.password:
        fail("QA Supabase URL must not contain userinfo; authentication test not started")
    if parsed.path not in ("", "/"):
        fail("QA Supabase URL must not contain a path; authentication test not started")
    if parsed.query or parsed.fragment:
        fail("QA Supabase URL must not contain a query or fragment; authentication test not started")
    return "https://" + QA_HOST


def role_matches(role, account):
    if role not in ("passenger", "driver"):
        return False
    return str(account.get("user_type") or "").strip().casefold() == role


def fetch_account():
    """Return the QA account state from Supabase; never print credentials/tokens."""
    url = validate_qa_url(os.environ.get("RIDE_QA_SUPABASE_URL", ""))
    anon = os.environ.get("RIDE_QA_SUPABASE_ANON_KEY", "")
    if not anon:
        fail("QA Supabase anon key is missing; authentication test not started")

    try:
        session = http_json(
            url + "/auth/v1/token?grant_type=password",
            {"apikey": anon, "Content-Type": "application/json"},
            {"email": EMAIL, "password": PASSWORD},
        )
    except urllib.error.HTTPError:
        fail("QA Supabase rejected the credentials; authentication test stopped")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        fail("QA Supabase authentication is unavailable; authentication test stopped")

    if not isinstance(session, dict):
        fail("QA Supabase returned an invalid session; authentication test stopped")
    token = session.get("access_token")
    user = session.get("user") or {}
    user_id = user.get("id")
    if not token or not user_id:
        fail("QA Supabase did not return a session; authentication test stopped")

    headers = {"apikey": anon, "Authorization": "Bearer " + token}
    user_id = urllib.parse.quote(str(user_id))
    try:
        users = http_json(
            url + "/rest/v1/users?select=user_type,terms_accepted&id=eq." + user_id,
            headers,
        )
        drivers = http_json(
            url + "/rest/v1/drivers?select=status&user_id=eq." + user_id,
            headers,
        )
    except urllib.error.HTTPError:
        fail("QA account profile is not readable; authentication test stopped")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        fail("QA account status is unavailable; authentication test stopped")

    if not isinstance(users, list) or not users:
        fail("QA account profile was not found; authentication test stopped")
    row = users[0] if isinstance(users[0], dict) else {}
    driver_status = None
    if isinstance(drivers, list) and drivers and isinstance(drivers[0], dict):
        driver_status = drivers[0].get("status")
    return {
        "user_type": row.get("user_type"),
        "terms_accepted": bool(row.get("terms_accepted")),
        "driver_status": driver_status,
    }


def ui_state():
    current = labels()
    text = text_of(current)
    if "correo electrónico" in text and "contraseña" in text:
        return "login"
    permission_phrases = (
        "no permitir", "don't allow", "permitir una vez", "allow once",
        "permitir mientras", "allow while using", "permitir al usar",
    )
    if any(phrase in text for phrase in permission_phrases):
        return "permission"
    if "términos" in text or "condiciones" in text:
        return "terms"
    if "verificación" in text or "identidad" in text or "documento" in text:
        return "identity"
    if "cuenta suspendida" in text or "suspendida" in text:
        return "suspended"
    if "cuenta baneada" in text or "baneada" in text:
        return "banned"
    if "cuenta eliminada" in text or "eliminada" in text:
        return "deleted"
    if (
        "driveronlinetoggle" in text
        or "conectar" in text
        or "desconectar" in text
        or "en línea" in text
        or "desconectado" in text
    ):
        return "driver_home"
    if (
        "passengerrequesttripbutton" in text
        or "passengerdestinationbutton" in text
        or "¿a dónde vas?" in text
        or "solicitar viaje" in text
    ):
        return "passenger_home"
    return "unknown"


def dismiss_permission():
    for label in ("No permitir", "Don't Allow"):
        frame = find(label)
        if frame:
            tap(frame)
            return
    for label in ("Permitir", "Allow"):
        frame = find(label)
        if frame:
            tap(frame)
            return


def fill_login():
    email_frame = wait("Correo electrónico", kind="field") or find("Correo electrónico")
    if not email_frame:
        fail("email field not found; authentication test not started")
    tap(email_frame)
    type_secret(EMAIL)

    # Re-read the password frame after the keyboard/layout moves.
    password_frame = wait("Contraseña", kind="field") or find("Contraseña")
    if not password_frame:
        fail("password field not found; authentication test not started")
    tap(password_frame)
    type_secret(PASSWORD)

    submit = wait("Iniciar sesión", seconds=10, kind="button")
    if not submit:
        fail("login button not found; authentication test not started")
    tap(submit)

    deadline = time.time() + LOGIN_TIMEOUT
    while time.time() < deadline:
        state = ui_state()
        if state in POST_LOGIN_STATES:
            return state
        if state == "permission":
            dismiss_permission()
            time.sleep(1)
            continue
        if LOGIN_ERROR.casefold() in text_of(labels()):
            fail("the QA account was rejected; authentication test stopped")
        time.sleep(1)
    fail("no specific authenticated screen after login; session could not be verified; agent not started")


def login():
    deadline = time.time() + LOGIN_TIMEOUT
    while time.time() < deadline:
        state = ui_state()
        if state in POST_LOGIN_STATES:
            return state
        if state == "login":
            return fill_login()
        if state == "permission":
            dismiss_permission()
            time.sleep(1)
            continue
        # Intro or welcome: tap only navigation, never treat it as proof.
        tapped = False
        for label in ("Saltar", "Comenzar", "Siguiente"):
            frame = find(label)
            if frame:
                tap(frame)
                tapped = True
                break
        if not tapped:
            frame = find("Iniciar sesión", kind="button")
            if frame:
                tap(frame)
                tapped = True
        time.sleep(1)
    fail("login screen not found; authentication test not started")


def classify(role, account, state):
    """Return (authenticated, operational, role_state).

    user_type must match the requested role. terms_accepted is required for
    OPERATIONAL. Terms, permissions, onboarding and generic buttons are never
    operational proof.
    """
    if not role_matches(role, account):
        return False, False, "role_mismatch"
    if state in ("login", "unknown", "permission"):
        return False, False, "unverified"
    if state in ("suspended", "banned", "deleted"):
        return True, False, state
    terms = bool(account.get("terms_accepted"))
    if role == "passenger":
        if not terms:
            return True, False, "passenger_terms_required"
        if state == "passenger_home":
            return True, True, "passenger"
        if state == "terms":
            return True, False, "passenger_terms_required"
        if state == "identity":
            return True, False, "passenger_identity_verification"
        if state == "driver_home":
            return True, False, "passenger_role_mismatch"
        return True, False, "passenger_unexpected_screen"
    if role == "driver":
        driver_status = str(account.get("driver_status") or "").casefold()
        if driver_status == "pending":
            return True, False, "driver_pending"
        if driver_status in ("approved", "active"):
            if not terms:
                return True, False, "driver_terms_required"
            if state == "driver_home":
                return True, True, "driver"
            if state == "passenger_home":
                return True, False, "driver_mode_required"
            if state == "terms":
                return True, False, "driver_terms_required"
            if state == "identity":
                return True, False, "driver_identity_verification"
            return True, False, "driver_unexpected_screen"
        if driver_status in ("rejected", "blocked"):
            return True, False, "driver_" + driver_status
        if not driver_status:
            return True, False, "driver_profile_missing"
        return True, False, "driver_status_" + driver_status
    return False, False, "unknown_role"


def write_state(authenticated, operational, role_state):
    path = os.environ.get("GITHUB_ENV")
    if not path:
        fail("GITHUB_ENV is missing; cannot publish authentication state")
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("RIDE_QA_AUTHENTICATED=%d\n" % (1 if authenticated else 0))
        handle.write("RIDE_QA_OPERATIONAL=%d\n" % (1 if operational else 0))
        handle.write("RIDE_QA_ROLE_STATE=%s\n" % role_state)


def main():
    if not ROLE or not EMAIL or not PASSWORD or not UDID or not APP_ID:
        fail("RIDE_QA_ROLE, RIDE_QA_EMAIL, RIDE_QA_PASSWORD, UDID and APP_ID are required; authentication test not started")
    if ROLE not in ("passenger", "driver"):
        fail("unknown QA role; authentication test not started")

    check_app()
    account = fetch_account()
    if not role_matches(ROLE, account):
        fail("QA account user_type does not match the requested role; authentication test stopped")
    state = login()
    check_app()

    authenticated, operational, role_state = classify(ROLE, account, state)
    if not authenticated:
        fail("no specific authenticated session indicator; agent not started")
    write_state(authenticated, operational, role_state)
    clear_clipboard()
    print("RIDE QA authentication completed; state=%s; operational=%s." % (role_state, operational))


if __name__ == "__main__":
    main()
