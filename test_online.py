import os,tempfile,threading,time,json,urllib.request,urllib.error,unittest
from pathlib import Path
TMP=tempfile.TemporaryDirectory();os.environ['DOME_DEMO_DB']=str(Path(TMP.name)/'test.sqlite3')
import server
class OnlineTest(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.http=server.ThreadingHTTPServer(('127.0.0.1',0),server.H);cls.url='http://127.0.0.1:'+str(cls.http.server_port);threading.Thread(target=cls.http.serve_forever,daemon=True).start()
 @classmethod
 def tearDownClass(cls):cls.http.shutdown();cls.http.server_close();TMP.cleanup()
 def api(self,path,data=None,who=None,status=200):
  q=urllib.request.Request(self.url+'/api/'+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+who['token']} if who else {})})
  try:r=urllib.request.urlopen(q,timeout=5)
  except urllib.error.HTTPError as e:r=e
  self.assertEqual(r.status,status,(path,r.read() if r.status!=status else ''));return json.loads(r.read())
 def test_two_players(self):
  a=self.api('signup',{'name':'테스트A','password':'passwordA'});b=self.api('signup',{'name':'테스트B','password':'passwordB'});self.api('login',{'name':'테스트A','password':'bad-password'},status=401);self.api('blog',status=401)
  self.api('post',{'title':'첫 글','body':'안녕!'},a);post=self.api('blog',who=b)['posts'][0];self.assertEqual(post['title'],'첫 글');pid=post['id'];self.api('comment',{'post':pid,'body':'반가워'},b);self.api('like',{'post':pid},b);p=self.api('blog',who=a)['posts'][0];self.assertEqual(p['comments'][0]['name'],'테스트B');self.assertEqual(p['likes'],1);self.api('delete',{'post':pid},b,403)
  for u in (a,b):self.api('join',{},u)
  def world(u,x):return self.api('world',{'x':x,'y':0,'facing':1},u)
  def invite(kind):
   self.api('invite',{'target':b['id'],'kind':kind},a);i=world(b,160)['invites'][0];self.api('reply',{'id':i['id'],'accept':True},a,400);self.api('reply',{'id':i['id'],'accept':True},b)
  self.assertEqual(world(a,160)['players'][0]['name'],'테스트B');time.sleep(.25);world(b,220);self.assertGreater(world(a,160)['players'][0]['x'],160)
  self.api('attack',{},a,400)
  invite('duel');time.sleep(.56);self.api('attack',{},a);self.assertEqual(world(b,750)['duel']['hp'][b['id']],88);self.api('attack',{},a,429)
  for _ in range(8):
   time.sleep(.56);world(a,650);world(b,750);self.api('attack',{},a)
  self.assertEqual(world(b,750)['duel']['winner'],a['id']);invite('party')
  for _ in range(8):
   time.sleep(.25);world(a,1100);world(b,1100)
  self.assertEqual(world(a,1100)['party']['members'],[a['id'],b['id']]);
  for _ in range(7):
   time.sleep(.56);world(a,1100);world(b,1100);self.api('attack',{},a);self.api('attack',{},b)
  self.assertTrue(world(b,1100)['party']['cleared']);self.api('party-reset',{},b,400);self.api('party-reset',{},a);self.assertEqual(world(b,1100)['party']['round'],2)
  self.api('report',{'post':pid,'reason':'테스트 신고'},b);self.api('block',{'target':a['id']},b);self.assertEqual(self.api('blog',who=b)['posts'],[]);self.assertEqual(world(b,1100)['players'],[]);self.api('invite',{'target':b['id'],'kind':'duel'},a,400);self.api('delete',{'post':pid},a);self.api('logout',{},a);self.api('blog',who=a,status=401)
if __name__=='__main__':unittest.main(verbosity=2)
