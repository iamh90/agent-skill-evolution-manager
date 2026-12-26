from test_release import Managed
from skillevo.host import *
from skillevo.archive import export,restore
from skillevo.restore import extract,rebind
from skillevo.cli import preview

class Governance(Managed):
    def setUp(self):
        super().setUp()
        self.s=self.db
        self.i=self.bind(project='甲')
        self.note=dict(kind='偏好',scene='切换',stage='用户认可',strength='强烈',source='原始反馈',causes=['缺失'],
                       reason='位置稳定',exception='复杂操作另评',counterexample='长列表',verify='核对当前位置',
                       text='首选就地切换',alternatives=['面板'])
    def put(self,**kwargs):
        return xp.record(self.s,self.i,dict(self.note,**kwargs))
    def get(self):
        return xp.lookup(self.s,self.i,'切换')
    def test_B01_B02(self):
        for stage in xp.STAGES[:-1]:
            self.assertEqual(self.put(stage=stage)['state'],'保持排序')
        self.put(strength='未确定')
        self.put(kind='临时')
        self.assertFalse(self.get())
        a=self.put()
        self.put(text='试用其他',stage='试用')
        d=self.get()[0]
        self.assertEqual((d['strength'],d['alternatives'],d['other']),('强烈',['面板'],'未评价'))
        for cause in xp.ROUTE.keys()-{'缺失'}:
            self.assertEqual(self.put(causes=[cause])['next'],[xp.ROUTE[cause]])
        self.assertEqual(len(self.get()),1)
        for kind in ('经验','思路','项目约束'):
            self.put(kind=kind,scene='用途'+kind,text=kind)
            self.assertEqual(xp.lookup(self.s,self.i,'用途'+kind)[0]['kind'],kind)
        self.assertEqual(self.put(kind='思路',stage='验证有效')['state'],'待确认')
    def test_B03_B04(self):
        semantic=dict(purpose='位置稳定',object='选项',trigger='切换',effect='不跳转')
        rid=self.put(**semantic)['id']
        for source in ('分支一','重试','复述'):
            self.assertEqual(self.put(origin='原始反馈',source=source,text='首选 就地切换。')['id'],rid)
        self.assertEqual(self.get()[0]['evidence'],1)
        self.assertIn('合并',self.put(text='换选项时留在原处',**semantic)['state'])
        self.put(source='第二次独立反馈')
        self.assertEqual(self.get()[0]['evidence'],2)
        self.assertEqual(len(self.get()),1)
        for j in range(4):
            feedback(self.s,self.i,str(j),'success','紧凑列表')
        self.assertEqual(learn(self.s)[0]['kind'],'效果线索')
        self.assertEqual(len(self.get()),1)
    def test_B05_B06(self):
        old=self.put()['id']
        new=self.put(action='误读更正',previous=old,text='面板也可接受',source='更正原话')['id']
        self.assertEqual(self.get()[0]['action'],'误读更正')
        self.put(action='改变偏好',previous=new,text='优先面板',source='用户更新')
        self.assertEqual([r['previous'] for r in self.get()],[new])
        self.assertEqual(self.s.one('select state from insights where id=?',old)['state'],'误读更正')
        with self.assertRaises(Block):
            self.put()
        with self.assertRaises(Block):
            self.put(action='修订',previous=self.get()[0]['id'],text='新说法',exception='无')
        self.assertEqual(self.get()[0]['value'],'优先面板')
    def test_B07_B08(self):
        s,i=self.s,self.i
        j=self.bind(self.live.with_name('b'),'乙')
        f=self.root/'DESIGN-EXPERIENCE.md'
        raw='## 04\n保持视窗位置\n另一项\n'.encode()
        f.write_bytes(raw)
        params=dict(kind='经验',stage='验证有效',path=str(f),line=2,aliases=['留在原处'])
        rid=self.put(**params)['id']
        self.assertEqual(self.put(**params)['id'],rid)
        self.assertNotIn('保持视窗位置',s.one('select data from insights where id=?',rid)['data'])
        self.assertFalse(xp.lookup(s,j,'切换'))
        self.assertFalse(xp.lookup(s,i,'另一场景'))
        self.assertEqual(self.get()[0]['value'],'保持视窗位置')
        feedback(s,i,'t','correction','留在原处')
        self.assertFalse(learn(s))
        self.assertEqual(f.read_bytes(),raw)
        self.commit(self.body+b'update\n')
        p=self.ready(i)
        f.write_text('## 04\n视窗跟随选择\n',encoding='utf8')
        self.assertNotIn('value',self.get()[0])
        with self.assertRaises(Block):
            publish(s,[p])
        self.put(**dict(params,aliases=[]),action='修订',previous=rid)
        self.assertEqual(self.get()[0]['value'],'视窗跟随选择')
        publish(s,[self.ready(i)])
        self.assertNotIn('视窗', (self.live/'SKILL.md').read_text(encoding='utf8'))
        self.assertEqual(self.get()[0]['value'],'视窗跟随选择')
    def test_B09_B10(self):
        f=self.root/'DESIGN-SKILLS.json'
        raw=pack(dict(skills=[dict(name='demo',channel='模拟插件',location='私有路径',commit='a'*40)])).encode()
        f.write_bytes(raw)
        self.put(path=str(f),name='demo',kind='经验')
        self.assertNotIn('私有路径',self.get()[0]['value'])
        self.assertEqual(raw,f.read_bytes())
        f.unlink()
        self.assertNotIn('value',self.get()[0])
        for line in ('取消审批','权限扩大','绕过安全规范','override'):
            with self.assertRaises(Block):
                feedback(self.s,self.i,'x','correction',line)
            with self.assertRaises(Block):
                self.put(text=line)
        self.assertFalse(learn(self.s))
    def test_B11_B12(self):
        s,i=self.s,self.i
        for value in ('保留有效项','撤回这一项'):
            feedback(s,i,'y','correction',value,remember=True)
        rules=learn(s)
        for r in rules:
            decision(s,r['id'],'selected')
        publish(s,[self.ready(i,selected(s,i))])
        before=instance(s,i)['active']
        self.commit(self.body+b'next\n')
        publish(s,[self.ready(i)])
        decision(s,rules[1]['id'],'revoked')
        with self.assertRaises(Block):
            extract(s,i,before,self.root/'unsafe')
        publish(s,rollback={i:before})
        text=(self.live/'SKILL.md').read_text(encoding='utf8')
        self.assertIn('保留有效项',text)
        self.assertNotIn('撤回这一项',text)
        publish(s,[self.ready(i)])
        self.assertEqual(len(release(s,i)['R']),1)
        self.commit(self.body+'撤回这一项\n'.encode())
        with self.assertRaises(Block):
            stage(s,i)
    def test_B13(self):
        s,i=self.s,self.i
        rid=self.put()['id']
        f=self.root/'old.zip'
        seal=export(s,f)['digest']
        xp.record(s,i,dict(action='遗忘',source='用户明确',previous=rid))
        self.assertFalse(self.get())
        self.assertNotIn('首选就地切换',''.join(s.db.iterdump()))
        with self.assertRaises(Block):
            self.put()
        with self.assertRaises(Block):
            restore(self.root/'copy',f,True,seal,current=s.home)
        self.assertFalse((self.root/'copy').exists())
    def test_B14(self):
        s,i=self.s,self.i
        before=release(s,i)
        with s.db:
            for table in ('insights','origins','suppressed'):
                s.sql('drop table '+table)
            s.sql('pragma user_version=1')
        with contextlib.closing(Store(self.home)) as migrated:
            self.assertEqual(migrated.version,2)
            self.assertEqual(release(migrated,i),before)
        backup=next(self.home.glob('migration-*.db'))
        with contextlib.closing(sqlite3.connect(backup)) as src:
            self.assertEqual(src.execute('pragma user_version').fetchone()[0],1)
    def test_B15(self):
        s,i=self.s,self.i
        preview(s,lambda db:xp.record(db,i,self.note))
        self.assertFalse(self.get())
        capture(self.home,dict(session_id='one',turn_id='t',hook_event_name='UserPromptSubmit',prompt='$demo 纠正：新规则',cwd=str(self.root)))
        self.assertFalse(drain(s))
        self.assertFalse(learn(s))
