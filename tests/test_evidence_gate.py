"""反馈入库、归纳或审批期间换版，以及每条规则的独立对照。"""
from unittest.mock import patch
from test_release import Managed
from skillevo.cli import *

class EvidenceGate(Managed):
    def setUp(self):
        super().setUp()
        self.s=self.db
        self.i=self.bind()
        policy(self.s,[self.i],'auto','review',True,settings={'corrections':1})
        self.key='density'
        self.line='density=compact'

    def feedback(self,origin='root',text=None):
        return feedback(self.s,self.i,origin,'correction',text or self.line,stage='用户认可')

    def change(self):
        self.commit(self.body+b'newer=yes\n')
        publish(self.s,[self.ready(self.i)])

    def prepare_auto(self):
        for n in range(5):
            case_add(self.s,self.i,dict(family='条件'+str(n),kind='option',split='holdout',key='k'+str(n),expected='yes'))
        case_add(self.s,self.i,dict(family='布局',kind='option',split='train',key='density',expected='compact'))
        policy(self.s,[self.i],'auto','auto',True)
        self.commit(self.body+b''.join(f'k{n}=yes\n'.encode() for n in range(5)))

    def test_C211_change_between_ingestion_and_learning(self):
        self.feedback()
        self.change()
        self.assertEqual(learn(self.s)[0]['kind'],'历史线索')
        self.assertFalse(selected(self.s,self.i,True))

    def test_C212_change_after_learning_before_selection(self):
        self.feedback()
        rule=learn(self.s)[0]
        self.assertEqual(selected(self.s,self.i,True),[rule])
        self.change()
        self.assertFalse(selected(self.s,self.i,True))
        next_rule=learn(self.s)[0]
        self.assertEqual(next_rule['kind'],'历史线索')
        self.assertEqual(next_rule['previous'],rule['id'])
        self.assertFalse(learn(self.s))

    def test_C213_no_late_rule_when_manual_review_bypasses_picker(self):
        self.feedback()
        rule=learn(self.s)[0]
        self.change()
        self.prepare_auto()
        q=stage(self.s,self.i,[rule])
        result=evaluate(self.s,q['proposal'])
        self.assertTrue(result['passed'])
        self.assertEqual(result['holdout'],5)
        self.assertIn('反馈较早、版本变化或当前版独立纠正不足，须人工核实',result['reasons'])
        with self.assertRaises(Block):
            auto(self.s,q['proposal'])
        self.assertNotIn(self.line,(self.live/'SKILL.md').read_text())

    def test_C214_legacy_without_release_stays_manual(self):
        key=self.feedback()['event']
        payload=json.loads(self.s.sql('select text from events where id=?',key).fetchone()[0])
        payload.pop('attribution')
        with self.s.db:
            self.s.sql('update events set text=? where id=?',pack(payload),key)
        self.assertFalse(learn(self.s))
        self.assertTrue(self.s.sql('select 1 from events where id=?',key).fetchone())
        self.assertFalse(selected(self.s,self.i,True))

    def test_C215_same_origin_variant_not_new_evidence(self):
        self.feedback('same','核对成果')
        self.change()
        self.feedback('same','核对成果。')
        stale=learn(self.s)[0]
        self.assertEqual(stale['kind'],'历史线索')
        self.assertEqual(len(stale['evidence']),1)
        self.assertFalse(selected(self.s,self.i,True))
        self.feedback('different','核对成果！')
        fresh=learn(self.s)[0]
        self.assertEqual(len(fresh['evidence']),2)
        self.assertEqual(selected(self.s,self.i,True),[fresh])

    def test_C216_new_independent_evidence_replaces_pending_only(self):
        self.feedback()
        first=learn(self.s)[0]
        q=stage(self.s,self.i,[first],False)
        approve(self.s,q['proposal'],q['digest'])
        self.feedback('independent')
        new=learn(self.s)[0]
        self.assertEqual(new['previous'],first['id'])
        self.assertEqual(len(new['evidence']),2)
        with self.assertRaises(Block):
            publish(self.s,[q['proposal']])
        self.assertFalse(learn(self.s))
        decision(self.s,new['id'],'selected')
        self.feedback('third')
        self.assertFalse(learn(self.s))
        self.assertEqual(selected(self.s,self.i),[new])

    def test_C217_scope_effect_does_not_create_holdout(self):
        self.feedback()
        rule=learn(self.s)[0]
        q=stage(self.s,self.i,[rule],False)
        result=evaluate(self.s,q['proposal'])
        c=result['rule_checks'][0]
        self.assertEqual(c['probe'],'option')
        self.assertTrue(c['included'] and c['excluded_elsewhere'] and c['rule_effect'])
        self.assertEqual(result['results'],[])
        self.assertEqual(result['holdout'],0)
        self.assertTrue(result['reasons'])

    def test_C218_author_already_provides_result(self):
        self.feedback()
        self.prepare_auto()
        self.commit((self.repo/'SKILL.md').read_bytes()+b'density=compact\n')
        q=stage(self.s,self.i,learn(self.s))
        result=evaluate(self.s,q['proposal'])
        self.assertTrue(result['passed'])
        self.assertFalse(result['rule_checks'][0]['rule_effect'])
        self.assertTrue(result['rule_checks'][0]['excluded_elsewhere'])
        self.assertTrue(any('正文覆盖' in r for r in result['reasons']))
        with self.assertRaises(Block):
            auto(self.s,q['proposal'])

    def test_C219_leaked_rule_in_negative_control(self):
        self.feedback()
        q=stage(self.s,self.i,learn(self.s))
        def leak(files,rules):
            if not rules:
                raw,mode=files['SKILL.md']
                return {'SKILL.md':(raw+b'density=compact\n',mode)},[]
            return render(files,rules)
        with patch('skillevo.evaluate.render',side_effect=leak):
            result=evaluate(self.s,q['proposal'])
            self.assertFalse(result['passed'])
            self.assertFalse(result['rule_checks'][0]['excluded_elsewhere'])
            with self.assertRaises(Block):
                approve(self.s,q['proposal'],q['digest'])

    def test_C220_literal_is_not_model_validation(self):
        self.feedback(text='保留段落标题')
        q=stage(self.s,self.i,learn(self.s))
        result=evaluate(self.s,q['proposal'])
        self.assertEqual(result['rule_checks'][0]['probe'],'literal')
        self.assertIn('新规则缺少可复现行为断言',result['reasons'])
        self.assertEqual(result['model'],'未测')

    def test_C221_option_effect_and_author_change_both_verified(self):
        self.feedback()
        self.prepare_auto()
        learn(self.s)
        result=batch(self.s,[self.i],worker=True)[0]
        self.assertEqual(result['status'],'active')
        self.assertFalse(result['tests']['reasons'])
        self.assertTrue(result['tests']['rule_checks'][0]['rule_effect'])
        self.assertIn(self.line,(self.live/'SKILL.md').read_text())
        self.assertFalse(learn(self.s))
        self.assertEqual(batch(self.s,[self.i],worker=True)[0]['status'],'no_change')

    def test_C222_unrelated_case_does_not_authorize_unchecked_rule(self):
        self.feedback()
        self.feedback('independent','other=on')
        self.prepare_auto()
        learn(self.s)
        result=batch(self.s,[self.i],worker=True)[0]
        self.assertEqual(result['status'],'awaiting_review')
        self.assertIn('新规则缺少可复现行为断言',result['tests']['reasons'])
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)
