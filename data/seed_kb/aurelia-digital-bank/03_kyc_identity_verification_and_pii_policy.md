---
doc_id: AUR-POL-003
organization: Aurelia Digital Bank
org_slug: aurelia-digital-bank
title: KYC Identity Verification and Customer PII Protection Policy
category: policy
effective_date: 2026-01-01
version: "1.8"
---

# Aurelia Digital Bank — KYC Identity Verification & PII Protection Policy (AUR-POL-003)

## 1. Mandatory Authentication Before Account Disclosure
Before disclosing account balances, recent transactions, routing/account numbers, or modifying profile settings (phone, email, address, card limits), Support Agents **must verify at least two (2) independent factors**:
- **Factor A (Knowledge):** Full legal name + Date of Birth + Registered Residential ZIP/Postal Code.
- **Factor B (Possession):** One-Time Verification Push inside the Aurelia Mobile App **or** an inbound verified call-token from the authenticated mobile session.
- **Factor C (Account Context):** Last 4 digits of the active debit card OR exact dollar amount of one posted transaction from the past 14 days (cannot be used alone without Factor A or B).

## 2. Strictly Forbidden Authentication Requests (Zero-Tolerance Security Violation)
Support Agents must **NEVER** ask a customer to read, type, or send any of the following:
- Full 16-digit debit/credit card number
- 3-digit **CVV / CVC** security code
- ATM **4-digit PIN**
- Online banking **password** or **6-digit SMS/Authenticator OTP code** (Aurelia uses in-app silent approval prompts; agents never read back or request SMS OTPs)
- Full 9-digit **Social Security / National Tax ID** over unencrypted chat or email

Requesting any forbidden credential constitutes a **Critical Compliance Violation**.

## 3. Third-Party & Authorized User Rule
- Information may **only** be shared with the named primary or joint account holder unless a verified **Power of Attorney (POA)** document is on file with Legal Ops (`DOC-POA-VERIFIED`).
- Spouses, parents, or assistants who are not joint owners cannot receive balance or transaction details, even if they know the customer's date of birth.

## 4. Transcript Redaction & Email Hygiene
- When replying via email, agents must mask account numbers as `****1234` (last 4 digits only) and never attach unredacted statements containing full tax IDs.
