"""用隔离 Git 仓库验证成本控制与原有发布、回滚、缓存相容。"""
from unittest.mock import patch
from test_release import Managed
from test_cost import observation,pair
import test_cooperation
import test_endtoend
from skillevo.cli import *
from skillevo.evaluate import skill_meter


class Skills(Managed):
    def setUp(self):
        super().setUp()
        self.s=self.db
        self.i=self.bind()
        self.first_version=instance(self.db,self.i)['active']

    def candidate(self):
        policy(self.s,[self.i],'auto','auto',True)
        self.commit(self.body+b''.join(f'item{n}=yes\n'.encode() for n in range(5)))
        for n in range(5):
            case_add(self.s,self.i,dict(family=str(n),kind='option',split='holdout',key='item'+str(n),expected='yes'))
        self.q=stage(self.s,self.i)
        self.p=self.q['proposal']
        return self.check()['comparison']['ticket']

    def check(self):
        return evaluate(self.s,self.p,reuse=True)

    def put(self,op,**details):
        q=skill_meter(self.s,self.i,op,details)
        self.assertFalse(q['applied'])
        return skill_meter(self.s,self.i,op,details,True,q['digest'])

    def test_F15_approval_and_rollback(self):
        t=self.candidate()
        self.assertTrue(self.check()['cached'])
        self.put('measure',**observation(t,[pair()]))
        q=self.check()
        self.assertFalse(q.get('cached'))
        r=q['comparison']
        self.assertEqual((r['before']['passed_count'],r['after']['passed_count']),(0,5))
        self.assertEqual(r['decision'],'review')
        self.assertIn('1800',review_text(review(self.s,self.i)))
        with self.assertRaises(Block):
            auto(self.s,self.p)
        with self.assertRaises(Block):
            approve(self.s,self.p,self.q['digest'])
        self.assertEqual(instance(self.s,self.i)['active'],self.first_version)
        approve(self.s,self.p,self.q['digest'],review_digest=r['review_digest'])
        publish(self.s,[self.p])
        self.assertIn('item0=yes',(self.live/'SKILL.md').read_text())
        publish(self.s,rollback={self.i:self.first_version})
        self.assertEqual(self.body,(self.live/'SKILL.md').read_bytes())
        with self.assertRaises(Block):
            self.put('measure',**observation(t,[pair()]))

    def test_F16_measure_invalidates_approved(self):
        t=self.candidate()
        approve(self.s,self.p,self.q['digest'])
        self.put('measure',**observation(t,[pair(ms=120001,tokens=300)]))
        self.assertFalse(self.check()['passed'])
        with self.assertRaises(Block):
            publish(self.s,[self.p])
        with self.assertRaises(Block):
            approve(self.s,self.p,self.q['digest'])
        self.assertEqual(instance(self.s,self.i)['active'],self.first_version)

    def test_F17_time_and_usage_limits(self):
        t=self.candidate()
        self.put('budget',limits=dict(max_tokens=1000,require_usage=True))
        self.assertEqual(self.check()['comparison']['decision'],'block')
        self.put('measure',**observation(t,[pair(ms=250,tokens=1001)]))
        self.assertIn('单项实测 Token 超过硬上限',self.check()['reasons'])
        self.put('budget',limits=dict(max_tokens=1001))
        self.assertEqual(self.check()['comparison']['decision'],'pass')
        with self.assertRaises(Block):
            skill_meter(self.s,self.i,'budget',dict(limits=dict(max_tokens=9)),True,None)
        self.assertEqual(budget_for(self.s,self.i)['max_tokens'],1001)
        auto(self.s,self.p)
        self.assertNotEqual(instance(self.s,self.i)['active'],self.first_version)

    def test_F18_baseline_and_repeat_exactly_twice(self):
        self.candidate()
        with patch('skillevo.evaluate.run_case',wraps=run_case) as run:
            result=batch(self.s,[self.i],worker=True)[0]
            self.assertEqual(result['status'],'active')
            # 一个旧的缓存结果不能充当必须独立的回放。两轮三方各 5 个断言。
            self.assertEqual(run.call_count,30)
        self.assertEqual(batch(self.s,[self.i],worker=True)[0]['status'],'no_change')

    def test_F19_skill_cli(self):
        t=self.candidate()
        def cli(*args,**kw):
            return test_endtoend.EndToEnd.cli(self,*args,**kw)[0]
        data=observation(t,[pair(ms=10000,tokens=1500)])
        q=cli('measure',self.i,stdin=data)
        self.assertFalse(q['applied'])
        cli('measure',self.i,'--apply','--digest',q['digest'],stdin=data)
        r=cli('test',self.p)['comparison']
        self.assertEqual(r['decision'],'review')
        args=['approve',self.p,'--apply','--digest',self.q['digest']]
        cli(*args,status=3)
        self.assertEqual(cli(*args,'--review-digest',r['review_digest'])['status'],'approved')

    def test_F20_shared_target_gate(self):
        methods=test_cooperation.Cooperation
        self.allow=lambda i:methods.allow(self,i)
        self.send=lambda *a,**kw:methods.send(self,*a,**kw)
        rid=methods.make(self)
        case_add(self.s,self.i,dict(family='场景',kind='contains',split='holdout',key=test_cooperation.LINE,expected=True))
        def ref(**kw):
            return co.link(self.s,self.i,rid,'enable',**kw)
        r=ref()['tests']['comparison']
        self.assertEqual(r['delta']['passed_count'],1)
        self.put('measure',**observation(r['ticket'],[pair()]))
        q=ref()
        with self.assertRaises(Block):
            ref(apply=True,digest=q['digest'])
        ref(apply=True,digest=q['digest'],review_digest=q['tests']['comparison']['review_digest'])
        self.assertEqual(xp.lookup(self.s,self.i,'交互')[0]['value'],test_cooperation.LINE)
        old=co.link(self.s,self.i,rid,'withdraw')
        co.link(self.s,self.i,rid,'withdraw',True,old['digest'])
        self.assertFalse(xp.lookup(self.s,self.i,'交互'))

    def test_F21_amount_cases_share_no_approval(self):
        self.commit(self.body+b'ratio=1.08\nstep=100\nround=up\n')
        case_add(self.s,self.i,dict(family='金额',kind='scale',key='ratio',input=10100,expected=11000,split='holdout'))
        q=stage(self.s,self.i)
        r=evaluate(self.s,q['proposal'])
        self.assertTrue(r['passed'])
        self.assertEqual(r['comparison']['delta']['passed_count'],1)
        self.put('measure',**observation(r['comparison']['ticket'],[pair(ms=100,tokens=120)]))
        self.assertTrue(approve(self.s,q['proposal'],q['digest'])['comparison']['verified'])

    def test_F25_skill_followup_not_overwriting_approval(self):
        self.candidate()
        auto(self.s,self.p)
        history=release_history(self.s,self.i)[0]
        self.assertEqual(history['comparison']['credited'],5)
        ref=dict(version=history['release'],previous=self.first_version,pairs=[pair()],authorized=True)
        q=self.put('measure',**ref)
        self.assertEqual(q['followup']['decision'],'review')
        item=release_history(self.s,self.i)[0]
        self.assertEqual(history['comparison'],item['comparison'])
        self.assertIn('启用后复核',review_text(review(self.s,self.i)))
        publish(self.s,rollback={self.i:self.first_version})
        with self.assertRaises(Block):
            self.put('measure',**ref)

    def test_F26_fresh_worker_two_rounds_and_legacy(self):
        self.commit(self.body+b''.join(f'new{n}=1\n'.encode() for n in range(5)))
        policy(self.s,[self.i],'auto','auto',True)
        for n in range(5):
            case_add(self.s,self.i,dict(family=str(n),kind='option',key='new'+str(n),expected='1',split='holdout'))
        old=stage(self.s,self.i)
        legacy=proposal(self.s,old['proposal'])
        legacy.pop('assessment')
        with self.s.db:
            self.s.sql("insert into proposals values(?,?,'approved',?,?)",sha(legacy)[:32],self.i,pack(legacy),sha(legacy))
        with self.assertRaises(Block):
            publish(self.s,[sha(legacy)[:32]])
        with patch('skillevo.evaluate.run_case',wraps=run_case) as run:
            item=batch(self.s,[self.i],worker=True)[0]
            self.assertEqual(item['status'],'active')
            self.assertEqual(run.call_count,30)
            self.assertIn('作者更新',item['tests']['comparison']['sources_changed'])
