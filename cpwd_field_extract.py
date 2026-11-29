"""
Field extraction for CPWD tender documents.

CPWD NITs follow a very consistent skeleton: an "Information and Instructions"
table (NIT No / Name of Work / Estimated Cost / Earnest money / Period of
completion / submission & opening datetimes), a CPWD-6 preamble naming the
inviting officer and eligible contractor classes, and Schedule A-F carrying
performance guarantee, security deposit, water charges, milestones, etc.

This module turns the extracted document text of one tender into a flat dict of
bidder-relevant fields. It is deliberately separate from the downloader so it
can be re-run over already-stored text (see cpwd_docs_extract.py) whenever a
pattern is improved -- no re-crawling needed.
"""

from __future__ import annotations

import itertools
import re

RS = r"(?:Rs\.?|₹|INR)\s*"
# A comma group is sometimes followed by a stray space in the PDF's text layer
# ("Estimated cost Rs. 30,73,77, 994/-"), which truncated the number at the space
# and reported Rs 3.07 lakh for a Rs 30.7 crore tender. Allowing one space after a
# comma fixes 3 values across the band and breaks none (measured against the
# portal's published figures: 95.4% -> 95.6% agreement on estimated cost).
AMT = r"([0-9](?:[0-9]|,[ \t]?)*(?:\.\d{1,2})?)"
# CPWD writes the completion period with the figure spelled out beside it --
# "Period of completion : 12 (Twelve) Months" -- and the parenthetical sat
# between the number and its unit, so the duration never matched. 127 of the
# 366 tenders missing period_of_completion read exactly that way. The
# parenthetical is captured here and stripped by _clean() before validation,
# so DURATION and the completion_days derivation still see "12 Months".
DUR = r"([0-9]{1,4}\s*(?:\([A-Za-z\s\-]{2,20}\)\s*)?(?:days?|months?|weeks?|years?))"
# "Up to 12.00 Hrs. 01/06/2022" -- the abbreviation carries a full stop, and
# neither the time-then-date alternative nor the {0,180} prose window could
# cross it, so the deadline was dropped on tenders that write it this way.
DT = r"([0-9]{1,2}[:.][0-9]{2}\s*(?:Hours|Hrs|hours)?\.?\s*(?:on)?\s*[0-9]{1,2}[/.\-][0-9]{1,2}[/.\-][0-9]{2,4}|[0-9]{1,2}[/.\-][0-9]{1,2}[/.\-][0-9]{2,4}(?:\s*(?:at|,)?\s*[0-9]{1,2}[:.][0-9]{2})?)"
# CPWD officer designations -- used to anchor the "who" fields to a real post.
OFFICER = (r"(?:Chief\s*Engineer|Superintending\s*Engineer|Executive\s*Engineer|"
           r"Assistant\s*Engineer|Additional\s*Director\s*General|Director\s*General|"
           r"ADG|SDG|DG|EE|AE|SE|CE)\b")


def _norm(s: str) -> str:
    """Collapse whitespace so patterns survive PDF line wrapping."""
    s = s.replace("’", "'").replace("‘", "'")
    s = s.replace("“", '"').replace("”", '"')
    s = s.replace("–", "-").replace("—", "-")
    return re.sub(r"[ \t\r\n\f\v]+", " ", s)


def _amt(v):
    if v is None:
        return None
    d = re.sub(r"[^0-9.]", "", v)
    if d in ("", "."):
        return None
    try:
        return float(d)
    except Exception:
        return None


