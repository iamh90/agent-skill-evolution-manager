from test_release import Managed
from skillevo.cli import *

class Signals(Managed):
    def setUp(self):
        super().setUp()
        self.s=self.db
        self.i=self.bind()
        self.note=dict(kind='经验',source='一次反馈',causes=['缺失'],stage='验证有效',scene='工作台',text='修改后复核',
                       reason='避免遗漏',exception='静态稿',counterexample='有误差',verify='比对原稿')

    def test_C103_no_backfill_from_observe(self):
        policy(self.s,[self.i],'observe','off',True)
        feedback(self.s,self.i,'abc','correction','不应保留的手工原话')
        self.assertNotIn('手工原话',''.join(self.s.db.iterdump()))
        with self.assertRaises(Block):
            xp.record(self.s,self.i,self.note)
        policy(self.s,[self.i],'auto','off',True)
        self.assertFalse(learn(self.s))
        self.assertFalse(selected(self.s,self.i,True))

    def test_C104_root_feedback(self):
        for task in ('主线','分支','分支二','重试'):
            feedback(self.s,self.i,task,'success','输出前自检',origin='同一工作')
        self.assertFalse(learn(self.s))
        for task in ('第二份','第三份'):
            feedback(self.s,self.i,task,'success','输出前自检')
        self.assertEqual(len(learn(self.s)[0]['evidence']),3)

    def test_C105_synonymous_events(self):
        for n,t in enumerate(['核对原文','核对 原文。','核对原文！']):
            feedback(self.s,self.i,str(n),'success',t)
        item=learn(self.s)[0]
        self.assertEqual(item['kind'],'效果线索')
        self.assertEqual(len(item['evidence']),3)
        self.assertFalse(learn(self.s))

    def test_C106_explicit_after_observation(self):
        for n in range(3):
            feedback(self.s,self.i,str(n),'success','格式完整')
        old=learn(self.s)[0]
        feedback(self.s,self.i,'user','correction','格式完整',remember=True)
        new=learn(self.s)[0]
        self.assertEqual(new['revision'],2)
        self.assertEqual(new['kind'],'待审核纠正')
        self.assertEqual(new['previous'],old['id'])
        self.assertEqual(self.s.one('select state from rules where id=?',old['id'])['state'],'superseded')
        self.assertFalse(learn(self.s))
        with self.assertRaises(Block):
            decision(self.s,old['id'],'selected')

    def test_C107_misattribution(self):
        for reason in ('未执行','冲突','环境','实现偏差','验收遗漏','需求误读','设计取舍','待核'):
            result=feedback(self.s,self.i,reason,'correction','重复执行旧规则',cause=reason)
            self.assertIn(xp.ROUTE[reason],result['next'])
        self.assertFalse(learn(self.s))
        self.assertNotIn('重复执行旧规则',''.join(self.s.db.iterdump()))
        feedback(self.s,self.i,'ok','correction','补充条件',cause='缺失',remember=True)
        self.assertEqual(len(learn(self.s)),1)

    def test_C108_pass_is_not_user_preference(self):
        for stage in xp.STAGES[:-1]:
            feedback(self.s,self.i,stage,'correction','短文优先',stage=stage)
        self.assertFalse(learn(self.s))
        feedback(self.s,self.i,'choice','correction','短文优先',stage='用户认可',remember=True)
        self.assertEqual(len(learn(self.s)),1)
        self.assertFalse(xp.lookup(self.s,self.i,'工作台'))

    def test_C109_dont_ignore_extra_constraint(self):
        rid=xp.record(self.s,self.i,self.note)['id']
        for field in ('exception','counterexample','verify','reason'):
            repeat=xp.record(self.s,self.i,dict(self.note,source='补充',**{field:'有新条件'}))
            self.assertIn('合并',repeat['state'])
            self.assertEqual(repeat['id'],rid)
        self.assertEqual(xp.lookup(self.s,self.i,'工作台')[0]['evidence'],1)

    def test_C110_ambiguous_late_same_turn(self):
        item=dict(session_id='A',turn_id='B',hook_event_name='UserPromptSubmit')
        capture(self.home,dict(item,prompt='$demo 记住：靠左'))
        drain(self.s)
        old=learn(self.s)[0]
        capture(self.home,dict(item,prompt='$demo 记住：靠右'))
        drain(self.s)
        self.assertFalse(learn(self.s))
        self.assertFalse(selected(self.s,self.i,True))
        with self.assertRaises(Block):
            decision(self.s,old['id'],'selected')
        self.assertEqual(self.s.sql("select count(*) from events where kind='unknown'").fetchone()[0],1)

    def test_C111_same_evidence_rewording(self):
        feedback(self.s,self.i,'abc','correction','认真复核',remember=True)
        old=learn(self.s)[0]
        decision(self.s,old['id'],'rejected')
        feedback(self.s,self.i,'abc','correction','认真 复核。',remember=True)
        self.assertFalse(learn(self.s))
        feedback(self.s,self.i,'def','correction','认真 复核。',remember=True)
        self.assertEqual(learn(self.s)[0]['revision'],2)

    def test_C112_same_selector_conflicting_values(self):
        for text in ('short=yes','short=no'):
            feedback(self.s,self.i,'one','correction',text,remember=True)
        for r in learn(self.s):
            decision(self.s,r['id'],'selected')
        self.assertEqual(batch(self.s,[self.i])[0]['status'],'blocked')
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)

    def test_C113_prevent_scope_leak(self):
        b=self.bind(self.live.with_name('b'))
        policy(self.s,[b],'observe','off',True)
        with self.assertRaises(Block):
            feedback(self.s,self.i,'trial','correction','写通用总结','category',[self.i,b])
        self.assertFalse(learn(self.s))

    def test_C114_changed_exception_cannot_silently_replace(self):
        initial=xp.record(self.s,self.i,self.note)
        updated=dict(self.note,action='修订',previous=initial['id'],source='修订',text='改后核实')
        with self.assertRaises(Block):
            xp.record(self.s,self.i,dict(updated,exception='取消静态稿例外'))
        with self.assertRaises(Block):
            xp.record(self.s,self.i,dict(updated,counterexample='不再有误差'))
        self.assertEqual(xp.lookup(self.s,self.i,'工作台')[0]['value'],self.note['text'])

    def test_C115_observe_sibling_disables_pending(self):
        b=self.bind(self.live.with_name('b'))
        feedback(self.s,self.i,'t','correction','先复核','category',[self.i,b],remember=True)
        policy(self.s,[b],'observe','off',True)
        self.assertFalse(learn(self.s))
        policy(self.s,[b],'review','off',True)
        self.assertFalse(learn(self.s))
        feedback(self.s,self.i,'fresh','correction','先复核','category',[self.i,b],remember=True)
        r=learn(self.s)[0]
        policy(self.s,[b],'observe','off',True)
        with self.assertRaises(Block):
            decision(self.s,r['id'],'selected')

    def test_C116_task_cannot_impersonate_evidence(self):
        for v in ({'task':1},['x'],True,'  ','x'*1024):
            with self.subTest(v=type(v)),self.assertRaises(Block):
                feedback(self.s,self.i,v,'correction','测试规则')
        self.assertFalse(learn(self.s))
