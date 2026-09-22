# Live outcome gate

The first controlled synthetic coding comparisons have run through the installed
CLI's supported existing login: [v1](coding-live-v1.json), [v2](coding-live-v2.json).
They used isolated edit/test/repair runs and checks withheld from model context.
Both arms passed 3/3 tasks; V2 reported 30.1% fewer input tokens for compiled
context. These are small, one-turn development tasks, not the broader outcome
gate below. No credential files or API-key values were read.

Before a live comparison, freeze the following in a machine-readable manifest:

1. Runtime/adapter hashes, corpus snapshots, model identifier, reasoning settings,
   context/output caps, pricing assumptions and allowed wall-clock time.
2. Unseen task set separated from the 12 development queries and the 24 synthetic
   retrieval cases. Include code navigation, multi-file repair, changed facts,
   support-policy exceptions, no-answer cases and adversarial source instructions.
3. Independent task verdicts: executable held-back tests for code changes; exact
   or blinded human-reviewed answer criteria for non-code work. Matching a cited
   reference or retrieving one target sentence is not sufficient.
4. Matched arms: actual native harness baseline, native harness with retrieval
   extension, and standalone compiled sessions. The standalone coding harness now
   has a mutation/verification boundary, but native multi-turn comparisons have
   not been run.
5. Ablations: lexical only, structured extraction, hybrid retrieval, durable task
   decisions, compiled sessions, and optional classifier routing. Do not force a
   classifier into every request: exact mechanical actions require no inference.

Run all arms on identical isolated snapshots. Record failures, retries, local
indexing/model-load/inference costs, latency, all provider calls, cached and
uncached input, output/reasoning tokens and provider-reported usage uncertainty.
Randomize arm order and distinguish warm/cold caches; don't compare a warm arm
with a cold baseline as if caching were a reasoning improvement.

Preflight an explicit live-call allowance and expected maximum spend based on the
selected provider's current pricing. Runtime input units are not an enforceable
dollar cap. Do not rerun failed calls invisibly. Billing can remain unknown for
timeouts/errors; preserve that uncertainty in the report.

Publish both completion rate and cost per independently correct task with sample
size/uncertainty. Count failures as failures, not missing rows. Report whether
savings persist at matched quality. Gate the broad goal on this outcome, not on
passing the development corpus or producing a new CLI.
