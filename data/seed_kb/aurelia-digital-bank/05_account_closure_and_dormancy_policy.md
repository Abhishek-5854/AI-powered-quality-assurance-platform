---
doc_id: AUR-POL-005
organization: Aurelia Digital Bank
org_slug: aurelia-digital-bank
title: Account Closure, Pending Holds, and Dormancy Policy
category: policy
effective_date: 2026-01-10
version: "1.5"
---

# Aurelia Digital Bank — Account Closure, Pending Holds, and Dormancy Policy (AUR-POL-005)

## 1. Voluntary Account Closure Prerequisites
A checking or savings account can only be closed by a Support Agent if:
1. Customer identity is verified under `AUR-POL-003`.
2. The current and available balances are **\$0.00** (remaining positive balances must be transferred out via ACH or check before closure; negative balances must be settled first).
3. There are **no pending card authorizations, uncleared mobile check deposits, or open disputes**. If pending items exist, the account must be placed in `CLOSURE_PENDING` hold for up to **5 business days** until items settle.

## 2. Post-Closure Disclosures (Mandatory)
- Inform the customer that **recurring direct deposits or automated bill payments** directed to a closed account will automatically bounce/return to the sender.
- Confirm that electronic statements and tax forms (1099-INT) remain accessible via read-only portal login for **7 years** per regulatory record-keeping rules.
- Closed accounts **cannot be reopened** after 30 calendar days; the customer must apply for a new account.

## 3. Dormant & Escheatment Policy
- Accounts with zero customer-initiated activity (logins do not count; deposits, withdrawals, or transfers count) for **18 consecutive months** are flagged `DORMANT`.
- No dormancy fee is charged by Aurelia Digital Bank, but outgoing transfers require fresh KYC re-verification. After **36 months** (or applicable state threshold), unclaimed funds are escheated to the state treasury after 60-day written notice.
