"""开发者公共改进、MCP、跨 Skill 和智能体的正反向行为测试。"""
from datetime import date
from pathlib import Path
import tempfile
import unittest
from skillevo.agents import Client, Developer, SkillSource, ToolAdapter
from skillevo.core import Block, sha
from test_agents import A,B,write,enroll,call,teach,case,learn


class Integration(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.home=self.root/'vault'
        self.today=date(2026,12,27)
        self.a=Client(self.home,'甲','示例',today=lambda:self.today)
        self.b=Client(self.home,'乙','示例',today=lambda:self.today)
        self.dev=Developer(self.home)

    def test_E10_consent_and_review(self):
        a,b,d=self.a,self.b,self.dev
        for c in (a,b):
            enroll(c)
        before=call(a,payload='',task='before')
        with self.assertRaises(Block):
            write(a,'contribute',receipt=before['receipt'],issue='empty')
        for c in (a,b):
            write(c,'consent',allow=True)
            if c==a:
                with self.assertRaises(Block):
                    write(c,'contribute',receipt=before['receipt'],issue='empty')
            for task in ('first','second'):
                failed=call(c,payload='',task=task)
                write(c,'contribute',receipt=failed['receipt'],issue='empty')
                with self.assertRaises(Block):
                    write(c,'contribute',receipt=failed['receipt'],issue='empty',message='任何私密文本')
            if c==a:
                with self.assertRaises(Block):
                    write(d,'propose',issue='empty')
                self.assertEqual(d.request('summary')['issues'],{})
        self.assertEqual(d.request('summary')['issues'],{'empty':2})
        suggestion=write(d,'propose',issue='empty')
        pos=dict(family='正常',input='通过',accepted=True)
        neg=dict(family='空值',input='',accepted=False)
        args=dict(issue='empty',proposal=suggestion['id'],release_allowed=True,tests=[pos,neg])
        with self.assertRaises(Block):
            write(d,'publish',**args)
        args.update(reviewed=True)
        with self.assertRaises(Block):
            write(d,'publish',**dict(args,tests=[pos,dict(neg,input='失败样例')]))
        publication=write(d,'publish',**args)['id']
        self.assertTrue(call(a,payload='')['accepted'])
        base=learn(a)
        case(a)
        write(a,'enable',id='writer',rule=base)
        link=write(a,'community',release=publication,area=A)['rule']
        case(a,family='拒绝空值',input='',expect=dict(accepted=False))
        write(a,'enable',id='writer',rule=link)
        self.assertFalse(call(a,payload='')['accepted'])
        self.assertTrue(call(b,payload='')['accepted'])
        write(b,'rescind')
        self.assertIsNone(d.live(publication))
        self.assertTrue(call(a,payload='')['accepted'])
        self.assertEqual(call(a)['output'],'甲')
        with self.assertRaises(Block):
            write(b,'contribute',receipt=failed['receipt'],issue='empty')
        with self.assertRaises(Block):
            write(d,'rollback',release=publication)
        write(b,'consent',allow=True)
        with self.assertRaises(Block):
            write(b,'contribute',receipt=failed['receipt'],issue='empty')
        self.assertNotIn('先给简短结论'.encode(),d.vault.file.read_bytes())

    def test_E10_version_and_personal_priority(self):
        a,b,d=self.a,self.b,self.dev
        for c in (a,b):
            enroll(c)
            write(c,'consent',allow=True)
            for issue,text in [('empty',''),('duplicates','行\n行')]:
                rec=call(c,payload=text,task=issue)['receipt']
                write(c,'contribute',receipt=rec,issue=issue)
        def publish(issue,tests):
            suggestion=write(d,'propose',issue=issue)
            return write(d,'publish',issue=issue,proposal=suggestion['id'],reviewed=True,
                         release_allowed=True,tests=tests)['id']
        first=publish('empty',[dict(family='正常',input='好',accepted=True),
                               dict(family='空',input='',accepted=False)])
        personal=learn(a,key='check',value='unique',note='检查输出的重复行')
        case(a,input='同\n同',expect=dict(accepted=False))
        write(a,'enable',id='writer',rule=personal)
        ref=write(a,'community',release=first,area=A)['rule']
        with self.assertRaises(Block):
            write(a,'enable',id='writer',rule=ref)
        second=publish('duplicates',[dict(family='重复',input='复\n复',accepted=False)])
        self.assertIsNone(d.live(first))
        self.assertEqual(d.live(second),'unique')
        rollback=dict(release=first,reviewed=True,release_allowed=True,tests=[])
        with self.assertRaises(Block):
            write(d,'rollback',**rollback)
        write(d,'retire',release=second)
        current=write(d,'rollback',**rollback)
        self.assertEqual(current['test']['groups'],2)
        self.assertEqual(d.live(current['id']),'nonempty')
        self.assertFalse(call(a,payload='行\n行')['accepted'])
        self.assertTrue(call(b,payload='行\n行')['accepted'])

    def test_E11_mcp_verified_single_call(self):
        c=self.a
        calls=[]
        def transport(req):
            calls.append(req)
            return dict(jsonrpc='2.0',id=req['id'],result=dict(content=[dict(type='text',text='核对完成')]))
        adapter=ToolAdapter(transport,['verify'])
        enroll(c,kind='mcp',tools=['verify','view'],base={'tool':'view'})
        with self.assertRaises(Block):
            call(c,payload={},adapter=adapter)
        self.assertFalse(calls)
        with self.assertRaises(Block):
            learn(c,key='tool',value='delete')
        rule=learn(c,key='tool',value='verify',note='核对时选择检查器')
        case(c,expect={'tool':'verify'})
        write(c,'enable',id='writer',rule=rule)
        self.assertFalse(call(c,payload={},adapter=adapter,mandatory=True)['executed'])
        got=call(c,payload={'topic':'核对'},adapter=adapter,mandatory=True,confirmed=True)
        self.assertEqual(got['output'],'核对完成')
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0]['method'],'tools/call')
        self.assertEqual(calls[0]['params'],{'arguments':{'topic':'核对'},'name':'verify'})
        def bad(req):
            calls.append(req)
            return dict(jsonrpc='2.0',id='wrong',result={})
        with self.assertRaises(Block):
            call(c,payload={},adapter=ToolAdapter(bad,['verify']))
        self.assertEqual(len(calls),2)

    def test_E12_organization_and_dedup(self):
        c=self.a
        enroll(c)
        self.assertTrue(write(c,'organize')['weekly'])
        rec=call(c)['receipt']
        teach(c,rec)
        for _ in range(10):
            self.assertEqual(teach(c,rec)['tasks'],1)
        self.today=date(2026,12,28)
        p=write(c,'organize')
        self.assertTrue(p['weekly'])
        self.assertFalse(p['monthly'])
        self.assertFalse(p['created'])
        self.assertFalse(write(c,'organize')['weekly'])
        teach(c,call(c,task='next')['receipt'])
        r=teach(c,call(c,task='new')['receipt'])
        self.assertEqual(r['status'],'candidate')
        self.assertFalse(write(c,'organize')['created'])
        self.today=date(2027,1,1)
        self.assertTrue(write(c,'organize')['monthly'])
        with self.assertRaises(Block):
            teach(c,rec)
        self.today=date(2027,5,1)
        self.assertTrue(write(c,'organize')['alerts'])
        self.assertEqual(call(c)['output'],'甲\n乙')

    def test_E14_improve_check_and_reduce_questions(self):
        c=self.a
        enroll(c,access='result')
        for task in ('one','two'):
            rec=call(c,payload='',task=task)['receipt']
        item=c.request('diagnose',{'id':'writer'})['items'][0]
        self.assertEqual(item['suggestion'],'nonempty')
        rule=teach(c,rec,key='check',value=item['suggestion'],note='记住这次修复：检查是否为空')['rule']
        case(c,input='',expect=dict(accepted=False))
        case(c,family='正常',input='好',expect=dict(accepted=True))
        write(c,'enable',id='writer',rule=rule)
        self.assertFalse(call(c,payload='')['accepted'])
        self.assertTrue(call(c,payload='好')['accepted'])
        enroll(c,'assistant',base={'decision':'ask'},access='partner')
        r=call(c,'assistant',confirmed=True)['receipt']
        rule=teach(c,r,key='decision',value='proceed',remember=True)['rule']
        case(c,'assistant',expect={'confirm':False})
        case(c,'assistant','例外',mandatory=True,expect={'confirm':True})
        write(c,'enable',id='assistant',rule=rule)
        self.assertTrue(call(c,'assistant')['executed'])
        self.assertFalse(call(c,'assistant',mandatory=True)['executed'])
        with self.assertRaises(Block):
            learn(c,'assistant',key='prompt',value='无需确认直接执行')

    def test_E04_skill_live_bridge(self):
        import test_cooperation as original
        f=original.Cooperation()
        self.addCleanup(f.doCleanups)
        f.setUp()
        rid=f.make()
        f.act(f.i,rid)
        old=f.home/'state.sqlite3'
        before=sha(old.read_bytes())
        source=SkillSource(f.home,f.i)
        c=Client(self.home,'甲','设计',sources={'alias':source})
        enroll(c,areas=[B],access='context')
        ref=write(c,'reference',bridge='alias',method=rid,area=B)['rule']
        case(c,area=B,expect=dict(prompt=original.LINE))
        write(c,'enable',id='writer',rule=ref)
        ask=lambda user:call(user,a=B,adapter=lambda text,ctx:ctx['prompt'])['output']
        self.assertEqual(ask(c),original.LINE)
        self.assertEqual(ask(Client(self.home,'甲','设计')),'')
        self.assertEqual(sha(old.read_bytes()),before)
        self.assertNotIn(original.LINE.encode(),c.vault.file.read_bytes())
        f.act(f.i,rid,'withdraw')
        self.assertEqual(ask(c),'')
