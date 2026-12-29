"""本机可信接入方和合成用量。没有调用真实宿主、模型或历史。"""
import unittest

import test_delivery as delivery
import test_history_purpose as past
import test_retrospective as old
from test_agents import write
from test_work_cost import row
from test_work_events import Fixture,CTX
from sesas.agents import local_text
from sesas.core import Block,sha
from sesas.evaluate import DEFAULT_BUDGET
from sesas.signals import ARTICLE as A,EXCEPT,place
from sesas.working import comparison,report,verify


class Work(Fixture):
    prepare=delivery.Delivery.prepare
    finish=delivery.Delivery.finish
    checks=delivery.Delivery.checks

    def event(self,n='1',**kw):
        return dict(dict(cwd=str(self.root),session_id='s',turn_id=n,
                     hook_event_name='UserPromptSubmit',prompt='依照当前指定的栏位排版'),**kw)

    def task(self,n='1',ctx=CTX,**event):
        return self.c.task('writer',self.event(n,**event),root='r'+n,artifact='a'+n,
                           stage='新任务',version='v'+n,context=ctx)

    def test_X09_only_observe(self):
        self.scope(mode='仅观察')
        task=self.task()
        self.assertIsNone(task.before_use())
        task.event(self.event(hook_event_name='Stop',session_id='other'))
        self.assertEqual(self.state()[0]['status'],'进行中')
        task.event(self.event(hook_event_name='Stop'))
        stats=self.c.request('work-status',{'id':'writer'})['stats']
        self.assertEqual((stats['stopped'],stats['eligible'],stats['missing_rate']),(1,0,None))
        self.assertEqual(self.state()[0]['status'],'仅观察')
        self.assertFalse(self.items())

    def test_X10_misbound_and_off(self):
        self.assertIsNone(self.task(cwd=str(self.root.parent)))
        self.assertIsNone(self.task(hook_event_name='Stop'))
        self.assertIsNone(self.task(ctx=dict(CTX,层级='全局规范')))
        self.assertEqual(self.state(),[])
        task=self.task()
        self.assertTrue(task.before_use())
        write(self.c,'work-stop',id='writer')
        self.assertIsNone(task.before_use())
        self.assertIsNone(self.task('2'))
        task.event(self.event(hook_event_name='Stop'))
        self.assertEqual(self.state(),[])
        self.assertNotIn('当前指定',str(self.c.vault.snapshot()))

    def test_X11_followup(self):
        for n in '123':
            entry=self.finish(n)
        self.checks()
        write(self.c,'pref-decide',id='writer',rule=entry['rule'],state='采用')
        task=self.task('4')
        view=task.before_use()
        self.assertEqual(len(view['hints']),1)
        self.assertEqual(task.before_use(flags=EXCEPT)['hints'],[])
        self.assertTrue(task.before_use(mandatory=True)['confirm'])
        x='声明：数据\n后续任务'
        r=self.c.invoke('writer','r4',A,x,local_text,expected_snapshot=view['snapshot'],capture=True,link=True)
        self.assertEqual(r['output'],place(x,'notice-last'))
        p=dict(receipt=r['receipt'],before=x,after=r['output'])
        check=task.audit(**p)
        self.assertEqual((check['execution'],check['read'],check['effect']),('一致',None,None))
        self.assertFalse(task.audit(**dict(p,after=x))['verified'])
        self.assertFalse(self.task('5').audit(**p)['verified'])
        self.assertFalse(task.audit(**p,read=True,accepted=True)['recognized'])
        task.event(self.event('4',hook_event_name='Stop'))
        self.assertFalse(task.audit(**p)['verified'])

    def test_X12_recall_not_execution(self):
        for n in '123':
            entry=self.finish(n)
        self.checks()
        write(self.c,'pref-decide',id='writer',rule=entry['rule'],state='采用')
        x='声明：其他样例\n不同的任务'
        for i,output,status in (('4',x,'未执行'),('5','不同结果','不一致')):
            task=self.task(i)
            r=self.c.invoke('writer','r'+i,A,x,lambda *_:output,role='辅',capture=True,link=True)
            check=task.audit(receipt=r['receipt'],before=x,after=output,read=True,accepted=False)
            self.assertEqual((check['execution'],check['role'],check['effect']),(status,'辅',False))

    def test_X13_decisions(self):
        write(self.c,'pref-grant',id='writer',sources=['Codex','选择'],directory=str(self.root),area=A)
        self.scope()
        k,b,p=self.prepare(context=dict(CTX,来源='选择'))
        p['facts']['部件'].update(choice=True,default=False)
        b['items'].append(dict(b['items'][0],object='其他'))
        p['facts']['其他']=dict(p['facts']['部件'],default=True)
        report(self.c,k,b)
        result=verify(self.c,k,b,**p)
        self.assertEqual(result['status'],'部分待核')
        self.assertIn('rule',result['items'][0])
        self.assertEqual(result['items'][1]['status'],'待核')
        self.assertEqual(self.items()[0]['tasks'],1)

    def test_X14_superseded_route(self):
        self.scope(allow=[{'全部':True}])
        record=self.finish('1',context=dict(CTX,层级='专项规范'))
        self.assertTrue(self.c.request('work-queue',{'id':'writer'})['items'])
        self.send(prompt='撤回这个改动')
        self.assertEqual(self.c.request('work-queue',{'id':'writer'})['items'],[])
        self.assertRaises(Block,write,self.c,'work-route',id='writer',ticket=record['ticket'],state='转入候选流程')

    def test_X15_manual_edits(self):
        write(self.c,'pref-grant',id='writer',sources=['Codex','手改'],directory=str(self.root),area=A)
        self.scope()
        for i,opts in enumerate((dict(provenance='未知'),dict(generated=True),dict(saved=False),
                                  dict(default=True),dict(comparable=False),{})):
            n=str(i)
            task=self.task(n,ctx=dict(CTX,来源='手改'))
            x='声明：稿件'+n+'\n一段正文'
            y=place(x,'notice-last')
            out=self.c.invoke('writer','r'+n,A,x,local_text,capture=True,link=True)
            part=dict(object='声明块',direction='notice-last',claim='观察',state='持续采用',cause=['缺失'])
            b=dict(before=sha(x),after=sha(y),items=[part],open=False)
            fact=dict(actor='writer',version='v'+n,direction='notice-last',origin='用户',state='持续采用',
                      cause=['缺失'],conditions=True,protected=False,exceptions=EXCEPT,effective=True,
                      choice=True,default=False,comparable=True,generated=False,saved=True,provenance='用户修订记录')
            fact.update(opts)
            task.report(b)
            result=task.verify(b,receipt=out['receipt'],before=x,after=y,facts={'声明块':fact})
            self.assertEqual('rule' in result['items'][0],not opts)
        self.assertEqual(self.items()[0]['tasks'],1)
        self.assertNotIn('一段正文',str(self.c.vault.snapshot()))

    def test_X16_pause_legacy(self):
        before='声明：示例\n正文'
        after=place(before,'notice-last')
        p=dict(id='writer',author='用户',history=False,verified=True,cause='缺失',source='要求',
               before=before,after=after,text='把声明放在最后',comparable=True,artifact='本稿')
        def send():
            r=self.c.invoke('writer','历史任务',A,after,local_text,capture=True,link=True)
            return write(self.c,'pref-signal',receipt=r['receipt'],**p)
        self.scope(mode='仅观察')
        self.assertEqual(send()['status'],'off')
        write(self.c,'work-stop',id='writer')
        self.assertEqual(send()['status'],'off')
        self.assertFalse(self.items())

    def test_X17_revisit(self):
        self.finish('1')
        k,b,p=self.prepare('2',root='r1',artifact='a1',revision=2,
                direction='other',before='表格一',after='表格二')
        b['items'][0]['object']='第二项'
        p['facts']['第二项']=dict(p['facts'].pop('部件'),hint='使用常见的栏目名称')
        report(self.c,k,b)
        verify(self.c,k,b,**p)
        self.assertEqual(len(self.items()),2)
        k,b,p=self.prepare('3',root='r1',artifact='a1',revision=3,kind='改口')
        p['facts']['部件']['replaces']=True
        report(self.c,k,b)
        verify(self.c,k,b,**p)
        self.assertEqual(len(self.items()),1)
        self.assertIn('栏目',self.items()[0]['change'])

    def test_X18_no_automatic(self):
        self.scope(mode='授权自动',actions=['读取','学习','生成','测试','自动采用','写入'])
        result=self.c.request('work-check',dict(id='writer',context=CTX))
        self.assertTrue(result['approval_required'])
        self.assertFalse(result['can_auto_apply'])

    def test_X19_budget_from_scope(self):
        self.scope(budget=dict(DEFAULT_BUDGET,max_tokens=100))
        p=dict(id='writer',authorized=True,context=CTX,rows=[row(1,'native'),row(1,output_tokens=None)])
        saved=self.c.vault.snapshot()
        r=self.c.request('work-compare',p)
        self.assertEqual(r['arms']['native']['decision'],'block')
        self.assertRaises(Block,self.c.request,'work-compare',dict(p,authorized=False))
        self.assertEqual(saved,self.c.vault.snapshot())
        self.scope(mode='仅建议')
        self.assertRaises(Block,self.c.request,'work-compare',p)


