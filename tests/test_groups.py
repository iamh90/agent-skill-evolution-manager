"""固定分组只筛选实例，不能改变来源、规则作用域与批准范围。"""
from test_release import Managed
from skillevo.cli import *
from skillevo.archive import epoch,references
from unittest.mock import patch

class Groups(Managed):
    def setUp(self):
        super().setUp()
        self.s=self.db
        self.a=self.bind()
        self.b=self.bind(self.live.with_name('b'))
        self.name='中文 临时组'

    def set_group(self,*ids):
        q=change_group(self.s,'save',self.name,list(ids))
        return change_group(self.s,'save',self.name,list(ids),True,q['digest'])

    def cli(self,*args):
        with patch.object(sys,'argv',['run.py','--home',str(self.home),'--json',*args]):
            return execute(parse())

    def test_C201_exact_members_and_preview(self):
        before=self.s.db.total_changes
        q=self.cli('group','save',self.name,'--members',self.a,self.b,self.a)
        self.assertEqual(groups(self.s),[])
        self.assertEqual(self.s.db.total_changes,before)
        self.assertEqual(q['after'],sorted([self.a,self.b]))
        self.cli('group','save',self.name,'--members',self.b,self.a,'--digest',q['digest'],'--apply')
        self.assertEqual(self.cli('group','list'),[dict(name=self.name,members=q['after'])])
        self.assertEqual(self.cli('group','list',self.name),groups(self.s))

    def test_C202_member_changed_requires_confirmation(self):
        self.set_group(self.a)
        q=group_policy(self.s,self.name,'observe','off')
        self.set_group(self.a,self.b)
        with self.assertRaises(Block):
            group_policy(self.s,self.name,'observe','off',True,q['digest'])
        self.assertEqual([instance(self.s,j)['learn'] for j in (self.a,self.b)],['review','review'])

    def test_C203_stale_removal_does_not_disable(self):
        self.set_group(self.a,self.b)
        p=change_group(self.s,'remove',self.name)
        self.set_group(self.a)
        with self.assertRaises(Block):
            change_group(self.s,'remove',self.name,apply=True,digest=p['digest'])
        q=change_group(self.s,'remove',self.name)
        change_group(self.s,'remove',self.name,apply=True,digest=q['digest'])
        self.assertEqual(groups(self.s),[])
        self.assertEqual(instance(self.s,self.a)['learn'],'review')

    def test_C204_cli_group_policy_and_no_spread(self):
        self.set_group(self.a)
        q=self.cli('policy','--group',self.name,'--learn','observe','--update','off')
        self.assertEqual([x['id'] for x in q['changes']],[self.a])
        self.cli('policy','--group',self.name,'--learn','observe','--update','off','--apply','--digest',q['digest'])
        self.assertEqual(instance(self.s,self.a)['learn'],'observe')
        self.assertEqual(instance(self.s,self.b)['learn'],'review')
        feedback(self.s,self.b,'task','correction','保留短标题',remember=True)
        learn(self.s)
        self.assertFalse(rule_list(self.s,self.a))
        self.assertEqual(len(rule_list(self.s,self.b)),1)

    def test_C205_batch_rollback_after_second_write_error(self):
        self.set_group(self.a,self.b)
        q=group_policy(self.s,self.name,'observe','off')
        self.s.sql("""create temp trigger fail_second before update on instances
                      when old.id=(select max(id) from instances)
                      begin select raise(abort,'injected'); end""")
        with self.assertRaises(sqlite3.IntegrityError):
            group_policy(self.s,self.name,'observe','off',True,q['digest'])
        self.assertEqual([instance(self.s,j)['learn'] for j in (self.a,self.b)],['review','review'])
        self.assertEqual(self.s.sql("select count(*) from audit where action='policy'").fetchone()[0],0)

    def test_C206_check_and_sync_only_members(self):
        self.set_group(self.b)
        self.commit(self.body+b'new=1\n')
        for cmd in ('check','sync'):
            result=self.cli(cmd,'--group',self.name)
            if cmd=='sync':
                result=result['items']
            self.assertEqual([x['id'] for x in result],[self.b])
        self.assertEqual(self.s.sql('select count(*) from proposals').fetchone()[0],0)
        self.cli('sync','--group',self.name,'--apply')
        self.assertEqual([r[0] for r in self.s.sql('select i from proposals')],[self.b])

    def test_C207_reject_bad_member_or_group(self):
        for name in ('../bad','1234567890','bad\n','客户项目',''):
            with self.subTest(name=name),self.assertRaises(Block):
                change_group(self.s,'save',name,[self.a])
        with self.assertRaises(Block):
            change_group(self.s,'save',self.name,[self.a,'0'*32])
        with self.assertRaises(Block):
            self.cli('policy',self.a,'--group',self.name,'--learn','off')
        with self.assertRaises(Block):
            self.cli('sync','--group','不存在')
        self.assertFalse(groups(self.s))

    def test_C208_group_round_trip_and_epoch(self):
        original=epoch(self.s)
        self.set_group(self.a,self.b)
        self.assertNotEqual(epoch(self.s),original)
        backup=self.root/'transfer.zip'
        export(self.s,backup)
        dest=self.root/'restored'
        q=restore(dest,backup,current=self.home)
        restore(dest,backup,True,q['digest'],current=self.home)
        with contextlib.closing(Store(dest,True)) as db:
            self.assertEqual(groups(self.s),groups(db))
            self.assertEqual(instance(db,self.a)['learn'],'off')

    def test_C209_group_archive_reject_missing_id(self):
        self.set_group(self.a)
        with self.s.db:
            self.s.sql('update jobs set data=? where id=?',pack(dict(name=self.name,members=['a'*32])),group_key(self.name))
        with self.assertRaises(Block):
            references(self.s)

    def test_C210_existing_id_selection_and_idempotence(self):
        self.set_group(self.a,self.b)
        total=self.s.db.total_changes
        self.set_group(self.b,self.a)
        self.assertEqual(self.s.db.total_changes,total)
        q=self.cli('policy',self.a+','+self.b,'--learn','suggest','--apply')
        self.assertEqual([x['id'] for x in q],sorted([self.a,self.b]))
        self.assertEqual(instance(self.s,self.b)['learn'],'suggest')
