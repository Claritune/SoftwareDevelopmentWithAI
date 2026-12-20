# Firmware version strings: specification

## Background

Every ECU image built for the test fleet carries a version string. The release tooling uses `fwversion.py` to decide which image is the newest, whether a bench needs reflashing, and what the next version number is. The flashing station on each bench calls the same code before every flash.

Last month a bench flashed `2.4.0-rc.9` over `2.4.0-rc.10`, because the tooling thought rc.9 was newer. That bug was patched in the flashing station by hand. Nobody is sure the library itself is right.

## Format

```
MAJOR.MINOR.PATCH[-PRERELEASE][+BUILD]
```

- `MAJOR`, `MINOR`, `PATCH` are non-negative integers written in decimal, with no leading zeros. `0` is valid, `01` is not.
- `PRERELEASE` is one or more identifiers separated by dots. Each identifier is non-empty and uses only `0-9`, `A-Z`, `a-z` and `-`. An identifier made only of digits is numeric and must not have leading zeros.
- `BUILD` is one or more identifiers separated by dots, each non-empty and using only `0-9`, `A-Z`, `a-z` and `-`. Leading zeros are allowed in build identifiers.

Examples: `1.0.0`, `2.4.0-rc.10`, `2.4.0-rc.10+b417`, `0.9.12+20261220.bench-07`.

## Functions

### `parse(text) -> Version`

Returns the version, or raises `VersionError` if `text` doesn't follow the format. It never raises any other exception, for any string.

### `str(version)`

Gives back the text. For every valid string `s`, `str(parse(s)) == s`.

### Ordering: `compare(a, b)` and the `<`, `<=`, `>`, `>=` operators

`compare` returns -1, 0 or 1.

1. Compare `MAJOR`, then `MINOR`, then `PATCH`, as numbers.
2. If those are equal, a version with a prerelease is lower than the same version without one: `1.0.0-rc.1 < 1.0.0`.
3. Two prereleases are compared identifier by identifier, left to right:
   - two numeric identifiers compare as numbers: `rc.9 < rc.10`
   - two other identifiers compare as ASCII strings: `alpha < beta`
   - a numeric identifier is lower than a non-numeric one: `1.0.0-1 < 1.0.0-alpha`
   - if every identifier is equal, the shorter prerelease is lower: `rc < rc.1`
4. Build metadata does not affect ordering: `compare(parse("1.0.0+a"), parse("1.0.0+b")) == 0`.

### `bump(version, part) -> Version`

`part` is `"major"`, `"minor"` or `"patch"`. The result has no prerelease and no build.

- `major`: `MAJOR + 1`, minor and patch reset to 0
- `minor`: `MINOR + 1`, patch reset to 0
- `patch`: `PATCH + 1`

### `latest(versions, include_prerelease=False) -> Version | None`

The highest version in the list by the ordering above. Prereleases are skipped unless `include_prerelease` is true. Returns `None` if nothing qualifies.