# (field, regex, group) -- first match wins. Patterns are ordered most-specific
# first so the canonical NIT table beats loose prose elsewhere in the document.
PATTERNS: list[tuple[str, str]] = [
    # ---- identity
    # 116 tenders write "NIT No.:- 23/CE/NDZ-3/2025-26"; a bare `:?` could not
    # cross the ":-" pair and the capture group (which must start alnum) died
    # on the hyphen.
    ("nit_no", r"NIT\s*No\.?\s*[:\-]{0,2}\s*([A-Za-z0-9][A-Za-z0-9/\-]{3,60})"),
    ("name_of_work_pdf", r"Name\s*of\s*Work\s*(?:and\s*Location)?\s*:?\s*(.{10,300}?)(?:\s+\d+\s+Estimated|\s+Estimated\s*Cost|\s+2\.\s|$)"),

    # ---- money
    ("estimated_cost", r"Estimated\s*Cost\s*(?:put\s*to\s*(?:bid|tender))?\s*:?\s*" + RS + AMT),
    ("earnest_money", r"(?:Earnest\s*money(?:\s*Deposit)?|Amount\s*of\s*Earnest\s*Money\s*Deposit|Bid\s*Security)\s*:?\s*" + RS + AMT),
    ("cost_of_bid_document", r"(?:Cost\s*of\s*(?:bid|tender)\s*document|Tender\s*(?:document\s*)?fee)\s*:?\s*(?:is\s*)?" + RS + AMT),

    # ---- time
    ("period_of_completion", r"(?:Stipulated\s*)?(?:Period|Time)\s*(?:allowed\s*for\s*(?:completion|execution)\s*of\s*work|of\s*completion(?:\s*of\s*work)?)\s*[:\-]?\s*" + DUR),
    ("bid_submission_deadline", r"(?:Last\s*date\s*(?:and|&)?\s*time\s*of\s*(?:online\s*)?(?:submission|receipt)[^.]{0,180}?|Last\s*date\s*of\s*submission\s*of\s*bid\s*:?\s*)(?:Up\s*to\s*)?" + DT),
    ("doc_opening_datetime", r"Time\s*(?:&|and)\s*date\s*of\s*(?:online\s*)?opening\s*of\s*documents?\s*:?\s*" + DT),
    ("financial_bid_opening", r"(?:Time\s*(?:&|and)\s*date\s*of\s*opening\s*of\s*(?:Online\s*)?Financial\s*Bids?)\s*:?\s*" + DT),
    # NITs state bid validity three different ways, and only the first was
    # matched before: "...valid for a period of 90 days", "The bid shall remain
    # valid for 75days" (no space), "The validity of the bid shall be thirty
    # (30) days". Anchor on bid/offer/tender so bank-guarantee validity -- which
    # is a different number in the same document -- is never picked up instead.
    ("bid_validity",
     r"(?:validity\s*for\s*a\s*period\s*of\s*\(?([0-9]{1,3})\)?\s*days"
     r"|(?:bids?|offers?|tenders?)\s+shall\s+remain\s+valid\s+for\s+\(?([0-9]{1,3})\)?\s*days"
     r"|validity\s+of\s+(?:the\s+)?(?:bid|offer|tender)\s+shall\s+be\s+"
     r"[a-z\s\-]{0,22}?\(?([0-9]{1,3})\)?\s*days)"),
    ("defect_liability",
     r"(?:Defect\s*Liability\s*Period|maintenance\s*period)[^.]{0,40}?" + DUR),

    # ---- guarantees / deposits
    # These two failed on the corpus's two commonest phrasings:
    #   "(iii)Security Deposits : 2.5%of tendered value"   <- plural, no space
    #   "...by way of Security deposit ... an amount equal to 2.5% of the
    #    tendered amount"                                   <- % is a clause away
    # The quantifier is lazy and cannot cross a full stop, so it takes the
    # nearest percentage after the label rather than a neighbouring clause's.
    # A wide window (0-110 chars) did lift the hit rate, but it also reached
    # into neighbouring clauses and produced security_deposit=90 and a
    # table-sourced 5.00 flipping to 3. Wrong data is worse than missing data,
    # so match only the two forms actually observed in the corpus:
    #   "Security Deposits : 2.5%of tendered value"      (plural, no space)
    #   "...Security deposit ... an amount equal to 2.5% of the tendered amount"
    # Left deliberately narrow. Widening the label to "Guarantees?" gained
    # nothing (+0 on a 150-tender A/B) and actively broke tender 111092: the
    # document carries a prose "Performance Guarantee of 3%" special condition
    # *before* the canonical schedule line "1.4 Performance Guarantee 5.00% of
    # tendered value", and re.search takes the leftmost match, not the best one.
    ("performance_guarantee", r"Performance\s*Guarantee\s*:?\s*(?:\(a\)\s*)?([0-9]{1,2}(?:\.[0-9]{1,2})?)\s*%"),
    # Anchored on "% of (the) (composite) tendered/accepted value", which is how
    # the canonical Schedule F line reads. Without that anchor the leftmost
    # match wins, and large tenders carry special conditions first -- e.g. a
    # "security deposit of 5% of 80% of the price quoted for LED fittings"
    # clause that would otherwise override the real 2.5%.
    # Two entries on purpose. Later patterns overwrite earlier ones for the same
    # key, so the loose form below acts as a fallback and the anchored form
    # after it wins whenever the canonical Schedule F wording is present.
    # Loose alone: 192/200 but picks up special-condition percentages.
    # Anchored alone: 187/200 and never wrong. Together: 192/200, anchored wins.
    ("security_deposit",
     r"Security\s*Deposits?\s*[:\-]?\s*(?:of\s+)?([0-9]{1,2}(?:\.[0-9]{1,2})?)\s*%"),
    ("security_deposit",
     r"Security\s*Deposits?[^.%]{0,90}?([0-9]{1,2}(?:\.[0-9]{1,2})?)\s*%"
     r"\s*(?:\([^)]{0,25}\)\s*)?of\s+(?:the\s+)?(?:composite\s+)?(?:tendered|accepted)"),
    ("water_charges", r"water\s*(?:charges|to\s*be\s*charged)[^.%]{0,60}?([0-9]{1,2}(?:\.[0-9]{1,2})?)\s*%"),
    # Most NITs do not charge a water percentage at all -- they say the
    # contractor bears it outright. That is the decision-relevant fact, and
    # reporting nothing made it look as if the question was unanswered.
    ("water_charges_by",
     r"water\s+charges?[^.]{0,90}?shall\s+be\s+borne\s+by\s+the\s+(contractor|department)"),

    # ---- eligibility
    # CPWD almost never names a class number: the standard wording is
    # "enlisted contractors of appropriate class in <category> category".
    # Matching only roman numerals found it on 9 tenders out of 955 and made
    # the eligibility question look unanswerable, when the documents do answer
    # it -- just not with a numeral.
    ("eligible_classes",
     r"(?:enlisted\s*contractors\s*of\s*class[\s\-]*|contractors\s*of\s*class[\s\-]*)"
     r"([IVX0-9]+(?:\s*,\s*[IVX0-9]+)*(?:\s*(?:and|&)\s*[IVX0-9]+)?)"),
    # "contractors of appropriate class in" was the only form matched; the
    # corpus also writes "enlisted in appropriate class in ...", "of
    # appropriate class and above in ..." and "in appropriate class and in ...".
    ("eligible_class_text",
     r"(?:contractors?\s+of|enlisted\s+in|contractors?\s+in)\s+"
     r"(appropriate\s+class(?:\s+and\s+above)?)"
     r"|(appropriate\s+class(?:\s+and\s+above)?)\s+(?:and\s+)?in\s+[A-Za-z&/\s\-]{2,45}category"),
    ("enlisting_authority", r"Enlisting\s*authority\s*(?:i\.?e\.?)?\s*:?\s*(.{5,120}?)\s*(?:shall|as\s*per|\.)"),
    # The eligible category is written four different ways across the corpus:
    #   "...contractors of CPWD (Buildings & Roads Category)"        <- only this matched
    #   "...of CPWD enlisted contractors of appropriate class in Buildings & Roads … category"
    #   "...of CPWD enlisted in appropriate class in Building & Road category"
    #   "...contractor of CPWD in B&R category"
    ("work_category",
     # "...contractors of CPWD registered (Buildings & Roads category)" -- the
     # enlisted/registered participle sat between CPWD and the bracket.
     r"contractors?\s*of\s*CPWD\s*(?:enlisted|registered)?\s*\(([^)]{3,60})\)"
     # greedy, not lazy: "…CPWD enlisted in appropriate class in Building &
     # Road category" has two "in"s and only the last one introduces the
     # category. A lazy quantifier captures "appropriate class in Building & Road".
     r"|contractors?\s+of\s+CPWD[^.]{0,110}\bin\s+([A-Za-z&/\s\-]{2,45}?)\s*"
     r"(?:\([^)]{0,60}\)\s*)?category"
     # The commonest form in the band names the class, not CPWD, before the
     # category: "enlisted contractors of appropriate class in Buildings &
     # Roads (erstwhile composite/Building/Infrastructure) category". Anchoring
     # on the class is also what keeps this off the near-relative clause
     # ("...in case of contractors of Horticulture/Nursery category..."), which
     # names a category but says nothing about *this* tender -- a bare
     # "contractors of X category" pattern matches it on 100+ tenders.
     r"|(?:appropriate\s+class|class\s+[IVX0-9]+)(?:\s+and(?:\s+above)?)?\s+in\s+"
     r"([A-Za-z&/\s\-]{2,45}?)\s*(?:\([^)]{0,60}\)\s*)?category"
     # Some NITs never say "class": "...invites ... bids from approved and
     # eligible enlisted contractor in Buildings and Roads category of CPWD".
     # The invite verb is required here in place of the class anchor, which is
     # what keeps this off the near-relative clause.
     # The capture must not start on the qualifier. This branch is anchored on
     # "invites", which sits *earlier* in the sentence than the class anchor
     # above, so under leftmost-match it wins the race -- and on "contractors of
     # CPWD in appropriate class and in building & roads category" it captured
     # "appropriate class and in building & roads". Refusing that start forces
     # the engine on to the class-anchored branch, which reads it correctly.
     r"|invites[^.]{0,200}?\bcontractors?\s+(?:of\s+CPWD\s+)?in\s+"
     r"((?!appropriate\b|class\b|composite\b)[A-Za-z&/\s\-]{2,45}?)\s*"
     r"(?:\([^)]{0,60}\)\s*)?category"),
    # Three orders occur and only the first was matched: "invites online
    # Percentage rate bids", "invites on behalf of the President of India
    # online Percentage rate composite bid" (the anchor and the rate type are a
    # clause apart), and "Percentage rate bids are invited by Executive
    # Engineer" (rate type first). The invite verb stays required in every
    # branch -- without it "Percentage rate tender & contract for works CPWD-7"
    # in the index matches on a document that never states the rate type.
    ("rate_type",
     r"invites?[^.]{0,120}?(Percentage\s*rate|Item\s*rate|Lump\s*sum|EPC)\s*"
     r"(?:composite\s*)?(?:bids?|tenders?)"
     r"|(Percentage\s*rate|Item\s*rate|Lump\s*sum|EPC)\s*(?:composite\s*)?"
     r"(?:bids?|tenders?)\s*(?:are|is)\s*invited"),
    ("dsc_class", r"valid\s*Class[\s\-]*([IVX0-9]+)\s*digital\s*signature"),

    # ---- authorities. Anchored on a real officer designation, otherwise these
    # patterns happily swallow surrounding prose.
    ("inviting_officer", r"Officer\s*inviting\s*(?:bid|tender)\s*:?\s*(" + OFFICER + r".{0,100}?)\s*(?=Maximum|Definition|Standard|Accepting|Percentage|Clause|Schedule|\(|$)"),
    ("invited_by_office", r"The\s*(?:Executive|Assistant|Superintending)\s*Engineer[^,]{0,20},?\s*(.{3,80}?)\s*(?:on\s*behalf\s*of|invites)"),
    ("engineer_in_charge", r"Engineer[\s\-]*in[\s\-]*Charge\s*:?\s*(" + OFFICER + r".{0,100}?)\s*(?=Accepting|Standard|Maximum|Clause|Schedule|or\s*successor|\(|$)"),
    ("accepting_authority", r"Accepting\s*authority\s*:?\s*(" + OFFICER + r".{0,100}?)\s*(?=Percentage|Standard|Maximum|Clause|Schedule|\(|$)"),

    # ---- process / risk
    ("bid_system", r"((?:single|two|three)\s*(?:-|\s)?(?:bid|envelope|stage)\s*system)"),
    ("pre_bid_meeting", r"[Pp]re[\s\-]*bid\s*(?:meeting|conference)[^.]{0,80}?" + DT),
    # Beware: "Form of Bank Guarantee for EMD / Performance Guarantee /
    # Security Deposit / Mobilization Advance" appears in the index of nearly
    # every NIT. That is a document title, not a statement that an advance is
    # payable, so the verb must be required close by.
    ("mobilization_advance",
     r"[Mm]obili[sz]ation\s*advance[^.]{0,50}?"
     r"(shall\s*not\s*be\s*(?:paid|given|admissible)|not\s*be\s*(?:paid|given)"
     r"|shall\s*be\s*(?:paid|given)|be\s*(?:paid|given)|is\s*admissible|admissible)"),
    # "TABLE OF MILESTONE" is only one of the headings used. The others are
    # "Mile stone(s) as per table given below" and the table's own column
    # header "Description of Mile Stone". A bare /milestone/ must not be used:
    # "shall submit a programme ... in accordance with the master programme/
    # milestone" says nothing about whether milestones apply to this contract.
    ("milestones_apply",
     r"(TABLE\s+OF\s+MILE\s?STONE"
     r"|Mile\s?stone\(?s?\)?\s*as\s*(?:per\s*)?table\s*given\s*below"
     r"|Description\s*of\s*Mile\s?stone)"),
    # In CPWD's GCC, mobilisation advance IS clause 10B(ii). Schedule F answers
    # it directly ("Clause 10 B (ii) Whether ... shall be applicable : No"),
    # which is far more reliable than hunting for the words in prose.
    # "Not Applicable" is listed first so it cannot be shadowed by "Applicable".
    ("clause_10b_ii",
     r"Clause\s*-?\s*10\s*B\s*\(?\s*ii\s*\)?[^.]{0,120}?"
     r"(Not\s*Applicable|Applicable|No\b|Yes\b)"),
    ("price_escalation", r"(?:Clause\s*10\s*CC|price\s*(?:variation|escalation))[^.]{0,60}?(applicable|not\s*applicable|shall\s*not\s*be)"),
    ("compensation_for_delay", r"[Cc]ompensation\s*for\s*delay[^.%]{0,80}?([0-9]{1,2}(?:\.[0-9]{1,2})?)\s*%"),
    # The rate per week is rarely tabulated, but the *ceiling* almost always is
    # ("total compensation ... shall not exceed 10% of the tendered value"), and
    # the ceiling is the number that actually bounds the downside.
    ("delay_penalty_cap",
     r"(?:compensation|penalty)[^.]{0,140}?shall\s+not\s+exceed\s+"
     r"([0-9]{1,2}(?:\.[0-9]{1,2})?)\s*%"),

    # ---- misc
    ("schedule_of_rates", r"(?:DSR|Delhi\s*Schedule\s*of\s*Rates)[\s,]*((?:19|20)[0-9]{2})"),
    ("gst_inclusive", r"(inclusive\s*of\s*GST)"),
    ("email", r"([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})"),
    ("phone", r"(?:Ph|Phone|Tel|Mob)[^0-9]{0,12}((?:0?[0-9]{2,5}[\-\s]?)?[0-9]{6,10})"),
]
_COMPILED = [(k, re.compile(p, re.I)) for k, p in PATTERNS]

