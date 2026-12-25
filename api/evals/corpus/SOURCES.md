# Evaluation corpus

Six public PDFs (310 pages) that may be redistributed. They were chosen to look like the documents people keep
private: security policies, a tax guide full of dollar limits and tables, and a technical manual with exact
command names. Page numbers in `../testset.jsonl` are PDF page indices starting at 1 (not the printed page labels).

| File | Document | Pages | Licence | Source | SHA-256 |
|---|---|---|---|---|---|
| `nist-csf-2.0.pdf` | NIST CSWP 29, The NIST Cybersecurity Framework (CSF) 2.0 (Feb 2024) | 32 | US Government work, not subject to copyright in the United States (17 U.S.C. 105) | <https://nvlpubs.nist.gov/nistpubs/CSWP/NIST.CSWP.29.pdf> | `3c31f46fee98cac0…` |
| `nist-sp-800-63b-4.pdf` | NIST SP 800-63B-4, Digital Identity Guidelines: Authentication and Authenticator Management (Jul 2025) | 129 | US Government work, not subject to copyright in the United States (17 U.S.C. 105) | <https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-63B-4.pdf> | `d9ab89576b5ae2cf…` |
| `nist-sp-800-61r3.pdf` | NIST SP 800-61r3, Incident Response Recommendations and Considerations for Cyber Risk Management (Apr 2025) | 48 | US Government work, not subject to copyright in the United States (17 U.S.C. 105) | <https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-61r3.pdf> | `e5593d6bb85daece…` |
| `nist-ai-rmf-1.0.pdf` | NIST AI 100-1, Artificial Intelligence Risk Management Framework (AI RMF 1.0) (Jan 2023) | 48 | US Government work, not subject to copyright in the United States (17 U.S.C. 105) | <https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf> | `7576edb531d98488…` |
| `irs-pub-15b.pdf` | IRS Publication 15-B, Employer's Tax Guide to Fringe Benefits, for use in 2026 | 36 | US Government work, public domain in the United States (17 U.S.C. 105) | <https://www.irs.gov/pub/irs-pdf/p15b.pdf> | `a0af8513d6f45e65…` |
| `postgresql-17-backup-and-restore.pdf` | PostgreSQL 17 Documentation: Legal Notice + Chapter 25, Backup and Restore (PDF pages 2 and 824-839 of the A4 manual) | 17 | PostgreSQL License (copyright notice and licence text are on page 1 of the excerpt) | <https://www.postgresql.org/files/documentation/pdf/17/postgresql-17-A4.pdf> | `a48924ab7eae76b7…` |

Total: 310 pages.

The PostgreSQL excerpt was cut from the full manual with pypdfium2 (`PdfDocument.import_pages`), keeping the
Legal Notice page so the licence travels with the excerpt. All other files are unmodified downloads (December 2026).
