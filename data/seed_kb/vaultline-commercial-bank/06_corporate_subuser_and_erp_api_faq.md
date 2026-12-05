---
doc_id: VLT-FAQ-006
organization: VaultLine Commercial Bank
org_slug: vaultline-commercial-bank
title: Corporate Sub-User Roles, ERP Sync, and Multi-Entity FAQ
category: faq
effective_date: 2026-01-22
version: "1.2"
---

# VaultLine Commercial Bank — Corporate Sub-Users & ERP API FAQ (VLT-FAQ-006)

## Q1: How do Treasury Admins configure maker-checker sub-user limits?
- Treasury Admins can create up to **50 sub-users** under **Admin → Entitlements → Role Templates** and assign per-transaction and daily approval limits per subsidiary account.
- Changes to approval thresholds above **\$100,000.00** require dual-admin sign-off and take effect after a **12-hour cooling-off period**.

## Q2: How does ERP reconciliation (CSV / BAI2 / ISO 20022) sync work?
- Enterprise Treasury supports automated **BAI2 and ISO 20022 camt.053** end-of-day feeds generated at **11:30 PM EST**, plus **SFTP & mTLS webhook** delivery.
- Support Agents must never ask for or reset a company's **API Client Secret** over phone or email; secrets can only be rotated inside the **Developer Console** by a verified Treasury Admin.