# fields that should also be exposed as numbers
NUMERIC = {"estimated_cost": "estimated_cost_num", "earnest_money": "earnest_money_num",
           "cost_of_bid_document": "cost_of_bid_document_num"}


# --------------------------------------------------------------- table lookups
# Label -> field. Matched against the first cells of a recovered table row; the
# value is taken from the last non-empty cell of that row. This is exact where
# the regex pass is guesswork, so table hits always win.
TABLE_LABELS: list[tuple[str, str]] = [
    (r"^NIT\s*No", "nit_no"),
    (r"^Name\s*of\s*Work", "name_of_work_pdf"),
    (r"^Estimated\s*Cost", "estimated_cost"),
    (r"^Earnest\s*money|^EMD|^Bid\s*Security", "earnest_money"),
    # Clause 10CC states a *threshold* using the same words as the field:
    # "Clause 10CC to be applicable in contracts with stipulated period of
    # completion exceeding the period shown in next column : 12 (Twelve)
    # Months". That row matched this label and handed back the threshold as if
    # it were the tender's own period -- 10 of 12 sampled table/regex
    # disagreements were exactly this, all reading "12 Months". Exclude it.
    (r"^(?!.*exceeding)(?:Stipulated\s*)?Period\s*of\s*completion"
     r"|^(?!.*exceeding).*Time\s*allowed\s*for\s*completion", "period_of_completion"),
    (r"Last\s*date.*submission|Last\s*date.*receipt", "bid_submission_deadline"),
    (r"(?:Time\s*(?:&|and)\s*date\s*of\s*)?(?:online\s*)?opening\s*of\s*documents", "doc_opening_datetime"),
    (r"opening\s*of\s*(?:Online\s*)?Financial\s*Bids?", "financial_bid_opening"),
    (r"Cost\s*of\s*(?:bid|tender)\s*document|Tender\s*fee", "cost_of_bid_document"),
    (r"^Officer\s*inviting", "inviting_officer"),
    (r"Engineer[\s\-]*in[\s\-]*Charge", "engineer_in_charge"),
    (r"^Accepting\s*authority", "accepting_authority"),
    (r"Performance\s*Guarantee", "performance_guarantee_text"),
    (r"Security\s*Deposit", "security_deposit_text"),
    (r"Defect\s*Liability|maintenance\s*period", "defect_liability"),
    (r"pre[\s\-]*bid\s*(?:meeting|conference)", "pre_bid_meeting"),
    (r"water\s*charges", "water_charges_text"),
    (r"Time\s*allowed\s*for\s*execution", "period_of_completion"),
]
_TABLE_LABELS = [(re.compile(p, re.I), f) for p, f in TABLE_LABELS]
# these arrive as prose in a cell; pull the number back out afterwards
_PCT_FROM_TEXT = {"performance_guarantee_text": "performance_guarantee",
                  "security_deposit_text": "security_deposit",
                  "water_charges_text": "water_charges"}


