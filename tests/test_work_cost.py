"""同根、同条件计量和新旧路径独立比较。"""
import unittest
from sesas.core import Block
from sesas.working import comparison
from sesas.workbench import demo


def row(i,path='working',conditions='same',**changes):
    facts=dict(effect=True,elapsed_ms=2000,input_tokens=300,output_tokens=20,wrong=False)
    return dict(root='任务'+str(i),path=path,conditions=conditions,metrics=dict(facts,**changes))


class Pairing(unittest.TestCase):
    def test_W46_align(self):
        rows=[row(1,'legacy',effect=False),row(1),row(1),row(2),row(2,'legacy','other')]
        report=comparison(rows)
        self.assertEqual(report['duplicates'],1)
        self.assertEqual(report['arms']['legacy']['decision'],'gain')
        self.assertEqual(report['arms']['native']['decision'],'unknown')
        self.assertEqual(report['arms']['legacy']['metrics']['effect'],
                         dict(n=1,before=0,after=1,delta=1))
        self.assertRaises(Block,comparison,rows+[row(1,effect=False)])

    def test_W47_no_average(self):
        rows=[row(i,'legacy',effect=False) for i in range(4)]+[row(i,wrong=i==2) for i in range(4)]
        self.assertEqual(comparison(rows)['arms']['legacy']['decision'],'block')

    def test_W48_cost(self):
        for info,status in ((dict(elapsed_ms=3000),'review'),(dict(input_tokens=364),'review'),
                            (dict(input_tokens=None),'unknown'),(dict(elapsed_ms=120001),'block'),
                            (dict(input_tokens=65517),'block'),(dict(elapsed_ms=2001),'same')):
            r=comparison([row(1,'native'),row(1,**info)])['arms']['native']
            self.assertEqual(r['decision'],status)
            self.assertIsNone(r['metrics']['wait_ms']['delta'])

    def test_W49_example(self):
        result=demo()
        self.assertTrue(result['passed'] and result['撤回恢复'] and result['例外保持'])
        self.assertEqual((result['独立依据'],result['新增提醒'],result['额外模型调用']),(3,0,0))
        self.assertEqual(result['停止未回传'],0)
        self.assertIsNone(result['实际宿主用量'])
