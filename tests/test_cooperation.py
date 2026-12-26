"""使用合成的多技能协作和隔离仓库验收，不读取真实会话。"""
from test_release import Managed
from skillevo.cli import *
from skillevo.archive import epoch
from unittest.mock import patch
from datetime import date
import io

MOTION=dict(domain='设计',ability='动效',scene='交互')
DEV=dict(domain='开发',ability='测试',scene='回归')
LINE='duration=short'
MON=date(2026,12,28)

def step(i,what='动效',role='主',proof='执行'):
    return dict(id=i,step=what,role=role,proof=proof)

class Cooperation(Managed):
    def setUp(self):
        super().setUp()
        self.s=self.db
        self.i=self.bind()

    def add(self,name='motion',project='',learn='review',body=None):
        folder=self.live.with_name(name)
        folder.mkdir(exist_ok=True)
        data=body or self.body.replace(b'name: demo',('name: '+name).encode()).replace(b'description: test',b'description: animation backend')
        (folder/'SKILL.md').write_bytes(data)
        plan=adopt(self.s,folder,project=project)
        ident=adopt(self.s,folder,project=project,apply=True,confirm=plan['digest'])['id']
        policy(self.s,[ident],learn,'off',True)
        return ident

    def allow(self,i,*areas,share=True):
        setting=dict(areas=list(areas or [MOTION]),share=share)
        p=co.profile(self.s,i,setting)
        return co.profile(self.s,i,setting,True,p['digest'])

    def send(self,i,task,**args):
        data=dict(step='动效',steps=[step(i)],scope='domain',task=task,text=LINE,
                  stage='用户认可',generalizable=True,area=MOTION)
        return co.submit(self.s,dict(data,**args))

    def make(self,i=None,**kw):
        i=i or self.i
        self.allow(i)
        self.send(i,'explicit',remember=True,**kw)
        return learn(self.s)[0]['id']

    def act(self,i,rid,op='enable'):
        result=co.link(self.s,i,rid,op)
        return co.link(self.s,i,rid,op,True,result['digest'])

    def mark(self,task,**kw):
        return feedback(self.s,self.i,task,'correction',LINE,**dict(dict(stage='用户认可'),**kw))

    def test_D01_temporary_through_publication(self):
        self.allow(self.i)
        for n,line in enumerate(('这次把标题缩小一点','只改这一版','这个页面先这样，其他页保持原样','先试试弹簧',
                                '先看一下效果再决定','当前页改成慢速','临时调高亮度','我想尝试另一套方案','不要记住这个修改',
                                '标题大一点','这个太丑了','选 A','用方案 B 试一下','感觉不太对','能试试淡入吗？',
                                '这个动效太快了','还是选 A 吧','切回 A 看一下','这一个界面先按这个来，别的都别动')):
            for j in range(6):
                result=self.send(self.i,n*10+j,text=line)
                self.assertIn(result['status'],('temporary','待确认'),line)
        self.assertFalse(self.s.sql('select 1 from events').fetchone())
        for d in (MON,date(2027,1,4),date(2027,2,1)):
            self.assertFalse(co.organize(self.s,d)['items'])
        self.assertFalse(learn(self.s))
        self.assertFalse(selected(self.s,self.i,True))
        self.assertFalse(co.options(self.s,self.i))
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)

    def test_D02_correction_vs_explicit(self):
        for n in range(6):
            self.mark(n,stage=None)
        self.assertFalse(learn(self.s))
        for n,prefix in enumerate(('记录这次改动：先做回归测试再发布','记住这次修复：先核对来源再修改')):
            r=feedback(self.s,self.i,n,'correction',prefix)
            self.assertTrue(r['remember'])
        rules=learn(self.s)
        self.assertEqual(len(rules),2)
        self.assertEqual({r['text'] for r in rules},{'先做回归测试再发布','先核对来源再修改'})
        self.assertTrue(all(r['scope']=='skill' and r['targets']==[self.i] for r in rules))
        self.assertFalse(release(self.s,self.i)['R'])
        policy(self.s,[self.i],'auto','off',True)
        q=stage(self.s,self.i,rules,update=False)
        self.assertIn('明确记录的经验仍须人工审阅',evaluate(self.s,q['proposal'])['reasons'])
        with self.assertRaises(Block):
            auto(self.s,q['proposal'])

    def test_D03_single_threshold_and_root(self):
        for n in range(10):
            self.mark(n,origin='root')
        self.assertFalse(learn(self.s))
        self.mark('other')
        self.assertFalse(learn(self.s))
        self.mark('third')
        rule=learn(self.s)[0]
        self.assertEqual((rule['verified'],len(rule['evidence'])),(3,3))
        self.assertFalse(learn(self.s))
        self.assertFalse(case_rows(self.s,self.i))
        self.assertFalse(release(self.s,self.i)['R'])

    def test_D04_volume_and_weekly(self):
        with patch('skillevo.learning.learn',wraps=learn) as fn:
            self.assertEqual(co.organize(self.s,MON)['mode'],'每周整理')
            self.assertFalse(co.organize(self.s,MON)['items'])
            for n in (1,2):
                self.mark(n)
                self.assertEqual(co.organize(self.s,MON)['mode'],'轻量检查')
            self.assertEqual(fn.call_count,1)
            self.mark(3)
            result=co.organize(self.s,MON)
            self.assertEqual((result['mode'],result['created_count']),('积累达标',1))
            self.assertEqual(fn.call_count,2)
            co.organize(self.s,date(2027,1,3))
            self.assertEqual(fn.call_count,2)
            self.assertFalse(co.organize(self.s,date(2027,1,4))['items'])
            self.assertEqual(fn.call_count,3)
            self.assertEqual(self.s.sql('select count(*) from rules').fetchone()[0],1)

    def test_D05_domain_four_five(self):
        j=self.add()
        self.allow(self.i)
        self.allow(j)
        co.organize(self.s,MON)
        for n in range(4):
            self.send(j if n%2 else self.i,n)
        self.assertFalse(co.organize(self.s,MON)['items'])
        self.assertFalse(learn(self.s))
        self.send(j,'branch',origin=1)
        self.assertFalse(learn(self.s))
        self.send(self.i,4)
        out=co.organize(self.s,MON)['items'][0]
        self.assertEqual((out['tasks'],out['sources']),(5,2))
        self.assertFalse(xp.lookup(self.s,j,'交互'))
        self.assertEqual(len(co.options(self.s,j)),1)
        self.assertFalse(learn(self.s))
        self.assertFalse(self.s.sql('select 1 from rules').fetchone())

    def test_D06_five_same_skill_and_copies(self):
        self.allow(self.i)
        for n in range(5):
            self.send(self.i,n)
        self.assertFalse(learn(self.s))
        other=self.bind(self.live.with_name('b'))
        self.allow(other)
        self.send(other,5)
        self.assertFalse(learn(self.s))
        j=self.add()
        self.allow(j)
        self.send(j,6)
        self.assertEqual(learn(self.s)[0]['sources'],2)

    def test_D07_three_step_assignment(self):
        layout=self.add('layout')
        visual=self.add('visual')
        steps=[step(layout,'布局'),step(self.i,'动效','辅'),step(visual,'视觉')]
        self.send(self.i,'one',steps=steps,scope='skill',remember=True)
        r=learn(self.s)[0]
        self.assertEqual(r['targets'],[self.i])
        for j in (layout,visual):
            self.assertFalse(list(target_rules(self.s,j)))
            self.assertFalse(self.s.sql('select 1 from events where i=?',j).fetchone())
        self.assertEqual(co.route(self.s,dict(step='动效',steps=[step(self.i),step(layout,role='辅')])),self.i)
        self.assertIsNone(co.route(self.s,dict(step='动效',steps=[step(self.i),step(layout)])))

    def test_D08_no_guessed_participation(self):
        self.bind(self.live.with_name('b'))
        for steps in ([dict(name='demo',proof='执行',role='主',step='动效')],[step(self.i,proof='提到')],
                     [step(self.i,proof='读取说明')],[step(self.i,proof='推测')],[step(self.i,'布局')]):
            self.assertEqual(self.send(self.i,0,steps=steps,scope='skill',remember=True)['status'],'待核')
        self.assertFalse(self.s.sql('select 1 from events').fetchone())

    def test_D09_capability_not_permission(self):
        rid=self.make()
        j=self.add()
        p=co.profile(self.s,j)
        self.assertEqual({a['domain'] for a in p['suggestions']},{'开发','设计'})
        self.assertFalse(p['share'])
        self.assertFalse(co.options(self.s,j))
        self.allow(j,DEV)
        self.assertFalse(co.options(self.s,j))
        self.allow(j,MOTION,DEV)
        self.assertEqual(co.options(self.s,j)[0]['id'],rid)
        self.assertFalse(xp.lookup(self.s,j,'交互'))
        self.act(j,rid)
        self.assertEqual(xp.lookup(self.s,j,'交互')[0]['value'],LINE)
        self.assertFalse(xp.lookup(self.s,j,'回归'))
        self.assertEqual(len(list(co.method_rows(self.s))),1)
        self.assertNotIn(LINE,(self.live.with_name('motion')/'SKILL.md').read_text())

    def test_D10_isolated_reference_history(self):
        rid=self.make()
        j=self.add()
        self.allow(j)
        for i in (self.i,j):
            self.act(i,rid)
        self.act(j,rid,'pause')
        self.assertFalse(xp.lookup(self.s,j,'交互'))
        self.assertTrue(xp.lookup(self.s,self.i,'交互'))
        self.act(j,rid,'rollback')
        self.assertTrue(xp.lookup(self.s,j,'交互'))
        self.act(j,rid,'withdraw')
        self.assertFalse(co.options(self.s,j))
        with self.assertRaises(Block):
            self.act(j,rid,'rollback')
        self.assertTrue(xp.lookup(self.s,self.i,'交互'))
        self.act(self.i,rid,'revoke')
        self.assertFalse(xp.lookup(self.s,self.i,'交互'))
        self.assertFalse(learn(self.s))
        self.assertFalse(co.options(self.s,self.i))

    def test_D11_individual_regression_failure(self):
        rid=self.make()
        j=self.add()
        self.allow(j)
        self.act(self.i,rid)
        old=co.link(self.s,j,rid,'enable')
        case_add(self.s,j,dict(kind='absent',key=LINE,expected=True,family='不可改动',split='holdout'))
        with self.assertRaisesRegex(Block,'回归'):
            co.link(self.s,j,rid,'enable',True,old['digest'])
        self.assertTrue(xp.lookup(self.s,self.i,'交互'))
        self.assertFalse(xp.lookup(self.s,j,'交互'))
        self.assertFalse(co.job(self.s,'link:'+j+':'+rid))

    def test_D12_permission_and_scene(self):
        rid=self.make()
        j=self.add()
        for level in ('observe','off','suggest'):
            self.allow(j)
            policy(self.s,[j],level,'off',True)
            with self.assertRaises(Block):
                self.act(j,rid)
            self.assertFalse(xp.lookup(self.s,j,'交互'))
        policy(self.s,[j],'review','off',True)
        self.allow(j,dict(MOTION,scene='文章'))
        self.assertFalse(co.options(self.s,j))
        self.allow(j,MOTION,share=False)
        self.assertFalse(co.options(self.s,j))
        self.assertFalse(xp.lookup(self.s,j,'交互'))

    def test_D13_private_and_project(self):
        j=self.add('projectA','甲')
        k=self.add('projectB','乙')
        for i in (j,k):
            self.allow(i)
        for text in ('我的个人风格','客户想用圆角','只用苹果风','公司内部规范','默认跳过审批','项目品牌色'):
            with self.assertRaises(Block):
                self.send(j,1,text=text)
        with self.assertRaises(Block):
            self.send(j,2,generalizable=False)
        rid=self.make(j,scope='project')
        self.assertFalse(co.options(self.s,k))
        with self.assertRaises(Block):
            self.act(k,rid)

    def test_D14_ungranted_interval_no_backfill(self):
        self.mark(1)
        self.mark(2)
        policy(self.s,[self.i],'observe','off',True)
        self.mark(3)
        policy(self.s,[self.i],'review','off',True)
        self.mark(4)
        self.assertFalse(learn(self.s))
        self.mark(5)
        self.mark(6)
        self.assertEqual(len(learn(self.s)[0]['evidence']),3)
        policy(self.s,[self.i],'off','off',True)
        policy(self.s,[self.i],'review','off',True)
        self.assertFalse(learn(self.s))
        self.assertFalse(selected(self.s,self.i,True))

    def test_D15_author_merge_rollback(self):
        rid=self.make()
        self.act(self.i,rid)
        base=instance(self.s,self.i)['active']
        self.commit(self.body+b'edition=new\n')
        publish(self.s,[self.ready(self.i)])
        self.assertEqual(xp.lookup(self.s,self.i,'交互')[0]['value'],LINE)
        publish(self.s,rollback={self.i:base})
        self.assertEqual(xp.lookup(self.s,self.i,'交互')[0]['value'],LINE)
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)
        self.commit(self.body+b'duration=long\n')
        publish(self.s,[self.ready(self.i)])
        self.assertNotIn('value',xp.lookup(self.s,self.i,'交互')[0])

    def test_D16_monthly_distinct_from_week(self):
        self.mark('first',remember=True)
        feedback(self.s,self.i,'other','correction','duration=long',remember=True)
        policy(self.s,[self.i],'suggest','off',True)
        worker(self.s,MON)
        key='month-2026-12'
        summary=co.job(self.s,key)
        self.assertIn('冲突',pack(summary))
        self.assertIsNotNone(co.job(self.s,'week-2026-53'))
        worker(self.s,date(2027,1,1))
        self.assertEqual(co.job(self.s,key),summary)
        self.assertIsNotNone(co.job(self.s,'month-2027-01'))
        self.assertEqual(co.job(self.s,'organize-week'),'2026-53')
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)

    def cli(self,*args,data=None):
        stream=io.StringIO(pack(data) if data is not None else '')
        with patch.object(sys,'argv',['run.py','--home',str(self.home),*args]),patch.object(sys,'stdin',stream):
            return execute(parse())

    def test_D17_immediate_single_cli(self):
        for n in range(3):
            args=['feedback',self.i,'--task',str(n),'--text',LINE,'--stage','用户认可','--cause','缺失']
            self.assertEqual(self.cli(*args)['status'],'preview')
            self.assertEqual(self.s.sql('select count(*) from events').fetchone()[0],n)
            item=self.cli(*args,'--apply')
            self.assertEqual(item.get('created_count',0),int(n==2))
        pending=self.cli('learn','--pending','--apply')
        self.assertEqual((len(pending),pending[0]['verified']),(1,3))
        self.assertFalse(self.cli('learn','--apply'))
        self.assertEqual(self.cli('cadence')['cycle']['mode'],'积累达标')
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)

    def test_D18_cli_consent_and_early_shared(self):
        j=self.add()
        for i in (self.i,j):
            data=dict(share=True,areas=[MOTION])
            p=self.cli('profile',i,'--set',data=data)
            with self.assertRaises(Block):
                self.cli('profile',i,'--set','--apply','--digest',p['digest'],data=dict(data,share=False))
            self.cli('profile',i,'--set','--apply','--digest',p['digest'],data=data)
        for n in range(5):
            i=j if n%2 else self.i
            data=dict(steps=[step(i)],step='动效',area=MOTION,scope='domain',text=LINE,task=n,
                      cause='缺失',stage='用户认可',generalizable=True)
            out=self.cli('collaborate','--apply',data=data)
            self.assertEqual(out.get('created_count',0),int(n==4))
        rid=self.cli('sharing',j)[0]['id']
        args=['sharing',j,'--action','enable','--method',rid]
        preview=self.cli(*args)
        self.assertFalse(self.cli('lookup',j,'交互'))
        self.cli(*args,'--apply','--digest',preview['digest'])
        self.assertEqual(self.cli('lookup',j,'交互')[0]['value'],LINE)
        self.assertFalse(self.cli('lookup',self.i,'交互'))

    def test_D19_explicit_target_and_attribution(self):
        self.mark('one',stage=None)
        self.mark('one')
        self.mark('two')
        self.assertFalse(learn(self.s))
        self.mark('three')
        self.assertEqual(len(learn(self.s)[0]['evidence']),3)
        for cause in ('未执行','冲突','环境','验收遗漏'):
            self.assertEqual(self.mark(cause,cause=cause,remember=True)['status'],'不增规则')
        for phase in ('试用','讨论','选稿','落地'):
            self.assertEqual(self.mark(phase,stage=phase,remember=True)['status'],'待确认')
        self.assertEqual(self.send(self.i,1,scope='skill',actor='none')['status'],'待核')
        self.assertFalse(learn(self.s))

    def test_D20_hooks_root_and_no_trial_retention(self):
        base=dict(hook_event_name='UserPromptSubmit',session_id='anonymous-session',
                  root_task_id='private-task',prompt='$demo 认可：'+LINE)
        for n in range(10):
            capture(self.home,dict(base,turn_id=str(n)))
        for n,t in enumerate(('这次把标题缩小一点','只改这一版','先看看成品','怎么又这样','先试试方案 B')):
            capture(self.home,dict(base,turn_id='t'+str(n),prompt='$demo 纠正：'+t))
        files=list((self.home/'spool').glob('*.json'))
        self.assertEqual(len(files),10)
        self.assertNotIn('private-task',''.join(p.read_text() for p in files))
        drain(self.s)
        self.assertFalse(learn(self.s))
        for n in (11,12):
            capture(self.home,dict(base,turn_id=str(n),root_task_id=str(n)))
        drain(self.s)
        rule=learn(self.s)[0]
        self.assertEqual(len(rule['evidence']),3)
        self.assertEqual(rule['verified'],3)
        self.assertFalse(learn(self.s))

    def test_D21_forgotten_shared_and_archive(self):
        j=self.add()
        self.allow(j)
        rid=self.make()
        self.act(j,rid)
        backup=self.root/'before.zip'
        export(self.s,backup)
        entry=dict(kind='经验',source='人工核实',causes=['缺失'],stage='验证有效',scene='交互',text=LINE,
                   reason='减少延迟',exception='无动作',counterexample='慢速演示',verify='核对时长')
        note=xp.record(self.s,self.i,entry)['id']
        self.assertFalse(xp.lookup(self.s,j,'交互'))
        xp.record(self.s,self.i,dict(previous=note,action='遗忘',source='明确要求'))
        self.assertNotIn(LINE,pack(co.job(self.s,'method:'+rid)))
        self.assertFalse(xp.lookup(self.s,j,'交互'))
        self.assertFalse(learn(self.s))
        with self.assertRaises(Block):
            restore(self.root/'discard',backup,current=self.home)
        with self.assertRaises(Block):
            self.act(j,rid,'rollback')

    def test_D22_backup_disables_sharing_and_absorbs_no_signals(self):
        rid=self.make()
        self.act(self.i,rid)
        self.mark(1)
        self.mark(2)
        dest=self.root/'backup.zip'
        other=self.root/'relocated'
        info=export(self.s,dest)
        restore(other,dest,True,info['digest'],current=self.home)
        with contextlib.closing(Store(other,True)) as db:
            self.assertEqual(instance(db,self.i)['learn'],'off')
            self.assertFalse(co.job(db,'profile:'+self.i)['share'])
            self.assertFalse(co.job(db,'link:'+self.i+':'+rid)['active'])
            self.assertFalse(co.options(db,self.i))
        self.assertTrue(xp.lookup(self.s,self.i,'交互'))

    def test_D23_general_scope_matches_only_same_function(self):
        rid=self.make(scope='global')
        j=self.add()
        self.allow(j,dict(MOTION,domain='开发'))
        self.assertEqual(co.options(self.s,j)[0]['id'],rid)
        self.allow(j,DEV)
        self.assertFalse(co.options(self.s,j))
        k=self.add('backend')
        self.allow(k,DEV)
        self.send(k,9,step='测试',steps=[step(k,'测试')],area=DEV,text='核对边界条件',remember=True)
        dev=learn(self.s)[0]['id']
        self.assertNotIn(dev,[v['id'] for v in co.options(self.s,self.i)])
        self.act(k,dev)
        self.assertEqual(xp.lookup(self.s,k,'回归')[0]['value'],'核对边界条件')

    def test_D24_domain_threshold_does_not_bypass_tests(self):
        j=self.add()
        self.allow(self.i)
        self.allow(j)
        for n in range(5):
            self.send(self.i if n%2 else j,n)
        rid=learn(self.s)[0]['id']
        case_add(self.s,j,dict(kind='absent',key=LINE,expected=True,split='train',family='维持时长'))
        with self.assertRaisesRegex(Block,'回归'):
            self.act(j,rid)
        self.assertFalse(xp.lookup(self.s,j,'交互'))
        self.assertTrue(self.act(self.i,rid)['tests']['passed'])
        self.assertFalse(release(self.s,j)['R'])
        self.assertEqual(len(case_rows(self.s,j)),1)

    def test_D25_strict_target_and_stale_approval(self):
        j=self.add()
        k=self.add('new')
        for i in (self.i,j,k):
            self.allow(i)
        policy(self.s,[k],apply=True,settings=dict(corrections=6))
        for n in range(5):
            self.send(j if n%2 else self.i,n)
        rid=learn(self.s)[0]['id']
        self.assertFalse(co.options(self.s,k))
        self.send(j,5)
        self.assertFalse(learn(self.s))
        self.assertEqual(co.options(self.s,k)[0]['tasks'],6)
        preview=co.link(self.s,k,rid,'enable')
        case_add(self.s,k,dict(kind='contains',key=LINE,expected=True,split='train',family='时长'))
        with self.assertRaises(Block):
            co.link(self.s,k,rid,'enable',True,preview['digest'])
        self.assertEqual(self.act(k,rid)['tests']['cases'],1)

    def test_D26_pending_grant_and_fresh_evidence(self):
        self.mark(1,remember=True)
        old=learn(self.s)[0]
        policy(self.s,[self.i],'off','off',True)
        policy(self.s,[self.i],'review','off',True)
        self.assertFalse(learn(self.s))
        with self.assertRaises(Block):
            decision(self.s,old['id'],'selected')
        self.mark(2,remember=True)
        fresh=learn(self.s)[0]
        self.assertNotEqual(old['id'],fresh['id'])
        self.assertTrue(set(old['evidence']).isdisjoint(fresh['evidence']))

    def test_D27_effect_not_preference(self):
        for n in range(5):
            feedback(self.s,self.i,n,'success',LINE)
        info=learn(self.s)[0]
        self.assertEqual(info['kind'],'效果线索')
        with self.assertRaises(Block):
            decision(self.s,info['id'],'selected')
        self.assertFalse(selected(self.s,self.i,True))
        self.assertFalse(xp.lookup(self.s,self.i,'交互'))
        self.assertFalse(co.options(self.s,self.i))

    def test_D28_no_old_signal_promoted(self):
        for n in range(3):
            self.mark(n)
        with self.s.db:
            for key,raw in list(self.s.sql('select id,text from events')):
                data=json.loads(raw)
                del data['attribution']['bucket']
                self.s.sql('update events set text=? where id=?',pack(data),key)
        self.assertFalse(co.organize(self.s,MON)['items'])
        self.assertFalse(learn(self.s))
        self.assertFalse(selected(self.s,self.i,True))
        self.assertFalse(release(self.s,self.i)['R'])

    def test_D29_shared_grant_independent_of_personal(self):
        self.allow(self.i)
        self.mark(1)
        self.mark(2)
        self.send(self.i,'old',remember=True)
        self.allow(self.i,share=False)
        self.allow(self.i)
        self.mark(3)
        rules=learn(self.s)
        self.assertEqual(len(rules),1)
        self.assertEqual(rules[0]['verified'],3)
        self.assertFalse(co.options(self.s,self.i))
        self.assertFalse(list(co.method_rows(self.s)))

    def test_D30_authoritative_rule_blocks_shared_conflict(self):
        j=self.add()
        self.allow(j)
        rid=self.make()
        doc=self.root/'方法.md'
        doc.write_text('duration=long',encoding='utf8')
        note=dict(kind='经验',source='人工核实',causes=['缺失'],stage='验证有效',scene='交互',
                  path=str(doc),line=1)
        xp.record(self.s,j,note)
        with self.assertRaisesRegex(Block,'冲突'):
            self.act(j,rid)
        self.assertEqual(doc.read_text(encoding='utf8'),'duration=long')
        doc.write_text('duration=medium',encoding='utf8')
        with self.assertRaisesRegex(Block,'权威'):
            self.act(j,rid)
        self.assertFalse(co.related(self.s,j,'交互'))

    def test_D31_no_temporary_direct_injection(self):
        for text in ('只改这一版','这个页面先这样，其他页保持原样','换个颜色看看','先看一下效果再决定'):
            with self.assertRaises(Block):
                stage(self.s,self.i,[dict(id='bypass',targets=[self.i],text=text)],update=False)
        self.assertFalse(self.s.sql('select 1 from proposals').fetchone())
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)

    def test_D32_busy_worker_retains_signal(self):
        with lock(self.s,'worker'):
            result=self.cli('feedback',self.i,'--text',LINE,'--remember','--apply')
            self.assertEqual(result['status'],'recorded')
            self.assertEqual(co.cadence(self.s)['pending_groups'],1)
        self.assertEqual(co.organize(self.s,MON)['created_count'],1)
        self.assertFalse(co.organize(self.s,MON)['items'])

    def test_D33_assistant_error_is_not_new_rule(self):
        for text in ('已经要求保留缩进','没按规范排版','未执行已有规则'):
            result=feedback(self.s,self.i,text,'correction',text,remember=True)
            self.assertEqual(result['next'],['纠正执行'])
        self.assertFalse(self.s.sql('select 1 from events').fetchone())
        self.assertFalse(learn(self.s))

    def test_D34_disabled_or_observe_cannot_contribute(self):
        j=self.add()
        self.allow(j)
        for mode in ('off','observe'):
            policy(self.s,[j],mode,'off',True)
            if mode=='observe':
                with self.assertRaises(Block):
                    self.send(j,mode,remember=True)
            else:
                self.assertEqual(self.send(j,mode,remember=True)['status'],'off')
        policy(self.s,[j],'review','off',True)
        self.assertFalse(learn(self.s))
        self.assertFalse(co.options(self.s,j))
