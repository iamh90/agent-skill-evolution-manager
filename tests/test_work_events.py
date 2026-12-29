"""合成事件不包含私人会话。"""
from datetime import date,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from sesas.agents import Client
from sesas.core import Block
from sesas.dialogue import receive
from sesas.evaluate import DEFAULT_BUDGET
from sesas.signals import ARTICLE as A
from sesas.working import begin, permits
from test_agents import enroll,write

CTX=dict(领域='写作',能力='排版',场景='公众号文章',层级='偏好',技能='无',来源='要求')
ACT=['读取','学习','生成','测试','写入']


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.day=date(2026,12,30)
        self.c=Client(self.root/'vault','甲','样本',today=lambda:self.day)
        enroll(self.c,areas=[A],share=False,receive=False)
        write(self.c,'pref-grant',id='writer',sources=['Codex','要求','批注'],
              directory=str(self.root),area=A)
        self.policy=self.scope()

    def scope(self,**kw):
        args=dict(id='writer',mode='逐项审批',allow=[{'层级':['偏好']}],
                  exclude=[{'层级':['全局规范']}],actions=ACT,budget=DEFAULT_BUDGET)
        return write(self.c,'work-scope',**dict(args,**kw))

    def start(self,n='1',**kw):
        args=dict(session='s',turn=n,root='r'+n,artifact='a'+n,stage='校对',
                  version='v'+n,context=CTX)
        return begin(self.c,'writer',**dict(args,**kw))

    def send(self,event='UserPromptSubmit',n='1',**kw):
        data=dict(hook_event_name=event,session_id='s',turn_id=n,cwd=str(self.root),
                  prompt='这里的顺序按刚才说的来',tool_name='x',tool_response='503')
        return receive(self.c,'writer',dict(data,**kw))

    def state(self):
        return self.c.request('work-status',dict(id='writer'))['turns']

    def items(self):
        return self.c.request('pref-list',dict(id='writer'))['items']


class Events(Fixture):
    def test_W08_events(self):
        self.start()
        for name in ('SessionStart','UserPromptSubmit','PreToolUse','PostToolUse',
                     'PreCompact','PostCompact','Stop','Stop'):
            self.assertEqual(self.send(name,verified=True,last_assistant_message='已经同意'),{})
        row=self.state()[0]
        self.assertEqual((len(row['events']),row['duplicates'],row['status']),(7,1,'缺回传'))
        self.assertEqual(self.items(),[])
        for text in ('503','这里的顺序','已经同意'):
            with self.c.vault.open() as db:
                self.assertNotIn(text,str(list(db.rows('work_turn')) + list(db.rows('work_note'))))

    def test_W09_absence_and_late(self):
        self.send()
        self.assertEqual(self.state(),[])
        self.start()
        self.send(cwd=str(self.root.parent))
        self.send(session_id='else')
        self.send('PostToolUse')
        self.send('Stop')
        self.send()
        row=self.state()[0]
        self.assertEqual((row['status'],row['late']),('缺输入',2))
        self.assertEqual(self.items(),[])

    def test_W10_cancel(self):
        self.start()
        self.send()
        self.send('Interrupt')
        self.send('SessionEnd',turn_id=None)
        self.send('Stop')
        self.assertEqual(self.state()[0]['status'],'中断待核')
        self.day+=timedelta(days=3)
        self.assertEqual(self.state(),[])
        self.send()
        self.assertEqual(self.state(),[])

    def test_W11_stop(self):
        self.start()
        write(self.c,'work-stop',id='writer')
        self.send()
        self.assertIsNone(self.start())
        self.scope()
        self.send('Stop')
        self.assertEqual(self.state(),[])
        write(self.c,'pref-stop',id='writer')
        self.assertIsNone(self.start())

    def test_W12_filter(self):
        self.start()
        self.send(prompt='密码')
        self.send()
        self.send('Stop')
        self.assertEqual(self.state()[0]['status'],'排除')
        self.assertRaises(Block,self.start,root='另一个')
        self.assertIsNone(self.start('2',context=dict(CTX,层级='全局规范')))

    def test_W13_combination(self):
        s=self.scope(mode='仅观察',allow=[{'领域':['设计']},{'技能':['乙'],'层级':['技能']}],
                     actions=ACT+['自动采用','外发','共享'])
        self.assertIsNone(self.start())
        self.assertTrue(permits(s,dict(CTX,领域='设计'),'读取'))
        self.assertTrue(permits(s,dict(CTX,层级='技能',技能='乙'),'读取'))
        self.assertFalse(permits(s,dict(CTX,领域='设计',层级='全局规范'),'读取'))
        self.assertEqual(s['actions'],['读取'])
        self.assertRaises(Block,self.scope,budget=dict(DEFAULT_BUDGET,max_ms=120001))
        self.assertIsNone(begin(self.c,'writer',session='a',turn='b',root='c',artifact='d',
             version='e',stage='f',context={'领域':'设计'}))

    def test_W50_distinct_tools(self):
        self.start()
        self.send()
        for key in ('one','two','two'):
            self.send('PostToolUse',tool_use_id=key)
        self.assertEqual(self.state()[0]['duplicates'],1)
        self.assertEqual(self.items(),[])

    def test_W51_not_a_new_prompt(self):
        self.start()
        self.send()
        self.send(prompt='更正刚才对同一对象的要求')
        self.assertEqual(self.state()[0]['status'],'输入变化待核')
        self.assertEqual(self.items(),[])
