"""实际调用开发者接口，使用虚构的授权主体与离线智能体。"""
from datetime import date
import json
import tempfile
import unittest
from pathlib import Path
from skillevo.core import Block, sha
from skillevo.agents import Client, Developer, ToolAdapter, local_text

A=dict(domain='开发',ability='检查',scene='交付')
B=dict(domain='设计',ability='动效',scene='交互')


def write(c,action,**p):
    q=c.request(action,p)
    return c.request(action,p,apply=True,digest=q['digest'])


def enroll(c,i='writer',**kw):
    data=dict(id=i,name=i,kind='agent',platform='one',access='owned',mode='review',
              areas=[A],base={},author='v1',share=True,receive=True,confirm=False)
    data.update(kw)
    return write(c,'register',**data)


def call(c,i='writer',task='task1',a=A,**kw):
    args=dict(payload='甲\n乙',adapter=local_text,capture=True)
    args.update(kw)
    return c.invoke(i,task,a,**args)


def teach(c,receipt,**kw):
    data=dict(receipts=[receipt],step=A['ability'],key='format',value='brief',
              note='先给简短结论',cause='缺失',stage='用户认可')
    data.update(kw)
    return write(c,'feedback',**data)


def case(c,i='writer',family='摘要',expect=None,**kw):
    p=dict(id=i,family=family,area=A,input='甲\n乙',expect=expect or dict(output='甲'))
    p.update(kw)
    return write(c,'case',**p)


def learn(c,i='writer',**kw):
    return teach(c,call(c,i)['receipt'],remember=True,**kw)['rule']


