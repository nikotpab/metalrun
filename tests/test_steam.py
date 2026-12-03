import tempfile
import unittest
from pathlib import Path

from metalrun import steam

FAKE_SETUP = b"MZ\x90\x00" + b"\x00" * 64 + b"Nullsoft.NSIS.exehead" + b"\x00" * 16 + b"Valve Corp.1"

# Trimmed output of `osslsigncode verify` (2.16) for the real SteamSetup.exe.
VALID_OUTPUT = """Signature Index: 0  (Primary Signature)

Message digest algorithm  : SHA256
Current message digest    : 8E745D8BB1B2964F8E9A29C9EA6825CD8BCEAE4D0DB72E272BD41B15EF05BB99
Calculated message digest : 8E745D8BB1B2964F8E9A29C9EA6825CD8BCEAE4D0DB72E272BD41B15EF05BB99

Signer's certificate:
	------------------
	Signer #0:
		Subject: CN=Valve Corp.,O=Valve Corp.,L=Bellevue,ST=Washington,C=US
		Issuer : CN=DigiCert Trusted G4 Code Signing RSA4096 SHA384 2021 CA1,O=DigiCert\\, Inc.,C=US

Countersignatures:
	Timestamp time: May 20 21:59:32 2024 GMT

Timestamp verified using:
	------------------
	Signer #0:
		Subject: CN=DigiCert Timestamp 2023,O=DigiCert\\, Inc.,C=US

Timestamp Server Signature verification: ok
Signature CRL verification: ok
Signature verification: ok

Number of verified signatures: 1
Succeeded
"""
ROCKSTAR_SUBJECT = "CN=Rockstar Games\\, Inc.,OU=Rockstar Partners,O=Rockstar Games\\, Inc.,L=New York,ST=New York,C=US"
OTHER_VENDOR_OUTPUT = VALID_OUTPUT.replace("CN=Valve Corp.,O=Valve Corp.,L=Bellevue,ST=Washington,C=US", ROCKSTAR_SUBJECT)
TAMPERED_OUTPUT = """Message digest algorithm  : SHA256
Current message digest    : 8E745D8BB1B2964F8E9A29C9EA6825CD8BCEAE4D0DB72E272BD41B15EF05BB99
Calculated message digest : 098C9A9009A7EAABBCA97B95DBD04DDC2758193D4549CD101D10502735824E41     MISMATCH!!!

Signature verification: failed

Number of verified signatures: 0
Failed
"""
UNSIGNED_OUTPUT = "No signature found\n\nFailed\n"


class SteamTest(unittest.TestCase):
    def test_accepts_valve_installer(self):
        self.assertIsNone(steam.looks_like_valve_installer(FAKE_SETUP))

    def test_rejects_non_exe(self):
        self.assertIn("executable", steam.looks_like_valve_installer(b"<html>error</html>"))

    def test_rejects_non_nsis(self):
        self.assertIn("NSIS", steam.looks_like_valve_installer(b"MZ" + b"Valve Corp."))

    def test_accepts_valid_valve_signature(self):
        self.assertIsNone(steam.signature_problem(0, VALID_OUTPUT))

    def test_rejects_valid_signature_from_another_company(self):
        reason = steam.signature_problem(0, OTHER_VENDOR_OUTPUT)
        self.assertIn("Rockstar Games, Inc.", reason)
        self.assertIn("Valve Corp.", reason)

    def test_rejects_modified_file(self):
        self.assertIn("modified", steam.signature_problem(1, TAMPERED_OUTPUT))

    def test_rejects_unsigned_file(self):
        self.assertIn("isn't signed", steam.signature_problem(1, UNSIGNED_OUTPUT))

    def test_requires_success_and_exit_code(self):
        self.assertIsNotNone(steam.signature_problem(1, VALID_OUTPUT))
        self.assertIsNotNone(steam.signature_problem(0, VALID_OUTPUT.replace("Succeeded", "")))

    def test_organization_must_match_exactly(self):
        lookalike = VALID_OUTPUT.replace("O=Valve Corp.,", "OU=Valve Corp.,O=Valve Corp. Ltd,")
        self.assertIn("Valve Corp. Ltd", steam.signature_problem(0, lookalike))

    def test_signer_is_the_signing_certificate_not_the_timestamp(self):
        self.assertEqual(steam.signer_subject(VALID_OUTPUT), "CN=Valve Corp.,O=Valve Corp.,L=Bellevue,ST=Washington,C=US")
        self.assertIsNone(steam.signer_subject(UNSIGNED_OUTPUT))

    def test_split_dn_unescapes_commas(self):
        self.assertEqual(steam.split_dn(ROCKSTAR_SUBJECT)["O"], "Rockstar Games, Inc.")
        self.assertEqual(steam.split_dn(ROCKSTAR_SUBJECT)["OU"], "Rockstar Partners")

    def test_steam_args(self):
        exe = r"C:\Program Files (x86)\Steam\steam.exe"
        self.assertEqual(steam.steam_args(), [exe, "-cef-disable-gpu", "-cef-disable-sandbox"])
        self.assertEqual(steam.steam_args(["-silent"])[-1], "-silent")
        self.assertEqual(steam.steam_args(defaults=False), [exe])

    def test_is_installed(self):
        with tempfile.TemporaryDirectory() as d:
            pfx = Path(d)
            self.assertFalse(steam.is_installed(pfx))
            sd = steam.steam_dir(pfx)
            sd.mkdir(parents=True)
            (sd / "Steam.exe").write_bytes(b"MZ")
            self.assertTrue(steam.is_installed(pfx))


class LogRotationTest(unittest.TestCase):
    def test_keeps_newest(self):
        names = [f"steam-2026120{i}-120000.log" for i in range(1, 6)] + ["otro.txt"]
        self.assertEqual(
            steam.logs_to_delete(names, keep=3), ["steam-20261201-120000.log", "steam-20261202-120000.log"]
        )

    def test_nothing_to_delete(self):
        self.assertEqual(steam.logs_to_delete(["steam-1.log"], keep=3), [])


if __name__ == "__main__":
    unittest.main()
