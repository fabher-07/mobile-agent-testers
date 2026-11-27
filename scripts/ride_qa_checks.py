#!/usr/bin/env python3
"""Checks shared by the RIDE QA workflow.

Read-only: reads environment-provided values from stdin or files, never prints
secret values. Exit codes are the contract: 0 passes, anything else fails.
"""
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile

QA_REF = "quphxcglplwpwtcxwztm"
# SHA-256 of the DER SubjectPublicKeyInfo of the authorized QA results key.
# Change it only through an authorized key rotation.
RESULTS_KEY_SHA256 = "22554b9bc4e2504a0d93250fdf61417f7b53b35a5904823b998f0a982724142a"

SUPABASE_URL_RE = re.compile(rb"https://([a-z0-9]{20})\.supabase\.co")
JWT_RE = re.compile(rb"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")
SKIP_SUFFIXES = (
    ".so", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ttf", ".otf",
    ".woff", ".woff2", ".mp4", ".zip", ".jar", ".keystore", ".jks",
)
MAX_FILE_BYTES = 100 * 1024 * 1024


def fail(message):
    print("::error::" + message)
    return 1


def read_stdin_or_file(argument):
    if argument == "-":
        return sys.stdin.read()
    with open(argument, "r", encoding="utf-8") as handle:
        return handle.read()


def decode_jwt_claims(token):
    """Return the payload claims of a JWT, or None if it is not decodable."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
    except Exception:
        return None
    return claims if isinstance(claims, dict) else None


def jwt_ref_command(argument):
    token = read_stdin_or_file(argument).strip()
    if not token:
        return fail("anon key is empty")
    claims = decode_jwt_claims(token)
    if claims is None:
        return fail("anon key is not a decodable JWT")
    if claims.get("ref") != QA_REF:
        return fail("anon key JWT ref is not the QA project")
    print("QA anon key JWT ref OK")
    return 0


def google_services_command(argument):
    text = read_stdin_or_file(argument)
    try:
        data = json.loads(text)
    except Exception:
        return fail("RIDE_QA_GOOGLE_SERVICES_JSON is not valid JSON")
    packages = set()
    for client in data.get("client", []):
        package = (
            client.get("client_info", {})
            .get("android_client_info", {})
            .get("package_name")
        )
        if package:
            packages.add(package)
    if "com.goit.taxiapp.staging" not in packages:
        return fail(
            "RIDE_QA_GOOGLE_SERVICES_JSON has no client for com.goit.taxiapp.staging"
        )
    print("Firebase staging client present for com.goit.taxiapp.staging")
    return 0


def fingerprint_command(path):
    try:
        der = subprocess.check_output(
            ["openssl", "pkey", "-pubin", "-in", path, "-outform", "DER"],
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        return fail("cannot read results_public.pem as a public key")
    actual = hashlib.sha256(der).hexdigest()
    if actual != RESULTS_KEY_SHA256:
        return fail("results_public.pem is not the authorized QA results key")
    print("results_public.pem matches the authorized QA results key")
    return 0


def jwt_project_refs(data):
    refs = set()
    for token in JWT_RE.findall(data):
        claims = decode_jwt_claims(token.decode("ascii", "ignore"))
        if claims is None:
            continue
        ref = claims.get("ref")
        if isinstance(ref, str):
            refs.add(ref)
    return refs


def inspect_blob(data, source, refs, bad_jwts):
    refs.update(ref.decode("ascii") for ref in SUPABASE_URL_RE.findall(data))
    for ref in jwt_project_refs(data):
        if ref != QA_REF:
            bad_jwts.add((source, ref))


def finish_scan(refs, bad_jwts, label):
    bad_refs = refs - {QA_REF}
    if bad_jwts:
        for source, ref in sorted(bad_jwts):
            print(
                "::error::non-QA JWT for project {0} in {1}".format(ref, source)
            )
        return 1
    if bad_refs:
        print(
            "::error::non-QA Supabase project refs in {0}: {1}".format(
                label, ", ".join(sorted(bad_refs))
            )
        )
        return 1
    if QA_REF not in refs:
        return fail("QA Supabase URL not found in " + label)
    print("Supabase config in {0} references only the QA project".format(label))
    return 0


def scan_apk(path):
    refs, bad_jwts, read = set(), set(), 0
    try:
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                if name.endswith(SKIP_SUFFIXES):
                    continue
                info = archive.getinfo(name)
                if info.file_size > MAX_FILE_BYTES:
                    continue
                try:
                    data = archive.read(name)
                except Exception:
                    continue
                read += 1
                inspect_blob(data, name, refs, bad_jwts)
    except zipfile.BadZipFile:
        return fail("APK is not a readable zip file")
    return finish_scan(refs, bad_jwts, "APK ({0} entries)".format(read))


def scan_app(path):
    refs, bad_jwts, read = set(), set(), 0
    if not os.path.isdir(path):
        return fail("app path is not a directory")
    for root, _, files in os.walk(path):
        for name in files:
            full = os.path.join(root, name)
            if name.endswith(SKIP_SUFFIXES):
                continue
            try:
                if os.path.getsize(full) > MAX_FILE_BYTES:
                    continue
                with open(full, "rb") as handle:
                    data = handle.read()
            except Exception:
                continue
            read += 1
            inspect_blob(data, os.path.relpath(full, path), refs, bad_jwts)
    return finish_scan(refs, bad_jwts, "app ({0} files)".format(read))


def main(argv):
    if len(argv) < 2:
        return fail(
            "usage: ride_qa_checks.py <jwt-ref|google-services|fingerprint> ..."
        )
    command = argv[1]
    if command == "jwt-ref":
        return jwt_ref_command(argv[2] if len(argv) > 2 else "-")
    if command == "google-services":
        return google_services_command(argv[2] if len(argv) > 2 else "-")
    if command == "fingerprint":
        if len(argv) < 3:
            return fail("usage: ride_qa_checks.py fingerprint <public-key.pem>")
        return fingerprint_command(argv[2])
    if command == "scan-apk":
        return scan_apk(argv[2] if len(argv) > 2 else "app.apk")
    if command == "scan-app":
        return scan_app(argv[2] if len(argv) > 2 else "app")
    return fail("unknown command: " + command)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