# A table hit is exact about *where* the value came from but not about whether
# the cell holds what we asked for: a merged/shifted row cheerfully yields
# earnest_money="5" or period_of_completion="Not Applicable". Wrong data is worse
# than missing data, so every table value must pass a type check for its field.
# The plural must be part of the match: DURATION is now used to *rewrite* the
# value in _clean(), not just to test it, so a pattern that stopped before the
# "s" silently turned "24 Months" into "24 Month".
DURATION = re.compile(r"\d+\s*(?:day|week|month|year)s?", re.I)
DATEISH = re.compile(r"\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|\d{1,2}[:.]\d{2}")
VALIDATORS = {
    "estimated_cost": lambda v: (_amt(v) or 0) >= 1000,
    "earnest_money": lambda v: (_amt(v) or 0) >= 100,
    "cost_of_bid_document": lambda v: (_amt(v) or 0) >= 1,
    # _clean() has already reduced these to the bare duration, so anchor the
    # check: a value that still carries prose around it is a mis-shaped cell.
    "period_of_completion": lambda v: DURATION.fullmatch(v),
    "defect_liability": lambda v: DURATION.fullmatch(v),
    "bid_submission_deadline": lambda v: DATEISH.search(v),
    "doc_opening_datetime": lambda v: DATEISH.search(v),
    "financial_bid_opening": lambda v: DATEISH.search(v),
    "pre_bid_meeting": lambda v: DATEISH.search(v),
    "performance_guarantee": lambda v: 0 < (_amt(v) or 0) <= 100,
    "security_deposit": lambda v: 0 < (_amt(v) or 0) <= 100,
    "water_charges": lambda v: 0 < (_amt(v) or 0) <= 100,
    # an NIT number is a token like "83/2026-27/HYD-III/HYD": has a digit, no
    # spaces, and is not a sentence lifted out of a neighbouring header cell
    "nit_no": lambda v: (re.search(r"\d", v) and " " not in v.strip()
                         and 4 <= len(v.strip()) <= 60),
    # the "who" fields must name a post, not a number
    "inviting_officer": lambda v: re.search(OFFICER, v),
    "engineer_in_charge": lambda v: re.search(OFFICER, v),
    "accepting_authority": lambda v: re.search(OFFICER, v),
    # a work description is a phrase, not a stray fragment like "& location"
    "name_of_work_pdf": lambda v: len(re.sub(r"[^A-Za-z]", "", v)) >= 15,
    # the category patterns sometimes stop on a qualifier instead of the
    # category itself ("appropriate", "appropriate class in", "composite");
    # those say nothing about which category, so treat them as no answer
    # Anything that merely *leads up to* the category ("appropriate class and",
    # "enlisted in") is not an answer to which category, so reject on the
    # opening word rather than trying to enumerate every trailing variant.
    "work_category": lambda v: len(v.strip()) >= 3 and not re.match(
        r"(?:appropriate|composite|enlisted|class)\b", v.strip(), re.I),
}


