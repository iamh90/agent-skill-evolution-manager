"""生命周期：实例独立暂停、显式撤换过时用例、队列关闭与审阅。"""
from test_release import Managed
from skillevo.cli import *
from skillevo.archive import epoch

class Lifecycle(Managed):
    def setUp(self):
        super().setUp()
        self.s=self.db
        self.i=self.bind()
        self.old=instance(self.db,self.i)['active']
        self.check=dict(kind='option',key='style',expected='short',family='样式',split='holdout')

    def add(self,other=None):
        targets=[self.i,other] if other else [self.i]
        feedback(self.s,self.i,'test','correction','style=short','category' if other else 'skill',targets,remember=True)
        r=learn(self.s)[0]
        decision(self.s,r['id'],'selected')
        publish(self.s,[self.ready(i,selected(self.s,i)) for i in targets])
        return r['id']

    def choose(self,fn,*args):
        q=fn(self.s,self.i,*args)
        with self.assertRaises(Block):
            fn(self.s,self.i,*args,True,'bad')
        return fn(self.s,self.i,*args,True,q['digest'])

    def test_C63_off_means_off(self):
        policy(self.s,[self.i],'off','off',True)
        (self.live/'SKILL.md').write_bytes(self.body+b'new edit\n')
        self.assertEqual(worker(self.s)[0]['status'],'disabled')
        self.assertFalse(self.s.sql("select 1 from audit where action in ('drift','blocked')").fetchone())
        self.assertFalse((self.home/'objects'/sha(self.body+b'new edit\n')).exists())

    def test_C64_review_without_adoption(self):
        policy(self.s,[self.i],'review','off',True)
        feedback(self.s,self.i,'x','correction','style=short',remember=True)
        r=worker(self.s)[0]
        self.assertEqual(r['status'],'awaiting_review')
        self.assertTrue(r['tests']['passed'])
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)
        self.assertEqual(worker(self.s)[0]['proposal'],r['proposal'])
        self.assertFalse(selected(self.s,self.i))

    def test_C65_rollback_one_binding(self):
        b=self.bind(self.live.with_name('b'))
        rid=self.add(b)
        publish(self.s,rollback={self.i:self.old})
        self.assertFalse(selected(self.s,self.i,True))
        self.assertEqual(selected(self.s,b,True)[0]['id'],rid)
        self.assertEqual(batch(self.s,[self.i],worker=True)[0]['status'],'no_change')
        self.commit(self.body+b'separate=fix\n')
        publish(self.s,[self.ready(self.i,selected(self.s,self.i))])
        self.assertNotIn(b'style=short',(self.live/'SKILL.md').read_bytes())
        self.assertIn(b'style=short',(self.live.with_name('b')/'SKILL.md').read_bytes())
        self.choose(binding,rid,'resume','已核对')
        q=stage(self.s,self.i,selected(self.s,self.i))
        self.assertIn('已调整绑定或测试范围，须人工审阅',q['risks'])
        approve(self.s,q['proposal'],q['digest'])
        publish(self.s,[q['proposal']])
        self.assertIn(b'style=short',(self.live/'SKILL.md').read_bytes())

    def test_C66_pause_persists(self):
        b=self.bind(self.live.with_name('b'))
        rid=self.add(b)
        original=instance(self.s,self.i)['active']
        before=epoch(self.s)
        self.choose(binding,rid,'pause','该实例不适用')
        self.assertNotEqual(before,epoch(self.s))
        self.assertFalse(selected(self.s,self.i))
        self.assertTrue(selected(self.s,b))
        self.assertTrue(release(self.s,self.i)['R'])
        publish(self.s,[self.ready(self.i,[])])
        publish(self.s,rollback={self.i:original})
        self.assertFalse(release(self.s,self.i)['R'])
        self.assertTrue(release(self.s,b)['R'])
        decision(self.s,rid,'revoked')
        with self.assertRaises(Block):
            binding(self.s,self.i,rid,'resume','不能复活')

    def test_C67_retire_needs_proof(self):
        cid=case_add(self.s,self.i,self.check)
        self.assertEqual(case_rows(self.s,self.i)[0]['status'],'enabled')
        before=epoch(self.s)
        with self.assertRaises(Block):
            change_case(self.s,self.i,cid,'retire','')
        self.choose(change_case,cid,'retire','用户更正')
        self.assertNotEqual(epoch(self.s),before)
        self.assertEqual(case_rows(self.s,self.i)[0]['status'],'retired')
        with self.assertRaises(Block):
            case_add(self.s,self.i,self.check)
        self.choose(change_case,cid,'restore','确认原用例')
        self.assertEqual(case_rows(self.s,self.i)[0]['status'],'enabled')
        self.assertEqual(case_add(self.s,self.i,self.check),cid)

    def test_C68_withdraw_checked_rule(self):
        cid=case_add(self.s,self.i,self.check)
        rid=self.add()
        decision(self.s,rid,'revoked')
        q=stage(self.s,self.i,selected(self.s,self.i))
        trial=evaluate(self.s,q['proposal'])
        self.assertFalse(trial['passed'])
        self.assertEqual(trial['results'][0]['case'],cid)
        with self.assertRaises(Block):
            approve(self.s,q['proposal'],q['digest'])
        self.choose(change_case,cid,'retire','已明确撤回短样式')
        with self.assertRaises(Block):
            approve(self.s,q['proposal'],q['digest'])
        new=stage(self.s,self.i,selected(self.s,self.i))
        self.assertTrue(evaluate(self.s,new['proposal'])['passed'])
        self.assertTrue(new['risks'])
        approve(self.s,new['proposal'],new['digest'])
        publish(self.s,[new['proposal']])
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)
        self.assertEqual(case_rows(self.s,self.i)[0]['case'],cid)

    def test_C69_no_case_side_door(self):
        cid=case_add(self.s,self.i,self.check)
        self.choose(change_case,cid,'retire','开始换版')
        with self.assertRaises(Block):
            case_add(self.s,self.i,dict(self.check,expected='long',split='train'))
        next_id=case_add(self.s,self.i,dict(self.check,expected='long'))
        with self.assertRaises(Block):
            change_case(self.s,self.i,cid,'restore','不兼容')
        self.choose(change_case,next_id,'retire','替换')
        self.choose(change_case,cid,'restore','核实后恢复')
        self.assertEqual(len([r for r in case_rows(self.s,self.i) if r['status']=='enabled']),1)

    def test_C70_case_changes_stale_approval(self):
        cid=case_add(self.s,self.i,dict(self.check,key='format',expected='text'))
        self.commit(self.body+b'check=ok\n')
        q=self.ready(self.i)
        operation=change_case(self.s,self.i,cid,'retire','更正')
        self.choose(change_case,cid,'retire','更正')
        self.choose(change_case,cid,'restore','需保留')
        with self.assertRaises(Block):
            change_case(self.s,self.i,cid,'retire','更正',True,operation['digest'])
        with self.assertRaises(Block):
            publish(self.s,[q])
        request=stage(self.s,self.i)
        self.assertNotEqual(q,request['proposal'])
        self.assertTrue(request['risks'])

    def test_C71_rule_rejection_invalidation(self):
        feedback(self.s,self.i,'k','correction','style=short',remember=True)
        r=learn(self.s)[0]
        q=self.ready(self.i,[r])
        decision(self.s,r['id'],'rejected')
        self.assertEqual(self.s.one('select state from proposals where id=?',q)['state'],'stale')

    def test_C72_independent_evidence_on_deploy(self):
        rid=self.add()
        view=release_history(self.s,self.i)[0]
        self.assertEqual(view['rules'],[rid])
        self.assertEqual(view['parent'],self.old)
        self.assertTrue(view['test_digest'])
        self.assertTrue(view['transaction'])
        self.assertEqual(view['action'],'deploy')
        self.assertTrue(view['proposal'])
        publish(self.s,rollback={self.i:self.old})
        undo=release_history(self.s,self.i)[0]
        self.assertEqual(undo['action'],'rollback')
        self.assertEqual(undo['restored_from'],self.old)
        self.assertIsNone(undo['test_digest'])

    def test_C73_harmless_signal_after_opt_in(self):
        capture(self.home,dict(hook_event_name='UserPromptSubmit',session_id='x',turn_id='abc',prompt='$demo 纠正：保留旧文'))
        policy(self.s,[self.i],'off','off',True)
        policy(self.s,[self.i],'review','off',True)
        drain(self.s)
        self.assertFalse(self.s.sql('select * from events').fetchone())
        self.assertNotIn('保留旧文',''.join(self.s.db.iterdump()))

    def test_C74_rule_no_longer_suggested(self):
        policy(self.s,[self.i],'suggest','off',True)
        feedback(self.s,self.i,'test','correction','style=short',remember=True)
        self.assertEqual(worker(self.s)[0]['status'],'no_change')
        self.assertTrue(self.s.sql("select 1 from rules where state='proposed'").fetchone())
        self.assertFalse(self.s.sql('select 1 from proposals').fetchone())

    def test_C75_cli_retire_restore(self):
        def run(*args,status=0):
            cp=subprocess.run([sys.executable,'-X','utf8',str(ROOT/'run.py'),'case',self.i,*args,
                               '--home',str(self.home),'--json'],capture_output=True,input=b'',timeout=10)
            self.assertEqual(cp.returncode,status,cp.stdout.decode(errors='replace'))
            return json.loads(cp.stdout)['items'][0]
        cid=case_add(self.s,self.i,self.check)
        self.assertEqual(run('--list')['case'],cid)
        for mode,status in [('--retire','retired'),('--restore','enabled')]:
            args=mode,cid,'--reason','改动已核实'
            digest=run(*args)['digest']
            run(*args,'--apply',status=3)
            run(*args,'--apply','--digest',digest)
            self.assertEqual(run('--list')['status'],status)

    def test_C76_not_reusing_prior_review_when_cases_change(self):
        policy(self.s,[self.i],'auto','off',True)
        for n in range(5):
            for task in range(3):
                feedback(self.s,self.i,task,'correction',f'flag{n}=yes',stage='用户认可')
            c=case_add(self.s,self.i,dict(self.check,key='flag'+str(n),expected='yes',family=str(n)))
        self.choose(change_case,c,'retire','复核')
        self.choose(change_case,c,'restore','更正')
        self.assertEqual(worker(self.s)[0]['status'],'awaiting_review')
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)
