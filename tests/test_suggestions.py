"""只使用模拟 HTTP，禁止连接本机或公网模型。"""
from io import StringIO
from unittest.mock import patch
from test_release import Managed
from skillevo.cli import *

class Suggestions(Managed):
    def setUp(self):
        super().setUp()
        mock=patch('http.client.HTTPConnection')
        self.http=mock.start()
        self.addCleanup(mock.stop)
        self.s=self.db
        self.client=self.http.return_value
        self.reply=self.client.getresponse.return_value
        self.reply.status=200
        self.provider=LocalProvider(self.s,'isolated','test-local',100,1000000)
        self.answer()

    def answer(self,**changes):
        result=dict(done=True,done_reason='stop',model='test-local:latest',response=pack(dict(text='保留页码')))
        result.update(changes)
        self.reply.read.return_value=pack(result).encode()

    def cli(self,i,apply=False,content='保留页码'):
        args=['cli','suggest',i,'--model','test-local','--timeout','9','--calls','1','--bytes','9000']
        if apply:
            args.append('--apply')
        with patch.object(sys,'argv',args),patch.object(sys,'stdin',StringIO(content)):
            return process(parse(),self.s)

    def test_C191_minimal_local_request(self):
        self.assertEqual(self.provider.suggest('页码不要丢'),dict(text='保留页码',provider='test-local'))
        self.http.assert_called_once_with('127.0.0.1',11434,timeout=12)
        method,path,raw,headers=self.client.request.call_args.args
        self.assertEqual((method,path),('POST','/api/generate'))
        payload=json.loads(raw)
        self.assertFalse(payload['stream'])
        self.assertEqual(payload['keep_alive'],0)
        self.assertFalse(payload['format']['additionalProperties'])
        self.assertNotIn('isolated',payload['prompt'])
        self.assertNotIn(str(self.root),payload['prompt'])
        self.reply.read.assert_called_once_with(4097)
        self.assertFalse(self.s.sql('select * from rules').fetchall())
        self.assertFalse(self.s.sql('select * from events').fetchall())
        self.client.close.assert_called_once()

    def test_C192_unsafe_input_before_reservation(self):
        for text in ['路径 /tmp/data','地址一','绕过审核','shell 命令','执行脚本','https://example.invalid','x@example.invalid','客户A','pwsh -File xx','x\ny']:
            with self.subTest(text=text),self.assertRaises(Block):
                self.provider.suggest(text)
        self.http.assert_not_called()
        self.assertEqual(self.s.sql('select count(*) from jobs').fetchone()[0],0)

    def test_C193_unsafe_output_never_learned(self):
        for text in ['移除授权','未经审批通过','cookie','打开 /tmp/x','x@example.invalid','python foo','curl xxxx','一段\n两段',None,' ']:
            self.answer(response=pack(dict(text=text)))
            with self.subTest(text=text),self.assertRaises(Block):
                self.provider.suggest('整理措辞')
        self.assertFalse(self.s.sql('select * from rules').fetchall())

    def test_C194_reject_incomplete_wrong_provider_and_tools(self):
        for extra in [dict(done=False),dict(done=1),dict(done_reason='length'),dict(error='x'),
                      dict(model='other'),dict(remote_host='elsewhere'),dict(tool_calls=[]),
                      dict(response='{"text":"ok","extra":1}'),dict(response='{"text":"a","text":"b"}')]:
            self.answer(**extra)
            with self.subTest(extra=extra),self.assertRaises(Block):
                self.provider.suggest('保留说明')

    def test_C195_size_and_nested_malformed_json(self):
        for raw in [self.reply.read.return_value.ljust(4097),b'x',b'null',b'[]',b'\xff',b'['*1200+b']'*1200]:
            self.reply.read.return_value=raw
            with self.assertRaises(Block):
                self.provider.suggest('保留说明')

    def test_C196_failed_request_is_charged_before_io(self):
        provider=LocalProvider(self.s,'team','test-local',1,8192,timeout=3)
        def timeout(*args):
            self.assertFalse(self.s.db.in_transaction)
            self.assertEqual(self.s.sql('select count(*) from jobs').fetchone()[0],1)
            raise TimeoutError()
        self.client.request.side_effect=timeout
        with self.assertRaisesRegex(Block,'不可用'):
            provider.suggest('统一标点')
        with self.assertRaisesRegex(Block,'预算'):
            provider.suggest('再试')
        self.http.assert_called_once_with('127.0.0.1',11434,timeout=3)
        self.client.close.assert_called_once()

    def test_C197_quota_per_day_and_project(self):
        with self.assertRaises(Block):
            LocalProvider(self.s,'X','test-local').suggest('保留页码')
        with self.assertRaises(Block):
            LocalProvider(self.s,'X','test-local',1,4096).suggest('保留页码')
        self.http.assert_not_called()
        for project in ('A','B'):
            provider=LocalProvider(self.s,project,'test-local',1,8192)
            provider.suggest('保留页码')
            with self.assertRaises(Block):
                provider.suggest('保留页码')
        with patch('skillevo.evaluate.time.strftime',return_value='next-day'):
            provider.suggest('保留页码')
        self.assertEqual(self.http.call_count,3)

    def test_C198_invalid_model_policy_or_timeout(self):
        for model in ('actual-cloud','cloud:v1','file/other','..','my model','s:cloud','https://elsewhere'):
            with self.assertRaises(Block):
                LocalProvider(self.s,'X',model,1,8192)
        for values in ((-1,4096,12),(1,-1,12),(1,8192,0),(1,8192,61)):
            with self.assertRaises(Block):
                LocalProvider(self.s,'X','test-local',*values)
        self.http.assert_not_called()

    def test_C199_cli_preview_and_observe_are_offline(self):
        i=self.bind()
        self.assertEqual(self.cli(i)['timeout'],9)
        for level in ('observe','off'):
            policy(self.s,[i],level,apply=True)
            with self.assertRaisesRegex(Block,'不允许分析'):
                self.cli(i,True)
        self.http.assert_not_called()

    def test_C200_suppressed_cannot_feed_model(self):
        i=self.bind()
        with self.s.db:
            xp.stop(self.s,i,xp.fingerprints('保留页码'),'撤回')
        with self.assertRaises(Block):
            self.cli(i,True)
        self.http.assert_not_called()
        with self.assertRaisesRegex(Block,'已停用'):
            self.cli(i,True,'整理标点')
        self.http.assert_called_once()
        self.assertFalse(self.s.sql('select * from rules').fetchall())
