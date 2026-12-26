from test_release import Managed
from skillevo.host import *
from skillevo.restore import *
from skillevo.archive import export,restore

class Boundaries(Managed):
    def test_B21_auto_learning(self):
        s,i=self.db,self.bind()
        policy(s,[i],'auto','off',True)
        for n in range(3):
            feedback(s,i,str(n),'success','trial=yes')
        learn(s)
        self.assertFalse(selected(s,i,True))
        for n in range(5):
            for task in range(3):
                feedback(s,i,task,'correction',f'item{n}=yes',stage='用户认可')
            case_add(s,i,dict(family=str(n),kind='option',split='holdout',key='item'+str(n),expected='yes'))
        self.assertEqual(worker(s)[0]['status'],'active')
        self.assertEqual(len(release(s,i)['R']),5)
        self.assertNotIn(b'trial=',(self.live/'SKILL.md').read_bytes())
        self.assertEqual(worker(s)[0]['status'],'no_change')
    def test_B22_no_copy(self):
        s,i=self.db,self.bind()
        feedback(s,i,'x','correction','只用简表',remember=True)
        r=learn(s)[0]
        decision(s,r['id'],'selected')
        publish(s,[self.ready(i,[r])])
        item=dict(kind='经验',stage='验证有效',scene='表格',source='测试',causes=['缺失'],text='只用简表',
                  reason='短',exception='长表',counterexample='明细',verify='检查列')
        rid=xp.record(s,i,item)['id']
        xp.record(s,i,dict(previous=rid,action='遗忘',source='明确'))
        dest=self.root/'blocked.zip'
        with self.assertRaises(Block):
            export(s,dest)
        self.assertFalse(dest.exists())
        self.assertFalse(xp.lookup(s,i,'表格'))
    def test_A03_bind(self):
        s=self.db
        i=adopt(s,self.live,apply=True,confirm=adopt(s,self.live)['digest'])['id']
        args=s,i,str(self.repo),self.first
        digest=bind_source(*args)['digest']
        with self.assertRaises(Block):
            bind_source(*args,apply=True,seal='old')
        bind_source(*args,apply=True,seal=digest)
        self.assertEqual(release(s,i)['commit'],self.first)
        self.assertEqual(instance(s,i)['updating'],'off')
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)
        with self.assertRaises(Block):
            bind_source(*args)
        policy(s,[i],update='review',apply=True)
        self.commit(self.body+b'update\n')
        publish(s,[self.ready(i)])
        self.assertIn(b'update',(self.live/'SKILL.md').read_bytes())
    def test_A26_synthetic_only(self):
        s=self.db
        a=self.bind()
        b=self.bind(self.live.with_name('b'))
        e=dict(session_id='x',hook_event_name='UserPromptSubmit')
        for n,text in enumerate(['$demo 记住：默认中文','$other','$demo $other','请自动演示']):
            capture(self.home,dict(e,turn_id=n+1,prompt=text))
            capture(self.home,dict(e,turn_id=n+1,hook_event_name='Stop'))
        capture(self.home,dict(e,turn_id='tool',hook_event_name='PostToolUse',tool_name='Read',tool_input='SKILL.md'))
        capture(self.home,dict(e,turn_id='fail',hook_event_name='PostToolUse',tool_name='fetch',tool_response='503'))
        drain(s)
        self.assertTrue(all(r['i'] is None for r in s.sql('select * from events')))
        self.assertFalse(learn(s))
        self.assertEqual(feedback(s,b,'t','correction','默认中文',remember=True)['status'],'recorded')
        self.assertEqual(learn(s)[0]['targets'],[b])
    def test_B16_project_paths(self):
        s=self.db
        with self.assertRaises(Block):
            adopt(s,self.live,project=str(self.repo))
        a=self.bind(project=str(self.live))
        b=self.bind(self.live.with_name('b'),str(self.live.with_name('b')))
        capture(self.home,dict(session_id='x',turn_id='one',cwd=str(self.live),hook_event_name='UserPromptSubmit',prompt='$demo 记住：仅甲采用'))
        drain(s)
        self.assertEqual(learn(s)[0]['targets'],[a])
        self.assertFalse(selected(s,b))
    def test_B17_revision(self):
        s=self.db
        i=self.bind()
        md=self.root/'rules.md'
        md.write_text('独立一行\n',encoding='utf8')
        data=dict(kind='经验',scene='切换',source='确认',stage='验证有效',causes=['缺失'],path=str(md),line=1)
        rid=xp.record(s,i,data)['id']
        md.write_text('标题\n独立一行\n',encoding='utf8')
        self.assertEqual(xp.record(s,i,dict(data,line=2))['id'],rid)
        self.assertEqual(xp.lookup(s,i,'切换')[0]['value'],'独立一行')
        policy(s,[i],'off','off',True)
        xp.record(s,i,dict(action='误读更正',source='更正',previous=rid))
        self.assertFalse(xp.lookup(s,i,'切换'))
    def test_B18_transfer(self):
        s=self.db
        a,b=self.bind(),self.bind(self.live.with_name('b'))
        feedback(s,a,'same','correction','按步骤核对','category',[a,b],remember=True)
        r=learn(s)[0]
        decision(s,r['id'],'selected')
        p=[self.ready(i,selected(s,i)) for i in (a,b)]
        publish(s,p)
        old=instance(s,b)['active']
        decision(s,r['id'],'revoked')
        p=[self.ready(i,selected(s,i)) for i in (a,b)]
        publish(s,p)
        publish(s,rollback={b:old})
        for i in (a,b):
            self.assertFalse(release(s,i)['R'])
    def test_B19_restore_guard(self):
        s=self.db
        i=self.bind()
        f=self.root/'copy.zip'
        q=export(s,f)
        h=self.root/'new'
        with self.assertRaises(Block):
            restore(h,f,True,q['digest'])
        restore(h,f,True,q['digest'],latest=q['epoch'])
        with contextlib.closing(Store(h)) as other:
            with self.assertRaises(Block):
                writable(other,self.live)
            self.assertEqual(instance(other,i)['learn'],'off')
            self.assertEqual(instance(other,i)['updating'],'off')
    def test_B20_migration_history(self):
        s=self.db
        i=self.bind()
        item=dict(kind='经验',stage='验证有效',scene='恢复',source='测试',causes=['缺失'],text='保留旧版本',
                  reason='可恢复',exception='无旧版',counterexample='首次运行',verify='核对摘要')
        rid=xp.record(s,i,item)['id']
        old=instance(s,i)['active']
        self.commit(self.body+b'next\n')
        publish(s,[self.ready(i)])
        publish(s,rollback={i:old})
        self.assertEqual(xp.lookup(s,i,'恢复')[0]['id'],rid)
        dest=self.root/'relocated'
        shutil.copytree(self.live,dest)
        rebind(s,i,dest,True,rebind(s,i,dest)['digest'])
        self.assertEqual(xp.lookup(s,i,'恢复')[0]['id'],rid)
