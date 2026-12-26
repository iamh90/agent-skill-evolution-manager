"""跨版本信号、反向用例诊断和范围检查。全部文件、任务和仓库为隔离夹具。"""
from unittest.mock import patch
from test_release import Managed
from skillevo.cli import *
from skillevo.report import overview

class Attribution(Managed):
    def setUp(self):
        super().setUp()
        self.s=self.db
        self.i=self.bind()
        self.first_id=instance(self.s,self.i)['active']
        self.event=dict(session_id='private-session',turn_id='private-turn',hook_event_name='UserPromptSubmit',
                        prompt='$demo 记住：format2=compact')

    def advance(self):
        self.commit(self.body+b'new=1\n')
        publish(self.s,[self.ready(self.i)])

    def signal(self):
        result=rule_list(self.s,self.i)[0]
        self.assertEqual(len(result['signals']),1)
        return result['signals'][0]

    def test_C175_previous_version_signal(self):
        capture(self.home,self.event)
        self.advance()
        self.assertEqual(drain(self.s),1)
        self.assertEqual(learn(self.s)[0]['kind'],'历史线索')
        signal=self.signal()
        self.assertTrue(signal['late'])
        self.assertEqual([signal[k] for k in ('channel','release','confidence')],['hook',self.first_id,'用户明示'])
        self.assertFalse(selected(self.s,self.i,True))
        self.assertNotIn('private-session',pack(review(self.s)))
        self.assertNotIn('private-turn',pack(review(self.s)))

    def test_C176_repeat_after_release(self):
        capture(self.home,self.event)
        drain(self.s)
        self.advance()
        capture(self.home,self.event)
        drain(self.s)
        self.assertEqual(learn(self.s)[0]['kind'],'历史线索')
        self.assertEqual(self.signal()['release'],self.first_id)
        self.assertFalse(self.signal()['late'])  # On time at intake, historical at learning.
        self.assertFalse(selected(self.s,self.i,True))
        self.assertEqual([r[0] for r in self.s.sql('select kind from events')],['correction'])

    def test_C177_mixed_versions_same_batch(self):
        capture(self.home,self.event)
        self.advance()
        capture(self.home,self.event)
        self.assertEqual(drain(self.s),2)
        self.assertEqual(learn(self.s)[0]['kind'],'历史线索')
        self.assertIsNone(self.signal()['release'])
        self.assertTrue(self.signal()['late'])

    def test_C178_manual_signal_provenance_and_dedup(self):
        data=(self.s,self.i,'demo-branch','correction','保留草稿')
        policy(self.s,[self.i],apply=True,settings={'corrections':1})
        feedback(*data,origin='root',cause='缺失',stage='用户认可')
        self.advance()
        self.assertEqual(feedback(*data,origin='root')['status'],'duplicate')
        learn(self.s)
        signal=self.signal()
        self.assertEqual([signal[k] for k in ('channel','cause','stage','release')],['manual','缺失','用户认可',self.first_id])

    def test_C179_foreign_release_rejected(self):
        capture(self.home,self.event)
        second=self.bind(self.live.with_name('b'))
        version=instance(self.s,second)['active']
        with self.assertRaises(Block):
            feedback(self.s,self.i,'x','correction','保留短名称',channel='hook',at_release=version)
        file=next((self.home/'spool').glob('*.json'))
        record=dict(json.loads(file.read_bytes()),release=version)
        file.unlink()
        atomic(file.with_name(sha(record)+'.json'),pack(record).encode())
        drain(self.s)
        self.assertEqual(self.s.sql('select count(*) from events').fetchone()[0],0)
        self.assertEqual(self.s.sql("select count(*) from audit where action='event_invalid'").fetchone()[0],1)

    def test_C180_observation_and_redaction(self):
        policy(self.s,[self.i],'observe',apply=True)
        capture(self.home,self.event)
        packet=next((self.home/'spool').glob('*.json')).read_bytes()
        self.assertNotIn(b'compact',packet)
        capture(self.home,dict(self.event,hook_event_name='PostToolUse',tool_name='other',tool_input='file'))
        drain(self.s)
        payload=json.loads(self.s.sql("select text from events where kind='use'").fetchone()[0])
        self.assertEqual(payload['attribution']['release'],self.first_id)
        self.assertNotIn('compact',pack(payload))
        self.assertFalse(learn(self.s))

    def test_C181_multi_instance_hide_origin_version(self):
        j=self.bind(self.live.with_name('b'))
        feedback(self.s,self.i,'origin','correction','保留简短说明','category',[j,self.i],remember=True)
        learn(self.s)
        self.assertEqual(self.signal()['release'],self.first_id)
        self.assertNotIn('release',rule_list(self.s,j)[0]['signals'][0])

    def test_C182_current_confirmation_replaces_old_lead(self):
        capture(self.home,self.event)
        self.advance()
        drain(self.s)
        old=learn(self.s)[0]
        feedback(self.s,self.i,'separate','correction','format2=compact',remember=True)
        new=learn(self.s)[0]
        self.assertEqual(new['previous'],old['id'])
        self.assertEqual(selected(self.s,self.i,True),[new])
        self.assertEqual(len(new['evidence']),2)

    def rounding(self):
        rules=[dict(id=key,targets=[self.i],text=key+'='+value)
               for key,value in [('ratio','1.08'),('step','100'),('round','up')]]
        publish(self.s,[self.ready(self.i,rules)])
        failed=case_add(self.s,self.i,dict(split='train',family='非整百',kind='scale',key='ratio',input=10100,expected=11000))
        case_add(self.s,self.i,dict(split='holdout',family='整百',kind='scale',key='ratio',input=10000,expected=10800))
        self.commit(self.body+b'\n## Rounding\nround=down\n')
        before=(self.live/'SKILL.md').read_bytes()
        out=batch(self.s,[self.i])[0]
        self.assertEqual(out['status'],'blocked')
        self.assertEqual((self.live/'SKILL.md').read_bytes(),before)
        return failed,out

    def test_C183_only_regressing_values(self):
        failed,out=self.rounding()
        self.assertEqual(out['impact'],dict(rule_ids=['round'],failed_cases=[dict(case=failed,current_value=11000,simulated_value=10900)]))
        self.assertIn('round',out['reason'])

    def test_C184_persist_only_identifiers(self):
        failed,out=self.rounding()
        self.assertEqual(overview(self.s,self.i)['impact'],dict(rule_ids=['round'],failed_cases=[failed]))
        raw=self.s.sql('select data from jobs where id=?','sync-result:'+self.i).fetchone()[0]
        self.assertNotIn('10900',raw)
        self.assertNotIn('11000',raw)
        self.assertIn(failed,review_text(review(self.s,self.i)))
        self.commit(self.body+b'round=up\n')
        self.assertEqual(batch(self.s,[self.i])[0]['status'],'awaiting_review')
        self.assertNotIn('impact',overview(self.s,self.i))

    def test_C185_no_guessed_impact_without_author_field(self):
        rules=[dict(id=str(n),targets=[self.i],text='tone2='+str(n)) for n in (1,2)]
        with self.assertRaises(Block) as ctx:
            stage(self.s,self.i,rules)
        self.assertEqual(ctx.exception.impact,dict(rule_ids=['1','2'],failed_cases=[]))

    def test_C186_scope_control_and_already_present(self):
        rules=[dict(id='first',text='format=text',targets=[self.i]),dict(id='second',text='tone2=happy',targets=[self.i])]
        q=stage(self.s,self.i,rules)
        r=evaluate(self.s,q['proposal'])
        self.assertTrue(r['passed'])
        self.assertEqual([x['present_in_body'] for x in r['rule_checks']],[True,False])
        self.assertTrue(all(x['included'] and x['excluded_elsewhere'] for x in r['rule_checks']))
        self.assertEqual(r['holdout'],0)
        check=rule_checks(self.s,self.i,'',rules,'format=text')[1]
        self.assertFalse(check['included'])

    def test_C187_illegal_scope_and_misrouting(self):
        j=self.bind(self.live.with_name('b'))
        r=dict(id='x',text='tone2=plain',targets=[self.i,j],scope='skill')
        q=stage(self.s,self.i,[r])
        self.assertFalse(evaluate(self.s,q['proposal'])['passed'])
        with self.assertRaisesRegex(Block,'未通过'):
            approve(self.s,q['proposal'],q['digest'])
        with patch('skillevo.evaluate.applicable',side_effect=lambda rules,target:rules):
            self.assertFalse(rule_checks(self.s,self.i,'',[r],r['text'])[0]['excluded_elsewhere'])

    def test_C188_shared_even_when_single_target(self):
        for scope in ('global','category'):
            r=dict(id='x',text='tone2=plain',targets=[self.i],scope=scope)
            q=stage(self.s,self.i,[r])
            self.assertIn('规则需审阅',evaluate(self.s,q['proposal'])['reasons'])

    def test_C189_lock_isolates_only_busy_instance(self):
        j=self.bind(self.live.with_name('b'))
        self.commit(self.body+b'new=1\n')
        with lock(self.s,self.i):
            result=batch(self.s,[self.i,j])
        self.assertEqual([r['status'] for r in result],['blocked','awaiting_review'])
        self.assertIn('已有任务',result[0]['reason'])
        self.assertEqual(batch(self.s,[self.i])[0]['status'],'awaiting_review')

    def test_C190_plan_paths_with_option_like_words(self):
        path=self.root/'example -X sample'/'python.exe'
        with patch.object(sys,'executable',str(path)):
            plan=schedule(self.home)
            self.assertEqual(plan['args'],subprocess.list2cmdline(command_args(self.home,'worker')[1:]))
            self.assertTrue(plan['args'].startswith('-X utf8 '))
            self.assertNotIn('sample',plan['args'])
            self.assertEqual(plan['exe'],str(path.with_name('pythonw.exe')))
