# Renewal emails (rewritten for Ledgerline Renewal Desk)

Replaces `data_room/docs/templates/renewal.md`. What changed and why:
- **Removed the 2024 "price change at renewal" email.** Its wording ("This adjustment reflects our continued
  investment…", "Dear… We are writing to inform you") was written for the 2024 increase and has been
  reused since. Customers moved to 2025 list at their first renewal after 1 January 2025; the new
  `price_uplift` variant says that plainly, with the old and new per-seat price and the annual total.
- **No calendar link.** The tool books nothing (HubSpot Meetings changes need Renata's approval). The call
  invitation asks for times and the AM sends the invite by hand.
- **No discount, promotion or "special" wording anywhere.** The guardrail check blocks it.
- `{{ai:...}}` slots are short paragraphs the model writes from a redacted payload. They may contain
  only allowed `{{placeholders}}`, no digits. Every sentence that carries a number is written here, in the
  template, and filled in locally by code.

Placeholders filled by code: `{{first_name}}` `{{company}}` `{{account_manager}}` `{{renewal_date}}`
`{{plan}}` `{{seats}}` `{{new_seats}}` `{{unit_price}}` `{{current_price}}` `{{platform_fee}}`
`{{annual_total}}` `{{new_annual_total}}` `{{active_users}}` `{{fee_line}}` (Enterprise only: the platform
fee bullet). Timing sentences chosen by code: `{{change_request}}`, `{{confirm_request}}` and `{{invoice_note}}`.
They name the reply-by date (renewal − 30 days) only when it is at least `min_notice_days` (7) ahead, otherwise
"reply before your renewal on …"; and the invoice date (renewal − 14 days) only while it is still ahead.

<!-- variant: standard -->
Subject: Your Ledgerline renewal on {{renewal_date}}

Hi {{first_name}},

{{ai:opening}}

Your {{plan}} subscription for {{company}} renews on {{renewal_date}}. Here's what renews:
- Plan: {{plan}}
- Seats: {{seats}}
- Price: {{unit_price}} per seat per month
{{fee_line}}- Annual total: {{annual_total}}

{{ai:value_note}}

{{change_request}} If everything looks right, you don't need to do anything: {{invoice_note}}.

{{ai:closing}}

Thanks,
{{account_manager}}

<!-- variant: price_uplift -->
Subject: Your Ledgerline renewal on {{renewal_date}}, and your new per-seat price

Hi {{first_name}},

{{ai:opening}}

Your {{plan}} subscription for {{company}} renews on {{renewal_date}}. Your contract is still on our earlier price list, so at renewal it moves to the current {{plan}} list price: {{unit_price}} per seat per month, up from {{current_price}}.

Here's what renews:
- Plan: {{plan}}
- Seats: {{seats}}
- Price: {{unit_price}} per seat per month
{{fee_line}}- Annual total: {{annual_total}}

{{ai:value_note}}

{{change_request}} Otherwise there's nothing to do: {{invoice_note}}.

{{ai:closing}}

Thanks,
{{account_manager}}

<!-- variant: seat_change -->
Subject: Your Ledgerline renewal on {{renewal_date}}: room for more seats?

Hi {{first_name}},

{{ai:opening}}

Your {{plan}} subscription for {{company}} renews on {{renewal_date}}. You currently have {{active_users}} people active on {{seats}} seats, so you're at or near your seat limit.

Here's what renews today:
- Plan: {{plan}}
- Seats: {{seats}}
- Price: {{unit_price}} per seat per month
{{fee_line}}- Annual total: {{annual_total}}

If you'd like room to grow, we can renew at {{new_seats}} seats instead, at the same {{unit_price}} per seat per month, for an annual total of {{new_annual_total}}. {{confirm_request}} If we don't hear from you, we'll renew at {{seats}} seats.

{{ai:value_note}}

{{ai:closing}}

Thanks,
{{account_manager}}

<!-- variant: call_invitation -->
Subject: Your Ledgerline renewal on {{renewal_date}}: time for a quick call?

Hi {{first_name}},

{{ai:opening}}

{{company}}'s {{plan}} subscription renews on {{renewal_date}}. Before then I'd like to set up a short call to go through how the year has gone and what you need from the next one.

{{ai:call_reason}}

Could you reply with two or three times that suit you over the next couple of weeks? I'll send a calendar invite for whichever works best.

For reference, your current terms are {{seats}} seats on {{plan}} at {{unit_price}} per seat per month{{fee_phrase}}, an annual total of {{annual_total}}.

{{ai:closing}}

Thanks,
{{account_manager}}
