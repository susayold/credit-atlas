# Private retail experiments

These commands read one UTF-8 JSON object from standard input and emit a private JSON report. Use a local controlled workspace. Do not include names, phone numbers or personal data in identifiers. The example objects in the two test files are synthetic.

## P1.06 ? Offer economics

Run python -m credit_atlas.offer_experiment. Use tests/test_offer_experiment.py for a complete payload. Supply the existing affordability schema with an empty proposed payment list. Every offer requires a unique reference, assumption source, annual nominal rate, monthly fee, whole-term PD and matching horizon, LGD, annual funding and capital charges, monthly servicing cost and take-up fraction. Amounts and rates use decimal strings. The only target is first default over the contract. The 365-day delinquency score from P1.02 is ineligible.

The amortising schedule reconciles opening and closing balances and derives monthly default mass from constant conditional hazard. Loss uses opening principal. Survivors pay interest and fees. Funding, capital charges and servicing costs accrue on accounts entering the month. The offer margin weights booked margin by assumed take-up. There is no discounting, early repayment, fee financing, recovery timing or causal acceptance model. The affordability assessment substitutes the contractual payment plus fee and retains the stated income and expense stress. The output never chooses an optimal price.

## P1.08 ? Recorded collections history

Run python -m credit_atlas.collection_history. See tests/test_collection_history.py for the schema. Each event requires a unique reference, source reference, UTC occurrence time and UTC availability. One case uses a single currency. A receipt can reference one earlier promise or remain unallocated. Late cash does not repair an on-time shortfall. The latest recorded delinquency is a dated observation. Intervening days are never imputed.

An assignment records an owner. It does not authenticate an operator. The report displays the recorded timeline and cash less recorded cost. Missing receipt history can change promise status. An event ledger cannot show incremental collection benefit without a counterfactual. No contact, recommendation, automatic assignment or SLA event is created.

Both experiments need authorised source records and independent review. Neither changes the completion register.