class Costs(unittest.TestCase):
    def test_X20_missing_conditions(self):
        for marker in ('未知','mixed','auto',None,dict(host='x')):
            r=comparison([row(1,'native',marker),row(1,conditions=marker)])['arms']['native']
            self.assertEqual((r['pairs'],r['unpaired'],r['decision']),(0,1,'unknown'))

    def test_X21_partial_cost(self):
        for metrics,status in ((dict(input_tokens=None,output_tokens=68000),'block'),
                (dict(effect=None,elapsed_ms=200000),'block'),(dict(first_pass=False),'block'),
                (dict(missed_approval=True),'block'),(dict(wrong_recall=True),'block'),
                (dict(questions=1),'review'),(dict(elapsed_ms=1999),'same'),
                (dict(wait_ms=None,output_tokens=None),'unknown')):
            r=comparison([row(1,'legacy',first_pass=True,wrong_recall=False,questions=0),
                          row(1,**metrics)])['arms']['legacy']
            self.assertEqual(r['decision'],status)


class History(unittest.TestCase):
    setUp=old.History.setUp
    client=old.History.client
    baseline=old.History.baseline
    split=old.History.split
    bind=past.HistoryPurpose.bind

    def chain(self):
        return [old.record(1),old.record(2),old.record(2,origin='证据1')]

    def load(self,rows,purpose='补漏'):
        self.bind(purpose,rows)
        return write(self.c,'past-import',**old.P,purpose=purpose)

    def test_X22_transitive(self):
        for rows in (self.chain(),list(reversed(self.chain()))):
            self.assertEqual(self.load(rows,'长期趋势')['independent'],1)
        first=self.load(self.chain())
        self.assertEqual((first['added'],first['counts']['duplicate']),(1,2))
        self.assertEqual(self.load([old.record(3,origin='证据2')])['added'],0)
        self.assertEqual(self.load([old.record(3)])['added'],0)
        self.assertEqual(self.load([old.record(4)])['added'],1)

    def test_X23_retract(self):
        self.load(self.chain())
        self.load([old.record(3,origin='证据2',state='撤回')])
        self.assertEqual(self.load([old.record(1)],'长期趋势')['independent'],0)
        self.assertEqual(self.load([old.record(4,origin='证据1')])['added'],0)

    def test_X24_untrusted_bridge(self):
        rows=self.chain()
        rows[-1]['reliable']=False
        self.assertEqual(self.load(rows)['added'],2)
