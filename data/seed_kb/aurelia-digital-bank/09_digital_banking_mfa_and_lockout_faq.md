---
doc_id: AUR-FAQ-009
organization: Aurelia Digital Bank
org_slug: aurelia-digital-bank
title: Digital Banking MFA, Account Lockout, and Third-Party Access FAQ
category: faq
effective_date: 2026-01-25
version: "1.3"
---

# Aurelia Digital Bank — Digital Banking MFA & Lockout FAQ (AUR-FAQ-009)

## Q1: Why is my online banking account locked and how do I unlock it?
- Profiles automatically enter a **30-minute soft lock** after **5 consecutive failed password or MFA attempts**.
- Customers can wait 30 minutes or tap **"Unlock via Biometric Selfie"** in the Aurelia App.
- If a profile is in **Security Hard Lock** (triggered by unrecognized device login from a high-risk IP or impossible travel), Tier-1 agents **cannot unlock it**. The agent must verify 2 factors per `AUR-POL-003` and transfer/escalate to **Account Security (`SEC-ACC-01`)** for government-ID video re-verification.

## Q2: Can I change my registered phone number or email without my old device?
- Yes, via the **In-App Identity Recovery Flow** using a live photo of an unexpired government ID plus selfie match.
- Support Agents **must never manually update** a customer's MFA phone number directly over chat or email (`SEC-MFA-04`). Phone number updates without the old device must go through automated biometric ID verification or Account Security review.

## Q3: How do third-party budgeting apps (open banking aggregators) connect safely?
- Aurelia supports **OAuth 2.0 tokenized read-only access** under Open Banking APIs.
- Customers should **never** enter their raw Aurelia password into a third-party scraper. Tokens can be revoked anytime under **Settings → Connected Apps**.