# The same category is written a dozen ways; collapse them so the brief can be
# filtered and compared rather than showing twelve spellings of one thing.
_CATEGORY_CANON = [
    (r"b\s*&\s*r|building.{0,4}(?:s)?\s*(?:&|and)\s*road", "Buildings & Roads"),
    (r"electric|e\s*&\s*m", "Electrical / E&M"),
    (r"horticult", "Horticulture"),
    (r"^building", "Buildings"),
    (r"road", "Roads"),
]


# rate_type arrives as "percentage rate", "Percentage rate", "Percentage Rate"
# and "PercentageRate" -- six spellings of two things, which split the grouping
# in cpwd_docs_report.py. Collapse to one canonical spelling per rate type.
_RATE_CANON = [(r"percentage\s*rate", "Percentage rate"),
               (r"item\s*rate", "Item rate"),
               (r"lump\s*sum", "Lump sum"),
               (r"epc", "EPC")]


def canon_rate(v):
    if not v:
        return None
    s = re.sub(r"\s+", " ", str(v)).strip()
    for pat, name in _RATE_CANON:
        if re.search(pat, s, re.I):
            return name
    return s


def canon_category(v):
    if not v:
        return None
    s = re.sub(r"\s+", " ", str(v)).strip(" .,-")
    s = re.sub(r"\s*category\s*$", "", s, flags=re.I)
    for pat, name in _CATEGORY_CANON:
        if re.search(pat, s, re.I):
            return name
    return s[:1].upper() + s[1:]


