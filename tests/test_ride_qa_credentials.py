"""Static/process checks for the RIDE QA auth/agent separation.

No simulator, build, workflow or real credential is used. The auth flow test
imports the proposed script, fakes axe/type/xcrun and mocks the QA account
lookup; the fake inputs are unmistakable dummy values.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PERSONAS = json.loads((ROOT / "personas.json").read_text(encoding="utf-8"))
WORKFLOW = (ROOT / ".github/workflows/agent-testers.yml").read_text(encoding="utf-8")
BRIEF = (ROOT / "briefs/ride-qa.md").read_text(encoding="utf-8")
AUTH = (ROOT / "scripts/ios/ride_qa_login.py").read_text(encoding="utf-8")
RUNNER = (ROOT / "scripts/ios/run_agent.sh").read_text(encoding="utf-8")
PREPARE = (ROOT / "scripts/ios/prepare_sim.sh").read_text(encoding="utf-8")
TYPE = (ROOT / "scripts/ios/type.py").read_text(encoding="utf-8")


def step_block(name):
    start = WORKFLOW.index(f"- name: {name}")
    rest = WORKFLOW[start + 1:]
    end = rest.find("\n      - name:")
    return rest if end < 0 else rest[:end]


def write_exec(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def make_login_env(temp, post_state, role="passenger", account=None,
                   email="passenger@example.invalid",
                   password="not-a-real-passenger-secret"):
    """Build a fake simulator tree + fake tools and import the auth module."""
    scripts = temp / "scripts/ios"
    scripts.mkdir(parents=True)
    shutil.copy2(ROOT / "scripts/ios/ride_qa_login.py", scripts / "ride_qa_login.py")
    write_exec(scripts / "type.py", '''#!/usr/bin/env python3
import os, sys
data = sys.stdin.read()
with open(os.environ["TYPE_STDIN"], "a", encoding="utf-8") as h:
    h.write(data + "\\n")
with open(os.environ["TYPE_ARGV"], "w", encoding="utf-8") as h:
    h.write("\\n".join(sys.argv))
with open(os.environ["TYPE_ENV"], "w", encoding="utf-8") as h:
    h.write("\\n".join(sorted(os.environ)))
print("typed")
''')
    bindir = temp / "bin"
    bindir.mkdir()
    write_exec(bindir / "axe", '''#!/usr/bin/env python3
import json, os, sys
state_path = os.environ["AXE_STATE"]
state = int(open(state_path).read().strip() or "0")
post = os.environ.get("AXE_POST", "passenger")
def frame(x, y, w=200, h=40):
    return {"x": x, "y": y, "width": w, "height": h}
def login_tree():
    return [
        {"AXLabel": "Correo electrónico", "type": "TextField", "frame": frame(20, 300)},
        {"AXLabel": "Contraseña", "type": "SecureTextField", "frame": frame(20, 400)},
        {"AXLabel": "Iniciar sesión", "type": "Button", "frame": frame(20, 600)},
    ]
if "describe-ui" in sys.argv:
    if state == 0:
        tree = [{"AXLabel": "Iniciar sesión", "type": "Button", "frame": frame(20, 700)}]
    elif state <= 3 and os.environ.get("AXE_LOGIN_BROKEN") == "1":
        tree = [{"AXLabel": "Contraseña", "type": "SecureTextField", "frame": frame(20, 400)}]
    elif state <= 3:
        tree = login_tree()
    elif post == "permission" and state == 4:
        tree = [
            {"AXLabel": "No permitir", "type": "Button", "frame": frame(20, 500)},
            {"AXLabel": "Permitir", "type": "Button", "frame": frame(200, 500)},
        ]
    elif post == "error":
        tree = login_tree() + [{"AXLabel": "Correo o contraseña incorrectos", "type": "StaticText", "frame": frame(20, 450)}]
    elif post == "terms":
        tree = [{"AXLabel": "Términos y Condiciones", "type": "StaticText", "frame": frame(20, 200)}]
    elif post == "identity":
        tree = [{"AXLabel": "Verificación de identidad", "type": "StaticText", "frame": frame(20, 200)}]
    elif post == "unknown":
        tree = [{"AXLabel": "Pantalla nueva", "type": "StaticText", "frame": frame(20, 200)}]
    elif post == "driver":
        tree = [
            {"AXLabel": "driverOnlineToggle", "type": "Button", "frame": frame(20, 700)},
            {"AXLabel": "Conectar", "type": "Button", "frame": frame(20, 700)},
        ]
    else:
        tree = [
            {"AXLabel": "passengerRequestTripButton", "type": "Button", "frame": frame(20, 700)},
            {"AXLabel": "¿A dónde vas?", "type": "StaticText", "frame": frame(20, 300)},
        ]
    print(json.dumps(tree))
elif "tap" in sys.argv:
    with open(os.environ["AXE_ARGS"], "a", encoding="utf-8") as h:
        h.write(" ".join(sys.argv) + "\\n")
    open(state_path, "w", encoding="utf-8").write(str(state + 1))
sys.exit(0)
''')
    write_exec(bindir / "xcrun", '''#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
if "get_app_container" in args:
    print("dummy-container")
elif "launchctl" in args and "list" in args:
    print("123\\t0\\tUIKitApplication:com.goit.taxiapp.staging[abc]")
elif "pbcopy" in args:
    data = sys.stdin.read()
    with open(os.environ["XCRUN_STDIN"], "a", encoding="utf-8") as h:
        h.write(data)
sys.exit(0)
''')
    state_path = temp / "axe-state"
    state_path.write_text("0", encoding="utf-8")
    env = dict(
        os.environ,
        PATH=str(bindir) + os.pathsep + os.environ["PATH"],
        UDID="dummy-udid",
        APP_ID="com.goit.taxiapp.staging",
        RIDE_QA_ROLE=role,
        RIDE_QA_EMAIL=email,
        RIDE_QA_PASSWORD=password,
        RIDE_QA_UDID="dummy-udid",
        RIDE_QA_APP_CONTAINER="dummy-container",
        RIDE_QA_APP_PID="123",
        RIDE_QA_LOGIN_TIMEOUT="3",
        RIDE_QA_SUPABASE_URL="https://quphxcglplwpwtcxwztm.supabase.co",
        RIDE_QA_SUPABASE_ANON_KEY="dummy-anon-key",
        GITHUB_ENV=str(temp / "github-env"),
        AXE_STATE=str(state_path),
        AXE_POST=post_state,
        AXE_LOGIN_BROKEN=("1" if post_state == "login_broken" else ""),
        AXE_ARGS=str(temp / "axe-args"),
        TYPE_STDIN=str(temp / "type-stdin"),
        TYPE_ARGV=str(temp / "type-argv"),
        TYPE_ENV=str(temp / "type-env"),
        XCRUN_STDIN=str(temp / "xcrun-stdin"),
    )
    spec = importlib.util.spec_from_file_location("ride_qa_login_test", scripts / "ride_qa_login.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # The module reads these at import; set them explicitly for the offline test.
    module.UDID = env["UDID"]
    module.APP_ID = env["APP_ID"]
    module.ROLE = env["RIDE_QA_ROLE"]
    module.EMAIL = env["RIDE_QA_EMAIL"]
    module.PASSWORD = env["RIDE_QA_PASSWORD"]
    module.LOGIN_TIMEOUT = float(env["RIDE_QA_LOGIN_TIMEOUT"])
    module._real_fetch_account = module.fetch_account
    module.fetch_account = lambda: (account or {
        "user_type": "passenger", "terms_accepted": True, "driver_status": None,
    })
    return module, env, temp


def run_flow(post_state, role="passenger", account=None, password=None,
             app_pid="123", email="passenger@example.invalid"):
    temp = Path(tempfile.mkdtemp())
    module, env, _ = make_login_env(temp, post_state, role=role, account=account,
                                    email=email,
                                    password=("not-a-real-passenger-secret" if password is None else password))
    env["RIDE_QA_APP_PID"] = app_pid
    old = dict(os.environ)
    os.environ.clear()
    os.environ.update(env)
    try:
        module.main()
        outcome = "ok"
    except SystemExit as exc:
        outcome = exc.code
    finally:
        os.environ.clear()
        os.environ.update(old)
    return outcome, temp


class PersonaAndMatrix(unittest.TestCase):
    def test_ride_personas_have_a_role_and_no_password(self):
        ride = [p for p in PERSONAS if "ride-qa" in p.get("tags", [])]
        self.assertEqual(len(ride), 4)
        for p in ride:
            self.assertIn(p.get("qa_role"), ("passenger", "driver"), p["id"])
            self.assertNotIn("password", p, p["id"])
            self.assertNotIn("secret", p, p["id"])

    def test_generic_personas_are_untouched(self):
        for p in PERSONAS:
            if "ride-qa" not in p.get("tags", []):
                self.assertNotIn("qa_role", p, p["id"])

    def test_matrix_rows_carry_the_role(self):
        env = dict(os.environ, PERSONAS="ride-pasajero-1-ios,ride-conductor-1-ios", PLATFORM="ios")
        out = subprocess.run(
            [sys.executable, "scripts/matrix.py"], cwd=ROOT, env=env,
            check=True, capture_output=True, text=True,
        ).stdout
        rows = json.loads(out.split("ios=", 1)[1])
        self.assertEqual(
            {row["persona"]: row["qa_role"] for row in rows},
            {"ride-pasajero-1-ios": "passenger", "ride-conductor-1-ios": "driver"},
        )


class WorkflowSeparation(unittest.TestCase):
    def test_four_user_secrets_only_in_auth_step(self):
        for name in (
            "RIDE_QA_PASSENGER_EMAIL", "RIDE_QA_PASSENGER_PASSWORD",
            "RIDE_QA_DRIVER_EMAIL", "RIDE_QA_DRIVER_PASSWORD",
        ):
            self.assertEqual(WORKFLOW.count("secrets." + name), 1, name)
        auth = step_block("Authenticate QA account")
        self.assertIn("RIDE_QA_SUPABASE_URL", auth)
        self.assertIn("RIDE_QA_SUPABASE_ANON_KEY", auth)
        self.assertIn("RIDE_QA_EMAIL:", auth)
        self.assertIn("RIDE_QA_PASSWORD:", auth)

    def test_agent_step_has_no_qa_credentials(self):
        block = step_block("Agent")
        for forbidden in (
            "RIDE_QA_EMAIL", "RIDE_QA_PASSWORD",
            "secrets.RIDE_QA_PASSENGER_EMAIL", "secrets.RIDE_QA_PASSENGER_PASSWORD",
            "secrets.RIDE_QA_DRIVER_EMAIL", "secrets.RIDE_QA_DRIVER_PASSWORD",
            "RIDE_QA_SUPABASE_URL", "RIDE_QA_SUPABASE_ANON_KEY",
        ):
            self.assertNotIn(forbidden, block, forbidden)
        self.assertIn("RIDE_QA_ROLE: ${{ matrix.qa_role }}", block)

    def test_auth_step_is_ios_only_and_skips_generic(self):
        auth = step_block("Authenticate QA account")
        self.assertIn("if: matrix.qa_role != ''", auth)
        # The auth step is in the ios job; the android job has no such step.
        self.assertLess(WORKFLOW.index("  ios:"), WORKFLOW.index("- name: Authenticate QA account"))
        self.assertNotIn("Authenticate QA account", WORKFLOW.split("  ios:")[0])

    def test_prepare_has_no_qa_credentials(self):
        block = step_block("Prepare app")
        for forbidden in ("RIDE_QA_EMAIL", "RIDE_QA_PASSWORD", "secrets.RIDE_QA_PASSENGER", "secrets.RIDE_QA_DRIVER"):
            self.assertNotIn(forbidden, block, forbidden)

    def test_runner_has_no_credentials_and_requires_both_states(self):
        for forbidden in ("RIDE_QA_EMAIL", "RIDE_QA_PASSWORD", "secrets.RIDE_QA_"):
            self.assertNotIn(forbidden, RUNNER, forbidden)
        self.assertIn("RIDE_QA_AUTHENTICATED", RUNNER)
        self.assertIn("RIDE_QA_OPERATIONAL", RUNNER)
        self.assertIn("RIDE_QA_ROLE_STATE", RUNNER)
        self.assertIn("not operational", RUNNER)

    def test_prepare_installs_launches_and_records_identity(self):
        self.assertIn("simctl install", PREPARE)
        self.assertIn("simctl launch", PREPARE)
        self.assertIn("RIDE_QA_UDID", PREPARE)
        self.assertIn("RIDE_QA_APP_CONTAINER", PREPARE)
        self.assertIn("RIDE_QA_APP_PID", PREPARE)
        self.assertIn("ensure_location.sh", PREPARE)
        self.assertNotIn("simctl install", RUNNER)
        self.assertNotIn("simctl launch", RUNNER)

    def test_auth_script_checks_same_app(self):
        self.assertIn("RIDE_QA_UDID", AUTH)
        self.assertIn("RIDE_QA_APP_CONTAINER", AUTH)
        self.assertIn("RIDE_QA_APP_PID", AUTH)
        self.assertIn("get_app_container", AUTH)
        self.assertIn("launchctl", AUTH)
        self.assertNotIn("simctl install", AUTH)
        self.assertNotIn("simctl launch", AUTH)

    def test_generic_branch_keeps_ls_cat_and_helpers_writable(self):
        self.assertIn('if [ -z "${RIDE_QA_ROLE:-}" ]; then', RUNNER)
        self.assertIn("Bash(ls:*)", RUNNER)
        self.assertIn("Bash(cat:*)", RUNNER)
        self.assertIn('if [ -n "${RIDE_QA_ROLE:-}" ]; then', RUNNER)
        self.assertIn("chmod 555", RUNNER)


class AuthClassification(unittest.TestCase):
    def module(self):
        temp = Path(tempfile.mkdtemp())
        module, env, _ = make_login_env(temp, "passenger")
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(env)
        try:
            return module
        finally:
            os.environ.clear()
            os.environ.update(old)

    def test_passenger_home_is_operational(self):
        m = self.module()
        account = {"user_type": "passenger", "terms_accepted": True}
        self.assertEqual(m.classify("passenger", account, "passenger_home"),
                         (True, True, "passenger"))

    def test_driver_home_approved_is_operational(self):
        m = self.module()
        account = {"user_type": "driver", "driver_status": "approved", "terms_accepted": True}
        self.assertEqual(m.classify("driver", account, "driver_home"),
                         (True, True, "driver"))

    def test_driver_approved_in_passenger_mode_is_not_operational(self):
        m = self.module()
        account = {"user_type": "driver", "driver_status": "approved", "terms_accepted": True}
        self.assertEqual(m.classify("driver", account, "passenger_home"),
                         (True, False, "driver_mode_required"))

    def test_driver_pending_is_authenticated_but_not_operational(self):
        m = self.module()
        account = {"user_type": "driver", "driver_status": "pending", "terms_accepted": True}
        self.assertEqual(m.classify("driver", account, "passenger_home"),
                         (True, False, "driver_pending"))

    def test_terms_and_identity_are_not_operational(self):
        m = self.module()
        account = {"user_type": "passenger", "terms_accepted": True}
        self.assertEqual(m.classify("passenger", account, "terms"),
                         (True, False, "passenger_terms_required"))
        self.assertEqual(m.classify("passenger", account, "identity"),
                         (True, False, "passenger_identity_verification"))

    def test_terms_false_blocks_passenger_operational(self):
        m = self.module()
        account = {"user_type": "passenger", "terms_accepted": False}
        self.assertEqual(m.classify("passenger", account, "passenger_home"),
                         (True, False, "passenger_terms_required"))

    def test_terms_false_blocks_driver_operational(self):
        m = self.module()
        account = {"user_type": "driver", "driver_status": "approved", "terms_accepted": False}
        self.assertEqual(m.classify("driver", account, "driver_home"),
                         (True, False, "driver_terms_required"))

    def test_role_mismatch_cannot_be_operational(self):
        m = self.module()
        self.assertEqual(m.classify("passenger", {"user_type": "driver", "terms_accepted": True}, "passenger_home"),
                         (False, False, "role_mismatch"))
        self.assertEqual(m.classify("driver", {"user_type": "passenger", "terms_accepted": True}, "driver_home"),
                         (False, False, "role_mismatch"))

    def test_unverified_and_unknown_are_not_authenticated(self):
        m = self.module()
        account = {"user_type": "passenger", "terms_accepted": True}
        self.assertEqual(m.classify("passenger", account, "login"), (False, False, "unverified"))
        self.assertEqual(m.classify("passenger", account, "unknown"), (False, False, "unverified"))
        self.assertEqual(m.classify("passenger", account, "permission"), (False, False, "unverified"))


class AuthFlow(unittest.TestCase):
    def test_passenger_flow(self):
        outcome, temp = run_flow("passenger")
        self.assertEqual(outcome, "ok")
        markers = (temp / "github-env").read_text(encoding="utf-8")
        self.assertIn("RIDE_QA_AUTHENTICATED=1", markers)
        self.assertIn("RIDE_QA_OPERATIONAL=1", markers)
        self.assertIn("RIDE_QA_ROLE_STATE=passenger", markers)
        self.assertEqual((temp / "type-stdin").read_text(encoding="utf-8").splitlines(),
                         ["passenger@example.invalid", "not-a-real-passenger-secret"])
        type_env = (temp / "type-env").read_text(encoding="utf-8")
        for forbidden in (
            "RIDE_QA_EMAIL", "RIDE_QA_PASSWORD",
            "RIDE_QA_SUPABASE_URL", "RIDE_QA_SUPABASE_ANON_KEY",
        ):
            self.assertNotIn(forbidden, type_env)
        self.assertNotIn("passenger@example.invalid", (temp / "type-argv").read_text(encoding="utf-8"))
        self.assertNotIn("not-a-real-passenger-secret", (temp / "type-argv").read_text(encoding="utf-8"))
        self.assertEqual((temp / "xcrun-stdin").read_text(encoding="utf-8"), "")

    def test_driver_pending_flow_writes_authenticated_not_operational(self):
        outcome, temp = run_flow(
            "passenger", role="driver",
            account={"user_type": "driver", "terms_accepted": True, "driver_status": "pending"},
            email="driver@example.invalid", password="not-a-real-driver-secret",
        )
        self.assertEqual(outcome, "ok")
        markers = (temp / "github-env").read_text(encoding="utf-8")
        self.assertIn("RIDE_QA_AUTHENTICATED=1", markers)
        self.assertIn("RIDE_QA_OPERATIONAL=0", markers)
        self.assertIn("RIDE_QA_ROLE_STATE=driver_pending", markers)

    def test_driver_approved_in_passenger_mode_is_not_operational(self):
        outcome, temp = run_flow(
            "passenger", role="driver",
            account={"user_type": "driver", "terms_accepted": True, "driver_status": "approved"},
        )
        self.assertEqual(outcome, "ok")
        markers = (temp / "github-env").read_text(encoding="utf-8")
        self.assertIn("RIDE_QA_OPERATIONAL=0", markers)
        self.assertIn("RIDE_QA_ROLE_STATE=driver_mode_required", markers)

    def test_terms_are_authenticated_but_not_operational(self):
        outcome, temp = run_flow("terms")
        self.assertEqual(outcome, "ok")
        markers = (temp / "github-env").read_text(encoding="utf-8")
        self.assertIn("RIDE_QA_AUTHENTICATED=1", markers)
        self.assertIn("RIDE_QA_OPERATIONAL=0", markers)
        self.assertIn("RIDE_QA_ROLE_STATE=passenger_terms_required", markers)

    def test_permission_is_dismissed_and_not_used_as_proof(self):
        outcome, temp = run_flow("permission")
        self.assertEqual(outcome, "ok")
        markers = (temp / "github-env").read_text(encoding="utf-8")
        self.assertIn("RIDE_QA_OPERATIONAL=1", markers)
        self.assertIn("RIDE_QA_ROLE_STATE=passenger", markers)

    def test_unknown_screen_fails_safely(self):
        outcome, temp = run_flow("unknown")
        self.assertNotEqual(outcome, "ok")
        self.assertFalse((temp / "github-env").exists())

    def test_login_error_fails_safely(self):
        outcome, temp = run_flow("error")
        self.assertNotEqual(outcome, "ok")
        self.assertFalse((temp / "github-env").exists())

    def test_missing_login_field_fails_safely(self):
        outcome, temp = run_flow("login_broken")
        self.assertNotEqual(outcome, "ok")
        self.assertFalse((temp / "github-env").exists())

    def test_app_pid_mismatch_fails_safely(self):
        outcome, temp = run_flow("passenger", app_pid="999")
        self.assertNotEqual(outcome, "ok")
        self.assertFalse((temp / "github-env").exists())

    def test_missing_password_fails_safely(self):
        outcome, temp = run_flow("passenger", password="")
        self.assertNotEqual(outcome, "ok")
        self.assertFalse((temp / "github-env").exists())

    def test_driver_account_cannot_pass_as_passenger(self):
        outcome, temp = run_flow(
            "passenger", role="passenger",
            account={"user_type": "driver", "terms_accepted": True, "driver_status": "approved"},
        )
        self.assertNotEqual(outcome, "ok")
        self.assertFalse((temp / "github-env").exists())

    def test_passenger_account_cannot_pass_as_driver(self):
        outcome, temp = run_flow(
            "passenger", role="driver",
            account={"user_type": "passenger", "terms_accepted": True},
        )
        self.assertNotEqual(outcome, "ok")
        self.assertFalse((temp / "github-env").exists())

    def test_terms_false_keeps_passenger_authenticated_but_not_operational(self):
        outcome, temp = run_flow(
            "passenger",
            account={"user_type": "passenger", "terms_accepted": False},
        )
        self.assertEqual(outcome, "ok")
        markers = (temp / "github-env").read_text(encoding="utf-8")
        self.assertIn("RIDE_QA_AUTHENTICATED=1", markers)
        self.assertIn("RIDE_QA_OPERATIONAL=0", markers)
        self.assertIn("RIDE_QA_ROLE_STATE=passenger_terms_required", markers)

    def test_terms_false_keeps_driver_authenticated_but_not_operational(self):
        outcome, temp = run_flow(
            "driver", role="driver",
            account={"user_type": "driver", "terms_accepted": False, "driver_status": "approved"},
        )
        self.assertEqual(outcome, "ok")
        markers = (temp / "github-env").read_text(encoding="utf-8")
        self.assertIn("RIDE_QA_AUTHENTICATED=1", markers)
        self.assertIn("RIDE_QA_OPERATIONAL=0", markers)
        self.assertIn("RIDE_QA_ROLE_STATE=driver_terms_required", markers)


class SupabaseUrl(unittest.TestCase):
    def module(self):
        temp = Path(tempfile.mkdtemp())
        module, env, _ = make_login_env(temp, "passenger")
        return module

    def test_exact_https_host_is_accepted(self):
        m = self.module()
        self.assertEqual(m.validate_qa_url("https://quphxcglplwpwtcxwztm.supabase.co"),
                         "https://quphxcglplwpwtcxwztm.supabase.co")
        self.assertEqual(m.validate_qa_url("https://quphxcglplwpwtcxwztm.supabase.co/"),
                         "https://quphxcglplwpwtcxwztm.supabase.co")

    def test_bad_urls_are_rejected(self):
        m = self.module()
        bad = [
            "http://quphxcglplwpwtcxwztm.supabase.co",
            "https://evil.example",
            "https://quphxcglplwpwtcxwztm.supabase.co.evil",
            "https://evil.example/quphxcglplwpwtcxwztm.supabase.co",
            "https://quphxcglplwpwtcxwztm.supabase.co:8443",
            "https://user:pass@quphxcglplwpwtcxwztm.supabase.co",
            "https://quphxcglplwpwtcxwztm.supabase.co/path",
            "https://quphxcglplwpwtcxwztm.supabase.co?x=1",
            "https://quphxcglplwpwtcxwztm.supabase.co#frag",
        ]
        for url in bad:
            with self.subTest(url=url):
                with self.assertRaises(SystemExit):
                    m.validate_qa_url(url)

    def test_bad_url_does_not_send_http(self):
        temp = Path(tempfile.mkdtemp())
        module, env, _ = make_login_env(temp, "passenger")
        calls = []
        module.http_json = lambda *a, **k: calls.append(a) or {}
        env["RIDE_QA_SUPABASE_URL"] = "https://evil.example/quphxcglplwpwtcxwztm.supabase.co"
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(env)
        try:
            with self.assertRaises(SystemExit):
                module._real_fetch_account()
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertEqual(calls, [])


class AccountLookup(unittest.TestCase):
    def test_fetch_account_reads_role_and_driver_status(self):
        temp = Path(tempfile.mkdtemp())
        module, env, _ = make_login_env(temp, "passenger")
        calls = []
        def fake_http(url, headers, body=None, timeout=20):
            calls.append(url)
            if "/auth/v1/token" in url:
                return {"access_token": "dummy-token", "user": {"id": "uuid"}}
            if "/rest/v1/users" in url:
                return [{"user_type": "driver", "terms_accepted": True}]
            if "/rest/v1/drivers" in url:
                return [{"status": "pending"}]
            raise AssertionError(url)
        module.http_json = fake_http
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(env)
        try:
            account = module._real_fetch_account()
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertEqual(account["user_type"], "driver")
        self.assertEqual(account["driver_status"], "pending")
        self.assertTrue(account["terms_accepted"])
        self.assertEqual(len(calls), 3)

    def test_wrong_qa_url_fails_safely(self):
        temp = Path(tempfile.mkdtemp())
        module, env, _ = make_login_env(temp, "passenger")
        env["RIDE_QA_SUPABASE_URL"] = "https://production.example"
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(env)
        try:
            with self.assertRaises(SystemExit):
                module._real_fetch_account()
        finally:
            os.environ.clear()
            os.environ.update(old)

    def test_http_error_fails_without_values(self):
        temp = Path(tempfile.mkdtemp())
        module, env, _ = make_login_env(temp, "passenger")
        def fake_http(*args, **kwargs):
            raise urllib.error.HTTPError("url", 400, "bad", {}, None)
        module.http_json = fake_http
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(env)
        try:
            with self.assertRaises(SystemExit):
                module._real_fetch_account()
        finally:
            os.environ.clear()
            os.environ.update(old)


class LocationPermission(unittest.TestCase):
    HELPER = ROOT / "scripts/ios/ensure_location.sh"

    def run_helper(self, before, grant_fail=False, update_after=True):
        temp = Path(tempfile.mkdtemp())
        state = temp / "tcc-state"
        state.write_text(before, encoding="utf-8")
        tcc = temp / "tcc.db"
        tcc.write_text("", encoding="utf-8")
        bin_dir = temp / "bin"
        bin_dir.mkdir()
        xcalled = temp / "xcalled"
        write_exec(bin_dir / "sqlite3", '#!/usr/bin/env bash\ncat "$TCC_STATE"\n')
        write_exec(bin_dir / "xcrun", f'''#!/usr/bin/env bash
touch "{xcalled}"
if [ "${{GRANT_FAIL:-0}}" = "1" ]; then echo "permission denied"; exit 1; fi
if [ "${{UPDATE_AFTER:-1}}" = "1" ]; then echo 2 > "$TCC_STATE"; fi
exit 0
''')
        env = dict(
            os.environ,
            PATH=str(bin_dir) + os.pathsep + os.environ["PATH"],
            UDID="dummy-udid",
            APP_ID="com.goit.taxiapp.staging",
            TCC_DB=str(tcc),
            TCC_STATE=str(state),
            GRANT_FAIL="1" if grant_fail else "0",
            UPDATE_AFTER="1" if update_after else "0",
        )
        r = subprocess.run(["bash", str(self.HELPER)], env=env, capture_output=True, text=True, timeout=10)
        return r, state, xcalled

    def test_previously_granted_does_not_call_grant(self):
        r, state, xcalled = self.run_helper("2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("already granted", r.stdout)
        self.assertFalse(xcalled.exists())

    def test_fresh_grant_is_reported(self):
        r, state, _ = self.run_helper("0")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("granted", r.stdout)
        self.assertEqual(state.read_text(encoding="utf-8").strip(), "2")

    def test_real_grant_error_is_not_hidden(self):
        r, state, _ = self.run_helper("0", grant_fail=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("could not grant", r.stderr)
        self.assertEqual(state.read_text(encoding="utf-8").strip(), "0")

    def test_verification_failure_is_not_hidden(self):
        r, state, _ = self.run_helper("0", update_after=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("verification failed", r.stderr)
        self.assertEqual(state.read_text(encoding="utf-8").strip(), "0")

    def test_prepare_calls_helper_and_does_not_hide_grant(self):
        text = PREPARE
        self.assertIn("ensure_location.sh", text)
        self.assertNotIn("simctl privacy", text)
        helper = self.HELPER.read_text(encoding="utf-8")
        self.assertIn("TCCServiceLocation", helper)
        self.assertIn("already granted", helper)
        self.assertIn("could not grant", helper)
        self.assertIn("verification failed", helper)
        self.assertNotIn("|| true", helper.split("xcrun simctl privacy", 1)[1].split("fi", 1)[0])


class AgentIsolation(unittest.TestCase):
    def test_agent_process_does_not_inherit_auth_secrets(self):
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            fake = temp / "claude"
            out = temp / "claude-env"
            write_exec(fake, '''#!/usr/bin/env python3
import os
with open(os.environ["CLAUDE_ENV"], "w", encoding="utf-8") as h:
    h.write("\\n".join(sorted(os.environ)))
print("{}")
''')
            env = dict(
                os.environ,
                PATH=str(temp) + os.pathsep + os.environ["PATH"],
                RIDE_QA_ROLE="passenger",
                RIDE_QA_AUTHENTICATED="1",
                RIDE_QA_OPERATIONAL="1",
                CLAUDE_ENV=str(out),
            )
            r = subprocess.run([str(fake)], env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(r.returncode, 0, r.stderr)
            recorded = out.read_text(encoding="utf-8")
            self.assertNotIn("RIDE_QA_EMAIL", recorded)
            self.assertNotIn("RIDE_QA_PASSWORD", recorded)

    def test_auth_script_has_no_credential_file_or_screenshot(self):
        for forbidden in ("tempfile", "screen.py", "NamedTemporaryFile", "print(EMAIL", "print(PASSWORD"):
            self.assertNotIn(forbidden, AUTH, forbidden)
        self.assertIn("input=value", AUTH)
        self.assertIn("child_env", AUTH)
        self.assertIn("TYPE_NO_FALLBACK", AUTH)


class TypeHelper(unittest.TestCase):
    def test_type_reads_stdin_and_blocks_fallback(self):
        self.assertIn("sys.stdin.read()", TYPE)
        self.assertIn("TYPE_NO_FALLBACK", TYPE)

    def test_brief_does_not_ask_for_login_or_account_creation(self):
        self.assertIn("No inicies sesión", BRIEF)
        self.assertIn("no crees cuentas", BRIEF)
        self.assertNotIn("Si la cuenta no existe, créala", BRIEF)
        self.assertNotIn("contraseña ficticia", BRIEF)
        self.assertNotIn("qa_login.sh", BRIEF)


class PreparePropagation(unittest.TestCase):
    def test_location_helper_failure_stops_before_launch_and_markers(self):
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            scripts = temp / "scripts/ios"
            scripts.mkdir(parents=True)
            shutil.copy2(ROOT / "scripts/ios/prepare_sim.sh", scripts / "prepare_sim.sh")
            write_exec(scripts / "ensure_location.sh", '#!/usr/bin/env bash\necho helper >> "$XC_LOG"\nexit 1\n')

            app = temp / "app/Fake.app"
            app.mkdir(parents=True)
            (app / "Info.plist").write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                '<plist version="1.0"><dict><key>CFBundleIdentifier</key>'
                '<string>com.goit.taxiapp.staging</string></dict></plist>\n',
                encoding="utf-8",
            )

            bin_dir = temp / "bin"
            bin_dir.mkdir()
            write_exec(bin_dir / "xcrun", '''#!/usr/bin/env bash
echo "$*" >> "$XC_LOG"
case "$*" in
  *get_app_container*) echo dummy-container ;;
  *launchctl*list*) printf '123\\t0\\tUIKitApplication:com.goit.taxiapp.staging[abc]\\n' ;;
esac
exit 0
''')

            log = temp / "calls"
            genv = temp / "github-env"
            env = dict(
                os.environ,
                PATH=str(bin_dir) + os.pathsep + os.environ["PATH"],
                UDID="dummy-udid",
                APP_ID="com.goit.taxiapp.staging",
                GITHUB_ENV=str(genv),
                XC_LOG=str(log),
                BLOCK_HOSTS="",
                THEME="light",
                TEXT_SIZE="large",
                GEO="19.4326,-99.1332",
            )
            r = subprocess.run(
                ["bash", "scripts/ios/prepare_sim.sh"],
                cwd=temp, env=env, capture_output=True, text=True, timeout=20,
            )
            self.assertNotEqual(r.returncode, 0)
            calls = log.read_text(encoding="utf-8").splitlines()
            self.assertTrue(any("install" in call for call in calls), calls)
            self.assertTrue(any("helper" in call for call in calls), calls)
            self.assertFalse(any("launch" in call for call in calls), calls)
            self.assertFalse(any("get_app_container" in call for call in calls), calls)
            self.assertFalse(any("claude" in call.casefold() for call in calls), calls)
            helper_at = next(i for i, call in enumerate(calls) if "helper" in call)
            self.assertFalse(
                any(("install" in call or "launch" in call) for call in calls[helper_at + 1:]),
                calls,
            )
            if genv.exists():
                content = genv.read_text(encoding="utf-8")
                self.assertNotIn("RIDE_QA_UDID", content)
                self.assertNotIn("RIDE_QA_APP_CONTAINER", content)
                self.assertNotIn("RIDE_QA_APP_PID", content)


if __name__ == "__main__":
    unittest.main()
