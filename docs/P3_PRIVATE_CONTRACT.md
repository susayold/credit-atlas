# Private contract replay (P3.07 and P3.08)

Run python -m credit_atlas.facility_replay with one private JSON object on
stdin and retain stdout privately. See tests/test_facility_replay.py for
the complete synthetic schema. Never commit inputs, private references or
results. The SEC catalog and maturity buckets do not supply these inputs.

Scope is one versioned amortisation schedule in one currency, one minimum
DSCR test and a signed definition that counts scheduled principal plus
interest. Enter opening principal immediately before period_start, all
due dates through maturity in order, and payments since period_start
allocated by due_ref and component. Combine same-day instalments before
import. No revolving draws, fees, changes to the covenant formula or balance acceleration.
The reported closing principal is contractual. Past due uses unpaid
components strictly before the as_of date. Late payments are retained
with their dates and never reduce the contractual denominator.

Enter signed base cash available for debt service before adjustments.
Use globally distinct item references, pseudonymous source references
and known_on dates for all entries. An adjustment needs its own source
and the matching category in the contract. Caps apply across entries
within this test. Below minimum means negative arithmetic headroom.
No service means no ratio. The model does not verify signatures,
cash completeness, overlapping sources, amendments, waiver or cure
rights. Review those independently. No legal breach determination
is produced. These synthetic tests do not qualify a real issuer.

## Schedule versions

See the revised and relief fixtures in tests/test_facility_replay.py for
complete inputs. The optional amendments array is ordered by effective
date. Each signed document references the previous version and supplies
a complete new schedule starting on or after its effective date. Only
prospective amendments known by their effective date are supported.
Outstanding scheduled principal must be preserved. Prior due rows,
including arrears, stay intact. A payment allocated to a retired row
requires separate investigation and cannot be silently transferred.
The ledger records superseded dates, replacement terms, principal,
interest difference and the DSCR at each version on the same test inputs.

## Declared waiver and cure

The optional relief object binds the facility, covenant clause, test date
and current schedule. Set either unused entry to null. The inclusive
effective and through dates describe only the declared window at the
reporting cutoff. Independent signed references are required. Provide
distinct transaction-level source references for post-test cure cash.
This narrow calculation accepts only an explicitly permitted addition
to CFADS with a cumulative cash cap. It shows the illustrative result
of receipts within the declared window, even if that window has since
ended. The original headroom and below-minimum flag remain visible.
Neither a waiver nor a cure automatically resolves a legal breach.
