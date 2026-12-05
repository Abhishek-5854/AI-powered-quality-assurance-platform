---
doc_id: VLT-POL-004
organization: VaultLine Commercial Bank
org_slug: vaultline-commercial-bank
title: KYB Authorized Signer Verification and Role Access Policy
category: policy
effective_date: 2026-01-08
version: "1.7"
---

# VaultLine Commercial Bank — KYB Authorized Signer Verification Policy (VLT-POL-004)

## 1. Business Caller Verification (Mandatory)
Before discussing balances, tax documents, wire statuses, or user permissions on a business account, Support Agents must verify **all three** items:
1. Registered **Legal Business Name** and last **4 digits of the Corporate EIN**.
2. Caller's full name matching an active profile in the **Commercial Entitlements Matrix**.
3. Caller's **Corporate Verification Passcode (6-digit Treasury PIN)** OR live **FIDO2/Mobile Authenticator push approval**.

## 2. Role Boundaries (Bookkeeper vs Authorized Signer)
- **View-Only / Bookkeeper Roles:** May inquire about posted statements, check images, and read-only balances. They **cannot** authorize wire recalls, fee waivers, ACH limit increases, or add/remove corporate sub-users.
- **Authorized Signers / Treasury Admins:** May request operational changes within corporate mandate limits.
- **Never** accept emailed PDF corporate resolutions from an unverified external address to grant signer access; direct the customer to the **Treasury Onboarding Portal** for beneficial-owner KYB sign-off.
