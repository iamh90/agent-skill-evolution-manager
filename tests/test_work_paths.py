"""X 组。模拟调用方，只写临时用户、项目和脱敏规范。"""
from datetime import timedelta

from test_work_events import Fixture,CTX,ACT
from test_agents import write,enroll,case
from sesas.agents import local_text
from sesas.core import Block,sha
from sesas.dialogue import receive
from sesas.working import begin,report,verify
from sesas.signals import ARTICLE as A,EXCEPT,place
from sesas.standards import Library,Source
from sesas.evaluate import DEFAULT_BUDGET


class Paths(Fixture):
    def setUp(self):
        super().setUp()
        self.scope(allow=[{'全部':True}],exclude=[])
        self.file=self.root/'约定.md'
        self.c.standards=Library('甲','样本',{'项目':Source(self.file,'project','*',True),
                      '专项':Source(self.root/'专项.md','topic',A['scene'],True)})

    def issue(self,n='1',level='项目规范',actor='writer',skill='无',steps=None,**more):
        task='任务'+n
        ctx=dict(CTX,层级=level,技能=skill)
        key=begin(self.c,actor,session='s',turn=n,root=task,artifact='稿件'+n,stage='试稿',
                  context=ctx,version='v'+n)
        self.assertTrue(key)
        event=dict(cwd=str(self.root),session_id='s',turn_id=n)
        receive(self.c,actor,dict(event,hook_event_name='UserPromptSubmit',prompt='照所选区域改一下'))
        before='声明：样例'+n+'\n正文' if not steps else '甲'+n+'\n甲'+n+'\n乙'
        after=place(before,'notice-last') if not steps else '甲'+n+'\n乙'
        out=self.c.invoke(actor,task,A,after,local_text,current=True,capture=True,link=True)
        part=dict(object='稿件',direction='notice-last' if not steps else 'workflow',
                  claim='明说',state='明确要求',cause=['缺失'])
        b=dict(before=sha(before),after=sha(after),items=[part],open=False)
        proof=dict(actor=actor,version='v'+n,direction=part['direction'],origin='用户',
                   state=part['state'],cause=['缺失'],conditions=True,protected=False,
                   exceptions=EXCEPT,effective=True,steps=steps,required=False,external=False,
                   duplicates_safe=True)
        proof.update(more)
        report(self.c,key,b)
        r=verify(self.c,key,b,receipt=out['receipt'],version='v'+n,before=before,after=after,
                 facts={'稿件':proof})
        receive(self.c,actor,dict(event,hook_event_name='Stop'))
        return r['items'][0]

    def queue(self,i='writer'):
        return self.c.request('work-queue',dict(id=i))['items']

    def route(self,r,state='转入候选流程',i='writer'):
        return write(self.c,'work-route',id=i,ticket=r['ticket'],state=state)

    def checks(self,actor='writer',flow=False):
        before='红\n红\n蓝' if flow else '声明：保留题\n独立内容'
        after='红\n蓝' if flow else '独立内容\n声明：保留题'
        case(self.c,i=actor,area=A,family='新稿',input=before,expect=dict(output=after))
        case(self.c,i=actor,area=A,family='不变',input=before,flags=EXCEPT,expect=dict(output=before))

    def test_X01_project_scope(self):
        p=dict(context=CTX,id='writer')
        for project,permit in [('样本',True),('无关',False)]:
            self.scope(allow=[{'项目':[project],'智能体':['writer'],'层级':['偏好']}])
            self.assertEqual(self.c.request('work-check',p)['matched'],permit)
        self.scope(allow=[{'全部':True}],exclude=[{'项目':['样本']}])
        self.assertFalse(self.c.request('work-check',p)['matched'])
        self.assertIsNone(self.start())

    def test_X02_manual_approval(self):
        item=self.issue()
        preview=self.c.request('work-route',dict(id='writer',ticket=item['ticket'],state='转入候选流程'))
        self.assertEqual(preview['tasks'],1)
        self.assertFalse(self.items())
        self.assertEqual(self.route(item,'暂缓')['state'],'暂缓')
        self.assertEqual(self.queue()[0]['state'],'暂缓')
        self.route(item,'拒绝')
        self.assertEqual(self.route(item)['votes'],0)
        self.assertEqual(self.queue(),[])
        self.assertFalse(self.file.exists())

    def test_X03_standard_adopt(self):
        for n in '123':
            item=self.issue(n)
            result=self.route(item)
            self.assertEqual(result['tasks'],int(n))
        self.assertFalse(self.file.exists())
        rid=result['rule']
        self.checks()
        self.assertRaises(Block,write,self.c,'enable',id='writer',rule=rid)
        self.assertRaises(Block,write,self.c,'norm-adopt',id='writer',rule=rid,file='专项')
        adopted=write(self.c,'norm-adopt',id='writer',rule=rid,file='项目')
        self.assertTrue(self.file.is_file())
        x='声明：另一份\n正文'
        self.assertEqual(self.c.invoke('writer','后续',A,x,local_text)['output'],place(x,'notice-last'))
        write(self.c,'norm-undo',id='writer',change=adopted['change'])
        self.assertEqual(self.c.invoke('writer','再检查',A,x,local_text)['output'],x)

    def test_X04_global_and_actor(self):
        self.assertEqual(self.route(self.issue(level='全局规范'))['status'],'仅建议')
        self.assertRaises(Block,self.route,self.issue('2','技能',skill='other'))
        self.assertFalse(self.items())
        self.assertFalse(self.file.exists())

    def test_X05_flow(self):
        for n in '123':
            r=self.route(self.issue(n,'工作流程',steps=['dedupe']))
        self.checks(flow=True)
        write(self.c,'pref-decide',id='writer',rule=r['rule'],state='采用')
        self.assertEqual(self.c.invoke('writer','新请求',A,'一\n一\n二',local_text)['output'],'一\n二')
        self.assertEqual(self.c.invoke('writer','保留',A,'一\n一\n二',local_text,
                         flags=['保留明细'])['output'],'一\n一\n二')

    def test_X06_flow_no_guess(self):
        for i,opts in enumerate((dict(duplicates_safe=False),dict(external=True),
                                 dict(required=True),dict(steps=['sort']))):
            item=self.issue(str(i),'工作流程',**dict({'steps':['dedupe']},**opts))
            self.assertEqual(item['status'],'待核')
        self.assertFalse(self.queue())

    def test_X07_skill(self):
        target='排版'
        enroll(self.c,i=target,kind='skill',areas=[A],share=False,receive=False)
        write(self.c,'pref-grant',id=target,directory=str(self.root),area=A,sources=['Codex','要求'])
        write(self.c,'work-scope',id=target,allow=[{'技能':[target]}],exclude=[],mode='逐项审批',
              actions=ACT,budget=DEFAULT_BUDGET)
        for n in '123':
            work=self.issue(n,'技能',actor=target,skill=target)
            self.assertRaises(Block,self.route,work)
            r=self.route(work,i=target)
        self.checks(actor=target)
        write(self.c,'pref-decide',id=target,rule=r['rule'],state='采用')
        x='声明：测试\n正文'
        self.assertEqual(self.c.invoke(target,'甲',A,x,local_text)['output'],place(x,'notice-last'))
        self.assertEqual(self.c.invoke('writer','甲',A,x,local_text)['output'],x)

    def test_X08_pause_and_expire(self):
        r=self.issue()
        self.day+=timedelta(days=3)
        self.assertFalse(self.queue())
        self.assertRaises(Block,self.route,r)
        r=self.issue('2')
        write(self.c,'work-stop',id='writer')
        self.assertRaises(Block,self.route,r)
        self.assertFalse(self.queue())
        with self.c.vault.open() as db:
            self.assertFalse(list(db.rows('work_route')))
