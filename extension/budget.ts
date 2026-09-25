// Turn budget: stop a task that has run far past where tasks get solved.
//
// Why: across 127 benchmark runs (254 issues, every arm), issues that were solved took a median
// of 18 model turns; 190 of 191 took at most 50. Of the 26 issues that ran past 60 turns, one was
// solved; together they used 48% of all tokens, and their turns after turn 60 alone used 26%.
// One such runaway can decide a session's total.
//
// How: the budget counts model turns per user task. Ten turns before the limit, a one-time
// note asks the agent to bring the code to a consistent state and wrap up. At the limit, every
// further tool call is blocked; the host returns the reason to the model as the tool's error,
// so the agent can only reply with its report, which ends the task. A new user message starts
// a new budget. Unlike the tail guard (which asked the agent to try another way; none of its
// fires was followed by a solve), this lever only ever asks the agent to stop.
//
// Default: off (opt-in with STRATUM_CTX_BUDGET=on). The pre-registered DEV check of 1.1 kept it
// off by default: after a block, OMP background jobs that finished later woke the agent again, and
// one of the two blocked tasks ended 4 turns after the block, where the rule allowed 3.

export const DEFAULT_TURN_BUDGET = 80;
export const WARN_BEFORE = 10;
/** Turns after the limit in which the model still called tools before the run is aborted. */
export const DEFIANT_TURNS_TO_ABORT = 3;

/**
 * STRATUM_CTX_BUDGET: unset, off or 0 = no budget (the default); on or 1 = DEFAULT_TURN_BUDGET turns;
 * an integer 20–10000 sets the limit. Any other value falls back to the default (off).
 */
export function budgetLimit(value: string | undefined): number | undefined {
	const v = value?.trim();
	if (!v) return undefined;
	if (/^(?:0|off|false|no)$/i.test(v)) return undefined;
	if (/^(?:1|on|true|yes)$/i.test(v)) return DEFAULT_TURN_BUDGET;
	const n = Number(v);
	return Number.isSafeInteger(n) && n >= 20 && n <= 10_000 ? n : undefined;
}

export class TurnBudget {
	#turns = 0;
	#warned = false;
	#blocked = 0;
	#defiant = 0;
	#aborted = false;

	constructor(readonly limit: number | undefined, readonly warnBefore = WARN_BEFORE) {}

	get enabled(): boolean {
		return this.limit !== undefined;
	}

	get turns(): number {
		return this.#turns;
	}

	/** Tool calls blocked in the current task. */
	get blocked(): number {
		return this.#blocked;
	}

	/** The limit is reached: further tool calls are blocked. */
	get exhausted(): boolean {
		return this.limit !== undefined && this.#turns >= this.limit;
	}

	/** A new user task starts a fresh budget. */
	newTask(): void {
		this.#turns = 0;
		this.#warned = false;
		this.#blocked = 0;
		this.#defiant = 0;
		this.#aborted = false;
	}

	/**
	 * A turn ended after the limit and the model still called tools (they were blocked). Returns
	 * true once, when this has happened on DEFIANT_TURNS_TO_ABORT turns: the caller then aborts the
	 * run, so a model that ignores the blocks cannot keep spending turns.
	 */
	noteDefiantTurn(): boolean {
		if (!this.exhausted || this.#aborted) return false;
		this.#defiant++;
		if (this.#defiant < DEFIANT_TURNS_TO_ABORT) return false;
		this.#aborted = true;
		return true;
	}

	/** One model call in the current task. */
	noteTurn(): void {
		this.#turns++;
	}

	/** The one-time wrap-up note, once the task is within `warnBefore` turns of the limit. */
	warning(): string | undefined {
		if (this.limit === undefined || this.#warned || this.#turns < this.limit - this.warnBefore) return undefined;
		this.#warned = true;
		const left = Math.max(0, this.limit - this.#turns);
		return `[stratum budget: this task has used ${this.#turns} of its ${this.limit} model turns; ${left} remain. `
			+ "Wrap up now: finish or revert any half-done edit so the code is consistent, run the most relevant tests once, "
			+ "then stop and report what works, what still fails and what you would try next.]";
	}

	/** Once the budget is spent: the reason every further tool call is blocked with (else undefined). */
	blockReason(): string | undefined {
		if (this.limit === undefined || this.#turns < this.limit) return undefined;
		this.#blocked++;
		return `[stratum budget] This task has used ${this.#turns} model turns (the limit is ${this.limit}) without finishing, `
			+ "so tool calls are blocked for the rest of it. Do not call any more tools. Reply with a short report: "
			+ "what you changed, what still fails, and what you would try next. Then end your turn; "
			+ "the user can continue with a new message.";
	}
}
