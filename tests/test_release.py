from support import *
from asem.release import *

class Managed(Lab):
    def bind(self,path=None,project=''):
        args=(self.db,path or self.live,str(self.repo),self.first,project)
        preview=adopt(*args)
        result=adopt(*args,apply=True,confirm=preview['digest'])
        self.db.sql("update instances set learn='review',updating='review' where id=?",result['id'])
        self.db.db.commit()
        return result['id']
    def ready(self,i,rules=None):
        q=stage(self.db,i,rules)
        approve(self.db,q['proposal'],q['digest'])
        return q['proposal']

class Releases(Managed):
    def test_A03(self):
        q=adopt(self.db,self.live)
        i=adopt(self.db,self.live,apply=True,confirm=q['digest'])['id']
        with self.assertRaises(Block):
            stage(self.db,i)
    def test_A04_A05_A07_A08_A20(self):
        (self.live/'SKILL.md').write_bytes(self.body.replace(b'draft',b'polite'))
        (self.live/'memo').write_bytes(b'\0x')
        i=self.bind()
        rules=[dict(id='r',targets=[i],text='round=up')]
        old=release(self.db,i)
        rid=instance(self.db,i)['active']
        for n,line in enumerate((b'round=up\n',b'')):
            self.commit(self.body.replace(b'old',str(n).encode())+b'\n## Policy\n'+line)
            publish(self.db,[self.ready(i,rules)])
            body=(self.live/'SKILL.md').read_bytes()
            self.assertEqual(body.count(b'round=up'),1)
            self.assertIn(b'polite',body)
            self.assertEqual(stage(self.db,i)['status'],'no_change')
        self.commit(self.body+b'\n## Policy\nround=down\n')
        with self.assertRaisesRegex(Block,'语义'):
            stage(self.db,i)
        publish(self.db,rollback={i:rid})
        self.assertEqual(release(self.db,i),old)
        self.assertEqual(index(read_tree(self.live)),old['D'])
    def test_A06(self):
        with self.assertRaises(Block):
            combine(*({'f':(b'\0'+bytes([x]),420)} for x in range(3)))
        self.assertEqual(merge('a','b','c'),('conflict',None))
    def test_A09_A10_A18(self):
        i=self.bind()
        self.commit(self.body+b'more\n')
        p=self.ready(i)
        (self.live/'SKILL.md').write_bytes(b'changed')
        with self.assertRaises(Block):
            publish(self.db,[p])
        self.assertEqual((self.live/'SKILL.md').read_bytes(),b'changed')
    def test_A19(self):
        i=self.bind()
        self.commit(self.body+b'more\n')
        p=self.ready(i)
        for at,error in [('prepared',OSError(28,'disk full')),('renamed',PermissionError()),('switched',SystemExit()),('commit',sqlite3.OperationalError())]:
            def fault(step):
                if step==at:
                    raise error
            with self.assertRaises(type(error)):
                publish(self.db,[p],inject=fault)
            recover(self.db)
            self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)


class MeetingDemo(unittest.TestCase):
    def test_minutes_follow_the_file_and_preserve_unknowns(self):
        from asem.demo import minutes
        sample=dict(原文='周一开会',结论='周一开会',任务='订会议室')
        self.assertEqual(minutes('纪要格式=段落',sample),sample['原文'])
        fields=minutes('纪要格式=结论、任务、负责人、截止时间',sample)
        self.assertEqual(list(fields.items()),[('结论','周一开会'),('任务','订会议室'),
                                               ('负责人','待确认'),('截止时间','待确认')])

    def test_preview_escapes_and_does_not_appear_in_normal_reports(self):
        from asem.report import meeting_preview,report
        example=('<test>',{'<field>':'<script>unsafe</script>'})
        self.assertIn('&lt;test&gt;',meeting_preview(*example))
        self.assertNotIn('<script>',meeting_preview(*example))
        self.assertNotIn('<field>',meeting_preview(*example))
        with tempfile.TemporaryDirectory() as folder, contextlib.closing(Store(Path(folder)/'state')) as s:
            html=Path(report(s,meeting=example)['path']).read_text('utf8')
            self.assertNotIn('第四场会议',html)
            self.assertNotIn('&lt;test&gt;',html)

    def test_new_meeting_after_review_and_independent_rollback(self):
        from asem.demo import demo
        with tempfile.TemporaryDirectory() as folder:
            receipt=demo(folder)
            self.assertEqual(receipt['before'],receipt['after'])
            html=Path(receipt['report']).read_text('utf8')
            self.assertIn('前两个独立任务没有产生建议',' '.join(receipt['steps']))
            self.assertIn('第四场会议无需重提格式',' '.join(receipt['steps']))
            for text in ('周五开放报名','发布报名链接','小林','周四 17:00'):
                self.assertIn('<dd>'+text+'</dd>',html)
            self.assertIn('会议纪要',html)
            self.assertIn('日历提醒',html)
            self.assertEqual(html.count('<article '),2)
            self.assertNotIn(str(Path(folder)),html)
