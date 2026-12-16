#!/usr/bin/env python3
"""Write OTF-1 packets in canonical form, and check libotf1 writes the same.

The canonical form of a packet is one exact byte string: the same packet,
however it was spelled, always comes out the same. A digest taken over it
identifies the packet, which is what the Overby ledger's bridge records
for every published event. docs/canonical-form.md specifies it.

This script implements that specification on its own. It shares no code
with libotf1's encoder, only the document, so the two can be held to the
same bytes:

    python tools/canonical.py                 write tests/canonical/golden.txt
    python tools/canonical.py --check         fail if golden.txt is out of date
    python tools/canonical.py packet.json ... print each packet's canonical form

The golden file lists, for every packet under examples/ and
tests/canonical/, its path and its canonical form, separated by a tab.
The C++ tests read it and require otf1::encode(otf1::decode(file)) to give
every line byte for byte. CI runs --check, so the file cannot drift from
the packets it was made from.

A packet must be valid OTF-1 to have a canonical form, so each one is
checked against the schema first, with tools/validate.py.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate  # noqa: E402  (tools/validate.py: the schema, and real timestamp parsing)

REPO_ROOT = validate.REPO_ROOT
GOLDEN = REPO_ROOT / "tests" / "canonical" / "golden.txt"
SOURCES = ("examples", "tests/canonical")

# --------------------------------------------------------------------------
# Member order, kind by kind. A name alone is a value written as itself; a
# (name, members) pair is an object written in that order. This is the
# table in docs/canonical-form.md, section 2.

LOCATION = ["altitude_km", "inclination_deg", "zone"]
TARGET = ["catalogId", "objectType", "size_cm", "mass_kg"]
ENDPOINT = ["id", "role"]

ORDER = {
    "event": [
        "version", "kind", "timestamp",
        ("mission", ["id", "podId", "type"]),
        ("location", LOCATION),
        ("target", TARGET),
        "action",
        ("outcome", ["processedKg", "repurposedAs", "status"]),
        ("certifications", ["SMESSC", "ODCI_contribution", "ProofOfCleanupToken"]),
        "taskId",
    ],
    "status": [
        "version", "kind", "timestamp",
        ("source", ENDPOINT),
        "seq",
        ("node", ["type", "mode", "phase", "link", "capabilities"]),
        ("location", LOCATION),
        ("task", ["id", "state", "progress"]),
    ],
    "heartbeat": [
        "version", "kind", "timestamp",
        ("source", ENDPOINT),
        "seq",
    ],
    "assignment": [
        "version", "kind", "timestamp",
        ("source", ENDPOINT),
        "destination", "seq",
        ("task", ["id", "action", ("location", LOCATION), ("target", TARGET)]),
        "acceptBy",
    ],
    "ack": [
        "version", "kind", "timestamp",
        ("source", ENDPOINT),
        "destination", "seq", "taskId", "result", "reason",
    ],
}

# Members of the packet itself that hold an instant rather than a string.
TIMESTAMP_MEMBERS = ("timestamp", "acceptBy")

# --------------------------------------------------------------------------
# Values


def write_string(text):
    out = ['"']
    for ch in text:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\b":
            out.append("\\b")
        elif ch == "\f":
            out.append("\\f")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20:
            out.append("\\u%04x" % ord(ch))
        else:
            out.append(ch)  # everything else as itself, including non-ASCII
    out.append('"')
    return "".join(out)


def write_number(value):
    x = float(value)
    if x == int(x) and abs(x) < 9.0e15:
        return str(int(x))  # -0.0 is written 0
    for precision in (15, 16, 17):
        text = "%.*g" % (precision, x)
        if float(text) == x:
            return text
    return text


def write_timestamp(text):
    ms = validate.parse_timestamp_ms(text)
    if ms is None:
        raise ValueError(f"not an OTF-1 timestamp: {text!r}")
    days, of_day = divmod(ms, 86400000)
    year, month, day = civil_from_days(days)
    seconds, millis = divmod(of_day, 1000)
    out = "%04d-%02d-%02dT%02d:%02d:%02d" % (
        year, month, day, seconds // 3600, seconds // 60 % 60, seconds % 60)
    if millis:
        out += ".%03d" % millis
    return '"' + out + 'Z"'


def civil_from_days(days):
    """A day count from 1970-01-01 back to a proleptic-Gregorian date."""
    days += 719468
    era = days // 146097
    day_of_era = days - era * 146097
    year_of_era = (day_of_era - day_of_era // 1460 + day_of_era // 36524
                   - day_of_era // 146096) // 365
    day_of_year = day_of_era - (365 * year_of_era + year_of_era // 4 - year_of_era // 100)
    month_index = (5 * day_of_year + 2) // 153
    day = day_of_year - (153 * month_index + 2) // 5 + 1
    month = month_index + 3 if month_index < 10 else month_index - 9
    return year_of_era + era * 400 + (month <= 2), month, day


def write_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return write_number(value)
    if isinstance(value, str):
        return write_string(value)
    if isinstance(value, list):
        return "[" + ",".join(write_value(item) for item in value) + "]"
    raise TypeError(f"no canonical form for {value!r} here")


def write_object(obj, members, where, top_level=False):
    parts = []
    seen = set()
    for member in members:
        name, inner = member if isinstance(member, tuple) else (member, None)
        if name not in obj:
            continue  # an optional member that is absent stays absent
        seen.add(name)
        value = obj[name]
        if inner is not None:
            text = write_object(value, inner, f"{where}{name}/")
        elif top_level and name in TIMESTAMP_MEMBERS:
            text = write_timestamp(value)
        else:
            text = write_value(value)
        parts.append(write_string(name) + ":" + text)
    left_over = set(obj) - seen
    if left_over:
        # The schema forbids unknown members, so this means the table above
        # has fallen behind the schema.
        raise ValueError(f"{where or '/'}: no canonical place for {sorted(left_over)}")
    return "{" + ",".join(parts) + "}"


def canonical(packet):
    """The canonical form of one valid OTF-1 packet, as a str."""
    packet = dict(packet)
    packet.setdefault("kind", "event")  # an event may leave it unstated; its form states it
    return write_object(packet, ORDER[packet["kind"]], "", top_level=True)


# --------------------------------------------------------------------------
# Files


def no_duplicate_members(pairs):
    names = [name for name, _ in pairs]
    if len(names) != len(set(names)):
        raise ValueError("a member name appears twice")
    return dict(pairs)


def read_packet(path, validator):
    text = path.read_text(encoding="utf-8")
    packet = json.loads(text, object_pairs_hook=no_duplicate_members)
    errors = validate.problems(validator, packet)
    if errors:
        raise ValueError(f"{path} is not valid OTF-1:\n" + "\n".join(errors))
    return packet


def golden_text(validator):
    lines = ["# Canonical forms of the packets under examples/ and tests/canonical/.",
             "# Generated by tools/canonical.py: run it again after changing any of them.",
             "# Each line: path<TAB>canonical form. See docs/canonical-form.md."]
    for source in SOURCES:
        for path in sorted((REPO_ROOT / source).glob("*.json")):
            relative = path.relative_to(REPO_ROOT).as_posix()
            lines.append(relative + "\t" + canonical(read_packet(path, validator)))
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true",
                        help="fail if tests/canonical/golden.txt is out of date")
    parser.add_argument("files", nargs="*", type=Path,
                        help="print the canonical form of these packets instead")
    args = parser.parse_args()
    validator = validate.make_validator()

    try:
        if args.files:
            for path in args.files:
                print(canonical(read_packet(path, validator)))
            return 0

        expected = golden_text(validator)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1

    if args.check:
        actual = GOLDEN.read_bytes().decode("utf-8").replace("\r\n", "\n") if GOLDEN.exists() else ""
        if actual != expected:
            print(f"{GOLDEN.relative_to(REPO_ROOT)} is out of date: "
                  "run python tools/canonical.py and commit the result.", file=sys.stderr)
            return 1
        print(f"{GOLDEN.relative_to(REPO_ROOT)} is up to date "
              f"({expected.count(chr(10)) - 3} packets).")
        return 0

    GOLDEN.parent.mkdir(parents=True, exist_ok=True)
    GOLDEN.write_bytes(expected.encode("utf-8"))
    print(f"wrote {GOLDEN.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