# Duration fields capture the figure with its spelled-out twin attached --
# "12 (Twelve) Months". Strip the parenthetical so DURATION, the table pass and
# the completion_days derivation all see the same canonical "12 Months".
_PARENTHETICAL_WORD = re.compile(r"\s*\((?=[A-Za-z\s\-]{2,20}\))[^)]*\)\s*")
_DURATION_FIELDS = ("period_of_completion", "defect_liability")


def _clean(field: str, value: str) -> str:
    """Normalise a captured value before it is validated."""
    if field in _DURATION_FIELDS:
        if "(" in value:
            value = re.sub(r"\s+", " ", _PARENTHETICAL_WORD.sub(" ", value)).strip()
        # Deliberately NOT salvaging a duration out of surrounding prose here.
        # Every value that arrives wrapped in prose comes from the table pass,
        # and salvaging turns a merged/shifted cell into a clean-looking wrong
        # answer: on tender 29183 the document says "Time of completion: 18
        # Months" and the regex reads it correctly, but a neighbouring cell
        # salvaged to "10 Months" -- and tables outrank the regex, so the wrong
        # figure won. Leaving such cells un-salvaged makes them fail the
        # anchored validator below, which drops them from the table pass and
        # lets the label-anchored regex answer instead.
    return value


def _valid(field: str, value: str) -> bool:
    f = VALIDATORS.get(field)
    try:
        return bool(f(value)) if f else True
    except Exception:
        return False


