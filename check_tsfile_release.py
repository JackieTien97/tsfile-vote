#!/usr/bin/env python3
"""Apache TsFile Release Vote Checker

Usage:
    python check_tsfile_release.py <version> <rc>
    python check_tsfile_release.py 2.3.0 rc1
"""

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path


RED = "\033[0;31m"
GREEN = "\033[0;32m"
YELLOW = "\033[1;33m"
CYAN = "\033[0;36m"
NC = "\033[0m"

KEYS_URL = "https://dist.apache.org/repos/dist/dev/tsfile/KEYS"
KEYS_FALLBACK_URL = "https://downloads.apache.org/tsfile/KEYS"

# RC source trees load the Develocity Maven extension via .mvn/extensions.xml. Unless
# publishing is disabled, the extension ends every Maven run with a Terms of Use
# prompt: it is written to stdout (glued to the output of `help:evaluate`) and, on a
# terminal, it blocks until answered.
MVN_NO_BUILD_SCAN = "-Dscan=false"
BUILD_SCAN_PROMPT = "Publishing a Build Scan"


class ReleaseChecker:
    def __init__(self, version: str, rc: str, with_cpp: bool = False, with_python: bool = False):
        self.version = version
        self.rc = rc
        self.with_cpp = with_cpp
        self.with_python = with_python
        self.dist_url = f"https://dist.apache.org/repos/dist/dev/tsfile/{version}/{rc}"
        self.work_dir = Path.cwd() / f"tsfile-release-check-{version}-{rc}"
        self.source_pkg = f"apache-tsfile-{version}-source-release.zip"
        self.pass_count = 0
        self.fail_count = 0
        self.pass_items: list[str] = []
        self.fail_items: list[str] = []
        self.build_time = ""
        self.java_version = ""
        self.mvn_version = ""
        self.os_info = ""

    def ok(self, msg: str):
        self.pass_count += 1
        self.pass_items.append(msg)
        print(f"  {GREEN}✅ {msg}{NC}")

    def fail(self, msg: str, detail: str = ""):
        self.fail_count += 1
        self.fail_items.append(f"{msg}: {detail}" if detail else msg)
        print(f"  {RED}❌ {msg}{NC}")
        if detail:
            for line in detail.strip().splitlines():
                print(f"     {RED}{line}{NC}")

    @staticmethod
    def phase(title: str):
        print()
        print(f"{CYAN}══════════════════════════════════════{NC}")
        print(f"{CYAN}  {title}{NC}")
        print(f"{CYAN}══════════════════════════════════════{NC}")

    @staticmethod
    def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
        return subprocess.run(cmd, capture_output=True, text=True, **kwargs)

    # ── Phase 0: Prerequisites ──────────────────────────

    def check_prerequisites(self):
        self.phase("Phase 0/5: Prerequisites check")
        missing = []

        r = self.run(["java", "-version"])
        if r.returncode == 0:
            self.java_version = (r.stdout or r.stderr).strip().splitlines()[0]
            print(f"  {GREEN}✅ Java: {self.java_version}{NC}")
        else:
            missing.append("java (JDK 17+)")
            print(f"  {RED}❌ Java not found{NC}")

        r = self.run(["mvn", "-version"])
        if r.returncode == 0:
            self.mvn_version = (r.stdout or r.stderr).strip().splitlines()[0]
            print(f"  {GREEN}✅ Maven: {self.mvn_version}{NC}")
        else:
            missing.append("mvn (Maven 3.6+)")
            print(f"  {RED}❌ Maven not found{NC}")

        for tool in ("gpg", "svn", "unzip", "shasum"):
            if shutil.which(tool):
                r = self.run([tool, "--version"])
                ver = (r.stdout or r.stderr).strip().splitlines()[0] if r.returncode == 0 else ""
                print(f"  {GREEN}✅ {tool}: {ver}{NC}")
            else:
                missing.append(tool)
                print(f"  {RED}❌ {tool} not found{NC}")

        self.os_info = platform.platform()
        print(f"  OS: {self.os_info}")

        if missing:
            print(f"\n{RED}Missing tools: {', '.join(missing)}{NC}")
            print("Please install them before running this script.")
            sys.exit(1)

    # ── Phase 1: Download ───────────────────────────────

    def download_artifacts(self):
        self.phase("Phase 1/5: Downloading artifacts")
        self.work_dir.mkdir(parents=True, exist_ok=True)

        print(f"  Downloading from: {self.dist_url}")
        r = self.run(["svn", "co", "--quiet", self.dist_url, "."], cwd=self.work_dir)
        if r.returncode == 0:
            self.ok("SVN checkout completed")
        else:
            self.fail("SVN checkout failed", f"URL: {self.dist_url}\n{r.stderr}")
            print("Aborting.")
            sys.exit(1)

        print()
        print("  Files downloaded:")
        for f in sorted(self.work_dir.iterdir()):
            if f.name.startswith("."):
                continue
            print(f"    {f.name}")
        print()

        for doc in ("README.md", "README-zh.md", "RELEASE_NOTES.md"):
            if (self.work_dir / doc).exists():
                self.ok(f"Found {doc}")
            else:
                self.fail(f"Missing {doc}")

        for ext in ("", ".asc", ".sha512"):
            fname = f"{self.source_pkg}{ext}"
            if (self.work_dir / fname).exists():
                self.ok(f"Found {fname}")
            else:
                self.fail(f"Missing {fname}")

    # ── GPG key management ──────────────────────────────

    def _get_local_key_ids(self) -> set[str]:
        """Return the set of key IDs currently in the local GPG keyring."""
        r = self.run(["gpg", "--list-keys", "--with-colons", "--keyid-format", "long"])
        key_ids = set()
        if r.returncode == 0:
            for line in r.stdout.splitlines():
                parts = line.split(":")
                if parts[0] in ("pub", "sub") and len(parts) > 4:
                    key_ids.add(parts[4])
        return key_ids

    def _extract_key_ids_from_file(self, keys_data: bytes) -> set[str]:
        """Extract key IDs from a KEYS file without importing."""
        r = subprocess.run(
            ["gpg", "--with-colons", "--import-options", "import-show", "--dry-run", "--import"],
            input=keys_data, capture_output=True,
        )
        key_ids = set()
        output = (r.stdout or b"").decode("utf-8", errors="replace")
        for line in output.splitlines():
            parts = line.split(":")
            if parts[0] in ("pub", "sub") and len(parts) > 4:
                key_ids.add(parts[4])
        return key_ids

    def _download_keys(self) -> bytes | None:
        """Download the KEYS file, trying primary URL then fallback."""
        for url in (KEYS_URL, KEYS_FALLBACK_URL):
            try:
                print(f"  Fetching KEYS from {url} ...")
                req = urllib.request.Request(url, headers={"User-Agent": "TsFile-Release-Checker/1.0"})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    data = resp.read()
                    if data:
                        return data
            except Exception as e:
                print(f"  {YELLOW}Warning: failed to fetch {url}: {e}{NC}")
        return None

    def ensure_keys_up_to_date(self):
        """Check for new keys in the remote KEYS file and import any that are missing locally."""
        print("  Checking GPG keys for updates...")
        keys_data = self._download_keys()
        if keys_data is None:
            print(f"  {YELLOW}Warning: could not download KEYS file, proceeding with existing keyring{NC}")
            return

        local_ids = self._get_local_key_ids()
        remote_ids = self._extract_key_ids_from_file(keys_data)

        new_ids = remote_ids - local_ids
        if not new_ids:
            print(f"  {GREEN}All {len(remote_ids)} keys from KEYS file are already in local keyring{NC}")
            return

        print(f"  {YELLOW}Found {len(new_ids)} new key(s) not in local keyring, importing...{NC}")
        r = subprocess.run(["gpg", "--import"], input=keys_data, capture_output=True)
        import_output = (r.stderr or b"").decode("utf-8", errors="replace")

        imported_count = import_output.count("imported:")
        if imported_count > 0 or "imported:" in import_output:
            print(f"  {GREEN}Successfully imported new key(s){NC}")
        else:
            unchanged = import_output.count("not changed")
            if unchanged > 0 or r.returncode == 0:
                print(f"  {GREEN}Keys imported (some may have been unchanged){NC}")
            else:
                print(f"  {YELLOW}Warning: key import may have had issues: {import_output.strip()}{NC}")

        for line in import_output.strip().splitlines():
            if "imported" in line.lower() or "not changed" in line.lower():
                print(f"    {line.strip()}")

    # ── Phase 2: Signature & Checksum ───────────────────

    def verify_signature_and_checksum(self):
        self.phase("Phase 2/5: Signature & checksum verification")

        self.ensure_keys_up_to_date()
        print()

        asc_file = self.work_dir / f"{self.source_pkg}.asc"
        src_file = self.work_dir / self.source_pkg

        print("  Verifying GPG signature...")
        r = self.run(["gpg", "--verify", str(asc_file), str(src_file)])
        gpg_output = r.stdout + r.stderr

        if "Good signature" in gpg_output:
            m = re.search(r'Good signature from (.+)', gpg_output)
            signer = m.group(1) if m else "unknown"
            self.ok(f"GPG signature valid (signed by {signer})")
        else:
            self.fail("GPG signature verification failed", gpg_output)

        print("  Verifying SHA512 checksum...")
        sha_file = self.work_dir / f"{self.source_pkg}.sha512"
        expected = sha_file.read_text().strip().split()[0]
        r = self.run(["shasum", "-a", "512", str(src_file)])
        actual = r.stdout.strip().split()[0]

        if expected == actual:
            self.ok("SHA512 checksum matches")
        else:
            self.fail("SHA512 checksum mismatch", f"Expected: {expected}\nActual:   {actual}")

    # ── Phase 3: Source package inspection ──────────────

    def inspect_source(self) -> Path | None:
        self.phase("Phase 3/5: Source package inspection")

        print("  Extracting source package...")
        r = self.run(["unzip", "-q", "-o", self.source_pkg], cwd=self.work_dir)
        if r.returncode != 0:
            self.fail("Failed to extract source package", r.stderr)
            return None

        source_dirs = [
            d for d in self.work_dir.iterdir()
            if d.is_dir() and d.name.startswith("apache-tsfile-") and d.name != ".svn"
        ]
        if not source_dirs:
            self.fail("Could not find extracted source directory")
            return None

        source_dir = source_dirs[0]
        print(f"  Source directory: {source_dir.name}")

        # LICENSE
        license_file = source_dir / "LICENSE"
        if license_file.exists():
            content = license_file.read_text()
            if "Apache License" in content:
                self.ok("LICENSE file contains Apache License")
            else:
                self.fail("LICENSE file does not mention Apache License")
        else:
            self.fail("LICENSE file not found")

        # NOTICE
        notice_file = source_dir / "NOTICE"
        if notice_file.exists():
            content = notice_file.read_text()
            if re.search(r"tsfile|TsFile|IoTDB", content, re.IGNORECASE):
                self.ok("NOTICE file contains project reference")
            else:
                self.fail("NOTICE file does not reference TsFile/IoTDB")
        else:
            self.fail("NOTICE file not found")

        # DISCLAIMER
        if (source_dir / "DISCLAIMER").exists() or (source_dir / "DISCLAIMER-WIP").exists():
            print(f"  {YELLOW}ℹ️  DISCLAIMER file found (may not be needed for graduated project){NC}")

        # SNAPSHOT check
        print("  Checking for SNAPSHOT dependencies...")
        snapshot_hits = []
        for pom in source_dir.rglob("pom.xml"):
            for i, line in enumerate(pom.read_text().splitlines(), 1):
                if "SNAPSHOT" in line and "<!--" not in line and "-->" not in line:
                    rel = pom.relative_to(source_dir)
                    snapshot_hits.append(f"{rel}:{i}: {line.strip()}")

        if not snapshot_hits:
            self.ok("No SNAPSHOT dependencies found")
        else:
            self.fail("SNAPSHOT dependencies found", "\n".join(snapshot_hits))

        # Version consistency
        print("  Checking version consistency...")
        r = self.run(
            ["mvn", "help:evaluate", "-Dexpression=project.version", "-q", "-DforceStdout", MVN_NO_BUILD_SCAN],
            cwd=source_dir,
        )
        pom_version = (
            r.stdout.split(BUILD_SCAN_PROMPT)[0].strip() if r.returncode == 0 else "UNKNOWN"
        )
        if pom_version == self.version:
            self.ok(f"POM version matches release version ({self.version})")
        else:
            self.fail("POM version mismatch", f"POM={pom_version}, expected={self.version}")

        # Binary files
        print("  Checking for unexpected binary files...")
        binary_exts = {".jar", ".class", ".so", ".dll", ".exe", ".war"}
        binaries = [
            str(f.relative_to(source_dir))
            for f in source_dir.rglob("*")
            if f.is_file() and f.suffix in binary_exts
        ]
        if not binaries:
            self.ok("No unexpected binary files in source")
        else:
            self.fail("Binary files found in source", "\n".join(binaries))

        # RAT check
        print("  Running Apache RAT check (license headers)...")
        r = self.run(["mvn", "apache-rat:check", "-q", MVN_NO_BUILD_SCAN], cwd=source_dir)
        rat_output = r.stdout + r.stderr
        if r.returncode == 0 and "BUILD FAILURE" not in rat_output:
            self.ok("Apache RAT check passed (all files have license headers)")
        else:
            rat_details = ""
            rat_file = source_dir / "target" / "rat.txt"
            if rat_file.exists():
                lines = [l for l in rat_file.read_text().splitlines() if l.startswith("!")]
                rat_details = "\n".join(lines[:20])
            self.fail("Apache RAT check failed", rat_details or rat_output)

        return source_dir

    # ── Phase 4: Build ──────────────────────────────────

    def build_source(self, source_dir: Path):
        self.phase("Phase 4/5: Building from source")

        profiles = ["with-java"]
        if self.with_cpp:
            profiles.append("with-cpp")
        if self.with_python:
            profiles.append("with-python")
        profile_str = ",".join(profiles)

        print(f"  Running: mvn clean install -DskipTests -P {profile_str} -q {MVN_NO_BUILD_SCAN}")
        print("  This may take several minutes...")
        build_log = self.work_dir / "build.log"

        start = time.time()
        with open(build_log, "w") as log_f:
            result = subprocess.run(
                ["mvn", "clean", "install", "-DskipTests", "-P", profile_str, "-q", MVN_NO_BUILD_SCAN],
                cwd=source_dir, stdout=log_f, stderr=subprocess.STDOUT,
            )
        elapsed = int(time.time() - start)
        self.build_time = f"{elapsed}s"

        if result.returncode == 0:
            self.ok(f"Source build succeeded ({self.build_time})")
        else:
            self.fail(f"Source build failed ({self.build_time})", f"See {build_log} for details")
            tail = build_log.read_text().splitlines()[-30:]
            for line in tail:
                print(f"    {line}")

    # ── Phase 5: Vote email ─────────────────────────────

    def generate_vote_email(self):
        self.phase("Phase 5/5: Generating vote email")

        vote_file = self.work_dir / "vote-email.txt"

        if self.fail_count == 0:
            body = f"""+1 (binding)

I checked the following items:

- [x] Download links are valid
- [x] All expected release artifacts are present (source release + .asc + .sha512)
- [x] Checksums and PGP signatures are valid
- [x] LICENSE and NOTICE files are correct
- [x] No SNAPSHOT dependencies found
- [x] No unexpected binary files in source
- [x] All source files have ASF license headers (RAT check passed)
- [x] Version number in pom.xml is consistent ({self.version})
- [x] Source code compiles successfully

Build:
- Source compilation: SUCCESS ({self.build_time})

Test environment:
- OS: {self.os_info}
- JDK: {self.java_version}
- Maven: {self.mvn_version}
"""
        else:
            lines = ["-1 (binding)\n\nIssues found:\n"]
            for item in self.fail_items:
                lines.append(f"- ❌ {item}")
            lines.append("\nChecks that passed:\n")
            for item in self.pass_items:
                lines.append(f"- ✅ {item}")
            lines.append(f"\nTest environment:")
            lines.append(f"- OS: {self.os_info}")
            lines.append(f"- JDK: {self.java_version}")
            lines.append(f"- Maven: {self.mvn_version}")
            body = "\n".join(lines) + "\n"

        vote_file.write_text(body)

        print()
        print("══════════════════════════════════════")
        if self.fail_count == 0:
            print(f"{GREEN}  ALL CHECKS PASSED ✅  ({self.pass_count}/{self.pass_count}){NC}")
        else:
            total = self.pass_count + self.fail_count
            print(f"{RED}  ISSUES FOUND ❌  ({self.fail_count} failed, {self.pass_count} passed){NC}")
        print("══════════════════════════════════════")
        print()
        print(f"Vote email saved to: {vote_file}")
        print()
        print("────────────── Vote Email ──────────────")
        print(body)
        print("────────────────────────────────────────")
        print()
        print("Copy the above to: dev@tsfile.apache.org")

    # ── Run all phases ──────────────────────────────────

    def run_all(self):
        self.check_prerequisites()
        self.download_artifacts()
        self.verify_signature_and_checksum()
        source_dir = self.inspect_source()
        if source_dir:
            self.build_source(source_dir)
        self.generate_vote_email()


def main():
    parser = argparse.ArgumentParser(
        description="Apache TsFile Release Vote Checker",
        epilog="Example: python check_tsfile_release.py 2.3.0 rc1",
    )
    parser.add_argument("version", help="Release version (e.g. 2.3.0)")
    parser.add_argument("rc", help="Release candidate (e.g. rc1)")
    parser.add_argument("--with-cpp", action="store_true", help="Also build C++ library (requires cmake, g++)")
    parser.add_argument("--with-python", action="store_true", help="Also build Python library (requires cmake, g++)")
    args = parser.parse_args()

    checker = ReleaseChecker(args.version, args.rc, with_cpp=args.with_cpp, with_python=args.with_python)
    checker.run_all()


if __name__ == "__main__":
    main()
