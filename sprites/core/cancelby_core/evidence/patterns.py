"""Clause patterns: the only sentence shapes whose meaning the semantic gate accepts for each field."""

import re

DATE = r"\d{4}-\d{2}-\d{2}"
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December")
NEGATION = re.compile(r"\b(?:not|no|never|neither|nor|unless|except)\b", re.IGNORECASE)

# field -> list of fully-matching sentence patterns (re.fullmatch on the exact quote).
PATTERNS = {
    "company": [r"Company: (?P<v>[A-Z][^\n]{1,120})"],
    "document_type": [r"Document type: (?P<v>[A-Za-z][A-Za-z -]{1,60})\."],
    "subscription_id": [r"Subscription ID: (?P<v>[A-Z0-9][A-Z0-9-]{1,63})\."],
    "invoice_id": [r"Invoice ID: (?P<v>[A-Z0-9][A-Z0-9-]{1,63})\."],
    "invoice_date": [rf"Invoice date: (?P<v>{DATE})\."],
    "renewal_date": [rf"The next renewal date is (?P<v>{DATE})\."],
    "renewal_anchor": [rf"The recorded renewal anchor is (?P<v>{DATE})\."],
    "auto_renewal_true": [r"This (?:subscription|contract) renews automatically(?P<rest>[^.;]*)(?:;[^.]*)?\."],
    "auto_renewal_false": [rf"This contract expires on {DATE} and does not renew automatically\.",
                           r"This (?:subscription|contract) does not renew automatically\.",
                           r"No cancellation notice is required to prevent renewal because there is no "
                           r"automatic renewal\."],
    "notice": [r"Cancellation notice must be received (?P<n>\d{1,5}) (?P<u>calendar days|calendar months|"
               r"weekdays|business days) before the renewal date\."],
    "counting_policy": [r"For this demonstration (?:contract|email), subtract (?P<n>\d{1,5}) days from the "
                        r"renewal date; do not count the renewal date as a notice day\.",
                        r"Count backward starting on the day before renewal, counting a day only if it is "
                        r"Monday through Friday\."],
    "weekday_definition": [r"For this contract, weekdays mean Monday through Friday, excluding only Saturdays "
                           r"and Sundays; holidays are not excluded\."],
    "month_end_policy": [r"Subtract (?:one|two|three|four|five|six|\d{1,3}) whole calendar months? in one "
                         r"operation; if the target month lacks the original day number, use its last day\.",
                         r"This subscription renews automatically every calendar month using day \d{1,2} of the "
                         r"original anchor; in a shorter month use its last day, without changing the original "
                         r"anchor\."],
    "explicit_cutoff": [r"(?P<lead>Cancellation notice must be received|Cancel|Cancellation must be received) "
                        r"(?P<op>no later than|on or before|before) (?P<when>[^\n]{4,80}?)\.?"],
    "cutoff_inclusive": [r"The stated cutoff instant is inclusive; receipt at that instant is permitted\."],
    "governing_explicit": [r"The explicit cutoff above is the governing cancellation deadline for this renewal\.",
                           r"The explicit cancellation cutoff governs this renewal\."],
    "trial_end": [rf"The free trial ends on (?P<v>{DATE})\."],
    "trial_conversion": [r"The trial converts automatically to a paid (?:[a-z]+ )?subscription when it ends\."],
    "expiration": [rf"This contract expires on (?P<v>{DATE})(?: and does not renew automatically)?\."],
    "notice_absent": [r"These terms do not specify any cancellation notice period, cancellation deadline, "
                      r"cutoff time, or time zone\.",
                      r"This email does not specify a cancellation notice period or cancellation cutoff time\."],
    "no_renewal_terms": [r"No subscription renewal terms are stated on this (?:invoice|document)\."],
    "no_supersession": [r"This email does not state that it is a signed amendment or that it supersedes the "
                        r"annual contract\.",
                        r"This document does not designate any later email as an amendment or superseding "
                        r"agreement\."],
    "amendment": [rf"This signed amendment replaces only the cancellation deadline for (?P<sub>[A-Z0-9-]+) "
                  rf"with (?P<v>{DATE})\."],
}

COMPILED = {name: [re.compile(p) for p in pats] for name, pats in PATTERNS.items()}

WHEN = re.compile(
    rf"(?P<date>{DATE}|(?P<month>{'|'.join(MONTHS)}) (?P<day>\d{{1,2}})(?:, (?P<year>\d{{4}}))?)"
    r"(?:(?: at |T| )(?P<time>\d{1,2}:\d{2}(?::\d{2})?))?"
    r"(?P<offset_inline>[+-]\d{2}:\d{2}|Z)?"
    r"(?: (?P<zone>UTC|GMT|[A-Z][A-Za-z_]+(?:/[A-Za-z_+-]+)+|UTC[+-]\d{2}:\d{2}))?"
    r"(?: \((?P<offset>UTC[+-]\d{2}:\d{2})\))?")


def match(field_pattern_name, quote):
    """First full match of a quote against a field's patterns, or None."""
    for pattern in COMPILED[field_pattern_name]:
        found = pattern.fullmatch(quote)
        if found:
            return found
    return None
