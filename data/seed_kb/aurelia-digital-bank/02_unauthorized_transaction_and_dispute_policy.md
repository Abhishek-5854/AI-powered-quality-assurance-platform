---
doc_id: AUR-POL-002
organization: Aurelia Digital Bank
org_slug: aurelia-digital-bank
title: Unauthorized Transactions, Card Fraud, and Dispute Policy
category: policy
effective_date: 2026-02-01
version: "3.0"
---

# Aurelia Digital Bank — Unauthorized Transactions, Card Fraud, and Dispute Policy (AUR-POL-002)

## 1. Reporting Windows & Customer Liability
- **Debit Card / EFT Unauthorized Transfers:** Customers must report unauthorized electronic transfers within **60 calendar days** of the statement date on which the error appeared to receive full zero-liability protection under Aurelia's Consumer Protection Guarantee.
- Reports filed after 60 calendar days are reviewed on a best-effort basis and are **not guaranteed** automatic reimbursement.

## 2. Immediate Containment Protocol (Mandatory)
When a customer reports an unrecognized or unauthorized card charge, the Support Agent **must perform all three steps in sequence** during the interaction:
1. Verify customer identity per `AUR-POL-003` (2-of-3 MFA checks).
2. **Immediately freeze or permanently cancel** the compromised debit card before opening a dispute claim.
3. Confirm whether any digital wallet tokens (mobile tap-to-pay) should also be suspended.

## 3. Investigation Timeline & Provisional Credit
- **Provisional Credit SLA:** For eligible unauthorized debit/EFT disputes reported within 60 days, Aurelia issues provisional credit within **10 business days** if the investigation is not yet complete.
- **Final Resolution Window:** Standard merchant/network investigations conclude within **45 calendar days** (up to **90 calendar days** for international or newly opened accounts under 30 days old).
- **Pending Authorizations:** Agents **cannot** open a formal chargeback on a `PENDING` authorization. The customer must be advised to wait until the transaction moves to `POSTED` status (typically 1–3 business days), while still freezing the card immediately if fraud is suspected.

## 4. Prohibited Statements
- Agents **must never guarantee** a favorable dispute outcome prior to network/merchant adjudication.
- Agents **must never advise** a customer to share their dispute claim ID or full card number over unencrypted email.
- For confirmed account takeover (unrecognized login + password/MFA change), immediately escalate to **Fraud Operations (`FRD-SEV-1`)** and restrict outgoing ACH/wires.
