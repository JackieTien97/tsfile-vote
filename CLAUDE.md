# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Apache TsFile Release Vote Checker — a single-file Python CLI tool that automates verification of Apache TsFile Release Candidate (RC) packages and generates vote emails for the ASF mailing list.

## Running the Tool

```bash
python check_tsfile_release.py <version> <rc>
# Example: python check_tsfile_release.py 2.3.0 rc1
```

No pip dependencies — uses only Python 3.10+ standard library. Requires external tools: JDK 17+, Maven 3.6+, GPG, SVN, unzip, shasum.

## Architecture

The entire tool is a single `ReleaseChecker` class in `check_tsfile_release.py` that runs 6 sequential phases:

- **Phase 0**: Validates prerequisites (java, mvn, gpg, svn, unzip, shasum)
- **Phase 1**: SVN checkout of RC artifacts from ASF dist
- **Phase 2**: GPG signature + SHA512 checksum verification (auto-syncs KEYS)
- **Phase 3**: Source inspection (LICENSE/NOTICE, SNAPSHOT deps, version consistency, binary files, RAT headers)
- **Phase 4**: `mvn clean install -DskipTests` build
- **Phase 5**: Generates `+1` or `-1` vote email based on pass/fail results

Key design: `ok()` and `fail()` methods accumulate results into `pass_items`/`fail_items` lists, which Phase 5 uses to generate the vote email. The GPG key management (`ensure_keys_up_to_date`) does diff-based import — only imports keys missing from the local keyring.

## Output

Creates a working directory `tsfile-release-check-{version}-{rc}/` containing downloaded artifacts, extracted source, build log, and `vote-email.txt`.
