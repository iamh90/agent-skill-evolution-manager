"""验证脱敏、只读界面与真实开发库的状态变化保持一致。"""
from unittest.mock import patch
from test_release import Managed
from skillevo.cli import *
from skillevo.report import overview,review,write_report

class Review(Managed):
    def setUp(self):
        super().setUp()
        self.s,self.i=self.db,self.bind()
        self.arg=[sys.executable,'-B','-X','utf8',str(ROOT/'run.py'),'--home',str(self.home)]

    def view(self):
        return overview(self.s,self.i)

    def page(self):
        return Path(report(self.s)['path']).read_text(encoding='utf8')

    def test_C147_available_not_activated(self):
        policy(self.s,[self.i],'observe','notify',True)
        self.commit(self.body+b'new=1\n')
        self.assertEqual(batch(self.s,[self.i],check=True)[0]['status'],'available')
        self.assertFalse(self.view()['available'])
        before=(self.live/'SKILL.md').read_bytes()
        worker(self.s)
        self.assertTrue(self.view()['available'])
        self.assertIn('有新版',self.page())
        self.assertEqual((self.live/'SKILL.md').read_bytes(),before)

    def test_C148_last_success_clears_old_failure(self):
        path=self.repo.with_name('offline')
        self.repo.rename(path)
        for _ in range(2):
            self.assertEqual(batch(self.s,[self.i],worker=True)[0]['status'],'blocked')
        self.assertEqual(self.s.one("select count(*) n from audit where action='blocked'")['n'],1)
        self.assertEqual(self.view()['status'],'需核对')
        path.rename(self.repo)
        self.assertEqual(batch(self.s,[self.i])[0]['status'],'no_change')
        self.assertNotEqual(self.view()['status'],'需核对')
        self.assertEqual(self.s.one("select count(*) n from audit where action='blocked'")['n'],1)

    def test_C149_failed_test_blocks_report(self):
        case_add(self.s,self.i,dict(kind='option',family='格式',key='format',expected='broken',split='train'))
        self.commit(self.body+b'change=1\n')
        item=batch(self.s,[self.i])[0]
        self.assertFalse(item['tests']['passed'])
        self.assertIn('未通过回归',self.page())
        self.assertIs(review(self.s,self.i)['proposals'][0]['passed'],False)
        self.assertEqual(self.view()['status'],'需核对')

    def test_C150_approval_not_publish(self):
        self.commit(self.body+b'change=1\n')
        q=batch(self.s,[self.i])[0]
        self.assertEqual(self.view()['status'],'待审阅')
        approve(self.s,q['proposal'],q['digest'])
        self.assertEqual(self.view()['status'],'待发布')
        before=instance(self.s,self.i)['active']
        publish(self.s,[q['proposal']])
        self.assertEqual(self.view()['status'],'已更新')
        publish(self.s,rollback={self.i:before})
        self.assertEqual(self.view()['status'],'已回滚')

    def test_C151_no_stale_candidate(self):
        self.commit(self.body+b'change=1\n')
        p=self.ready(self.i)
        case_add(self.s,self.i,dict(kind='option',family='格式',key='format',expected='text',split='train'))
        self.assertFalse(review(self.s,self.i)['proposals'])
        self.assertNotIn('待发布',self.page())
        with self.assertRaises(Block):
            publish(self.s,[p])

    def test_C152_read_only_external_edit(self):
        self.commit(self.body+b'change=1\n')
        self.ready(self.i)
        prior=self.s.db.total_changes
        (self.live/'SKILL.md').write_bytes(self.body+b'manual edit')
        self.assertIn('外部改动',self.page())
        self.assertFalse(review(self.s,self.i)['proposals'])
        self.assertEqual(self.s.db.total_changes,prior)

    def test_C153_new_author_rev_expires_pending(self):
        self.commit(self.body+b'change=1\n')
        p=self.ready(self.i)
        self.commit(self.body+b'change=2\n')
        q=batch(self.s,[self.i])[0]['proposal']
        self.assertNotEqual(p,q)
        self.assertEqual([item['id'] for item in review(self.s,self.i)['proposals']],[q])
        with self.assertRaises(Block):
            publish(self.s,[p])
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)

    def test_C154_deleted_or_changed_authority(self):
        f=self.root/'guide.md'
        f.write_text('曾用方式',encoding='utf8')
        xp.record(self.s,self.i,dict(kind='经验',stage='验证有效',scene='选择',path=str(f),line=1,
                  causes=['缺失'],source='来源'))
        self.commit(self.body+b'change=1\n')
        self.ready(self.i)
        f.write_text('已过期',encoding='utf8')
        self.assertIn('旧引用已停用',self.page())
        self.assertNotIn('曾用方式',self.page())
        self.assertFalse(review(self.s,self.i)['proposals'])

    def test_C155_filter_rule_signals(self):
        j=self.bind(self.live.with_name('b'))
        feedback(self.s,self.i,'a','correction','甲内容',remember=True)
        feedback(self.s,j,'b','correction','乙内容',remember=True)
        learn(self.s)
        items=rule_list(self.s,self.i)
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]['signals'][0]['kind'],'correction')
        self.assertNotIn('乙内容',pack(review(self.s,self.i)))
        self.assertNotIn('甲内容',pack(review(self.s,j)))
        self.assertFalse(any('text' in r or 'task' in r for r in items[0]['signals']))
        with self.assertRaises(Block):
            rule_list(self.s,j,items[0]['id'])

    def test_C156_review_cli_and_json(self):
        feedback(self.s,self.i,'first','correction','核实范围',remember=True)
        rid=learn(self.s)[0]['id']
        for args in [['review',self.i],['rules','list',rid,'--instance',self.i]]:
            res=subprocess.run([*self.arg,*args,'--json'],capture_output=True,timeout=30)
            self.assertEqual(res.returncode,0,res.stdout.decode())
            self.assertIn('核实范围',pack(json.loads(res.stdout)['items']))
        output=subprocess.check_output([*self.arg,'review',self.i],timeout=30).decode()
        self.assertIn('证据',output)
        self.assertIn('当前版本',output)
        self.assertNotIn('recent_tests',output)

    def test_C157_disabled_and_detached(self):
        policy(self.s,[self.i],'off','off',True)
        with patch('skillevo.report.check_live',side_effect=AssertionError()):
            self.assertEqual(self.view()['status'],'已关闭')
            self.s.sql('insert into jobs values(?,?,?)','detach:'+self.i,time.time(),'{}')
            self.assertEqual(self.view()['status'],'已解除')

    def test_C158_report_no_private_fields(self):
        info=instance(self.s,self.i)['info']
        info['name']='私人/目录'
        with self.s.db:
            self.s.sql('update instances set info=? where id=?',pack(info),self.i)
        feedback(self.s,self.i,'private','correction','仅供本人审阅',remember=True)
        learn(self.s)
        page=self.page()
        for value in ['私人','仅供本人审阅',str(self.live),'http://','https://']:
            self.assertNotIn(value,page)
        self.assertIn('已隐藏名称',page)
        self.assertIn('sha256-',page)

    def test_C159_report_no_clobber(self):
        f=self.home/'reports'/time.strftime('%Y-%m-%d.html')
        f.parent.mkdir()
        f.write_text('用户内容',encoding='utf8')
        other=Path(report(self.s)['path'])
        self.assertNotEqual(other,f)
        self.assertEqual(f.read_text(encoding='utf8'),'用户内容')
        self.assertEqual(write_report(other,other.read_bytes()),other)
        with self.assertRaises(Block):
            write_report(self.live/'reports'/'x.html',b'x')

    def test_C160_broken_proof_not_ready(self):
        self.commit(self.body+b'a=1\n')
        p=self.ready(self.i)
        with self.s.db:
            self.s.sql("delete from jobs where id=?",'approval:'+p)
        self.assertNotIn('待发布',self.page())
        self.assertFalse(review(self.s,self.i)['proposals'])

    def test_C161_show_pending_removal(self):
        feedback(self.s,self.i,'origin','correction','格式要统一',remember=True)
        r=learn(self.s)[0]
        decision(self.s,r['id'],'selected')
        publish(self.s,[self.ready(self.i,[r])])
        decision(self.s,r['id'],'revoked')
        self.assertIn('文件仍待同步',self.page())
        self.assertNotIn('格式要统一',pack(rule_list(self.s,self.i)))
        self.assertEqual(rule_list(self.s,self.i)[0]['state'],'revoked')


