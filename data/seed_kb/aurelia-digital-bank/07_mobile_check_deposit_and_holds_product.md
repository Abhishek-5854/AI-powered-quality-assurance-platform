---
doc_id: AUR-PRD-007
organization: Aurelia Digital Bank
org_slug: aurelia-digital-bank
title: Mobile Check Deposit Limits and Funds Availability Holds
category: product_doc
effective_date: 2026-01-12
version: "1.9"
---

# Aurelia Digital Bank — Mobile Check Deposit & Funds Availability (AUR-PRD-007)

## 1. Deposit Limits
- **Core Checking:** **\$2,500.00** per check / **\$5,000.00** rolling 30-day total.
- **Aurelia Plus Checking:** **\$5,000.00** per check / **\$15,000.00** rolling 30-day total.
- **New Accounts (< 30 days open):** Capped at **\$1,000.00** per check regardless of tier.
- **Endorsement Requirement (Mandatory):** Back of check must be signed and clearly labeled **"For Mobile Deposit Only at Aurelia Digital Bank"**. Unendorsed checks are automatically rejected.

## 2. Standard Funds Availability Schedule
- **First \$225.00:** Available the **next business day** (if deposited before **6:00 PM EST** on a business day).
- **Remaining Check Amount:** Standard availability is **2 business days** after the deposit business day.

## 3. Extended Exception Holds (Up to 7 Business Days)
Aurelia may place an extended **7-business-day hold** under any of the following conditions:
- Single check or cumulative daily check deposits exceeding **\$5,525.00**.
- Account opened less than **30 calendar days** ago.
- Two or more returned/bounced checks within the past **6 months**.
- Reasonable suspicion of altered, duplicate, or uncollectible check item.

## 4. Agent Rules on Hold Overrides
- Tier-1 Support Agents **cannot manually release** a check hold before its scheduled release date.
- Only **Check Operations (`CHK-OPS-01`)** may review an early release request if the customer submits verifiable proof from the issuing bank.
