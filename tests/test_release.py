from support import *
from sesas.release import *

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


class SummaryDemo(unittest.TestCase):
    def test_same_short_request_changes_only_after_adoption(self):
        from sesas.demo import summarize,SHORT,FULL
        sample=('已完成例行检查。','服务恢复。')
        self.assertEqual(summarize('',SHORT,sample),''.join(sample))
        self.assertEqual(summarize('',FULL,sample),sample[1])
        self.assertEqual(summarize('摘要偏好=先说结论，尽量简短',SHORT,sample),sample[1])
        self.assertEqual(summarize('摘要偏好=先讲背景',SHORT,sample),''.join(sample))

    def test_one_off_detail_request_does_not_replace_the_preference(self):
        from sesas.demo import summarize,SHORT,DETAIL
        body='摘要偏好=先说结论，尽量简短'
        sample=('依据已收到。','审核通过。')
        self.assertEqual(summarize(body,DETAIL,sample),''.join(sample))
        self.assertEqual(summarize(body,SHORT,sample),sample[1])

    def test_missing_conclusion_is_not_invented(self):
        from sesas.demo import summarize,SHORT
        self.assertEqual(summarize('摘要偏好=先说结论，尽量简短',SHORT,('还在讨论。','')),'结论待确认。')

    def test_preview_escapes_and_does_not_appear_in_normal_reports(self):
        from sesas.report import summary_preview,report
        example=('<test>','<request>','<script>unsafe</script>')
        self.assertIn('&lt;test&gt;',summary_preview(*example))
        self.assertNotIn('<script>',summary_preview(*example))
        self.assertNotIn('<request>',summary_preview(*example))
        with tempfile.TemporaryDirectory() as folder, contextlib.closing(Store(Path(folder)/'state')) as s:
            html=Path(report(s,summary=example)['path']).read_text('utf8')
            self.assertNotIn('不用每次',html)
            self.assertNotIn('&lt;test&gt;',html)

    def test_new_notice_after_review_and_independent_rollback(self):
        from sesas.demo import demo
        with tempfile.TemporaryDirectory() as folder:
            receipt=demo(folder)
            self.assertEqual(receipt['before'],receipt['after'])
            html=Path(receipt['report']).read_text('utf8')
            steps=' '.join(receipt['steps'])
            self.assertIn('前两次没有产生建议',steps)
            self.assertIn('以前只用短指令会先讲背景',steps)
            for text in ('帮我总结一下，先说结论，尽量简短。','帮我总结一下。','活动改到周日，地点不变。'):
                self.assertIn(text,html)
                self.assertIn(text,steps)
            self.assertIn('文本总结',html)
            self.assertIn('日历提醒',html)
            self.assertEqual(html.count('<article '),2)
            self.assertNotIn(str(Path(folder)),html)
