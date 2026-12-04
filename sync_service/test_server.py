import tempfile, unittest
from pathlib import Path
import server
class SyncTest(unittest.TestCase):
 def test_merge_and_isolation(self):
  with tempfile.TemporaryDirectory() as d:
   server.DB=str(Path(d)/'test.db'); a='a'*64;b='b'*64
   self.assertEqual(server.merge(a,['https://one.test']),['https://one.test'])
   self.assertEqual(server.merge(a,['https://two.test']),['https://one.test','https://two.test'])
   self.assertEqual(server.merge(b,[]),[])
   with self.assertRaises(ValueError): server.merge('bad',[])
if __name__=='__main__':unittest.main()
