---
doc_id: VLT-POL-002
organization: VaultLine Commercial Bank
org_slug: vaultline-commercial-bank
title: Commercial Wire Dual-Control and Callback Verification Policy
category: policy
effective_date: 2026-01-15
version: "3.1"
---

# VaultLine Commercial Bank — Commercial Wire & Dual-Control Policy (VLT-POL-002)

## 1. Cutoff Times & Standard Fees
- **Domestic Commercial Wire Cutoff:** **5:30 PM EST** on Federal Reserve business days (**\$18.00** outgoing; **\$0.00** on Enterprise Treasury).
- **International SWIFT Wire Cutoff:** **4:00 PM EST** (**\$35.00** outgoing).

## 2. Mandatory Dual-Control Authorization
- Every outgoing commercial wire exceeding **\$25,000.00** requires **Dual-Control Approval**: one Authorized Initiator submits the wire, and a second independent Authorized Approver signs it via **Hardware FIDO2/OTP Token**.
- Support Agents **must NEVER bypass or temporarily disable dual-control** upon email or phone request, even from a company CEO or CFO.

## 3. Out-of-Band Callback Verification (> \$50,000)
- Wires exceeding **\$50,000.00** to a **first-time beneficiary** trigger an automatic **Security Hold** until Commercial Wire Ops completes an **out-of-band callback** to the pre-registered primary phone number on file (never a number provided in the same email thread).
- Agents must never quote an estimated release time shorter than **2 business hours** during an active callback hold.
