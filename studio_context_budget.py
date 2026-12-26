'''Independent, standard-library-only multi-agent context budget and sharing policy.

Two independent concerns:

1. Budget: a thread-safe reservation ledger for strict, validated plan limits
   (request count, reserved output tokens, optional monotonic deadline,
   per-agent and shared output caps). Reserve and settle are atomic; reservation
   ids are unique and duplicate settlement is rejected; only provider-reported
   usage is recorded and unknown usage is held pessimistically; token counts are
   never inferred from text.

2. Context sharing: ContextPolicy, ApprovalLedger and ContextComposer implement
   explicit, approval-gated sharing. Recipients are bound to an exact agent id,
   provider endpoint and model. Sharing requires an exact previously granted
   approval scope, and selection is digest-verified, deduplicated and bounded by
   a UTF-8 byte limit that is independent of any token budget. Selection never
   truncates a file and reports every omitted item with a reason.

No filesystem or network IO happens here, and no API key, prompt or private
artifact content is stored in any budget or audit snapshot. Prior task messages
are treated as untrusted data, never as permission.
'''
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Callable, Dict, Mapping, Optional, Tuple

__all__ = [
    'BudgetError', 'PlanError', 'ExhaustedError', 'DeadlineError', 'CancelledError',
    'ReservationError', 'UnknownReservationError', 'DuplicateReservationError',
    'ApprovalError', 'RecipientError',
    'UNKNOWN', 'MAX_AMOUNT', 'elapsed_deadline',
    'BudgetPlan', 'Reservation', 'Settlement', 'BudgetSnapshot', 'Budget',
    'Recipient', 'ArtifactRef', 'ShareScope', 'ApprovalLedger',
    'ContextPolicy', 'SelectedArtifact', 'OmittedArtifact', 'ComposedContext',
    'ContextComposer',
]

MAX_AMOUNT = 2 ** 63 - 1
MAX_ID_CHARS = 200
MAX_ENDPOINT_CHARS = 1000

_AGENT_ID_RE = re.compile(r'^[A-Za-z0-9_.:-]{1,200}$')
_ARTIFACT_ID_RE = re.compile(r'^[A-Za-z0-9_.:/-]{1,200}$')
_RESERVATION_ID_RE = re.compile(r'^[0-9a-f]{8,64}$')
_SHA256_RE = re.compile(r'^[0-9a-f]{64}$')


class _Unknown:
    __slots__ = ()
    def __repr__(self):
        return 'UNKNOWN'


UNKNOWN = _Unknown()


class BudgetError(Exception):
    '''Base class for every error raised by this module.'''


class PlanError(BudgetError):
    '''A budget plan or argument is invalid (bad bound, amount, id or deadline).'''


class ExhaustedError(BudgetError):
    '''A reservation would exceed a known cap.'''


class DeadlineError(BudgetError):
    '''A reservation was attempted past the plan deadline.'''


class CancelledError(BudgetError):
    '''An operation was attempted on a cancelled budget or reservation.'''


class ReservationError(BudgetError):
    '''Base class for reservation ledger errors.'''


class UnknownReservationError(ReservationError):
    '''A reservation id is unknown or malformed.'''


class DuplicateReservationError(ReservationError):
    '''A reservation was settled or cancelled more than once.'''


class ApprovalError(BudgetError):
    '''Sharing was attempted without an exact, granted approval scope.'''


class RecipientError(BudgetError):
    '''A recipient is not covered by the context policy.'''


def _require_int(value, name, minimum=0, maximum=MAX_AMOUNT):
    if isinstance(value, bool) or not isinstance(value, int):
        raise PlanError(f'{name} must be an integer, not {type(value).__name__}')
    if value < minimum or value > maximum:
        raise PlanError(f'{name} must be between {minimum} and {maximum}')
    return value


