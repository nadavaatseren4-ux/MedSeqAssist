import os,tempfile,unittest
from pathlib import Path
os.environ['MEDSEG_DATA']=tempfile.mkdtemp()
os.environ['MEDSEG_DOCTOR_PASSWORD']='test-password-12345'
import app
from fastapi.testclient import TestClient
from unittest.mock import patch
class Accounts(unittest.TestCase):
 def test_access(self):
  c=TestClient(app.app); self.assertEqual(c.get('/api/studies').status_code,401)
  self.assertEqual(c.post('/api/register',data={'name':'student','password':'test-password-12345'}).status_code,200)
  self.assertEqual(c.post('/api/login',data={'name':'STUDENT','password':'test-password-12345'}).status_code,200)
  self.assertEqual(c.get('/api/clinic/users').status_code,403)
  c.post('/api/login',data={'name':'admin','password':'test-password-12345'})
  self.assertEqual(c.get('/api/clinic/users').status_code,200)
  with patch.object(app.pool,'submit'):
   r=c.post('/api/studies',data={'kind':'xray'},files={'file':('test.jpg',b'test')}); self.assertEqual(r.status_code,200); i=r.json()['id']
  c.post('/api/logout'); c.post('/api/login',data={'name':'doctor','password':'test-password-12345'}); self.assertEqual(c.get('/api/clinic/users').status_code,200)
  app.update(i,status='review'); self.assertEqual(c.post('/api/studies/'+i+'/decision',data={'report':'test','status':'approved'}).status_code,200)
