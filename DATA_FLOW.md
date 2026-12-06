# DATA_FLOW — what leaves the building, for Legal

**Status: AI calls are OFF by default and blocked for real customer records.** Legal has not approved
any AI vendor for real customer records (COO rule 5). Ticket content may not go to a new vendor
without a DPA that Legal has approved (`docs/sla_policy.md`). The tool is built to work fully without
the model: in mock mode, drafts come from fixed templates and nothing leaves the machine.

## 1. When a model call can happen at all

One gate decides this: `draft/egress.py`, set in `config.yaml` under `ai:`. It fails closed.

| `ai.mode` | `ai.data_source` | `ai.legal_approval_reference` | Model call? |
|---|---|---|---|
| `mock` (shipped default) | any | any | **No.** Canned drafts; no network. |
| `live` | `data_room_fictional` | — | Yes, for building and testing on the invented Scaleworks data room only |
| `live` | `real_customer_records` | empty (shipped default) | **No.** Blocked with "Legal has not approved any AI vendor" |
| `live` | `real_customer_records` | e.g. `LEGAL-2027-014` | Yes, after Legal records the approval |

Only one file in the codebase may open a network connection: `draft/llm.py`, the model client. A test (`tests/test_redaction.py::test_only_one_module_may_touch_the_network`) fails the
build if any other module imports an HTTP or cloud SDK. Every payload passes `assert_clean` inside
the gate, whoever calls it. The tool reads CSV exports and never writes to Stripe, HubSpot or Zendesk.

## 2. Exactly which fields go to the model

Allowlist: `draft/redact.py::RedactedPayload`. Pydantic `extra="forbid"`, so adding a field is a code
change that a test catches. Every value is a fixed category, a rule code, or a placeholder name.
**No customer-specific numbers or dates are sent, and the model may not write any.** Every
sentence that carries a seat count, price, total or date is written by the template
(`templates/renewal.md`) and filled in locally. The model writes only short connecting prose, using
at most five name/date placeholders.

| Field | Values | Why it's needed |
|---|---|---|
| `token` | random 8 hex chars per call | match the reply to the request locally; not derived from any ID |
| `template_variant` | standard / price_uplift / seat_change / call_invitation / call_brief | which kind of text to write |
| `plan` | Core / Growth / Enterprise | plan wording |
| `billing_frequency` | annual / quarterly / monthly | invoice wording |
| `renewal_timing` | under_30_days / 30_to_60_days / 60_to_90_days | urgency of tone |
| `seat_utilisation` | low (<60%) / medium / high (>90%) / unknown | right-sizing or growth wording |
| `usage_trend` | falling / flat / rising / unknown | tone |
| `nps` | promoter / passive / detractor / none | tone |
| `nps_trend` | falling / flat / rising / unknown | tone |
| `price_change` | none / uplift_to_2025_list | whether to explain the 2025 price |
| `seat_change` | none / add / reduce | whether to explain a seat change |
| `risk_drivers` | fixed rule codes from `rules/`, e.g. `very_low_seat_use`, `billing_dispute_recent`. Sent only for call invitations and call briefs; empty for other emails | call topics (never free text) |
| `placeholders` | fixed list: `{{first_name}}`, `{{company}}`, `{{account_manager}}`, `{{renewal_date}}`, `{{plan}}` | where code will put the real values |

### Example payload: the real payload the pipeline built for the call invitation to an Enterprise, top-3 account

Print one yourself with `.venv/bin/python cli.py draft C1096`.

```json
{
  "billing_frequency": "annual",
  "nps": "promoter",
  "nps_trend": "rising",
  "placeholders": ["{{first_name}}", "{{company}}", "{{account_manager}}", "{{renewal_date}}", "{{plan}}"],
  "plan": "Enterprise",
  "price_change": "none",
  "renewal_timing": "60_to_90_days",
  "risk_drivers": ["billing_dispute_recent", "call_account", "very_low_seat_use", "usage_falling", "logins_falling"],
  "seat_change": "none",
  "seat_utilisation": "low",
  "template_variant": "call_invitation",
  "token": "be5f95d0",
  "usage_trend": "falling"
}
```

For a standard renewal email the payload is the same shape, with `risk_drivers: []`.

### What else goes in the request

- **System prompt:** fixed text in `draft/llm.py::SYSTEM_PROMPT`. It contains no customer data (tested). It tells
  the model not to write numbers or dates, not to offer or hint at any discount, credit, waiver or price lock,
  not to threaten collections, and not to mention tickets, payments or survey answers.
- **User message:** the payload JSON plus a fixed one-line instruction per slot (`EMAIL_SLOT_GUIDE` / `BRIEF_SLOT_GUIDE`).
- **Request settings:** model `claude-opus-5-5`, effort `low`, and structured output (`output_config.format` =
  JSON schema). The reply is a JSON object with exactly the requested slots and nothing else.
