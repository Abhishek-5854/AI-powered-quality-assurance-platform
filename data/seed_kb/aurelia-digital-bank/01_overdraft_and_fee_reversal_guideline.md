---
doc_id: AUR-REF-001
organization: Aurelia Digital Bank
org_slug: aurelia-digital-bank
title: Overdraft, NSF, and Fee Reversal Guidelines
category: refund_guideline
effective_date: 2026-01-15
version: "2.1"
---

# Aurelia Digital Bank — Overdraft, NSF, and Fee Reversal Guidelines (AUR-REF-001)

## 1. Standard Fee Schedule
- **Overdraft Fee (OD):** \$35.00 per settled item when available checking balance drops below -\$10.00.
- **Overdraft Grace Buffer:** Transactions resulting in an ending negative balance between -\$0.01 and -\$10.00 incur **\$0.00** fee (No-Fee Cushion).
- **Maximum Daily Cap:** No more than **3 overdraft fees (\$105.00 total)** may be assessed on a single calendar day.
- **NSF (Non-Sufficient Funds) Returned Item Fee:** **\$0.00** — Aurelia Digital Bank eliminated NSF return fees effective January 2026. Agents must never quote an NSF fee.

## 2. Courtesy Fee Waiver Eligibility (Tier-1 Authority)
Tier-1 Support Agents are authorized to approve a **one-time courtesy fee reversal** directly without supervisor approval **only if all of the following conditions are met**:
1. The fee amount does not exceed **\$35.00** (single fee item).
2. The customer has received **zero (0) courtesy waivers in the rolling 12-month period**.
3. The account has been open for at least **60 calendar days** and is currently in active, non-restricted status.
4. No active fraud or compliance hold exists on the profile.

## 3. Bank Error & Merchant Duplicate Reversals
- If an overdraft fee was triggered by a **confirmed bank processing error** (e.g., delayed direct deposit posting past SLA or duplicate internal debit), the agent must classify the reversal as `BANK_ERROR` rather than using the customer's annual courtesy waiver.
- **Tier-1 Limit for Bank Error:** Up to **\$105.00** (3 fees). Above \$105.00 requires **Tier-2 Billing Escalation** (`ESC-BIL-02`).

## 4. Prohibited Agent Behaviors (Mandatory Compliance)
- **Never** promise or execute more than one courtesy waiver within a 12-month rolling window at Tier-1.
- **Never** waive fees exceeding \$35.00 on courtesy grounds without submitting a Tier-2 Escalation ticket.
- **Never** consume a customer's annual courtesy waiver for a confirmed bank system error.
- Reversals post back to the checking account within **1 to 2 business days**.
