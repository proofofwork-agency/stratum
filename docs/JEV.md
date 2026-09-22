# Jev: research and adoption decision

Reviewed 2026-09-21 against TypeSafe's own documentation. No Jev inference calls
were made, no keys were requested, and no runtime integration was installed.

## What it is

Jev is a remote decision model, not a coding harness or code generator. It accepts
state and typed questions: Choice selects a supplied option, Score evaluates a
rubric, and Noul estimates a yes/no probability. Questions can share one request.
This makes it a candidate for selecting a model, not a replacement for the model
that writes the patch. [Introduction](https://docs.typesafe.ai/introduction)

The direct contract is `POST https://api.typesafe.ai/v1/systemone` with
`state`, `model`, and `questions`, returning answers and usage. This is not the
chat-completion contract used by Stratum's current `model.py`; pointing that
adapter at Jev would not work. [API reference](https://docs.typesafe.ai/api)

The model page currently lists `jev-1.13.0` at **$0.042 per million input tokens**,
with free output. It specifies 64k tokens for the whole request and 32k for state
plus the longest question. Pin a version and record the actual returned version;
aliases can move. SDKs retry by default, so an integration must explicitly bound
and account for attempts. These are published service terms, not measured bills
or guaranteed access for this workspace. [Models](https://docs.typesafe.ai/models)

## What not to infer

- A valid option is not necessarily the right option. Confidence is derived from
  the output distribution, not a measured probability that our coding task will
  pass. Thresholds require domain evaluation. [Confidence](https://docs.typesafe.ai/confidence)
- TypeSafe documents weaknesses involving indirection, arithmetic, irrelevant
  long inputs and adversarial content. It does not generate patches. These matter
  for complex repositories and untrusted source files. [Known limitations](https://docs.typesafe.ai/model-jaggedness/jev-1.13)
- The advertised 193.6× speed and 444.6× cost factors come from vendor workflow
  evaluations, not complete coding tasks. The vendor calls them the higher end
  of expected real-world gains; reference probabilities come from larger models,
  not independently executed code acceptance tests. They cannot be transferred
  to Stratum. [Launch methodology](https://typesafe.ai/blog/introducing-system-one-models-and-jev)

## Decision: keep optional and out of the trust boundary

First improve and measure a fixed-model coding baseline. Later evaluate Jev in
shadow mode: it suggests a route, but the existing configured route executes.
Shadow agreement is only diagnostic; whether a suggested cheaper route succeeds
requires actual matched executions on the frozen task set.

If adopted, the routing input would be a bounded packet containing task intent,
requirements, repair phase, observed failure categories and operator-approved
model capabilities. It would not include full transcript history. Freeze routes
for an attempt; do not switch models after every tool result without a separate
experiment establishing a benefit. Minimize source disclosure to the new service.

Local software owns the route allowlist, credentials, spending limits and
fallback. Malformed/out-of-list answers, timeout or low confidence choose an
explicit operator-configured fallback or stop. They never authorize a new model,
broaden writable paths, waive evidence checks, approve tests or promote a patch.
Required context cannot be deleted on a classifier's recommendation.

Start with the narrow question: which of these already measured model profiles
should attempt this task? Do not ask Jev to compute prices, count tokens, prove
correctness, certify citation entailment or replace deterministic checks.

## Economics and acceptance gate

An illustrative 2,000-input-token routing request costs $0.000084 at the listed
direct rate; this excludes transport latency and downstream work. The critical
cost is a bad route, not the classifier's tiny invoice.

For a simplified cheap-first route, let R be routing cost, L the cheap attempt,
H the expensive attempt, and p the fraction that escalate. Expected model cost
is `R + L + p*H`; always using the expensive model costs `H`. Routing only wins
this simplified cost comparison when `R + L < (1-p)*H`. Undetected wrong answers,
extra review, changed task success and latency invalidate that simple conclusion.

Evaluate at least: fixed strong model, fixed cheap model with observed-test
escalation, deterministic routing, and Jev routing. Hold task inputs, edit
protocol, acceptance tests and permissions constant. Include every routing call,
retry, failed attempt, escalation, output and unknown receipt. Measure verified
completion rate, cost per verified completion and latency; tune on development
tasks and judge on separate held-out tasks. Pin router and downstream versions.

Do not enable routing by default until it improves whole-task economics at the
predeclared quality gate. A lower-priced selection, confident answer or shorter
request alone is not that evidence.
