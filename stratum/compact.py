"""Request-local opaque IDs; never rewrite source text, claims or edit bodies.

The original digests and the bijection remain in local adapter memory. Restore
only typed response fields before the harness performs its normal validation.
This is not appropriate for tasks asking the model to reason about hash values.
"""
from copy import deepcopy
import re

from .core import StratumError, digest, dump


class LocalIds:
    def __init__(self, packet):
        if not isinstance(packet, dict):
            raise StratumError('Compact request must be an object')
        self.packet = deepcopy(packet)
        self.maps = {'ref':{}, 'version':{}}
        self.reverse = {'ref':{}, 'version':{}}
        namespace = digest(dump(packet))[:16]

        def encode(value, kind):
            if kind == 'version' and value is None:
                return None
            if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{64}', value):
                raise StratumError('Compact IDs require canonical SHA256 identifiers')
            if value not in self.maps[kind]:
                # The namespace catches accidental reuse across different
                # requests. IDs are not authorization tokens; full digests and
                # normal scope/version checks remain the validation boundary.
                short = ('r' if kind == 'ref' else 'v') + namespace + '.' + str(len(self.maps[kind])+1)
                self.maps[kind][value] = short
                self.reverse[kind][short] = value
            return self.maps[kind][value]

        for collection in ('evidence', 'decision_evidence'):
            entries = self.packet.get(collection, [])
            if not isinstance(entries, list) or not all(isinstance(e,dict) for e in entries):
                raise StratumError('Evidence must be an array of objects')
            for evidence in entries:
                for field, kind in (('ref','ref'), ('version','version')):
                    if field in evidence:
                        evidence[field] = encode(evidence[field], kind)
        decisions = self.packet.get('decisions', [])
        if not isinstance(decisions, list) or not all(isinstance(d,dict) and isinstance(d.get('refs'),list) for d in decisions):
            raise StratumError('Decisions must contain reference arrays')
        for decision in decisions:
            decision['refs'] = [encode(ref, 'ref') for ref in decision['refs']]
        state = self.packet.get('state', {})
        if not isinstance(state, dict):
            raise StratumError('Request state must be an object')
        versions = state.get('current_versions')
        if versions is not None:
            if not isinstance(versions, dict):
                raise StratumError('Current versions must be an object')
            self.packet['state']['current_versions'] = {path:encode(value,'version') for path,value in versions.items()}
        self.active = any(self.maps.values())
        if self.active:
            if 'id_contract' in self.packet:
                raise StratumError('Request already has an ID contract; do not encode twice')
            self.packet['id_contract'] = 'Copy opaque ref/version IDs exactly into citations or edits.version. IDs are valid only for this request; do not invent IDs.'
            response = self.packet.get('response', {})
            if not isinstance(response, dict):
                raise StratumError('Response protocol must be an object')
            if isinstance(response.get('edits'), list):
                for edit in response['edits']:
                    if isinstance(edit, dict) and 'version' in edit:
                        edit['version'] = 'copy current version ID, or null for a new file'
        self.stats = {'codec':'request_local_ids_v1', 'active':self.active,
                      'original_bytes':len(dump(packet).encode()), 'sent_bytes':len(dump(self.packet).encode()),
                      'ref_ids':len(self.maps['ref']), 'version_ids':len(self.maps['version']),
                      'sent_request_hash':digest(dump(self.packet))}

    def restore(self, answer):
        if not isinstance(answer, dict):
            raise StratumError('Model reply must be an object')
        result = deepcopy(answer)
        def decode(value, kind):
            if kind == 'version' and value is None:
                return None
            if not isinstance(value, str) or value not in self.reverse[kind]:
                raise StratumError(f'Unknown request-local {kind} ID')
            return self.reverse[kind][value]
        def citations(record):
            if 'citations' in record:
                if not isinstance(record['citations'], list):
                    raise StratumError('Citations must be an array')
                record['citations'] = [decode(value,'ref') for value in record['citations']]
        citations(result)
        if 'observations' in result:
            if not isinstance(result['observations'], list):
                raise StratumError('Observations must be an array')
            for observation in result['observations']:
                if not isinstance(observation, dict):
                    raise StratumError('Observation must be an object')
                citations(observation)
        if 'edits' in result:
            if not isinstance(result['edits'], list):
                raise StratumError('Edits must be an array')
            for edit in result['edits']:
                if not isinstance(edit, dict):
                    raise StratumError('Edit must be an object')
                if 'version' in edit:
                    edit['version'] = decode(edit['version'], 'version')
        return result
