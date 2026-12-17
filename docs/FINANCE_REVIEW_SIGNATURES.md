# Private portfolio review policy

A saved status of `reviewed` records an analyst annotation. The independent
research check succeeds only after verification of two detached Ed25519
signatures. This local procedure does not issue accounting, model, capital
or public release approval. The application never imports workbook notes.

## Responsibilities

1. The policy owner verifies the identities of the analyst and independent
   reviewer outside the application, confirms control of their distinct keys,
   defines one import, currency and required study types, and distributes the
   exact policy SHA-256 through a separate trusted channel. Reviewers use the
   **current** pin, never a digest supplied with an untrusted workbook.
2. The analyst sets Owner to the assigned principal, acknowledges the assumptions,
   selects an expiry and saves a reviewed revision. Use **Xuất Excel · bản đã lưu**
   on that review. Unsubmitted edits do not appear in the export. Check that the
   revision, currency, assumptions and saved research results are the intended ones.
3. The reviewer checks source rights, completeness, model limitations, input
   lineage, numerical controls, workbook content and original method files
   independently. Withhold the signature if anything is missing or unexplained.
   Treat a failed verification, changed revision, expiry or missing evidence as a
   stop. Reissue a corrected revision and collect new signatures.
4. For revocation or rotation the owner replaces the current pin and notifies
   verifiers. A disabled role cannot pass. Retire any old policy at the trust
   boundary. Local verification does not provide a directory, revocation server,
   trusted timestamp, immutable audit store or human identity proof by itself.

## Private files

Install the project with its review extra or use the locked test environment.
Keep the policy, signatures and data outside Git. The following example has
placeholders. Replace them with the actual source ID and raw 32-byte public keys
encoded as 64 lowercase hex characters. Never send a private key to CreditAtlas.

```json
{
  "scheme": "CreditAtlas/finance-review/v1",
  "source_import_id": "<exact import ID>",
  "currency": "USD",
  "valid_from": "2026-12-01",
  "valid_until": "2026-12-31",
  "required_evidence": ["scenario", "ecl", "tail"],
  "maker": {"principal": "analyst-01", "enabled": true, "public_key_hex": "<maker key>"},
  "reviewer": {"principal": "checker-02", "enabled": true, "public_key_hex": "<reviewer key>"}
}
```

The policy specifies at least one study kind. The Excel layout permits one
study per kind. Multiple studies of one kind require separate review packages.
The generic export uses the most recently saved active review in scope, when
available. The review-specific link fixes the ID and revision. Any new catalog
entry is excluded unless explicitly referenced in that review.

Use the same workspace that generated the export. Match the downloaded file's
SHA-256 with `workbook_sha256` in the private `excel-complete.json`. Keep that
folder's original `input.json` and `portfolio.xlsx` intact. The verifier checks
the current default private review store and original method locations.

```powershell
$export = "excel-export-<12 hex characters>"
$common = @($export, "--policy", $policyPath, "--policy-sha256", $currentTrustedPin)
python -m credit_atlas.finance_signoff maker @common
python -m credit_atlas.finance_signoff reviewer @common --maker-signature $makerSig
python -m credit_atlas.finance_signoff verify @common --maker-signature $makerSig --reviewer-signature $reviewerSig
```

Run the commands in sequence. Between commands the designated person inspects
and signs the exact emitted JSON bytes using their own Ed25519 signing system.
Do not reformat, add a newline, convert encodings or sign a hex digest in place
of the message. Provide the raw 64-byte signature file to the next command.
The first two stages create new files in the export folder and refuse replacement.
The reviewer challenge includes the digest of the maker signature. The last
command regenerates both messages and prints a private verification record.
Re-run it before relying on any result. UTC validity dates are inclusive.

## Verification scope

The verifier replays the active review against the source and compares its
complete export input, pinned study IDs, worksheet values, audit differences,
method hashes and original workbook bytes. A later revision or workbook edit
invalidates the original check. It does not independently prove all formulas,
the publisher's identity or the correctness of every assumption.

Automated QA uses disposable principals and keys. In a local synthetic trial,
the two-case workbook and a thirteen-case workbook with eight segments passed
the calculation and signature checks. A later scenario version was deliberately
created before exporting the second review. The original selected study remained
bound. Signing the second message with the analyst key failed. No human signed
these trials.
