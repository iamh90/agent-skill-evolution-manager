from support import *

class Base(Lab):
    def test_discover(self):
        self.assertEqual(len(list(scan([self.live.parent,self.live]))),2)
        self.assertEqual(doctor()['HOME'],str(self.root))
        self.assertEqual(self.db.sql('pragma user_version').fetchone()[0],2)
        self.assertEqual(FakeProvider().suggest('中文')['text'],'中文')
        self.assertEqual(len(self.first),40)
