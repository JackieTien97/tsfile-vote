# Apache TsFile Release Vote Checker

[中文文档](README.md)

One-click verification for Apache TsFile Release Candidate (RC) packages — automatically validates signatures, inspects source code, builds from source, and generates a vote email.

## Features

The script executes 6 phases in sequence:

| Phase | Description |
|-------|-------------|
| **Phase 0** | Check prerequisites (Java, Maven, GPG, SVN, unzip, shasum) |
| **Phase 1** | Download RC artifacts from ASF dist repository, verify file completeness |
| **Phase 2** | Auto-sync KEYS and import new public keys, verify GPG signatures and SHA512 checksums |
| **Phase 3** | Check LICENSE/NOTICE, SNAPSHOT dependencies, version consistency, binary files, RAT license headers |
| **Phase 4** | Build from source with `mvn clean install -DskipTests -P with-java[,with-cpp,with-python] -Dscan=false` |
| **Phase 5** | Generate `+1` or `-1` vote email based on check results |

## Prerequisites

- Python 3.10+ (standard library only, no pip install needed)
- JDK 17+
- Maven 3.6+
- GnuPG (`gpg`)
- Subversion (`svn`)
- `unzip`
- `shasum`

## Usage

```bash
python check_tsfile_release.py <version> <rc> [--with-cpp] [--with-python]
```

**Examples:**

```bash
# Java only (default)
python check_tsfile_release.py 2.3.0 rc1

# Include C++ build
python check_tsfile_release.py 2.3.0 rc1 --with-cpp

# Include Python build
python check_tsfile_release.py 2.3.0 rc1 --with-python

# Build everything
python check_tsfile_release.py 2.3.0 rc1 --with-cpp --with-python
```

> `--with-cpp` and `--with-python` require `cmake` and `g++` to be installed.

The script creates a `tsfile-release-check-2.3.0-rc1/` working directory in the current folder. All downloads and build artifacts are stored there.

## Automatic GPG Key Management

Each release may be signed by a different Release Manager. The script **handles public key synchronization automatically**:

1. Downloads the latest KEYS file from `https://dist.apache.org/repos/dist/dev/tsfile/KEYS`
2. Extracts all public key IDs from the remote KEYS via `gpg --dry-run --import` (without actually importing)
3. Compares with key IDs already in the local GPG keyring
4. If new keys are found, imports them automatically and prints the result
5. If all keys are already present, skips the import

No need to manually run `gpg --import` or worry about missing a new signer's public key.

## Output

### Console Output

Each check item displays ✅ (pass) or ❌ (fail), with a final summary of pass/fail counts.

### Vote Email

After all checks complete, the script generates `vote-email.txt` in the working directory.

**When all checks pass:**

```
+1 (binding)

I checked the following items:

- [x] Download links are valid
- [x] All expected release artifacts are present (source release + .asc + .sha512)
- [x] Checksums and PGP signatures are valid
- [x] LICENSE and NOTICE files are correct
- [x] No SNAPSHOT dependencies found
- [x] No unexpected binary files in source
- [x] All source files have ASF license headers (RAT check passed)
- [x] Version number in pom.xml is consistent (2.3.0)
- [x] Source code compiles successfully

Build:
- Source compilation: SUCCESS (120s)

Test environment:
- OS: macOS-15.4-arm64
- JDK: openjdk version "17.0.10" 2024-01-16
- Maven: Apache Maven 3.9.6
```

**When issues are found:** Generates a `-1 (binding)` email listing all failed and passed check items.

Copy the email content and send to `dev@tsfile.apache.org`.

## Project Structure

```
tsfile-vote/
├── check_tsfile_release.py          # Main checker script
├── test_check_tsfile_release.py     # Unit tests (python3 -m unittest -v)
├── README.md                        # Chinese documentation
├── README_EN.md                     # English documentation
└── tsfile-release-check-2.3.0-rc1/  # Working directory (generated at runtime)
    ├── apache-tsfile-2.3.0-source-release.zip
    ├── apache-tsfile-2.3.0-source-release.zip.asc
    ├── apache-tsfile-2.3.0-source-release.zip.sha512
    ├── apache-tsfile-2.3.0/          # Extracted source code
    ├── build.log                     # Build log
    └── vote-email.txt                # Generated vote email
```

## License

This project is licensed under the [Apache License 2.0](LICENSE).