class Agents(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name).resolve()
        self.home=self.root/'agents'
        self.today=date(2026,12,27)
        self.a=self.client('甲')
        self.b=self.client('乙')
        self.i='writer'

    def client(self,user):
        return Client(self.home,user,'甲项目',today=lambda:self.today)

    def test_E01_users_and_effect(self):
        a,b=self.a,self.b
        for c in (a,b):
            enroll(c)
        r=learn(a,strength='轻微',alternatives=['list'])
        self.assertEqual(call(a)['output'],'甲\n乙')
        self.assertEqual(b.request('inspect',{'id':self.i})['rules'],[])
        case(a)
        self.assertTrue(write(a,'enable',id=self.i,rule=r)['test']['passed'])
        self.assertEqual(call(a)['output'],'甲')
        self.assertEqual(call(b)['output'],'甲\n乙')
        self.assertEqual(Client(self.home,'甲','乙项目').request('list')['items'],[])
        self.assertNotIn('甲\\n乙',json.dumps(a.request('audit'),ensure_ascii=False))

    def test_E02_filter_task_and_intent(self):
        a=self.a
        enroll(a)
        rec=call(a)['receipt']
        for note in ('这次把标题缩小一点','只改这一版','这个页面先这样，其他页保持原样','就选方案 A','随便试试'):
            self.assertEqual(teach(a,rec,note=note,remember=True)['status'],'ignored')
        self.assertEqual(teach(a,rec,cause='未执行')['status'],'redirected')
        self.assertEqual(teach(a,rec,stage='验证有效')['status'],'unconfirmed')
        for _ in range(10):
            self.assertEqual(teach(a,rec)['tasks'],1)
        self.assertEqual(teach(a,call(a,task='two')['receipt'])['status'],'pending')
        self.assertEqual(teach(a,call(a,task='three')['receipt'])['status'],'candidate')
        self.assertEqual(len(a.request('inspect',{'id':self.i})['rules']),1)
        self.assertEqual(call(a)['output'],'甲\n乙')

    def test_E03_merge_twice_and_stop(self):
        a=self.a
        enroll(a)
        r=learn(a)
        case(a)
        write(a,'enable',id=self.i,rule=r)
        for n,k in enumerate(('nonempty','unique'),1):
            after=write(a,'upgrade',id=self.i,previous='v'+str(n),author='v'+str(n+1),base={'check':k})
            self.assertEqual(call(a)['output'],'甲')
        with self.assertRaises(Block):
            write(a,'upgrade',id=self.i,previous='v3',author='v4',base={'format':'list'})
        self.assertEqual(call(a)['version'],after['version'])

    def test_E04_team(self):
        a=self.a
        for i,k in [('A','agent'),('B','skill'),('C','mcp'),('D','agent')]:
            enroll(a,i,kind=k,areas=[A] if i!='D' else [B])
        def lesson(receipts,**kw):
            return teach(a,None,receipts=receipts,key='workflow',value=['sort'],scope='domain',
                         generalizable=True,**kw)
        x=call(a,'A')['receipt']
        y=call(a,'B')['receipt']
        self.assertEqual(lesson([x,y])['status'],'ambiguous')
        z=call(a,'D',a=B)['receipt']
        self.assertEqual(lesson([z])['status'],'ambiguous')
        for k in range(5):
            rec=call(a,'A',task=str(k))['receipt']
            self.assertEqual(lesson([rec])['status'],'pending')
        v=lesson([call(a,'B',task='more')['receipt']])
        self.assertEqual(v['sources'],2)
        self.assertEqual(v['status'],'candidate')
        self.assertEqual(a.request('inspect',dict(id='D'))['rules'],[])
        enroll(a,'later')
        for i in ('C','later'):
            case(a,i,input='甲\n乙',expect=dict(output='乙\n甲'))
            write(a,'enable',id=i,rule=v['rule'])
            self.assertEqual(call(a,i,payload='甲\n乙')['output'],'乙\n甲')
        write(a,'withdraw',id='C',rule=v['rule'])
        self.assertEqual(call(a,'C',payload='甲\n乙')['output'],'甲\n乙')
        self.assertEqual(call(a,'later',payload='甲\n乙')['output'],'乙\n甲')

    def test_E05_single_capability_regression(self):
        a=self.a
        enroll(a)
        r=learn(a)
        case(a)
        case(a,family='保留明细',input='一\n二',expect=dict(output='一\n二'))
        p={'id':self.i,'rule':r}
        q=a.request('enable',p)
        self.assertEqual(q['status'],'blocked')
        self.assertEqual(q['test']['failures'],['保留明细/output'])
        with self.assertRaises(Block):
            a.request('enable',p,apply=True,digest=q['digest'])
        self.assertEqual(call(a)['output'],'甲\n乙')

    def test_E06_independent(self):
        a=self.a
        enroll(a)
        r=learn(a)
        case(a)
        p={'id':self.i,'rule':r}
        q=a.request('enable',p)
        values=list(a.batch([dict(action='plan',payload=dict(id='missing',area=A)),
                dict(action='enable',payload=p,apply=True,digest=q['digest'])]))
        self.assertEqual(values[0]['status'],'blocked')
        self.assertTrue(values[1]['test']['passed'])
        self.assertEqual(call(a)['output'],'甲')

    def test_E07_migration_and_exceptions(self):
        a=self.a
        enroll(a)
        r=learn(a,**{'except':['详单']})
        case(a)
        case(a,family='例外',flags=['详单'],expect=dict(output='甲\n乙'))
        write(a,'enable',id=self.i,rule=r)
        dest=str(self.root/'copy.json')
        latest=write(a,'backup',path=dest)['epoch']
        other=Client(self.root/'new','甲','甲项目')
        write(other,'restore',path=dest,latest=latest)
        with self.assertRaises(Block):
            call(other)
        enroll(other,'new',platform='two')
        case(other,'new')
        write(other,'inherit',id='new',rule=r,**{'from':self.i})
        self.assertEqual(call(other,'new')['output'],'甲')
        self.assertEqual(call(other,'new',flags=['详单'])['output'],'甲\n乙')
        self.assertFalse(other.request('list')['items'][1]['enabled'])

    def test_E08_limited_third_party(self):
        c=self.a
        got=[]
        def remote(text,ctx):
            got.append(ctx)
            return text
        for kind in ('context','result'):
            enroll(c,kind,access=kind,base={'prompt':'仅使用摘要'} if kind=='context' else {})
            receipt=call(c,kind,adapter=remote)['receipt']
            with self.assertRaises(Block):
                teach(c,receipt,remember=True)
        self.assertEqual(got,[dict(prompt='仅使用摘要'),{}])
        enroll(c,'closed',access='closed',mode='off',share=False,receive=False)
        with self.assertRaises(Block):
            call(c,'closed',adapter=remote)
        self.assertEqual(len(got),2)
        self.assertFalse(call(c,'result',adapter=remote,mandatory=True)['executed'])

    def test_E09_restore_revocation(self):
        a=self.a
        enroll(a)
        r=learn(a)
        c=case(a)
        v=write(a,'enable',id=self.i,rule=r)['version']
        write(a,'pause',id=self.i,rule=r)
        self.assertEqual(call(a)['output'],'甲\n乙')
        write(a,'rollback',id=self.i,to=v)
        self.assertEqual(call(a)['output'],'甲')
        write(a,'revoke',rule=r,reason='误读更正')
        self.assertEqual(call(a)['output'],'甲\n乙')
        write(a,'retire',id=self.i,case=c['case'],reason='用户已明确更正')
        case(a,family='更正',expect=dict(output='甲\n乙'))
        write(a,'rollback',id=self.i,to=v)
        self.assertEqual(call(a)['output'],'甲\n乙')
        with self.assertRaises(Block):
            learn(a)
        self.assertTrue(a.request('audit')['items'])
