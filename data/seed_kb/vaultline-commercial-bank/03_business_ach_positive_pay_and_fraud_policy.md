---
doc_id: VLT-POL-003
organization: VaultLine Commercial Bank
org_slug: vaultline-commercial-bank
title: Business ACH Positive Pay, Check Fraud, and Exception Policy
category: policy
effective_date: 2026-02-01
version: "2.0"
---

# VaultLine Commercial Bank — Business ACH & Positive Pay Fraud Policy (VLT-POL-003)

## 1. Commercial Liability vs Consumer Rules
- **CRITICAL DISTINCTION:** Commercial business accounts are **NOT** covered by consumer 60-day zero-liability rules.
- Businesses enrolled in **ACH Positive Pay / Check Positive Pay** must review and decision exception items by **11:00 AM EST** on the business day following presentation (**24-hour commercial decision window**).
- Unreviewed exceptions default to **"Return / Pay No"** if configured in strict mode, or **"Pay"** if left on legacy default—agents must verify the entity's Positive Pay profile before advising.

## 2. Unauthorized Business ACH Debit Protocol
- Unauthorized corporate ACH debits must be reported within **24 hours (1 business day)** of settlement via **ACH Return Code `R29` (Corporate Customer Advises Not Authorized)** to preserve automatic interbank return rights.
- Reports received after **1 business day** require a **Commercial Indemnity Recovery Request** (`COM-REC-03`), which is best-effort and **not guaranteed**.
- Agents must immediately verify Authorized Signer status and offer to place an **ACH Debit Block / Filter** on the commercial account.
