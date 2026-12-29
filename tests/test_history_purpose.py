"""分用途授权仅使用临时、脱敏的合成事实。"""
from unittest.mock import Mock
import unittest
from sesas.core import Block
from sesas.retrospective import Grant
import test_retrospective as old
from test_agents import write


class HistoryPurpose(unittest.TestCase):
    setUp=old.History.setUp
    client=old.History.client
    baseline=old.History.baseline
    split=old.History.split

    def bind(self,kind,rows):
        reader=Mock(return_value=rows)
        p=old.P
        self.c.past=Grant('甲','项目','样本',p['since'],p['until'],reader,purpose=kind)
        return reader

    def test_W26_mismatch(self):
        reader=self.bind('回测',[old.record(1)])
        for purpose in ('初始化','补漏','长期趋势'):
            self.assertRaises(Block,self.c.request,'past-import',dict(old.P,purpose=purpose))
        reader.assert_not_called()

    def test_W27_read_only_trend(self):
        self.bind('长期趋势',[old.record(1),old.record(2,origin='证据1'),old.record(3),
                 old.record(3,state='撤回'),old.record(4,project='乙'),old.record(5,kind='summary')])
        before=self.c.vault.snapshot()
        result=write(self.c,'past-import',**old.P,purpose='长期趋势')
        self.assertEqual((result['independent'],result['added']),(1,0))
        self.assertEqual(self.c.vault.snapshot(),before)

    def test_W28_backtest(self):
        self.bind('回测',[old.record(1),old.failed(2)])
        r=write(self.c,'past-import',**old.P,purpose='回测')
        self.assertEqual((len(r['cases']),len(r['accepted'])),(1,0))
        self.assertNotIn('expected',self.c.request('blind-task',{'id':'writer','case':r['cases'][0]}))

    def test_W29_fill_only(self):
        self.bind('补漏',[old.record(1),old.record(2,origin='证据1')])
        for n in (1,0):
            result=write(self.c,'past-import',**old.P,purpose='补漏')
            self.assertEqual(result['added'],n)