def extract_tables(tables) -> dict:
    """Pull fields out of recovered tables. `tables` is an iterable of
    (page_no, table_no, rows) as stored by the fetcher."""
    out: dict[str, object] = {}
    for _, _, rows in tables or []:
        for row in rows:
            cells = [(c or "").strip() for c in row]
            if len(cells) < 2:
                continue
            value = next((c for c in reversed(cells[1:]) if c), "")
            if not value:
                continue
            # the label is usually cell 0, but CPWD tables often lead with Sl.No
            for label in cells[:2]:
                if not label or label is value:
                    continue
                for rx, field in _TABLE_LABELS:
                    if field in out or not rx.search(label):
                        continue
                    v = re.sub(r"\s+", " ", value).strip(" .,:;-|")
                    if v and len(v) <= 250 and not re.fullmatch(r"[\d.]{1,3}", v):
                        out[field] = v
    for src, dst in _PCT_FROM_TEXT.items():
        if src in out and dst not in out:
            m = re.search(r"([0-9]{1,2}(?:\.[0-9]{1,2})?)\s*%", str(out[src]))
            if m:
                out[dst] = m.group(1)
    for k in _PCT_FROM_TEXT:
        out.pop(k, None)
    # money cells arrive as "Rs.42,328/-"
    for k in ("estimated_cost", "earnest_money", "cost_of_bid_document"):
        if k in out:
            m = re.search(AMT, str(out[k]))
            if m:
                out[k] = m.group(1)
    # "12Months" -> "12 Months" so downstream duration parsing sees the unit
    for k in ("period_of_completion", "defect_liability"):
        if k in out:
            out[k] = re.sub(r"(\d)([A-Za-z])", r"\1 \2", str(out[k]))
    out = {k: _clean(k, str(v)) for k, v in out.items()}
    return {k: v for k, v in out.items() if _valid(k, v)}


# Measured, not assumed. Checking both passes against the portal's independently
# published figures over all 957 band tenders:
#
#     estimated_cost   table first 84.8%   regex first 93.4%
#     earnest_money    table first 95.2%   regex first 96.7%
#
# with identical coverage either way (the same 73 and 26 tenders yield nothing
# under both). A table cell is exact about *where* it came from but not about
# *what* it is: `^Estimated Cost` matches a sub-component row in a cost-breakdown
# table, and `^Earnest money` matched a contents-page range ("124-127") and
# reported an EMD of Rs 124. The prose figure sits next to its own label and is
# far harder to confuse, so for money the regex wins and the table is the
# fallback. Everything else keeps table precedence, where it is not worse.
# period_of_completion joins them for the same measured reason. A duration is
# repeated all over an NIT -- the 10CC threshold, milestone periods, defect
# liability -- so a label-matched cell is easy to lift off the wrong row, while
# the regex is anchored to the label in the summary block that states the
# tender's own period. Over the band both passes produce a value on only 201
# tenders and agree on 176 of them (87.6%); the table is the sole source on 13
# tenders against the regex's 668, so preferring the regex costs almost nothing
# and removes a systematic error. Verified on tender 29183, where the document
# says "Time of completion: 18 Months" and a neighbouring cell said "10 (Ten)
# Months".
REGEX_PREFERRED = {"estimated_cost", "earnest_money", "period_of_completion"}


