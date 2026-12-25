# VANDAL BUSINESS — Investor Overview

## Executive summary

VANDAL BUSINESS is an early-stage software project building a multilingual AI operations assistant for customer-facing teams. It is designed to help small and medium-sized businesses prepare consistent, company-informed customer replies across languages without handing decision-making or message delivery over to an autonomous agent.

The initial market focus is Berlin and the wider DACH region, where many businesses serve customers and employ staff across multiple languages. The longer-term product direction is a shared workspace combining customer communication, business knowledge and team permissions.

## The problem we are addressing

Small businesses often face three connected operational frictions:

1. **Language overhead:** customer requests and staff workflows cross language boundaries.
2. **Fragmented company knowledge:** service details, policies and answers live in documents, messages and employees' memory.
3. **Inconsistent communication:** different staff members may respond with different levels of context, clarity and accuracy.

These are product hypotheses to validate with prospective users. This repository does not claim quantified customer pain, market size or validated willingness to pay.

## Proposed solution

VANDAL is designed around a controlled workflow:

1. A team member submits a customer message and language preferences.
2. The service authenticates the user and resolves their company permissions.
3. Relevant company context is selected from authorized business information.
4. AI prepares a structured response draft and highlights uncertainty or missing information where applicable.
5. A human operator reviews, edits and decides what to do next.

**The human remains the decision-maker.** The current product principle is that VANDAL does not autonomously send messages or perform external actions.

## Target customers and initial wedge

**Initial focus:** small and medium-sized businesses in Berlin and DACH that handle recurring customer communication across more than one language.

Potential early customer profiles for discovery—not confirmed customers—include service businesses, installation and delivery operators, property-related services, hospitality and other appointment- or enquiry-driven teams.

**Likely users:** business owners, office administrators and customer-facing employees.

**Buyer hypothesis:** an owner or operations manager who wants more consistent communication and less repetitive drafting work.

The first commercial step should be a narrow pilot with a small number of design partners, not a broad launch across every industry.

## Product differentiation hypotheses

- Multilingual workflow designed for real teams, not just translated interface labels.
- Company-specific answers grounded in approved business context.
- Role-aware access for owners, administrators and employees.
- Human review as a default control, rather than autonomous customer messaging.
- Traceable knowledge lifecycle: sources, review status, versions and retention controls as these capabilities complete validation.

These are intended differentiators. Their commercial advantage must be tested against customer alternatives and competing products.

## Technical foundation

The default branch contains a Python/FastAPI backend foundation with OIDC authentication, server-side identity mapping, company membership authorization and structured draft generation.

The repository also contains active development branches and stacked pull requests for additional capabilities, including tenant isolation, knowledge management, document handling, conversation history, retention and security hardening. Those changes must not be represented as released capabilities until they are merged and validated. The [development status register](DEVELOPMENT_STATUS.md) distinguishes baseline from work in progress.

## Business model — hypothesis, not a forecast

A plausible future model is subscription software priced by company, seats or usage, with plans differentiated by workflow volume, knowledge capacity and administrative controls. Pricing, packaging and gross margins have not been validated.

Before setting a price, the team should test:
- frequency and cost of customer-message handling;
- time saved per reviewed draft;
- quality and correction rates across supported languages;
- willingness to pay by company size and role;
- inference, hosting, support and onboarding costs.

No revenue, ARR, customer count, conversion rate or financial forecast is asserted in this overview.

## Go-to-market learning plan

1. Interview a focused group of Berlin-area businesses with multilingual customer communication.
2. Observe existing workflows and measure time spent drafting, translating and checking answers.
3. Recruit a small design-partner cohort using synthetic or explicitly consented pilot data.
4. Run a time-boxed pilot with clear success measures: review time, acceptance/edit rate, factual correction rate and repeat usage.
5. Convert only after product reliability, data protection and willingness to pay are demonstrated.

## Milestones

| Stage | Evidence required to exit |
|---|---|
| Product foundation | Stable core workflow, authentication and authorization tests |
| Isolated staging | Reproducible deployment, disposable data, verified migrations and secrets handling |
| Design-partner pilot | Consent, data-processing controls, measured workflow outcomes and user feedback |
| Commercial readiness | Support process, pricing evidence, monitoring, backups and incident response |
| Wider launch | Security review, operational readiness and repeatable onboarding |

## What an investor should know today

- This is an early-stage build, not a launched or revenue-generating business claim.
- The repository is public and the engineering work is actively evolving.
- Several capabilities are in open, stacked pull requests and are not yet part of the default-branch release.
- The latest integrated diagnostic snapshot (temporary PR #53, commit `7d31c38dffb05da96be4679d8d5d19b5ec983bc9`) passed 254 tests in GitHub CI, with dependency audit and CodeQL completing successfully. This snapshot remains in open, stacked pull requests and is not merged into the default branch. Live Auth0, staging TLS/scanner operation, scheduled retention and backup/restore evidence remain outstanding.
- No production deployment, independent security certification, customer traction or investment return is claimed.

## Open questions for diligence

- Which first vertical has the strongest, most frequent multilingual workflow pain?
- Which identity, document and messaging integrations are essential for the first paying customers?
- What data-processing and retention model is appropriate for the first pilot?
- What is the measurable cost and quality advantage versus general-purpose AI tools?
- What pricing structure matches demonstrated customer value?

This document is an honest snapshot of product intent and engineering stage. It is not an offer to sell securities or a promise of future performance.