class SharedRepository(Managed):
    def setUp(self):
        super().setUp()
        for name in ('a','b'):
            sub=self.repo/name
            sub.mkdir()
            (sub/'SKILL.md').write_bytes(self.body)
        self.start=self.commit(self.body)
        self.a=self.attach('a')
        self.b=self.attach('b')

    def attach(self,name):
        args=(self.db,self.live.with_name(name),str(self.repo),self.start,'',name)
        preview=adopt(*args)
        i=adopt(*args,apply=True,confirm=preview['digest'])['id']
        policy(self.db,[i],'review','review',True)
        return i

    def test_C249_update_only_changed_subdirectory(self):
        (self.repo/'b'/'SKILL.md').write_bytes(self.body+b'update\n')
        head=self.commit(self.body)
        self.assertEqual([r['status'] for r in batch(self.db,[self.a,self.b],check=True)],
                         ['no_change','available'])
        before=self.db.db.total_changes
        self.assertEqual(stage(self.db,self.a)['status'],'no_change')
        self.assertEqual(before,self.db.db.total_changes)
        changes=batch(self.db,[self.a,self.b])
        self.assertEqual([r['status'] for r in changes],['no_change','awaiting_review'])
        approve(self.db,changes[1]['proposal'],changes[1]['digest'])
        publish(self.db,[changes[1]['proposal']])
        self.assertEqual(release(self.db,self.a)['commit'],self.start)
        self.assertEqual(release(self.db,self.b)['commit'],head)

    def test_C250_notify_ignores_sibling_and_clears_reverted_update(self):
        policy(self.db,[self.a],'observe','notify',True)
        self.commit(self.body+b'unrelated\n')
        self.assertEqual(batch(self.db,[self.a],worker=True)[0]['status'],'no_change')
        self.assertFalse(overview(self.db,self.a)['available'])
        active=self.repo/'a'/'SKILL.md'
        active.write_bytes(self.body+b'updated\n')
        self.commit(self.body)
        self.assertEqual(batch(self.db,[self.a],worker=True)[0]['status'],'available')
        self.assertTrue(overview(self.db,self.a)['available'])
        active.write_bytes(self.body)
        self.commit(self.body)
        self.assertEqual(batch(self.db,[self.a],worker=True)[0]['status'],'no_change')
        self.assertFalse(overview(self.db,self.a)['available'])

    def test_C251_return_to_base_invalidates_pending_upgrade(self):
        active=self.repo/'a'/'SKILL.md'
        active.write_bytes(self.body+b'new\n')
        self.commit(self.body)
        outdated=self.ready(self.a)
        active.write_bytes(self.body)
        self.commit(self.body)
        self.assertEqual(stage(self.db,self.a)['status'],'no_change')
        with self.assertRaises(Block):
            publish(self.db,[outdated])
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)
        self.assertEqual(self.db.sql('select count(*) from proposals where i=? and state=?',self.a,'stale').fetchone()[0],1)

    def test_C252_independent_rule_still_publishes(self):
        self.commit(self.body+b'unrelated\n')
        rules=[dict(id='r',targets=[self.a],text='round=up')]
        p=self.ready(self.a,rules)
        self.assertEqual(proposal(self.db,p,('approved',))['new']['commit'],self.start)
        publish(self.db,[p])
        self.assertEqual(stage(self.db,self.a)['status'],'no_change')
        self.assertEqual((self.live/'SKILL.md').read_bytes().count(b'round=up'),1)
        self.assertEqual((self.live.with_name('b')/'SKILL.md').read_bytes(),self.body)