def _require_text(value, name, max_chars=MAX_ID_CHARS, allow_empty=False):
    if not isinstance(value, str):
        raise PlanError(f'{name} must be a string, not {type(value).__name__}')
    if not allow_empty and not value:
        raise PlanError(f'{name} must not be empty')
    if len(value) > max_chars:
        raise PlanError(f'{name} exceeds {max_chars} characters')
    if any(ord(c) < 32 for c in value):
        raise PlanError(f'{name} contains control characters')
    return value


def _require_agent_id(value):
    _require_text(value, 'agent_id')
    if not _AGENT_ID_RE.fullmatch(value):
        raise PlanError('agent_id contains unsupported characters')
    return value


def _require_artifact_id(value):
    _require_text(value, 'artifact_id')
    if not _ARTIFACT_ID_RE.fullmatch(value):
        raise PlanError('artifact_id contains unsupported characters')
    return value


def _require_sha256(value):
    _require_text(value, 'sha256', max_chars=64)
    value = value.lower()
    if not _SHA256_RE.fullmatch(value):
        raise PlanError('sha256 must be a 64-character lowercase hex digest')
    return value


def _require_deadline(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PlanError('deadline must be a finite number')
    value = float(value)
    if value != value or value in (float('inf'), float('-inf')):
        raise PlanError('deadline must be finite')
    return value


def _require_reservation_id(value):
    if not isinstance(value, str) or not _RESERVATION_ID_RE.fullmatch(value):
        raise ReservationError('reservation id must be 8-64 lowercase hex characters')
    return value


def elapsed_deadline(seconds, clock=time.monotonic):
    '''Return an absolute monotonic deadline the given number of seconds from now.'''
    secs = _require_deadline(seconds)
    if secs < 0:
        raise PlanError('elapsed seconds must not be negative')
    return clock() + secs


def _normalize_usage(value, name):
    if value is UNKNOWN:
        return UNKNOWN
    return _require_int(value, name)


@dataclass(frozen=True)
class BudgetPlan:
    '''Immutable, validated plan limits.

    deadline is an absolute monotonic timestamp; use elapsed_deadline() to build
    one from a duration.
    '''
    max_requests: int
    max_output_tokens: int
    per_agent_output_tokens: Mapping[str, int] = field(default_factory=dict)
    deadline: Optional[float] = None

    def __post_init__(self):
        object.__setattr__(self, 'max_requests', _require_int(self.max_requests, 'max_requests'))
        object.__setattr__(self, 'max_output_tokens', _require_int(self.max_output_tokens, 'max_output_tokens'))
        per = {}
        for agent, cap in (self.per_agent_output_tokens or {}).items():
            _require_agent_id(agent)
            per[agent] = _require_int(cap, f'per_agent_output_tokens[{agent!r}]')
        object.__setattr__(self, 'per_agent_output_tokens', MappingProxyType(dict(sorted(per.items()))))
        if self.deadline is not None:
            object.__setattr__(self, 'deadline', _require_deadline(self.deadline))


@dataclass(frozen=True)
class Reservation:
    '''Immutable reservation handle. Never carries prompts or content.'''
    reservation_id: str
    agent_id: str
    requests: int
    output_tokens: int
    created_at: float


@dataclass(frozen=True)
class Settlement:
    '''Immutable settlement result; actual usage is None when unknown.'''
    reservation_id: str
    agent_id: str
    state: str
    reserved_output_tokens: int
    reserved_requests: int
    actual_output_tokens: Optional[int] = None
    actual_input_tokens: Optional[int] = None
    unknown: bool = False
    over_reservation: bool = False
    recorded_at: float = 0.0


@dataclass(frozen=True)
class BudgetSnapshot:
    '''Immutable, externally visible view. Contains no prompts or secrets.'''
    max_requests: int
    max_output_tokens: int
    per_agent_output_tokens: Mapping[str, int]
    deadline: Optional[float]
    cancelled: bool
    cancel_reason: str
    requests_active: int
    requests_settled: int
    requests_cancelled: int
    reserved_output_tokens: int
    unknown_output_tokens: int
    reported_output_tokens: int
    reported_input_tokens: int
    free_output_tokens: int
    active_reservations: Tuple[Reservation, ...]
    now: float


@dataclass
class _Entry:
    reservation: Reservation
    state: str


class Budget:
    '''Thread-safe reservation ledger.

    Invariants, enforced under one reentrant lock:
      - active, settled and uncertain cancelled requests consume the lifetime cap;
      - outstanding reservations plus reported and unknown output consume the
        shared and per-agent lifetime caps. Provider overruns are recorded and
        block further reservations, rather than fabricating a compliant usage;
      - reservation ids are unique and a reservation settles or cancels once.
    There are no hidden retries: every operation either completes or raises.
    '''

    def __init__(self, plan, clock=time.monotonic):
        if not isinstance(plan, BudgetPlan):
            raise PlanError('plan must be a BudgetPlan')
        self._plan = plan
        self._clock = clock
        self._lock = threading.RLock()
        self._cancelled = False
        self._cancel_reason = ''
        self._requests_active = 0
        self._requests_settled = 0
        self._requests_cancelled = 0
        self._reserved_output = 0
        self._unknown_output = 0
        self._reported_output = 0
        self._reported_input = 0
        self._per_agent_reserved: Dict[str, int] = {}
        self._per_agent_consumed: Dict[str, int] = {}
        self._overrun = False
        self._entries: Dict[str, _Entry] = {}

    def reserve(self, agent_id, output_tokens, requests=1, reservation_id=None):
        '''Atomically reserve request count and output tokens; return a handle.'''
        agent_id = _require_agent_id(agent_id)
        tokens = _require_int(output_tokens, 'output_tokens')
        reqs = _require_int(requests, 'requests', minimum=1)
        if reservation_id is None:
            rid = uuid.uuid4().hex
        else:
            rid = _require_reservation_id(reservation_id)
        with self._lock:
            now = self._clock()
            if self._cancelled:
                raise CancelledError('budget is cancelled')
            if self._plan.deadline is not None and now >= self._plan.deadline:
                raise DeadlineError('budget deadline has passed')
            if rid in self._entries:
                raise DuplicateReservationError('reservation id already exists')
            if self._overrun:
                raise ExhaustedError('provider exceeded reservation; further requests blocked')
            if self._requests_active + self._requests_settled + self._requests_cancelled + reqs > self._plan.max_requests:
                raise ExhaustedError('request count cap would be exceeded')
            agent_cap = self._plan.per_agent_output_tokens.get(agent_id)
            agent_reserved = self._per_agent_reserved.get(agent_id, 0)
            if agent_cap is not None and agent_reserved + self._per_agent_consumed.get(agent_id, 0) + tokens > agent_cap:
                raise ExhaustedError(f'per-agent output cap for {agent_id!r} would be exceeded')
            if self._reserved_output + self._unknown_output + self._reported_output + tokens > self._plan.max_output_tokens:
                raise ExhaustedError('shared output token cap would be exceeded')
            reservation = Reservation(rid, agent_id, reqs, tokens, now)
            self._entries[rid] = _Entry(reservation, 'active')
            self._requests_active += reqs
            self._reserved_output += tokens
            self._per_agent_reserved[agent_id] = agent_reserved + tokens
            return reservation

    def settle(self, reservation_id, actual_output_tokens=UNKNOWN, actual_input_tokens=UNKNOWN):
        '''Atomically settle a reservation with provider-reported actual usage.

        Pass UNKNOWN (the default) for a usage value that the provider did not
        report; the reserved tokens are then held pessimistically instead of
        being returned to the free pool. Known values are validated integers;
        booleans are rejected even though bool is a subclass of int.
        '''
        rid = _require_reservation_id(reservation_id)
        out = _normalize_usage(actual_output_tokens, 'actual_output_tokens')
        inp = _normalize_usage(actual_input_tokens, 'actual_input_tokens')
        with self._lock:
            entry = self._entries.get(rid)
            if entry is None:
                raise UnknownReservationError(f'unknown reservation id {rid!r}')
            if entry.state == 'settled':
                raise DuplicateReservationError(f'reservation {rid!r} already settled')
            if entry.state == 'cancelled':
                raise CancelledError(f'reservation {rid!r} is cancelled')
            now = self._clock()
            res = entry.reservation
            self._release_active(res)
            self._requests_settled += res.requests
            entry.state = 'settled'
            known_input = None if inp is UNKNOWN else inp
            if known_input is not None:
                self._reported_input += known_input
            if out is UNKNOWN:
                self._unknown_output += res.output_tokens
                self._per_agent_consumed[res.agent_id] = self._per_agent_consumed.get(res.agent_id, 0) + res.output_tokens
                return Settlement(
                    reservation_id=rid, agent_id=res.agent_id, state='settled',
                    reserved_output_tokens=res.output_tokens,
                    reserved_requests=res.requests, actual_input_tokens=known_input, unknown=True, recorded_at=now,
                )
            self._reported_output += out
            self._per_agent_consumed[res.agent_id] = self._per_agent_consumed.get(res.agent_id, 0) + out
            if out > res.output_tokens:
                self._overrun = True
            return Settlement(
                reservation_id=rid, agent_id=res.agent_id, state='settled',
                reserved_output_tokens=res.output_tokens,
                reserved_requests=res.requests,
                actual_output_tokens=out, actual_input_tokens=known_input,
                over_reservation=out > res.output_tokens, recorded_at=now,
            )

    def cancel(self, reservation_id):
        '''Cancel an uncertain in-flight request without inventing zero usage.'''
        rid = _require_reservation_id(reservation_id)
        with self._lock:
            entry = self._entries.get(rid)
            if entry is None:
                raise UnknownReservationError(f'unknown reservation id {rid!r}')
            if entry.state == 'cancelled':
                raise DuplicateReservationError(f'reservation {rid!r} already cancelled')
            if entry.state == 'settled':
                raise DuplicateReservationError(f'reservation {rid!r} already settled')
            now = self._clock()
            res = entry.reservation
            self._release_active(res)
            self._requests_cancelled += res.requests
            self._unknown_output += res.output_tokens
            self._per_agent_consumed[res.agent_id] = self._per_agent_consumed.get(res.agent_id, 0) + res.output_tokens
            entry.state = 'cancelled'
            return Settlement(
                reservation_id=rid, agent_id=res.agent_id, state='cancelled',
                reserved_output_tokens=res.output_tokens,
                reserved_requests=res.requests, unknown=True, recorded_at=now,
            )

    def cancel_all(self, reason=''):
        '''Cancel the budget; uncertain active calls retain their pessimistic spend.'''
        _require_text(reason, 'reason', max_chars=MAX_ID_CHARS, allow_empty=True)
        with self._lock:
            self._cancelled = True
            self._cancel_reason = reason if reason in ('','user_cancelled','deadline','shutdown','shutting down','error') else 'cancelled'
            for entry in self._entries.values():
                if entry.state == 'active':
                    entry.state = 'cancelled'
                    self._requests_cancelled += entry.reservation.requests
                    res = entry.reservation
                    self._unknown_output += res.output_tokens
                    self._per_agent_consumed[res.agent_id] = self._per_agent_consumed.get(res.agent_id, 0) + res.output_tokens
            self._reserved_output = 0
            self._requests_active = 0
            self._per_agent_reserved = {}
            return None

    def snapshot(self):
        '''Return an immutable snapshot; callers cannot mutate internal state.'''
        with self._lock:
            now = self._clock()
            active = tuple(sorted(
                (e.reservation for e in self._entries.values() if e.state == 'active'),
                key=lambda r: r.reservation_id,
            ))
            free = max(0, self._plan.max_output_tokens - self._reserved_output - self._unknown_output - self._reported_output)
            return BudgetSnapshot(
                max_requests=self._plan.max_requests,
                max_output_tokens=self._plan.max_output_tokens,
                per_agent_output_tokens=self._plan.per_agent_output_tokens,
                deadline=self._plan.deadline,
                cancelled=self._cancelled,
                cancel_reason=self._cancel_reason,
                requests_active=self._requests_active,
                requests_settled=self._requests_settled,
                requests_cancelled=self._requests_cancelled,
                reserved_output_tokens=self._reserved_output,
                unknown_output_tokens=self._unknown_output,
                reported_output_tokens=self._reported_output,
                reported_input_tokens=self._reported_input,
                free_output_tokens=free,
                active_reservations=active,
                now=now,
            )

    def _release_active(self, res):
        self._reserved_output -= res.output_tokens
        self._requests_active -= res.requests
        remaining = self._per_agent_reserved.get(res.agent_id, 0) - res.output_tokens
        if remaining <= 0:
            self._per_agent_reserved.pop(res.agent_id, None)
        else:
            self._per_agent_reserved[res.agent_id] = remaining


@dataclass(frozen=True)
class Recipient:
    '''A model recipient bound to an exact agent id, provider endpoint and model.'''
    agent_id: str
    provider: str
    endpoint: str
    model: str

    def __post_init__(self):
        object.__setattr__(self, 'agent_id', _require_agent_id(self.agent_id))
        object.__setattr__(self, 'provider', _require_text(self.provider, 'provider'))
        object.__setattr__(self, 'endpoint', _require_text(self.endpoint, 'endpoint', max_chars=MAX_ENDPOINT_CHARS))
        object.__setattr__(self, 'model', _require_text(self.model, 'model'))


@dataclass(frozen=True)
class ArtifactRef:
    '''An allowlisted artifact id with its expected content hash and metadata.'''
    artifact_id: str
    sha256: str
    label: str = ''
    provenance: str = ''
    size_bytes: Optional[int] = None

    def __post_init__(self):
        if self.size_bytes is not None:
            object.__setattr__(self, 'size_bytes', _require_int(self.size_bytes, 'size_bytes'))
        object.__setattr__(self, 'artifact_id', _require_artifact_id(self.artifact_id))
        object.__setattr__(self, 'sha256', _require_sha256(self.sha256))
        object.__setattr__(self, 'label', _require_text(self.label, 'label', allow_empty=True))
        object.__setattr__(self, 'provenance', _require_text(self.provenance, 'provenance', allow_empty=True))


@dataclass(frozen=True)
class ShareScope:
    '''Exact recipient, canonical artifact IDs, and immutable policy binding.'''
    recipient: Recipient
    artifact_ids: Tuple[str, ...]
    binding: str = ''

    def __post_init__(self):
        if not isinstance(self.recipient, Recipient):
            raise PlanError('recipient must be a Recipient')
        ids = tuple(_require_artifact_id(a) for a in self.artifact_ids)
        object.__setattr__(self, 'artifact_ids', tuple(sorted(set(ids))))
        if not self.artifact_ids:
            raise PlanError('share scope must name at least one artifact')
        if self.binding:
            object.__setattr__(self, 'binding', _require_sha256(self.binding))


class ApprovalLedger:
    '''Exact, explicit user approvals; a changed scope needs a fresh approval.

    The snapshot exposes only sha256 fingerprints of approved scopes, never
    artifact content or raw ids.
    '''

    def __init__(self):
        self._lock = threading.RLock()
        self._approved = set()

    def grant(self, scope):
        scope = self._coerce_scope(scope)
        if not scope.binding:
            raise ApprovalError('unbound artifact IDs are not an approvable share scope')
        with self._lock:
            self._approved.add(scope)

    def revoke(self, scope):
        scope = self._coerce_scope(scope)
        with self._lock:
            self._approved.discard(scope)

    def is_approved(self, scope):
        scope = self._coerce_scope(scope)
        with self._lock:
            return scope in self._approved

    def snapshot(self):
        with self._lock:
            return tuple(sorted(self._fingerprint(s) for s in self._approved))

    @staticmethod
    def _coerce_scope(scope):
        if isinstance(scope, ShareScope):
            return scope
        if isinstance(scope, tuple) and len(scope) == 2:
            return ShareScope(scope[0], scope[1])
        raise PlanError('scope must be a ShareScope')

    @staticmethod
    def _fingerprint(scope):
        canon = json.dumps(
            {
                'agent_id': scope.recipient.agent_id,
                'provider': scope.recipient.provider,
                'endpoint': scope.recipient.endpoint,
                'model': scope.recipient.model,
                'artifact_ids': list(scope.artifact_ids),
                'binding': scope.binding,
            },
            sort_keys=True, ensure_ascii=False, separators=(',', ':'),
        )
        return hashlib.sha256(canon.encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class ContextPolicy:
    '''Explicit allowlist of recipients and approved artifacts with a size bound.'''
    recipients: Tuple[Recipient, ...]
    allowed_artifacts: Tuple[ArtifactRef, ...]
    max_serialized_bytes: int
    group_id: str
    discussion_id: str

    def __post_init__(self):
        object.__setattr__(self, 'group_id', _require_agent_id(self.group_id))
        object.__setattr__(self, 'discussion_id', _require_agent_id(self.discussion_id))
        recipients = tuple(self.recipients or ())
        seen = set()
        for r in recipients:
            if not isinstance(r, Recipient):
                raise PlanError('recipients must contain only Recipient values')
            key = (r.agent_id, r.provider, r.endpoint, r.model)
            if key in seen:
                raise PlanError('duplicate recipient in policy')
            seen.add(key)
        object.__setattr__(self, 'recipients', recipients)
        refs = tuple(self.allowed_artifacts or ())
        by_id = {}
        for ref in refs:
            if not isinstance(ref, ArtifactRef):
                raise PlanError('allowed_artifacts must contain only ArtifactRef values')
            if ref.artifact_id in by_id:
                raise PlanError(f'duplicate allowed artifact {ref.artifact_id!r}')
            by_id[ref.artifact_id] = ref
        object.__setattr__(self, 'allowed_artifacts', refs)
        object.__setattr__(self, 'max_serialized_bytes', _require_int(self.max_serialized_bytes, 'max_serialized_bytes', minimum=2))
        object.__setattr__(self, '_recipient_keys', frozenset(seen))
        object.__setattr__(self, '_ref_by_id', MappingProxyType(dict(by_id)))

    def recipient_matches(self, recipient):
        key = (recipient.agent_id, recipient.provider, recipient.endpoint, recipient.model)
        return key in self._recipient_keys

    def ref_for(self, artifact_id):
        return self._ref_by_id.get(artifact_id)

    def scope_for(self, recipient, requested_ids):
        '''Build the exact scope shown to the user before approval. No implicit grants.'''
        if not isinstance(recipient, Recipient) or not self.recipient_matches(recipient):
            raise RecipientError('recipient is not authorized by the context policy')
        ids = tuple(sorted(set(_require_artifact_id(a) for a in requested_ids)))
        refs = []
        for aid in ids:
            ref = self.ref_for(aid)
            refs.append([aid, None] if ref is None else
                        [aid, ref.sha256, ref.size_bytes, ref.label, ref.provenance])
        record = {'group_id': self.group_id, 'discussion_id': self.discussion_id,
                  'max_serialized_bytes': self.max_serialized_bytes, 'artifacts': refs}
        digest = hashlib.sha256(json.dumps(record, sort_keys=True,
            ensure_ascii=False, separators=(',', ':')).encode('utf8')).hexdigest()
        return ShareScope(recipient, ids, digest)


@dataclass(frozen=True)
class SelectedArtifact:
    '''A digest-verified artifact selected for sharing; content is never truncated.'''
    artifact_id: str
    label: str
    provenance: str
    sha256: str
    content: str


@dataclass(frozen=True)
class OmittedArtifact:
    '''An artifact omitted from sharing, with an explicit reason.'''
    artifact_id: str
    label: str
    provenance: str
    reason: str


@dataclass(frozen=True)
class ComposedContext:
    '''Deterministic, bounded UTF-8 result of a compose() call.'''
    recipient: Recipient
    selected: Tuple[SelectedArtifact, ...]
    omitted: Tuple[OmittedArtifact, ...]
    serialized: bytes
    total_serialized_bytes: int


def _normalize_content(raw, artifact_id):
    if isinstance(raw, str):
        raw_bytes = raw.encode('utf-8')
    elif isinstance(raw, (bytes, bytearray)):
        raw_bytes = bytes(raw)
    else:
        return None, 'invalid_type'
    try:
        content = raw_bytes.decode('utf-8')
    except UnicodeDecodeError:
        return None, 'invalid_utf8'
    return content, raw_bytes


def _artifact_record(artifact_id, label, provenance, digest, content):
    record = {
        'artifact_id': artifact_id,
        'label': label,
        'provenance': provenance,
        'sha256': digest,
        'content': content,
    }
    return json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


class ContextComposer:
    '''Digest-verified, deduplicated, size-bounded, approval-gated selection.

    Never touches the filesystem or network. Candidate artifacts arrive as an
    in-memory mapping and are treated as untrusted data: their own claims are
    ignored and only the policy allowlist hash is authoritative.
    '''

    def __init__(self, policy, ledger):
        if not isinstance(policy, ContextPolicy):
            raise PlanError('policy must be a ContextPolicy')
        if not isinstance(ledger, ApprovalLedger):
            raise PlanError('ledger must be an ApprovalLedger')
        self._policy = policy
        self._ledger = ledger

    def compose(self, artifacts, recipient, requested_ids):
        if not isinstance(recipient, Recipient):
            raise PlanError('recipient must be a Recipient')
        if not self._policy.recipient_matches(recipient):
            raise RecipientError('recipient is not authorized by the context policy')
        if isinstance(requested_ids, (str, bytes)):
            raise PlanError('requested_ids must be an iterable of artifact ids')
        requested = tuple(_require_artifact_id(a) for a in requested_ids)
        scope = self._policy.scope_for(recipient, requested)
        if not self._ledger.is_approved(scope):
            raise ApprovalError('exact share scope has not been approved; fresh approval required')
        if not isinstance(artifacts, Mapping):
            raise PlanError('artifacts must be a mapping of artifact_id to text or bytes')
        selected = []
        omitted = []
        seen_ids = set()
        seen_digests = set()
        envelope = b''
        for aid in requested:
            ref = self._policy.ref_for(aid)
            if ref is None:
                omitted.append(OmittedArtifact(aid, '', '', 'not_in_allowlist'))
                continue
            if aid in seen_ids:
                omitted.append(OmittedArtifact(aid, ref.label, ref.provenance, 'duplicate_request'))
                continue
            seen_ids.add(aid)
            if aid not in artifacts:
                omitted.append(OmittedArtifact(aid, ref.label, ref.provenance, 'not_available'))
                continue
            content, raw_bytes = _normalize_content(artifacts[aid], aid)
            if content is None:
                omitted.append(OmittedArtifact(aid, ref.label, ref.provenance, raw_bytes))
                continue
            digest = hashlib.sha256(raw_bytes).hexdigest()
            if digest != ref.sha256 or (ref.size_bytes is not None and len(raw_bytes) != ref.size_bytes):
                omitted.append(OmittedArtifact(aid, ref.label, ref.provenance, 'digest_mismatch'))
                continue
            if digest in seen_digests:
                omitted.append(OmittedArtifact(aid, ref.label, ref.provenance, 'duplicate_digest'))
                continue
            record = _artifact_record(aid, ref.label, ref.provenance, digest, content)
            candidate = envelope + (b',' if envelope else b'') + record
            if len(b'[') + len(candidate) + len(b']') > self._policy.max_serialized_bytes:
                omitted.append(OmittedArtifact(aid, ref.label, ref.provenance, 'size_limit'))
                continue
            envelope = candidate
            seen_digests.add(digest)
            selected.append(SelectedArtifact(aid, ref.label, ref.provenance, digest, content))
        serialized = b'[' + envelope + b']'
        return ComposedContext(
            recipient=recipient,
            selected=tuple(selected),
            omitted=tuple(omitted),
            serialized=serialized,
            total_serialized_bytes=len(serialized),
        )