def extract(text: str, tables=None) -> dict:
    """Extract bidder-relevant fields from one tender's documents.

    Tables are authoritative except for the money fields (see REGEX_PREFERRED);
    whichever pass does not win fills the gaps the other leaves.
    """
    t = _norm(text)
    out: dict[str, object] = dict(extract_tables(tables)) if tables else {}
    from_tables = set(out)
    for key, rx in _COMPILED:
        if key in from_tables and key not in REGEX_PREFERRED:
            continue  # a table hit is exact; never overwrite it with a guess
        # First *valid* match wins -- not first match. The old code took
        # rx.search() and dropped the field entirely when the validator
        # rejected it, which threw away a good value sitting further down the
        # same document. CPWD NITs lead with a summary table whose header row
        # carries the label without the value ("Sl. No. NIT No. Name of Work
        # ..."), so the leftmost match is routinely the header: `NIT No`
        # captured "Name", failed the has-a-digit check, and the real NIT
        # number two lines later was never looked at. Measured over the band,
        # 148 of the 243 tenders missing nit_no had a valid match later in the
        # document. Capped at 40 candidates so a pathological page cannot make
        # this quadratic.
        for m in itertools.islice(rx.finditer(t), 40):
            # a pattern may offer several alternative phrasings, each with its
            # own capture group; take whichever one actually matched
            val = next((g for g in m.groups() if g), None)
            if val is None:
                continue
            val = val.strip(" .,:;-|–")
            val = re.sub(r"\s+", " ", val)
            val = _clean(key, val)
            if not val or len(val) > 250 or not _valid(key, val):
                continue
            out[key] = val
            break

    if out.get("rate_type"):
        out["rate_type"] = canon_rate(out["rate_type"])

    for src, dst in NUMERIC.items():
        n = _amt(out.get(src))
        if n is not None:
            out[dst] = n

    # EMD is ~2% of estimated cost across virtually every CPWD tender, which
    # makes the ratio a cheap detector for a mis-parsed amount. If it lands far
    # outside the plausible band, try the other source before trusting it.
    def _ratio(ec, em):
        return (em / ec * 100) if (ec and em and ec > 0) else None

    ec, em = out.get("estimated_cost_num"), out.get("earnest_money_num")
    pct = _ratio(ec, em)
    if pct is not None and not (0.1 <= pct <= 10):
        alt = None
        for key, rx in _COMPILED:
            if key == "earnest_money":
                m = rx.search(t)
                if m:
                    alt = _amt(m.group(1))
                break
        if alt and 0.1 <= (_ratio(ec, alt) or 0) <= 10:
            out["earnest_money"], out["earnest_money_num"] = f"{alt:,.0f}", alt
            pct = _ratio(ec, alt)
        else:
            out["emd_ratio_suspect"] = round(pct, 3)
            for k in ("earnest_money", "earnest_money_num"):
                out.pop(k, None)
            pct = None
    if pct is not None:
        out["emd_pct_of_cost"] = round(pct, 3)

    # derived: completion period in days
    p = out.get("period_of_completion")
    if isinstance(p, str):
        m = re.match(r"([0-9]+)\s*(day|week|month|year)", p, re.I)
        if m:
            n, unit = int(m.group(1)), m.group(2).lower()
            out["completion_days"] = n * {"day": 1, "week": 7, "month": 30, "year": 365}[unit]

    # milestones: CPWD tables list them as "1 1/8th ... 2 2/4TH ..." -> count rows
    ms = re.findall(r"\b\d\s*/\s*\d\s*(?:th|TH|nd|ND|rd|RD|st|ST)\s*of\s*(?:Bided|Tendered)", t)
    if ms:
        out["milestone_count"] = len(ms)

    return out


FIELD_ORDER = [
    "nit_no", "name_of_work_pdf", "invited_by_office", "inviting_officer",
    "engineer_in_charge", "accepting_authority", "work_category", "rate_type",
    "estimated_cost", "estimated_cost_num", "earnest_money", "earnest_money_num",
    "emd_pct_of_cost", "cost_of_bid_document", "cost_of_bid_document_num",
    "period_of_completion", "completion_days", "bid_submission_deadline",
    "doc_opening_datetime", "financial_bid_opening", "bid_validity",
    "performance_guarantee", "security_deposit", "water_charges",
    "defect_liability", "milestone_count", "milestones_apply",
    "delay_penalty_cap", "clause_10b_ii",
    "eligible_classes", "eligible_class_text", "water_charges_by",
    "enlisting_authority", "dsc_class", "bid_system", "pre_bid_meeting",
    "mobilization_advance", "price_escalation", "compensation_for_delay",
    "schedule_of_rates", "gst_inclusive", "email", "phone",
]


# --------------------------------------------------------------- scoring
# extract_scored lives here, next to extract(), rather than in the downloader:
# it was previously defined inside cpwd_docs_fetch.py, so cpwd_docs_extract.py
# could not reach it and re-extraction silently wrote fields with NULL scores,
# wiping the confidence data the fetcher had stored. Same reason extract()
# itself lives here -- the two entry points must not drift apart.
def extract_scored(all_text, ocr_text, tables, meta_row=None, ocr_conf=None):
    """Extract fields, attribute each to its source, and score its confidence.

    Provenance is established by differencing three passes rather than by
    threading positions through every regex:
      * a value present in the recovered tables      -> source 'table' (exact)
      * else present using native text only          -> source 'regex'
      * else only appears once OCR text is included  -> source 'ocr' (weakest)
    """
    from cpwd_confidence import score_tender

    native = "\n".join(t for t in all_text if t not in set(ocr_text)) if ocr_text \
        else "\n".join(all_text)
    full = "\n".join(all_text)

    table_fields = extract_tables(tables) if tables else {}
    native_fields = extract(native, tables)
    full_fields = extract(full, tables) if ocr_text else native_fields

    sources = {}
    for k in full_fields:
        # For REGEX_PREFERRED fields a table hit no longer implies the table
        # supplied the value -- the regex may have overridden it. Attributing
        # those to "table" would misreport provenance and, worse, feed the
        # confidence scorer the wrong reason.
        from_table = k in table_fields and (
            k not in REGEX_PREFERRED
            or str(full_fields[k]) == str(table_fields[k]))
        if from_table:
            sources[k] = "table"
        elif k in native_fields:
            sources[k] = "regex"
        else:
            sources[k] = "ocr"

    scored = score_tender(full_fields, sources, meta_row, ocr_conf)
    for k, d in scored.items():
        d["source"] = sources.get(k, "regex")
    return scored
