"""Built-in realistic enterprise sample packs for instant live demos.

Clearly labeled as sample scenarios so users and judges can test CiteShield
immediately (PDF + Spreadsheet + Internal Memo with planted cross-source conflicts)
before or alongside uploading/pasting their own real URLs and documents.
"""

from __future__ import annotations

DEMO_CASES: dict[str, dict] = {
    "release_readiness": {
        "title": "UPI AutoPay v3 Launch — Release Readiness Review (Sample Pack)",
        "suggested_question": (
            "Should we approve the UPI AutoPay v3 production launch on Jan 15? "
            "Verify the budget math, flag every contradiction across the PRD, QA sheet, "
            "and security memo, and cite exact pages/rows."
        ),
        "sources": [
            {
                "label": "UPI_AutoPay_v3_PRD.pdf (Sample PDF)",
                "kind": "pdf",
                "format": "text",
                "url": "sample://UPI_AutoPay_v3_PRD.pdf",
                "pages": [
                    {
                        "locator": "p.1",
                        "text": (
                            "UPI AutoPay v3 Executive PRD — Payments Platform Team. "
                            "Target GA launch date: 15 January 2027. "
                            "Approved launch budget: ₹42.0 Lakhs across infrastructure, audit, and rollout. "
                            "Expected merchant onboarding uplift: +18% conversion within 30 days. "
                            "Target API p99 latency SLA: 220 ms."
                        ),
                    },
                    {
                        "locator": "p.2",
                        "text": (
                            "Security & Compliance Sign-off Requirements: "
                            "All P0 and P1 security vulnerabilities must be resolved before GA launch. "
                            "NPCI certification completed on 28 November 2026. "
                            "Rollback SLA: automated traffic drain within 5 minutes."
                        ),
                    },
                    {
                        "locator": "p.3",
                        "text": (
                            "Rollout Plan: Phase 1 canary at 10% merchant traffic for 48 hours, "
                            "Phase 2 at 50%, Phase 3 at 100%. On-call lead: Arjun Nair. "
                            "Customer support readiness confirmed for 24x7 mandate retries."
                        ),
                    },
                ],
            },
            {
                "label": "Launch_Budget_and_QA_Tracker.csv (Sample Sheet)",
                "kind": "spreadsheet",
                "format": "csv",
                "url": "sample://Launch_Budget_and_QA_Tracker.csv",
                "content": (
                    "Category,Line Item,Owner,Status,Estimated_INR_Lakhs,Notes\n"
                    "Infra,Cloud Run & Redis cluster scale-up,Priya,Approved,18.5,Region asia-south1\n"
                    "Security,External pen-test & re-verification,Karan,In Progress,14.0,Re-test ends 22 Jan 2027\n"
                    "Compliance,NPCI sandbox & cert renewal,Meera,Approved,6.5,Cleared\n"
                    "LoadTest,Peak TPS synthetic load harness,Rohan,Approved,8.0,Measured p99 = 385 ms at 4k TPS\n"
                    "Support,Merchant migration playbooks,Sneha,Approved,4.5,Ready\n"
                    "QA_Blocker,SEC-412 Webhook signature bypass (P0),Karan,OPEN,0,Fix merged to staging only\n"
                    "QA_Blocker,PAY-889 Duplicate debit on timeout (P1),Rohan,OPEN,0,Repro 1 in 2400 retries\n"
                ),
            },
            {
                "label": "CISO_Go_NoGo_Memo.txt (Sample Memo)",
                "kind": "memo",
                "format": "text",
                "url": "sample://CISO_Go_NoGo_Memo.txt",
                "pages": [
                    {
                        "locator": "¶1",
                        "text": (
                            "Internal Memo — From: CISO Office (18 Dec 2026). "
                            "Subject: UPI AutoPay v3 Launch Gate. "
                            "Security cannot approve a 15 January 2027 GA launch while SEC-412 (P0 webhook signature bypass) "
                            "remains open in production branch and external pen-test re-verification is scheduled to finish on 22 January 2027."
                        ),
                    },
                    {
                        "locator": "¶2",
                        "text": (
                            "Performance & Budget Note: Finance capped this launch at ₹42.0 Lakhs. "
                            "Engineering also updated the recommended GA date to 29 January 2027 unless SEC-412 and PAY-889 are closed "
                            "and p99 latency drops below 250 ms."
                        ),
                    },
                ],
            },
        ],
    },
    "vendor_audit": {
        "title": "Cloud AI Vendor RFP vs Finance Sheet (Sample Pack)",
        "suggested_question": (
            "Audit all three vendor documents: compute the true annual cost from the spreadsheet, "
            "flag every contradiction with the RFP PDF and legal memo, and give a recommendation with citations."
        ),
        "sources": [
            {
                "label": "NimbusAI_Enterprise_Proposal.pdf (Sample PDF)",
                "kind": "pdf",
                "format": "text",
                "url": "sample://NimbusAI_Enterprise_Proposal.pdf",
                "pages": [
                    {
                        "locator": "p.1",
                        "text": (
                            "NimbusAI Enterprise Proposal — Prepared for FinStack India. "
                            "Total Annual Contract Value (all-inclusive): $84,000/year. "
                            "Uptime SLA Guarantee: 99.95% monthly uptime. "
                            "Data residency: Primary hosting in Mumbai (asia-south1)."
                        ),
                    },
                    {
                        "locator": "p.2",
                        "text": (
                            "Security Certifications: SOC 2 Type II certified (report dated Oct 2026). "
                            "Zero customer data retained for model training. "
                            "Support response SLA: 15 minutes for Sev-1 incidents."
                        ),
                    },
                ],
            },
            {
                "label": "Procurement_Cost_Breakdown.csv (Sample Sheet)",
                "kind": "spreadsheet",
                "format": "csv",
                "url": "sample://Procurement_Cost_Breakdown.csv",
                "content": (
                    "Line_Item,Billing_Cycle,Annual_Cost_USD,Mandatory,Notes\n"
                    "Base Platform License (250 seats),Annual,60000,Yes,Quoted discount applied\n"
                    "Managed Vector DB Add-on,Annual,18000,Yes,Required for RAG ingestion\n"
                    "Mumbai Data Residency Surcharge,Annual,12000,Yes,US region is default otherwise\n"
                    "24x7 Sev-1 Support Tier,Annual,9500,Yes,Standard tier is 4-hour SLA\n"
                    "SOC2 Type II Bridge Letter,One-time,4500,Yes,Audit still in progress\n"
                ),
            },
            {
                "label": "Legal_Redline_Notes.txt (Sample Memo)",
                "kind": "memo",
                "format": "text",
                "url": "sample://Legal_Redline_Notes.txt",
                "pages": [
                    {
                        "locator": "¶1",
                        "text": (
                            "Legal Review — 17 Dec 2026. Section 4.2 of the Master Services Agreement caps uptime credits at "
                            "99.5% monthly availability (not 99.95% as cited in the sales deck)."
                        ),
                    },
                    {
                        "locator": "¶2",
                        "text": (
                            "Vendor counsel confirmed SOC 2 Type II audit completion is targeted for Q2 2027; "
                            "currently they only hold SOC 2 Type I. Contract draft also routes failover logs through us-central1."
                        ),
                    },
                ],
            },
        ],
    },
}
