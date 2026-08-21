"""
Privacy helpers.

The transparency dashboard (Week 6) was already fully anonymized — pure
SQL aggregates, no phone numbers ever in that response. This module
covers the other privacy gap: the raw report list/detail endpoints,
which return a phone number by default because a report is meaningless
to the consumer's own app without it.

The risk this closes: GET /api/reports (no filter, no auth) previously
returned every phone number in the system to anyone who called it — a
plain enumeration/privacy leak, not a hypothetical one. Masking by
default on the LIST endpoint (many records, easy to scrape) while still
allowing an admin-key holder to see full numbers keeps the ops use case
working without leaving the browse endpoint wide open.

GET /api/reports/{id} (single record, by an effectively unguessable
UUID) intentionally still returns the full number — that's how a
consumer's own app looks up its own report, and the ID itself acts as
the access token for that one record.
"""


def mask_phone_number(number: str) -> str:
    """
    +919812345678 -> +9198******78
    Keeps enough of the prefix to be recognizable as "your own number" in
    a UI, and enough of the suffix to distinguish between a household's
    multiple registered numbers, without exposing the full number to
    anyone browsing the list.
    """
    if not number or len(number) < 6:
        return "***"
    prefix = number[:6]
    suffix = number[-2:]
    masked_len = max(len(number) - len(prefix) - len(suffix), 4)
    return f"{prefix}{'*' * masked_len}{suffix}"
