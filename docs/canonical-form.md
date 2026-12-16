# OTF-1 Canonical Form

*One packet, one byte string. However a packet was spelled, its canonical form is the same.*

- **Status:** part of OTF-1. A change to anything below is a change to the format.
- **Reference implementations:** `otf1::encode()` in [libotf1](../cpp/), and [`tools/canonical.py`](../tools/canonical.py), which shares no code with it.
- **Held together by:** [`tests/canonical/golden.txt`](../tests/canonical/golden.txt) and [`tools/differential.py`](../tools/differential.py).

## 1. Why OTF-1 needs one

Two spellings of one packet are the same packet. Members can come in any order, whitespace is free, `5.20` is `5.2`, `2025-02-18T08:05:22-06:00` is `2025-02-18T14:05:22Z`, and an event may leave out `"kind": "event"`. A receiver that compares packets by their bytes would call them different.

That matters as soon as something takes a digest of a packet. The [Overby ledger's bridge](https://github.com/Overby-Industries/overby-transparency-protocol/blob/main/docs/BRIDGE.md) records every published event as a SHA-256 digest of its canonical form, so that anyone holding the ledger can check a stamped event against it. For that check to work:

- the same event has to give the same digest however it was written, or it could be published twice;
- any implementation, in any language, has to be able to compute the form from this document alone;
- the form must never change for an event already recorded, or its digest stops matching, permanently.

The bridge already relied on libotf1's encoder for this. This document states what that encoder writes, so the rule lives with the format it belongs to and cannot change by accident.

## 2. The form

The canonical form of a packet is defined only for a **valid** OTF-1 packet. Validate first; anything the schema or libotf1 rejects has no canonical form.

It is one line of JSON, written as follows.

**Members, in a fixed order.** Each kind writes its members in the order below, and each nested object writes its own members in the order given for it. A member that is optional and absent stays absent. Nothing is added except `kind` on an event that left it out.

| Kind | Members, in order |
|---|---|
| `event` | `version`, `kind`, `timestamp`, `mission`, `location`, `target`, `action`, `outcome`, `certifications`, `taskId` |
| `status` | `version`, `kind`, `timestamp`, `source`, `seq`, `node`, `location`, `task` |
| `heartbeat` | `version`, `kind`, `timestamp`, `source`, `seq` |
| `assignment` | `version`, `kind`, `timestamp`, `source`, `destination`, `seq`, `task`, `acceptBy` |
| `ack` | `version`, `kind`, `timestamp`, `source`, `destination`, `seq`, `taskId`, `result`, `reason` |

| Object | Members, in order |
|---|---|
| `mission` | `id`, `podId`, `type` |
| `location` (everywhere) | `altitude_km`, `inclination_deg`, `zone` |
| `target` (everywhere) | `catalogId`, `objectType`, `size_cm`, `mass_kg` |
| event `outcome` | `processedKg`, `repurposedAs`, `status` |
| event `certifications` | `SMESSC`, `ODCI_contribution`, `ProofOfCleanupToken` |
| `source` | `id`, `role` |
| status `node` | `type`, `mode`, `phase`, `link`, `capabilities` |
| status `task` | `id`, `state`, `progress` |
| assignment `task` | `id`, `action`, `location`, `target` |

An array keeps its order. `node.capabilities` is written in the order the node listed them.

**No whitespace** anywhere outside a string.

**Strings** are written with the fewest escapes: `\"`, `\\`, `\b`, `\f`, `\n`, `\r`, `\t`, and any other character below U+0020 as `\u00xx` in lower-case hex. Every other character is written as itself, in UTF-8, including non-ASCII. So `"Annäherung"` on the wire is `"Annäherung"` in canonical form.

**Numbers.** OTF-1 numbers are IEEE 754 doubles. A value that is a whole number and smaller in magnitude than 9 × 10^15 is written as an integer: `5.0` is `5`, `-0.0` is `0`, `4.12e2` is `412`. Any other value is written as the first of C's `%.15g`, `%.16g` and `%.17g` that reads back as exactly the same double: `5.20` is `5.2`, `2^53` is `9007199254740992`.

**Timestamps** (`timestamp`, and `acceptBy` on an assignment) are written in UTC with a trailing `Z`, as `YYYY-MM-DDTHH:MM:SS`, followed by `.mmm` only when the milliseconds are not zero.

- A numeric offset is applied: `2025-02-18T15:05:00+01:00` is `2025-02-18T14:05:00Z`.
- A fraction finer than a millisecond is truncated, not rounded: `14:05:30.2509Z` is `14:05:30.250Z`.
- A fraction that is all zeros disappears: `14:05:10.000Z` is `14:05:10Z`.
- A leap second is read as the first instant of the next minute: `2016-12-31T23:59:60Z` is `2017-01-01T00:00:00Z`.

Every valid timestamp has a canonical form, because OTF-1 only accepts instants whose UTC year is 0000 to 9999. An offset that would carry an instant past either edge, such as `9999-12-31T23:59:59-01:00`, makes the packet invalid.

**Booleans** are `true` and `false`.

### An example

This packet, from [`tests/canonical/event-respelled.json`](../tests/canonical/event-respelled.json):

```json
{
  "certifications": {
    "ProofOfCleanupToken": "otp:1:8412:9f3c1a4e77b20d51",
    "ODCI_contribution": 5.00,
    "SMESSC": true
  },
  "action": "captured",
  "target": { "mass_kg": 5.20, "size_cm": 45.0, "objectType": "fragment", "catalogId": "NORAD-33953" },
  "outcome": { "status": "stored", "processedKg": 5e0, "repurposedAs": "shield_block" },
  "location": { "zone": "LEO", "inclination_deg": 51.60, "altitude_km": 8.25e2 },
  "mission": { "type": "reclaimer", "podId": "A1", "id": "orbital-demo-1" },
  "timestamp": "2025-02-18T08:05:22-06:00",
  "version": "OTF-1"
}
```

has this canonical form:

```
{"version":"OTF-1","kind":"event","timestamp":"2025-02-18T14:05:22Z","mission":{"id":"orbital-demo-1","podId":"A1","type":"reclaimer"},"location":{"altitude_km":825,"inclination_deg":51.6,"zone":"LEO"},"target":{"catalogId":"NORAD-33953","objectType":"fragment","size_cm":45,"mass_kg":5.2},"action":"captured","outcome":{"processedKg":5,"repurposedAs":"shield_block","status":"stored"},"certifications":{"SMESSC":true,"ODCI_contribution":5,"ProofOfCleanupToken":"otp:1:8412:9f3c1a4e77b20d51"}}
```

## 3. What the form is not

- **Not what was sent.** The canonical form is a normalisation. It drops what the format does not distinguish (member order, spelling of numbers, time zone) and, for timestamps finer than a millisecond, precision the format does not keep. Keep the received bytes if you need them.
- **Not the ledger's digest by itself.** The bridge takes its digest over the canonical form of the event **with `ProofOfCleanupToken` removed**, because that field holds the ledger coordinate the digest produces. Removing the token is the bridge's rule, not part of this form. See its [BRIDGE.md](https://github.com/Overby-Industries/overby-transparency-protocol/blob/main/docs/BRIDGE.md), section 2.
- **Not a sorted-keys JSON.** Members follow the table above, not alphabetical order, so a generic "canonical JSON" library does not produce it.

## 4. How it is held in place

Three things make a change to the form impossible to miss:

1. **Two implementations.** `otf1::encode()` writes the form in C++. [`tools/canonical.py`](../tools/canonical.py) writes it in Python from this document, sharing no code with the C++.
2. **A golden file.** [`tests/canonical/golden.txt`](../tests/canonical/golden.txt) lists the canonical form of every packet under `examples/` and [`tests/canonical/`](../tests/canonical/), as `canonical.py` writes it. The packets in `tests/canonical/` are respelled on purpose: shuffled members, offsets, fractions, escapes, non-ASCII, a leap second. The C++ tests require `encode()` to give every line byte for byte, and the form to be its own canonical form. CI runs `canonical.py --check`, so the file cannot drift from the packets.
3. **Differential testing.** [`tools/differential.py`](../tools/differential.py) requires, for each of its thousands of mutated packets that both validators accept, that libotf1's re-encoding is exactly what `canonical.py` writes.

```bash
python tools/canonical.py --check            # golden.txt matches the packets
python tools/canonical.py my-packet.json     # print a packet's canonical form
ctest --test-dir build --output-on-failure   # encode() matches golden.txt
python tools/differential.py                 # and agrees on mutated packets too
```

**Changing the form.** If the form ever has to change, it changes with a new version of the format (`OTF-2`, or a versioned canonical form), never in place. Every event already recorded in a ledger was digested in this form, and its digest has to stay reproducible. A new member added to OTF-1 needs a place in the tables above before it can be published; `canonical.py` refuses a member it has no place for.
