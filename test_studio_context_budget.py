'''Unit tests for studio_context_budget: concurrency, atomicity, safety.

All fixtures are in-memory bytes and fake clocks; no network, no filesystem, no
flaky sleeps.
'''
import hashlib
import json
import threading
import unittest

from studio_context_budget import (
    Budget, BudgetPlan, ApprovalError, ArtifactRef, ApprovalLedger,
    BudgetError, CancelledError, ContextComposer, ContextPolicy,
    DeadlineError, DuplicateReservationError, ExhaustedError,
    MAX_AMOUNT, PlanError, Recipient, RecipientError, ReservationError,
    SelectedArtifact, ShareScope, UNKNOWN, UnknownReservationError,
    elapsed_deadline,
)


class FakeClock:
    def __init__(self, start=0.0):
        self._t = start
        self._lock = threading.Lock()

    def __call__(self):
        with self._lock:
            return self._t

    def advance(self, seconds):
        with self._lock:
            self._t += seconds

    def set(self, value):
        with self._lock:
            self._t = value


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def record_bytes(artifact_id, label, provenance, digest, content):
    rec = {
        'artifact_id': artifact_id,
        'label': label,
        'provenance': provenance,
        'sha256': digest,
        'content': content,
    }
    return json.dumps(rec, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def recipient(agent='agent-a', model='model-x', endpoint='https://example.invalid/v1', provider='prov'):
    return Recipient(agent, provider, endpoint, model)


class BudgetTests(unittest.TestCase):
    def test_concurrent_exact_reservation_never_overruns(self):
        n_threads = 10
        per = 10
        budget = Budget(BudgetPlan(max_requests=100, max_output_tokens=100))
        barrier = threading.Barrier(n_threads)
        results = []
        errors = []
        lock = threading.Lock()

        def worker():
            barrier.wait()
            try:
                res = budget.reserve('agent-a', per)
                with lock:
                    results.append(res)
            except Exception as exc:
                with lock:
                    errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(n_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(results), n_threads)
        snap = budget.snapshot()
        self.assertEqual(snap.reserved_output_tokens, 100)
        self.assertEqual(snap.free_output_tokens, 0)
        self.assertEqual(len({r.reservation_id for r in results}), n_threads)
        with self.assertRaises(ExhaustedError):
            budget.reserve('agent-a', 1)
        for r in results:
            budget.settle(r.reservation_id, actual_output_tokens=per)
        snap2 = budget.snapshot()
        self.assertEqual(snap2.reported_output_tokens, 100)
        self.assertEqual(snap2.reserved_output_tokens, 0)
        self.assertEqual(snap2.free_output_tokens, 0)

    def test_duplicate_settlement_and_cancel_rejected(self):
        budget = Budget(BudgetPlan(max_requests=10, max_output_tokens=100))
        r = budget.reserve('a', 10)
        budget.settle(r.reservation_id, actual_output_tokens=8)
        with self.assertRaises(DuplicateReservationError):
            budget.settle(r.reservation_id, actual_output_tokens=8)
        r2 = budget.reserve('a', 10)
        budget.cancel(r2.reservation_id)
        with self.assertRaises(DuplicateReservationError):
            budget.cancel(r2.reservation_id)
        with self.assertRaises(CancelledError):
            budget.settle(r2.reservation_id)
        r3 = budget.reserve('a', 10)
        with self.assertRaises(UnknownReservationError):
            budget.settle('ffffffffffffffff')
        with self.assertRaises(ReservationError):
            budget.settle('NOT-HEX')
        with self.assertRaises(ReservationError):
            budget.cancel(12345)
        self.assertEqual(budget.snapshot().reserved_output_tokens, 10)

    def test_unknown_usage_held_pessimistically(self):
        budget = Budget(BudgetPlan(max_requests=10, max_output_tokens=30))
        r = budget.reserve('a', 10)
        s = budget.settle(r.reservation_id)
        self.assertTrue(s.unknown)
        self.assertIsNone(s.actual_output_tokens)
        snap = budget.snapshot()
        self.assertEqual(snap.reserved_output_tokens, 0)
        self.assertEqual(snap.unknown_output_tokens, 10)
        self.assertEqual(snap.reported_output_tokens, 0)
        self.assertEqual(snap.free_output_tokens, 20)
        r2 = budget.reserve('a', 20)
        with self.assertRaises(ExhaustedError):
            budget.reserve('a', 1)
        budget.settle(r2.reservation_id, actual_output_tokens=20, actual_input_tokens=40)
        snap2 = budget.snapshot()
        self.assertEqual(snap2.reported_output_tokens, 20)
        self.assertEqual(snap2.reported_input_tokens, 40)
        self.assertEqual(snap2.unknown_output_tokens, 10)
        self.assertEqual(snap2.free_output_tokens, 0)

    def test_deadline_and_elapsed(self):
        clock = FakeClock(0.0)
        self.assertEqual(elapsed_deadline(10, clock=clock), 10.0)
        plan = BudgetPlan(max_requests=10, max_output_tokens=100, deadline=10.0)
        budget = Budget(plan, clock=clock)
        budget.reserve('a', 5)
        clock.advance(9.9)
        budget.reserve('a', 5)
        clock.advance(0.2)
        with self.assertRaises(DeadlineError):
            budget.reserve('a', 5)
        self.assertEqual(budget.snapshot().reserved_output_tokens, 10)

    def test_cancel_and_cancel_all(self):
        budget = Budget(BudgetPlan(max_requests=10, max_output_tokens=100))
        r = budget.reserve('a', 10)
        s = budget.cancel(r.reservation_id)
        self.assertEqual(s.state, 'cancelled')
        snap = budget.snapshot()
        self.assertEqual(snap.reserved_output_tokens, 0)
        self.assertEqual(snap.requests_cancelled, 1)
        budget.reserve('a', 20)
        budget.cancel_all('shutting down')
        snap2 = budget.snapshot()
        self.assertTrue(snap2.cancelled)
        self.assertEqual(snap2.cancel_reason, 'shutting down')
        self.assertEqual(snap2.reserved_output_tokens, 0)
        self.assertEqual(snap2.active_reservations, ())
        self.assertEqual(snap2.requests_cancelled, 2)
        with self.assertRaises(CancelledError):
            budget.reserve('a', 1)

    def test_bool_is_rejected_everywhere(self):
        with self.assertRaises(PlanError):
            BudgetPlan(max_requests=True, max_output_tokens=10)
        with self.assertRaises(PlanError):
            BudgetPlan(max_requests=10, max_output_tokens=True)
        budget = Budget(BudgetPlan(max_requests=10, max_output_tokens=100))
        with self.assertRaises(PlanError):
            budget.reserve('a', True)
        with self.assertRaises(PlanError):
            budget.reserve('a', 10, requests=False)
        r = budget.reserve('a', 10)
        with self.assertRaises(PlanError):
            budget.settle(r.reservation_id, actual_output_tokens=True)
        with self.assertRaises(PlanError):
            budget.settle(r.reservation_id, actual_input_tokens=False)
        budget.cancel(r.reservation_id)

    def test_invalid_amounts_and_bounds(self):
        with self.assertRaises(PlanError):
            BudgetPlan(max_requests=-1, max_output_tokens=10)
        with self.assertRaises(PlanError):
            BudgetPlan(max_requests=10, max_output_tokens=-1)
        with self.assertRaises(PlanError):
            BudgetPlan(max_requests=10, max_output_tokens=MAX_AMOUNT + 1)
        with self.assertRaises(PlanError):
            BudgetPlan(max_requests=10, max_output_tokens=10, deadline=float('nan'))
        with self.assertRaises(PlanError):
            BudgetPlan(max_requests=10, max_output_tokens=10, deadline=float('inf'))
        with self.assertRaises(PlanError):
            BudgetPlan(max_requests=10, max_output_tokens=10, deadline=True)
        with self.assertRaises(PlanError):
            BudgetPlan(max_requests=10, max_output_tokens=10, deadline='soon')
        with self.assertRaises(PlanError):
            BudgetPlan(max_requests=10, max_output_tokens=10, per_agent_output_tokens={'a': True})
        budget = Budget(BudgetPlan(max_requests=10, max_output_tokens=100))
        with self.assertRaises(PlanError):
            budget.reserve('bad id!', 10)
        with self.assertRaises(PlanError):
            budget.reserve('a', 10.5)
        with self.assertRaises(PlanError):
            budget.reserve('a', 10, requests=0)
        with self.assertRaises(PlanError):
            budget.reserve('a', 10, requests=-1)
        with self.assertRaises(ReservationError):
            budget.reserve('a', 10, reservation_id='bad-id')
        r = budget.reserve('a', 10)
        with self.assertRaises(PlanError):
            budget.settle(r.reservation_id, actual_output_tokens=-5)
        with self.assertRaises(PlanError):
            budget.settle(r.reservation_id, actual_output_tokens='many')

    def test_per_agent_and_shared_caps(self):
        plan = BudgetPlan(
            max_requests=10, max_output_tokens=30,
            per_agent_output_tokens={'a': 15, 'b': 20},
        )
        budget = Budget(plan)
        budget.reserve('a', 15)
        with self.assertRaises(ExhaustedError):
            budget.reserve('a', 1)
        budget.reserve('b', 15)
        with self.assertRaises(ExhaustedError):
            budget.reserve('b', 1)

    def test_request_count_cap(self):
        budget = Budget(BudgetPlan(max_requests=2, max_output_tokens=100))
        budget.reserve('a', 1)
        budget.reserve('a', 1)
        with self.assertRaises(ExhaustedError):
            budget.reserve('a', 1)
        self.assertEqual(budget.snapshot().requests_active, 2)

    def test_constructor_type_validation(self):
        with self.assertRaises(PlanError):
            Budget(object())
        with self.assertRaises(PlanError):
            Budget('plan')

    def test_snapshot_is_immutable(self):
        budget = Budget(BudgetPlan(max_requests=10, max_output_tokens=100))
        r = budget.reserve('a', 10)
        snap = budget.snapshot()
        with self.assertRaises(Exception):
            snap.reserved_output_tokens = 999
        self.assertEqual(snap.active_reservations[0].reservation_id, r.reservation_id)
        with self.assertRaises(Exception):
            snap.per_agent_output_tokens['x'] = 1

    def test_no_secret_content_in_budget_or_ledger_snapshots(self):
        secret = 'sk-live-0123456789abcdef'
        budget = Budget(BudgetPlan(max_requests=10, max_output_tokens=100))
        budget.reserve('a', 10)
        snap = budget.snapshot()
        text = json.dumps({
            'max_requests': snap.max_requests,
            'max_output_tokens': snap.max_output_tokens,
            'reserved': snap.reserved_output_tokens,
            'unknown': snap.unknown_output_tokens,
            'reported_out': snap.reported_output_tokens,
            'reported_in': snap.reported_input_tokens,
            'free': snap.free_output_tokens,
            'cancelled': snap.cancelled,
            'cancel_reason': snap.cancel_reason,
            'active': [r.reservation_id for r in snap.active_reservations],
        }, sort_keys=True)
        self.assertNotIn(secret, text)
        scope = ContextPolicy((recipient(),),(ArtifactRef('doc-1',sha('v1')),),1000,'g','d').scope_for(recipient(),['doc-1'])
        ledger = ApprovalLedger()
        ledger.grant(scope)
        led_text = json.dumps(ledger.snapshot())
        self.assertNotIn(secret, led_text)
        self.assertNotIn('doc-1', led_text)
        for fp in ledger.snapshot():
            self.assertRegex(fp, r'^[0-9a-f]{64}$')


class ContextSharingTests(unittest.TestCase):
    def setUp(self):
        self.recipient = recipient()
        self.ref = ArtifactRef('doc-1', sha('v1'), label='Doc 1', provenance='group-a')
        self.policy = ContextPolicy(
            recipients=(self.recipient,),
            allowed_artifacts=(self.ref,),
            max_serialized_bytes=100000, group_id="group-a", discussion_id="discussion-1",
        )
        self.ledger = ApprovalLedger()
        self.composer = ContextComposer(self.policy, self.ledger)

    def test_recipient_must_exactly_match(self):
        wrong = recipient(model='model-y')
        with self.assertRaises(RecipientError):
            self.composer.compose({'doc-1': 'v1'}, wrong, ['doc-1'])

    def test_approval_required_before_share(self):
        with self.assertRaises(ApprovalError):
            self.composer.compose({'doc-1': 'v1'}, self.recipient, ['doc-1'])
        self.ledger.grant(self.policy.scope_for(self.recipient, ['doc-1']))
        result = self.composer.compose({'doc-1': 'v1'}, self.recipient, ['doc-1'])
        self.assertEqual([s.artifact_id for s in result.selected], ['doc-1'])

    def test_changed_scope_needs_fresh_approval(self):
        other = recipient(agent='agent-b')
        policy = ContextPolicy(
            recipients=(self.recipient, other),
            allowed_artifacts=(self.ref,),
            max_serialized_bytes=100000, group_id="group-a", discussion_id="discussion-1",
        )
        ledger = ApprovalLedger()
        composer = ContextComposer(policy, ledger)
        ledger.grant(policy.scope_for(self.recipient, ['doc-1']))
        with self.assertRaises(ApprovalError):
            composer.compose({'doc-1': 'v1'}, self.recipient, ['doc-2'])
        with self.assertRaises(ApprovalError):
            composer.compose({'doc-1': 'v1'}, other, ['doc-1'])
        ledger.revoke(policy.scope_for(self.recipient, ['doc-1']))
        with self.assertRaises(ApprovalError):
            composer.compose({'doc-1': 'v1'}, self.recipient, ['doc-1'])

    def test_stale_digest_is_omitted_not_trusted(self):
        self.ledger.grant(self.policy.scope_for(self.recipient, ['doc-1']))
        result = self.composer.compose({'doc-1': 'v2-CHANGED'}, self.recipient, ['doc-1'])
        self.assertEqual(result.selected, ())
        self.assertEqual(result.omitted[0].reason, 'digest_mismatch')
        result2 = self.composer.compose({'doc-1': 'v1'}, self.recipient, ['doc-1'])
        self.assertEqual(result2.selected[0].sha256, sha('v1'))

    def test_allowlist_and_availability(self):
        ref2 = ArtifactRef('doc-2', sha('v2'), label='Doc 2', provenance='group-a')
        policy = ContextPolicy(
            recipients=(self.recipient,),
            allowed_artifacts=(self.ref, ref2),
            max_serialized_bytes=100000, group_id="group-a", discussion_id="discussion-1",
        )
        ledger = ApprovalLedger()
        composer = ContextComposer(policy, ledger)
        ledger.grant(policy.scope_for(self.recipient, ['doc-1', 'doc-2', 'other']))
        result = composer.compose({'doc-1': 'v1'}, self.recipient, ['doc-1', 'doc-2', 'other'])
        reasons = {o.artifact_id: o.reason for o in result.omitted}
        self.assertEqual(reasons['doc-2'], 'not_available')
        self.assertEqual(reasons['other'], 'not_in_allowlist')
        self.assertEqual([s.artifact_id for s in result.selected], ['doc-1'])

    def test_dedupe_exact_digest_preserves_labels_provenance(self):
        ref1 = ArtifactRef('doc-a', sha('same'), label='Alpha', provenance='group-a')
        ref2 = ArtifactRef('doc-b', sha('same'), label='Beta', provenance='group-b')
        policy = ContextPolicy(
            recipients=(self.recipient,), allowed_artifacts=(ref1, ref2),
            max_serialized_bytes=100000, group_id="group-a", discussion_id="discussion-1",
        )
        ledger = ApprovalLedger()
        composer = ContextComposer(policy, ledger)
        ledger.grant(policy.scope_for(self.recipient, ['doc-a', 'doc-b']))
        result = composer.compose(
            {'doc-a': 'same', 'doc-b': 'same'}, self.recipient, ['doc-a', 'doc-b'],
        )
        self.assertEqual([s.artifact_id for s in result.selected], ['doc-a'])
        self.assertEqual(result.selected[0].label, 'Alpha')
        dup = [o for o in result.omitted if o.artifact_id == 'doc-b'][0]
        self.assertEqual(dup.reason, 'duplicate_digest')
        self.assertEqual(dup.label, 'Beta')
        self.assertEqual(dup.provenance, 'group-b')

    def test_deterministic_bounded_utf8_output(self):
        content1 = 'first content block'
        content2 = 'second content block'
        ref1 = ArtifactRef('doc-a', sha(content1), label='A', provenance='p')
        ref2 = ArtifactRef('doc-b', sha(content2), label='B', provenance='p')
        policy = ContextPolicy(
            recipients=(self.recipient,), allowed_artifacts=(ref1, ref2),
            max_serialized_bytes=100000, group_id="group-a", discussion_id="discussion-1",
        )
        ledger = ApprovalLedger()
        composer = ContextComposer(policy, ledger)
        ledger.grant(policy.scope_for(self.recipient, ['doc-a', 'doc-b']))
        arts = {'doc-a': content1, 'doc-b': content2}
        r1 = composer.compose(arts, self.recipient, ['doc-a', 'doc-b'])
        r2 = composer.compose(arts, self.recipient, ['doc-a', 'doc-b'])
        self.assertEqual(r1.serialized, r2.serialized)
        self.assertEqual(r1.total_serialized_bytes, len(r1.serialized))
        self.assertIn(content1, r1.serialized.decode('utf-8'))
        self.assertIn(content2, r1.serialized.decode('utf-8'))

    def test_size_bound_omits_whole_item_no_truncation(self):
        content1 = 'hello world'
        content2 = 'this item will not fit because it is long ' * 5
        ref1 = ArtifactRef('doc-a', sha(content1), label='A', provenance='p')
        ref2 = ArtifactRef('doc-b', sha(content2), label='B', provenance='p')
        rec1 = record_bytes('doc-a', 'A', 'p', sha(content1), content1)
        bound = len(rec1) + 2
        policy = ContextPolicy(
            recipients=(self.recipient,), allowed_artifacts=(ref1, ref2),
            max_serialized_bytes=bound, group_id="group-a", discussion_id="discussion-1",
        )
        ledger = ApprovalLedger()
        composer = ContextComposer(policy, ledger)
        ledger.grant(policy.scope_for(self.recipient, ['doc-a', 'doc-b']))
        result = composer.compose(
            {'doc-a': content1, 'doc-b': content2}, self.recipient, ['doc-a', 'doc-b'],
        )
        self.assertLessEqual(len(result.serialized), bound)
        self.assertEqual([s.artifact_id for s in result.selected], ['doc-a'])
        self.assertEqual(result.selected[0].content, content1)
        om = {o.artifact_id: o.reason for o in result.omitted}
        self.assertEqual(om['doc-b'], 'size_limit')

    def test_invalid_utf8_is_omitted(self):
        self.ledger.grant(self.policy.scope_for(self.recipient, ['doc-1']))
        bad = bytes([0xff, 0xfe, 0x00]) + b'invalid'
        result = self.composer.compose({'doc-1': bad}, self.recipient, ['doc-1'])
        self.assertEqual(result.selected, ())
        self.assertEqual(result.omitted[0].reason, 'invalid_utf8')

    def test_invalid_content_type_omitted(self):
        self.ledger.grant(self.policy.scope_for(self.recipient, ['doc-1']))
        result = self.composer.compose({'doc-1': 12345}, self.recipient, ['doc-1'])
        self.assertEqual(result.selected, ())
        self.assertEqual(result.omitted[0].reason, 'invalid_type')

    def test_duplicate_requested_id_omitted(self):
        self.ledger.grant(self.policy.scope_for(self.recipient, ['doc-1']))
        result = self.composer.compose({'doc-1': 'v1'}, self.recipient, ['doc-1', 'doc-1'])
        self.assertEqual([s.artifact_id for s in result.selected], ['doc-1'])
        dup = [o for o in result.omitted if o.reason == 'duplicate_request']
        self.assertEqual(len(dup), 1)

    def test_unshared_content_not_leaked(self):
        secret = 'sk-live-do-not-leak'
        self.ledger.grant(self.policy.scope_for(self.recipient, ['doc-1']))
        arts = {'doc-1': 'v1', 'private-notes': 'token=' + secret}
        result = self.composer.compose(arts, self.recipient, ['doc-1'])
        self.assertNotIn(secret, result.serialized.decode('utf-8'))

    def test_share_scope_requires_nonempty_ids(self):
        with self.assertRaises(PlanError):
            ShareScope(self.recipient, [])
        with self.assertRaises(PlanError):
            elapsed_deadline(-1)


class IndependentRegressions(unittest.TestCase):
    def test_request_cap_is_cumulative(self):
        b=Budget(BudgetPlan(1,100));r=b.reserve('agent-a',10);b.settle(r.reservation_id,10)
        with self.assertRaises(ExhaustedError):b.reserve('agent-a',10)

    def test_output_cap_is_cumulative(self):
        b=Budget(BudgetPlan(10,10));r=b.reserve('agent-a',10);b.settle(r.reservation_id,10)
        with self.assertRaises(ExhaustedError):b.reserve('agent-a',10)
        self.assertEqual(b.snapshot().free_output_tokens,0)

    def test_per_agent_unknown_holds_capacity(self):
        b=Budget(BudgetPlan(10,100,{'agent-a':10}));r=b.reserve('agent-a',10);b.settle(r.reservation_id)
        with self.assertRaises(ExhaustedError):b.reserve('agent-a',10)
        b.reserve('agent-b',10)

    def test_per_agent_known_spend_is_consumed(self):
        b=Budget(BudgetPlan(10,100,{'agent-a':10}));r=b.reserve('agent-a',10);b.settle(r.reservation_id,6)
        with self.assertRaises(ExhaustedError):b.reserve('agent-a',5)
        b.reserve('agent-a',4)

    def test_unknown_output_does_not_hide_known_input(self):
        b=Budget(BudgetPlan(10,30));r=b.reserve('agent-a',10)
        st=b.settle(r.reservation_id,actual_input_tokens=17)
        self.assertEqual(st.actual_input_tokens,17)
        self.assertEqual(b.snapshot().reported_input_tokens,17)
        self.assertEqual(b.snapshot().unknown_output_tokens,10)

    def test_cancel_after_possible_dispatch_keeps_spend_and_request(self):
        b=Budget(BudgetPlan(1,20));r=b.reserve('agent-a',20);b.cancel(r.reservation_id)
        self.assertEqual((b.snapshot().unknown_output_tokens,b.snapshot().requests_cancelled),(20,1))
        with self.assertRaises(ExhaustedError):b.reserve('agent-a',1)
        b.cancel_all('dummy-secret-never-store')
        self.assertEqual(b.snapshot().cancel_reason,'cancelled')

    def test_provider_overrun_records_actual_and_blocks_future(self):
        b=Budget(BudgetPlan(10,100));r=b.reserve('a',1)
        self.assertTrue(b.settle(r.reservation_id,3).over_reservation)
        self.assertEqual(b.snapshot().reported_output_tokens,3)
        with self.assertRaises(ExhaustedError):b.reserve('b',1)

    def test_two_workers_compete_for_one_reservation(self):
        b=Budget(BudgetPlan(1,5));barrier=threading.Barrier(2);out=[]
        def worker(agent):
            barrier.wait()
            try:out.append(b.reserve(agent,5))
            except ExhaustedError:out.append(None)
        ts=[threading.Thread(target=worker,args=(i,)) for i in ('a','b')]
        for t in ts:t.start()
        for t in ts:t.join()
        self.assertEqual(sum(x is not None for x in out),1)

    def test_changed_content_requires_fresh_approval(self):
        r=recipient();aid='artifact-a'
        def policy(content,group='g',discussion='d',limit=1000):
            return ContextPolicy((r,),(ArtifactRef(aid,sha(content),size_bytes=len(content)),),limit,group,discussion)
        old=policy('old');ledger=ApprovalLedger()
        with self.assertRaises(ApprovalError):ledger.grant(ShareScope(r,(aid,)))
        scope=old.scope_for(r,(aid,));ledger.grant(scope)
        self.assertTrue(ContextComposer(old,ledger).compose({aid:'old'},r,(aid,)).selected)
        for changed in (policy('new'),policy('old',group='g2'),policy('old',discussion='d2'),policy('old',limit=999)):
            with self.assertRaises(ApprovalError):ContextComposer(changed,ledger).compose({aid:'new'},r,(aid,))
        self.assertEqual(len(ledger.snapshot()),1)

    def test_size_mismatch_is_omitted_and_minimum_envelope(self):
        r=recipient();ref=ArtifactRef('x',sha('a'),size_bytes=2)
        with self.assertRaises(PlanError):ContextPolicy((r,),(ref,),1,'g','d')
        p=ContextPolicy((r,),(ref,),1000,'g','d');l=ApprovalLedger();l.grant(p.scope_for(r,('x',)))
        result=ContextComposer(p,l).compose({'x':'a'},r,('x',))
        self.assertEqual(result.selected,())
        self.assertEqual(result.omitted[0].reason,'digest_mismatch')

    def test_oversized_duplicate_does_not_hide_smaller_candidate(self):
        r=recipient();data='x';a=ArtifactRef('a',sha(data),label='A'*50);b=ArtifactRef('b',sha(data),label='B')
        limit=len(record_bytes('b','B','',sha(data),data))+2
        p=ContextPolicy((r,),(a,b),limit,'g','d');l=ApprovalLedger();l.grant(p.scope_for(r,('a','b')))
        result=ContextComposer(p,l).compose({'a':data,'b':data},r,('a','b'))
        self.assertEqual([x.artifact_id for x in result.selected],['b'])

if __name__ == '__main__':
    unittest.main()

