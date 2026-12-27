"""F 组。只运行确定的本地代码，模型用量由虚构的宿主记录验证。"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from skillevo.core import Block,sha,pack
from skillevo.agents import Client,Developer,MeteredText,local_text
from skillevo.evaluate import summarize_usage,focus,comparison_summary
from test_agents import enroll,call,learn,case,teach,write,A
import test_agent_cli


def pair(task='alpha',*,ms=18000,tokens=1800,first=False,last=True):
    def row(passed,elapsed,n):
        return dict(task=sha(task),conditions=sha('fixture-v1/fixed-seed'),passed=passed,
                    input_tokens=n,output_tokens=0,elapsed_ms=elapsed)
    return dict(before=row(first,10000,1000),after=row(last,ms,tokens))


def observation(ticket,rows):
    return dict(ticket=ticket,authorized=True,pairs=rows)


class Costs(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.client=Client(self.root/'state','甲','开发')
        self.before=enroll(self.client)['version']

    def candidate(self):
        self.p=dict(id='writer',rule=learn(self.client))
        case(self.client)
        return self.compare()['ticket']

    def compare(self,op='enable'):
        return self.client.request(op,self.p)['test']['comparison']

    def attach(self,ticket,*rows):
        return write(self.client,'measure',id='writer',**observation(ticket,list(rows)))

    def test_F01_local_execution_no_extra_call(self):
        c=self.client
        with patch('socket.socket.connect',side_effect=AssertionError('禁止联网')):
            self.candidate()
            report=self.compare()
            self.assertEqual((report['before']['passed_count'],report['after']['passed_count']),(0,1))
            self.assertEqual(report['model_calls'],0)
            self.assertEqual(report['delta']['tokens'],0)
            self.assertFalse(report['verified'])
            self.assertIsNone(report['usage'])
            for side in ('before','after'):
                self.assertGreater(report[side]['elapsed_ms'],0)
            q=write(c,'enable',**self.p)
            self.assertEqual(q['status'],'accepted')
            self.assertEqual(call(c,capture=False)['output'],'甲')
            self.assertEqual(c.request('history',dict(id='writer'))['items'][0]['comparison'],q['test']['comparison'])
            self.assertIn('未验证',comparison_summary(report))

    def test_F02_review_and_diagnosis(self):
        c=self.client
        ticket=self.candidate()
        old=c.request('enable',self.p)
        self.attach(ticket,pair())
        q=c.request('enable',self.p)
        self.assertEqual(q['status'],'review')
        r=q['test']['comparison']
        self.assertEqual(r['usage']['delta']['elapsed_ms'],8000)
        self.assertEqual(r['usage']['delta']['tokens'],800)
        self.assertEqual(len(r['review']),2)
        with self.assertRaises(Block):
            c.request('enable',self.p,apply=True,digest=old['digest'])
        with self.assertRaises(Block):
            write(c,'enable',**self.p,review_digest='0'*64)
        self.assertEqual(call(c,capture=False)['version'],self.before)
        write(c,'enable',**self.p,review_digest=r['review_digest'])
        self.assertEqual(len(c.request('diagnose',{'id':'writer'})['focus']),2)
        self.assertEqual(focus([r,r])[0]['count'],1)
        self.assertEqual(call(c,capture=False)['output'],'甲')
        self.assertNotIn(sha('alpha'),pack(c.request('history',dict(id='writer'))))
        write(c,'withdraw',**self.p)
        self.assertEqual(call(c,capture=False)['output'],'甲\n乙')

    def test_F03_auto_cannot_accept_increased_tokens(self):
        c=self.client
        write(c,'configure',id='writer',mode='auto')
        for n in range(3):
            rid=teach(c,call(c,task='learn'+str(n))['receipt'])['rule']
        for n in range(5):
            case(c,family='验证'+str(n),input='甲\n行'+str(n))
        self.p=dict(id='writer',rule=rid)
        t=self.compare('auto')['ticket']
        self.assertEqual(t,self.compare()['ticket'])
        self.attach(t,pair(ms=10000))
        r=self.compare('auto')
        self.assertEqual(r['decision'],'review')
        with self.assertRaises(Block):
            write(c,'auto',**self.p,review_digest=r['review_digest'])
        self.assertEqual(call(c,capture=False)['output'],'甲\n乙')
        write(c,'enable',**self.p,review_digest=r['review_digest'])

    def test_F04_regression_hidden_by_total(self):
        self.attach(self.candidate(),pair(),pair('b'),pair('c',first=True,last=False))
        r=self.compare()
        self.assertGreater(r['usage']['delta']['passed_count'],0)
        self.assertEqual(r['usage']['regressions'],1)
        self.assertEqual(r['decision'],'block')
        with self.assertRaises(Block):
            write(self.client,'enable',**self.p,review_digest='0'*64)

    def test_F05_caps_cannot_be_reviewed_away(self):
        c=self.client
        ticket=self.candidate()
        self.attach(ticket,pair())
        r=self.compare()
        write(c,'budget',id='writer',limits=dict(max_tokens=1799,max_ms=17999))
        self.assertEqual(len(self.compare()['blockers']),2)
        with self.assertRaises(Block):
            write(c,'enable',**self.p,review_digest=r['review_digest'])
        write(c,'budget',id='writer',limits=dict(max_tokens=1800,max_ms=18000))
        r2=self.compare()
        self.assertEqual(r2['decision'],'review')
        self.assertNotEqual(r['review_digest'],r2['review_digest'])

    def test_F06_missing_is_not_zero(self):
        c=self.client
        t=self.candidate()
        self.attach(t,pair(ms=10000,tokens=None))
        r=self.compare()
        self.assertFalse(r['verified'])
        self.assertIsNone(r['usage']['after']['tokens'])
        self.assertIsNone(r['usage']['delta']['tokens'])
        self.assertEqual(r['decision'],'review')
        write(c,'budget',id='writer',limits=dict(require_usage=True))
        self.assertEqual(self.compare()['decision'],'block')
        with self.assertRaises(Block):
            self.attach(t,pair(ms=9999,tokens=400))
        self.attach(t,pair(ms=10000,tokens=400))
        self.assertEqual(self.compare()['decision'],'pass')
        self.assertEqual(self.compare()['usage']['delta']['tokens'],-600)

    def test_F07_equal_inputs_disjoint_users_and_idempotence(self):
        c=self.client
        t=self.candidate()
        row=pair(ms=10001,tokens=1001)
        data=dict(id='writer',**observation(t,[row]))
        for user,project in [('乙','开发'),('甲','隔离')]:
            other=Client(self.root/'state',user,project)
            enroll(other)
            with self.assertRaises(Block):
                write(other,'measure',**data)
        with self.assertRaises(Block):
            write(c,'measure',**dict(data,authorized=False))
        a=write(c,'measure',**data)
        self.assertFalse(a['duplicate'])
        count=len(c.request('audit')['items'])
        self.assertTrue(write(c,'measure',**data)['duplicate'])
        self.assertEqual(len(c.request('audit')['items']),count)
        with self.assertRaises(Block):
            self.attach(t,pair())
        self.assertEqual(self.compare()['decision'],'pass')
        write(c,'enable',**self.p)
        with self.assertRaises(Block):
            write(c,'measure',**data)

    def test_F08_unsafe_and_mismatched_pairs(self):
        p=pair()
        for change in [dict(task=sha('different')),dict(conditions=sha(2)),dict(input_tokens=-2),
                       dict(input_tokens=1.5),dict(elapsed_ms=True),dict(output_tokens=2**60),
                       dict(passed='true'),dict(note='整段对话'),dict(task='real-text')]:
            with self.subTest(change=change),self.assertRaises(Block):
                summarize_usage([dict(p,after=dict(p['after'],**change))])
        for rows in ([],[p,p],[p]*129):
            with self.assertRaises(Block):
                summarize_usage(rows)
        for limit in (dict(max_ms=0),dict(max_tokens=True),dict(require_usage=1),dict(max_cost=5)):
            with self.assertRaises(Block):
                write(self.client,'budget',id='writer',limits=limit)

    def test_F09_single_call_and_unknown_usage(self):
        calls=[]
        def handler(payload,context):
            calls.append(1)
            return MeteredText('本次答复',123,23)
        row=call(self.client,adapter=handler,capture=False)
        self.assertEqual((row['tokens'],row['elapsed_ms']>=0,len(calls)),(146,True,1))
        self.assertIsNone(call(self.client,adapter=lambda *a:'结果',capture=False)['tokens'])
        self.assertIsNone(call(self.client,adapter=lambda *a:MeteredText('结果',True,2),capture=False)['tokens'])
        self.assertEqual(call(self.client,adapter=local_text,capture=False)['tokens'],0)
        self.assertNotIn('本次答复',pack(self.client.request('audit')))

    def test_F10_jitter_and_clock_regression(self):
        self.candidate()
        def clock(ms):
            return patch('skillevo.evaluate.time.perf_counter_ns',side_effect=[0,1000000,2000000,2000000+ms*1000000])
        with clock(2):
            first=self.client.request('enable',self.p)
        with clock(3):
            self.assertEqual(self.client.request('enable',self.p)['digest'],first['digest'])
        with clock(100):
            self.assertEqual(self.compare()['decision'],'review')
        with clock(200000):
            self.assertEqual(self.compare()['decision'],'block')
        with clock(100),self.assertRaises(Block):
            self.client.request('enable',self.p,apply=True,digest=first['digest'])

    def test_F11_backup_and_transfer(self):
        c=self.client
        t=self.candidate()
        self.attach(t,pair(ms=9500,tokens=700))
        write(c,'budget',id='writer',limits=dict(max_tokens=2000))
        write(c,'enable',**self.p)
        path=str(self.root/'transfer.json')
        epoch=write(c,'backup',path=path)['epoch']
        other=Client(self.root/'elsewhere','甲','开发')
        write(other,'restore',path=path,latest=epoch)
        self.assertEqual(other.request('inspect',{'id':'writer'})['limits']['max_tokens'],2000)
        self.assertEqual(other.request('history',{'id':'writer'})['items'][0]['comparison']['usage']['delta']['tokens'],-300)
        with other.vault.open() as db:
            self.assertFalse(any(k.startswith('pair:') for k,_ in db.rows('meter')))
        with self.assertRaises(Block):
            write(other,'measure',id='writer',**observation(t,[pair()]))

    def test_F12_public_and_personal(self):
        board=Developer(self.root/'state')
        other=Client(self.root/'state','乙','开发')
        enroll(other)
        for user in (self.client,other):
            write(user,'consent',allow=True)
            result=call(user,payload='')
            write(user,'contribute',receipt=result['receipt'],issue='empty')
        suggestion=write(board,'propose',issue='empty')
        p=dict(issue='empty',proposal=suggestion['id'],release_allowed=True,reviewed=True,
               tests=[dict(family='正常',input='好',accepted=True),dict(family='空',input='',accepted=False)])
        t=board.request('publish',p)['test']['comparison']['ticket']
        write(board,'measure',id='public',**observation(t,[pair()]))
        q=board.request('publish',p)
        self.assertEqual(q['status'],'review')
        with self.assertRaises(Block):
            write(board,'publish',**p)
        q=write(board,'publish',**p,review_digest=q['test']['comparison']['review_digest'])
        self.assertEqual(board.request('summary')['comparison'],q['test']['comparison'])
        self.assertIsNone(self.client.request('history',dict(id='writer'))['items'][0]['comparison'])
        write(other,'rescind')
        self.assertIsNone(board.request('summary')['active'])

    def test_F13_protocol(self):
        cli=test_agent_cli.LocalProtocol()
        cli.setUp()
        self.addCleanup(cli.doCleanups)
        cli.put('register',id='writer',name='汇总',kind='agent',platform='test',access='owned',
                areas=[A],mode='review',author='初版')
        cli.put('budget',id='writer',limits=dict(max_tokens=0,require_usage=True))
        cli.put('case',id='writer',area=A,family='确认',expect={'confirm':True})
        p=dict(id='writer',previous='初版',author='新版本',base={})
        r=cli.send('upgrade',p,expect=5)
        self.assertEqual(r['status'],'blocked')
        t=r['test']['comparison']['ticket']
        cli.put('measure',id='writer',**observation(t,[pair(ms=10000,tokens=0)]))
        self.assertEqual(cli.put('upgrade',**p)['status'],'accepted')

    def test_F14_caps_and_outliers(self):
        t=self.candidate()
        self.attach(t,pair(ms=12000,tokens=1200),pair('other',ms=1000,tokens=1))
        r=self.compare()
        self.assertLess(r['usage']['delta']['tokens'],0)
        self.assertEqual(r['decision'],'review')
        self.assertEqual((r['usage']['slower'],r['usage']['larger']),(1,1))

    def test_F22_followup_records_actual_versions(self):
        c=self.client
        self.candidate()
        accepted=write(c,'enable',**self.p)
        args=dict(id='writer',version=accepted['version'],previous=self.before,authorized=True,
                  pairs=[pair(first=True,last=False)])
        with self.assertRaises(Block):
            write(c,'measure',**dict(args,previous=sha('wrong')))
        result=write(c,'measure',**args)
        self.assertEqual(result['followup']['decision'],'block')
        self.assertIn('回滚',result['advice'])
        self.assertTrue(write(c,'measure',**args)['duplicate'])
        history=c.request('history',{'id':'writer'})['items'][0]
        self.assertEqual(history['comparison']['decision'],'pass')
        self.assertEqual(history['followup'],result['followup'])
        self.assertEqual(len(c.request('diagnose',{'id':'writer'})['focus']),3)
        write(c,'pause',**self.p)
        with self.assertRaises(Block):
            write(c,'measure',**args)

    def test_F23_author_and_no_permissions(self):
        c=self.client
        case(c,input='一行',expect=dict(output='一行'))
        p=dict(id='writer',previous='v1',author='v2',base=dict(format='brief'))
        q=c.request('upgrade',p)
        r=q['test']['comparison']
        self.assertEqual(r['sources_changed'],['基础策略'])
        write(c,'configure',id='writer',mode='observe')
        with self.assertRaises(Block):
            self.attach(r['ticket'],pair())
        write(c,'configure',id='writer',mode='review')
        with self.assertRaises(Block):
            self.attach(r['ticket'],pair())

    def test_F24_minimum_and_boundary(self):
        t=self.candidate()
        r=self.attach(t,pair(ms=11999,tokens=1199))
        self.assertEqual(r['usage']['delta']['input_tokens'],199)
        self.assertEqual(self.compare()['decision'],'pass')
        p=pair(ms=1,tokens=1)
        p['before'].update(elapsed_ms=0,input_tokens=0)
        data=summarize_usage([p])
        self.assertEqual((data['larger'],data['slower']),(0,0))
        p['after'].update(elapsed_ms=1000,input_tokens=64)
        data=summarize_usage([p])
        self.assertEqual((data['larger'],data['slower']),(1,1))