- **Server-side fallback** (`fallbacks: "default"`): if the model declines a request, Anthropic re-runs it on
  another Claude model. It's the same vendor and the same payload. Legal may want to know that a request
  can be served by more than one Claude model. Set `model.server_side_fallback: false` to turn it off.

### What comes back and what happens to it

The reply is checked before anything else happens. A **guardrail check** (`draft/guardrail.py`) blocks the draft if:
- the model's text contains any digit, `$`, `%`, link or email, or a placeholder it may not use;
- the model's text writes a number, amount or date in words ("twenty", "sixty-eight dollars", "the ninth
  of February", "half"), names a plan other than the account's, or, in an email, mentions money at all
  (price, cost, free, credit, quote, "same rate");
- the final, filled draft contains any number or date that isn't in the offer, any discount wording, a price
  below list, an unfilled placeholder, another customer's name, or a suspension or legal threat.

A blocked draft goes to the review queue with the reasons listed.

## 3. What never leaves

- Customer, contact, account-manager and requester **names**; **emails**; websites
- `customer_id`, invoice, payment, ticket, opportunity and contact **identifiers**
- **Ticket text and subjects** of any kind. Dispute and escalation detection runs locally with regex
  (`dossier/ticket_rules.py`), and only fixed rule codes can reach a payload.
- Seat counts, prices, ARR, invoice amounts, dates, NPS scores and usage figures (only the bands above)
- Industry, country, headcount, payment method, accounting integration (could help re-identify an account)

Checks, all in `tests/test_redaction.py` and run on every commit:
- **Every payload from real dossiers:** every live dossier (98) × every template variant, plus a
  historical run, is serialised and scanned against every customer name, website, contact
  name and email, AM name and ticket requester in the data room.
- **Identifier shapes:** each payload is scanned for patterns shaped like emails, IDs, amounts and dates.
- **Injected identifiers:** a name, email, customer ID, invoice number, ticket ID, amount or date put into a payload is caught.
- **Dispute and overdue accounts:** for every account with a dispute, escalation or overdue invoice,
  none of its ticket IDs, ticket text or invoice IDs appear in the payload.

## 4. Where the model runs

- **Configured provider:** `ai.provider: anthropic`, the Anthropic API called directly. That would be a
  **new vendor** for Ledgerline; nothing in `finance/vendor_bills.csv` is an AI vendor.
- **Alternative:** `bedrock`, the same model family served from AWS. Ledgerline already pays AWS for
  hosting (Amazon Web Services in `vendor_bills.csv`). Whether that agreement covers it is the open question below.
- **Model name:** `config.yaml` → `model.name`.
- **Everything else runs on the AM's or reviewer's machine:** ingest, dossier, rules, dispute
  detection, fill-in, guardrail check and finance handoff. Nothing is stored off-machine.

### The one exception: a fictional-data-only experiment

`experiments/compare_exact_numbers.py` compares placeholder-only drafting with drafting where the model
**is** given the account's numbers (seats, active users, price, annual total, renewal date; still no names
or IDs). Its gate (`draft/egress.py::prepare_exact_numbers_experiment`) refuses unless `ai.mode` is `live`
**and** `ai.data_source` is `data_room_fictional`. It refuses real records **even with** a Legal approval
reference. The app never calls it.

## 5. Open questions for Legal

1. **Does the existing AWS agreement cover a model on Amazon Bedrock?** That includes whether a DPA
   is in place with the right data-processing terms. If yes, we switch `ai.provider` to `bedrock`
   and record the reference in `ai.legal_approval_reference`.
2. **If we use Anthropic directly, is a new DPA needed** even though the payload has no personal data
   and no ticket content? Our view is that the payload is not personal data. It is plan type plus bands,
   with no identifier, and a random token that is never stored with the vendor. Legal should confirm.
3. **Is the per-call payload anonymous or pseudonymous in Legal's view?** It can't be linked back
   without our local mapping, but plan + billing frequency + renewal window narrows the account down.
4. **Retention and training:** is the vendor's zero-retention / no-training commitment needed in writing
   before live use?
5. **The build itself.** The tool was built with an AI coding assistant (Claude Code) working on
   the **fictional** Scaleworks data room. The data room states that every company, person and record is
   invented ("Use any of it, in any way"). During development the assistant read data-room files,
   including ticket text and names. That is fine for invented data. **The same development workflow
   must not be pointed at real exports** without Legal's approval.
6. **Server-side fallback:** is it acceptable that a declined request may be re-run on another Claude model
   from the same vendor? If not, set `model.server_side_fallback: false`. The rule is in the README, and
   `data_source: real_customer_records` stays blocked by default.

## 6. What the person sees and approves

The model's text is never sent to a customer directly. After local fill-in, a guardrail check
(Phase 3) compares every number and date with the offer and blocks discount wording. Then it goes to
the review queue or the mock outbox. Nothing is sent to a real mailbox.
