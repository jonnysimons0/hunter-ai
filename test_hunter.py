import base64, math, os, tempfile, threading, unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen,Request
from urllib.error import HTTPError
import hunter as h

def fixture():
    return [(i*300,100+i*.05,102+i*.05,98+i*.05,100+i*.05+math.sin(i*.4),100+20*math.sin(i*.2)) for i in range(710)]

class Tests(unittest.TestCase):
    def test_return_cost(self):
        rows=[(i,100,101,99,100,10) for i in range(40)]
        self.assertAlmostEqual(h.net_return(rows,30),(1-h.HIST_COST)/(1+h.HIST_COST)-1)
    def test_nonoverlap_and_boundary(self):
        r=fixture(); f=h.features(r); m=h.evaluate(r,f,350,370,lambda x:True)
        self.assertEqual(m['n'],3)
    def test_research(self):
        r=h.research(fixture()); self.assertEqual(r['tested'],12); self.assertTrue(0<=r['ml_score']<=1)
    def test_accounting(self):
        with patch.object(h,'STATE',h.initial()):
            h.STATE['cash']=9000; h.STATE['positions']['BTC']={'qty':10,'cost':1000}
            h.close_position('BTC',110,'test',0)
            proceeds=10*110*(1-h.SLIP)*(1-h.FEE)
            self.assertAlmostEqual(h.STATE['cash'],9000+proceeds);self.assertAlmostEqual(h.STATE['trades'][0]['pnl'],proceeds-1000)
    def test_scan_and_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(h,'STATE',h.initial()),patch.object(h,'PATH',Path(tmp)/'state.json'),patch.object(h,'candles',side_effect=lambda pair,interval:[(int(h.time.time())-interval*60,100,101,99,100,10)]),patch.object(h,'research',return_value={'signal':True,'qualified':True,'strategy':'test','holdout':{'mean':.01}}),patch.object(h,'quote',return_value=(99.9,100)):
            h.scan();self.assertEqual(len(h.STATE['positions']),2);self.assertLess(h.STATE['cash'],8100);h.scan();self.assertEqual(len(h.STATE['positions']),2);self.assertTrue(h.PATH.exists())
    def test_http(self):
        server=h.ThreadingHTTPServer(('127.0.0.1',0),h.Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();base=f'http://127.0.0.1:{server.server_port}'
        try:
            with patch.dict(os.environ,{'HUNTER_PASSWORD':'test-password-1234'}):
                with self.assertRaises(HTTPError) as cm:urlopen(base+'/api/state')
                self.assertEqual(cm.exception.code,401)
                auth='Basic '+base64.b64encode(b'hunter:test-password-1234').decode()
                with urlopen(Request(base+'/',headers={'Authorization':auth})) as r:self.assertIn(b'HUNTER AI',r.read())
                with urlopen(Request(base+'/api/state',headers={'Authorization':auth})) as r:self.assertIn(b'PAPER ONLY',r.read())
        finally:server.shutdown();server.server_close();thread.join()
if __name__=='__main__':unittest.main()
