"""失效记录优先。所有真实文件均为测试创建的临时夹具。"""
from unittest.mock import patch
from test_release import Managed
from skillevo.archive import export,restore
from skillevo.cli import preview
from skillevo.host import *

class Safeguards(Managed):
    def setUp(self):
        super().setUp()
        self.s,self.i=self.db,self.bind()
        self.item=dict(kind='偏好',stage='用户认可',scene='切换',strength='偏好',source='源一',causes=['缺失'],
                       text='原位展开',reason='易定位',exception='长表单',counterexample='详情',verify='看位置')
        self.event=dict(session_id='演示',turn_id='第一轮',hook_event_name='UserPromptSubmit',prompt='$demo 记住：原位展开！')
        self.zip=self.root/'data.zip'

    def put(self,**changes):
        return xp.record(self.s,self.i,dict(self.item,**changes))

    def forget(self,rid,s=None):
        return xp.record(s or self.s,self.i,dict(action='遗忘',previous=rid,source='本人要求'))

    def queued(self):
        return list((self.home/'spool').glob('*.json'))

    def test_C132_forget_pending_and_replay(self):
        capture(self.home,self.event)
        self.assertEqual(len(self.queued()),1)
        path=self.queued()[0]
        data=path.read_bytes()
        rid=self.put()['id']
        self.assertEqual(self.forget(rid)['removed_pending'],1)
        self.assertFalse(self.queued())
        path.write_bytes(data)
        drain(self.s)
        self.assertFalse(self.s.sql('select * from events').fetchall())
        capture(self.home,self.event)
        self.assertFalse(self.queued())

    def test_C133_preview_and_foreign_queue(self):
        capture(self.home,self.event)
        capture(self.home,dict(self.event,turn_id='第二轮',prompt='$demo 记住：复查布局'))
        files={f:f.read_bytes() for f in self.queued()}
        rid=self.put()['id']
        preview(self.s,lambda db:self.forget(rid,db))
        self.assertEqual(files,{f:f.read_bytes() for f in self.queued()})
        self.assertTrue(xp.lookup(self.s,self.i,'切换'))
        self.forget(rid)
        self.assertEqual(len(self.queued()),1)
        self.assertIn('复查布局',self.queued()[0].read_text(encoding='utf8'))

    def test_C134_foreign_unverified_event_not_removed(self):
        capture(self.home,self.event)
        f=self.queued()[0]
        outsider=f.with_name('other.json')
        outsider.write_bytes(f.read_bytes())
        result=self.forget(self.put()['id'])
        self.assertTrue(outsider.exists())
        self.assertFalse(f.exists())
        self.assertGreater(result['unverified_pending'],0)

    def test_C135_normalized_forget(self):
        feedback(self.s,self.i,'k','correction','原位展开！',remember=True)
        old=learn(self.s)[0]
        decision(self.s,old['id'],'selected')
        self.forget(self.put()['id'])
        self.assertNotIn('原位展开',''.join(self.s.db.iterdump()))
        self.assertFalse(xp.valid(self.s,self.i,[old]))
        self.assertFalse(learn(self.s))
        self.assertTrue(export(self.s,self.zip))

    def test_C136_normalized_expired_body(self):
        self.forget(self.put()['id'])
        tree=read_tree(self.live)
        tree['SKILL.md']=(self.body+'原位展开！\n'.encode(),420)
        with self.assertRaises(Block):
            xp.check_body(self.s,self.i,tree)

    def test_C137_forget_not_exported_in_history(self):
        r=dict(id='r',targets=[self.i],text='原位展开！')
        publish(self.s,[self.ready(self.i,[r])])
        self.forget(self.put()['id'])
        with self.assertRaises(Block):
            export(self.s,self.zip)
        self.assertFalse(self.zip.exists())

    def test_C138_scope_and_strength(self):
        self.put(text='弹窗',strength='明确排斥')
        self.put(text='侧栏',strength='可接受')
        self.put(text='浮层',strength='不太喜欢')
        self.put(alternatives=['侧栏'],strength='强烈')
        self.put(text='抽屉',strength='轻微')
        self.assertEqual(self.put(text='试验',strength='强烈',stage='试用')['state'],'保持排序')
        out=xp.lookup(self.s,self.i,'切换')
        self.assertEqual([v['value'] for v in out],['原位展开','抽屉','侧栏','浮层','弹窗'])
        self.assertEqual(out[0]['alternatives'],['侧栏'])
        self.assertEqual(out[0]['other'],'未评价')
        self.assertFalse(xp.lookup(self.s,self.i,'导航'))

    def test_C139_explicit_strength_change_retains_history(self):
        old=self.put()['id']
        new=self.put(previous=old,action='改变偏好',source='源二',strength='不太喜欢')['id']
        curr=xp.lookup(self.s,self.i,'切换')
        self.assertEqual([(v['id'],v['previous'],v['strength']) for v in curr],[(new,old,'不太喜欢')])
        self.assertEqual(self.s.one('select state from insights where id=?',old)['state'],'改变偏好')
        self.assertEqual(curr[0]['evidence'],1)

    def test_C140_no_implicit_strength_change(self):
        old=self.put()['id']
        result=self.put(strength='不太喜欢',source='补充')
        self.assertEqual(result['id'],old)
        self.assertIn('核对',result['state'])
        with self.assertRaises(Block):
            self.put(previous=old,action='修订',source='补充',strength='轻微')
        self.assertEqual(xp.lookup(self.s,self.i,'切换')[0]['strength'],'偏好')

    def test_C141_forget_cannot_remove_another_instance(self):
        capture(self.home,self.event)
        j=self.bind(self.live.with_name('b'))
        rid=xp.record(self.s,j,self.item)['id']
        xp.record(self.s,j,dict(action='遗忘',previous=rid,source='仅乙'))
        self.assertEqual(len(self.queued()),1)
        drain(self.s)
        self.assertEqual(learn(self.s)[0]['targets'],[self.i])

    def test_C142_archive_never_inside_live_skill(self):
        proof=export(self.s,self.zip)
        dest=self.live/'shadow'
        with self.assertRaises(Block):
            restore(dest,self.zip,True,proof['digest'],latest=proof['epoch'])
        self.assertFalse(dest.exists())
        self.assertEqual(index(read_tree(self.live)),release(self.s,self.i)['D'])

    def test_C143_restore_rechecks_authority(self):
        proof=export(self.s,self.zip)
        dest=self.root/'copy'
        from skillevo import archive
        real=archive.atomic
        def concurrent_write(*args):
            real(*args)
            if not self.s.sql('select 1 from insights').fetchone():
                self.put()
        with patch.object(archive,'atomic',side_effect=concurrent_write),self.assertRaises(Block):
            restore(dest,self.zip,True,proof['digest'],current=self.home)
        self.assertFalse(dest.exists())

    def test_C144_no_nested_library_restore(self):
        proof=export(self.s,self.zip)
        with self.assertRaises(Block):
            restore(self.home/'objects'/'copy',self.zip,True,proof['digest'],current=self.home)

    def test_C145_retirement_stops_pending_control(self):
        feedback(self.s,self.i,'k','correction','原位展开！',remember=True)
        old=learn(self.s)[0]
        decision(self.s,old['id'],'selected')
        proposal_id=self.ready(self.i,[old])
        rid=self.put()['id']
        xp.record(self.s,self.i,dict(action='撤回',previous=rid,source='撤销'))
        with self.assertRaises(Block):
            publish(self.s,[proposal_id])
        self.assertFalse(selected(self.s,self.i,True))
        self.assertFalse(xp.valid(self.s,self.i,[old]))

    def test_C146_no_non_preference_replacement(self):
        rid=self.put(kind='经验')['id']
        with self.assertRaises(Block):
            self.put(kind='经验',previous=rid,action='改变偏好',source='二',text='不要展开')
        self.assertEqual(xp.lookup(self.s,self.i,'切换')[0]['id'],rid)
