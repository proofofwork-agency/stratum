"""Accounting projections: partial usage is never reported as complete or free."""
import math


def coding_report(state):
    attempts = state.get('rounds', [])
    normalized = []
    for attempt in attempts:
        usage = attempt.get('usage')
        usage = usage if isinstance(usage, dict) else {}
        if usage.get('source') == 'codex_cli_reported':
            raw = usage.get('raw')
            raw = raw if isinstance(raw, dict) else {}
            item = {key:raw.get(key) for key in ['input_tokens','cached_input_tokens','output_tokens']}
            item.update(provider_calls=usage.get('provider_requests'), estimated_cost_usd=None)
        elif usage.get('source') == 'provider_reported':
            item = {key:usage.get(key) for key in ['input_tokens','cached_input_tokens','output_tokens','provider_calls','estimated_cost_usd']}
        elif state.get('agent_mode') and all(key in usage for key in ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens')):
            item = {'input_tokens': usage['input'] + usage['cacheRead'] + usage['cacheWrite'],
                    'cached_input_tokens': usage['cacheRead'],
                    'output_tokens': usage['output'],
                    'provider_calls': attempt.get('provider_turns'),
                    'estimated_cost_usd': usage.get('estimated_cost_usd')}
        else:
            item = {}
        for key in ['input_tokens','cached_input_tokens','output_tokens','provider_calls']:
            if type(item.get(key)) is not int or item[key] < 0:
                item[key] = None
        if (item['cached_input_tokens'] is not None and item['input_tokens'] is not None
                and item['cached_input_tokens'] > item['input_tokens']):
            item['cached_input_tokens'] = None
        price = item.get('estimated_cost_usd')
        if type(price) not in {int, float} or not math.isfinite(price) or price < 0:
            item['estimated_cost_usd'] = None
        normalized.append(item)
    metrics = {}
    for key in ['input_tokens','cached_input_tokens','output_tokens','provider_calls','estimated_cost_usd']:
        values = [row.get(key) for row in normalized]
        metrics[key] = {'total':sum(values) if all(v is not None for v in values) else None,
                        'known_subtotal':sum(v for v in values if v is not None),
                        'unknown_attempts':sum(v is None for v in values)}
    incoming, outgoing = metrics['input_tokens']['total'], metrics['output_tokens']['total']
    return {'run':state['run'], 'status':state['status'], 'historical_record':True,
            'verification':'historical_receipt_not_revalidated',
            'verified_outcome':state.get('verified_outcome', False),
            'adapter_invocations':0 if state.get('agent_mode') else len(attempts),
            'agent_invocations':len(attempts) if state.get('agent_mode') else 0,
            'owned_input_units':state.get('input_units',0),
            'agent_model_tokens':state.get('model_tokens') if state.get('agent_mode') else None,
            'owned_input_meter':state.get('meter'), 'limits':state.get('limits'),
            'reported_usage':metrics, 'input_plus_output_tokens':incoming+outgoing if incoming is not None and outgoing is not None else None,
            'billed_cost_usd':None,
            'index_and_retrieval_bytes':sum(a.get('context_stats',{}).get('local_bytes_read',0) for a in attempts) if all('context_stats' in a for a in attempts) else None,
            'verification_executions':len(state.get('receipts',[])),
            'verifier_latency_ms':round(sum(r.get('latency_ms',0) for r in state.get('receipts',[])),2),
            'notes':['Owned units exclude transport/provider framing.',
                     ('Agent mode reports OMP logical input, cache reads/writes and provider turns.'
                      if state.get('agent_mode') else
                      'CLI totals include its instruction overhead; internal provider request count may be unknown.'),
                     'Price-based estimates are not invoices; missing usage is not zero.',
                     'Local byte metric excludes workspace copying, full verification manifests and OS/internal model I/O.']}
