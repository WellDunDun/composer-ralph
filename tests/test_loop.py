import os,pathlib,subprocess,sys,unittest,tempfile,json
ROOT=pathlib.Path(__file__).resolve().parents[1]
class TestLoop(unittest.TestCase):
 def run_case(self,mode,*args,stdin=None):
  return subprocess.run([sys.executable,str(ROOT/"ralph.py"),"Implement fixture",
    "--codex",str(ROOT/"tests/mock_codex.py"),"--timeout","5",*args],
    env={**os.environ,"RALPH_TEST_MODE":mode},text=True,input=stdin,capture_output=True,timeout=15)
 def check(self,mode,reason,*args,code=0,stdin=None):
  p=self.run_case(mode,*args,stdin=stdin)
  self.assertEqual(p.returncode,code,p.stdout+p.stderr)
  self.assertIn(reason,p.stdout+p.stderr)
  return p
 def test_null(self):self.check("null","predictor returned null","--auto","--require-stop-hook")
 def test_native_fork_repeated(self):self.check("repeat","repeated prediction","--auto","--require-stop-hook")
 def test_one_followup(self):
  p=self.check("one","predictor returned null","--auto","--require-stop-hook")
  self.assertIn("[2] Agent:",p.stdout);self.assertNotIn("[3] Agent:",p.stdout)
 def test_budget(self):self.check("repeat","budget reached","--auto","--max-followups","1")
 def test_decline(self):self.check("repeat","not approved",stdin="n\n")
 def test_missing_hook(self):self.check("missing-hook","missing Stop-hook receipt","--auto","--require-stop-hook",code=1)
 def test_wrong_hook(self):self.check("wrong-hook","missing Stop-hook receipt","--auto","--require-stop-hook",code=1)
 def test_approval(self):self.check("approval","requested user input or approval","--auto",code=1)
 def test_failed_turn(self):self.check("failed","did not complete","--auto",code=1)
 def test_invalid_prediction(self):self.check("malformed","STOP:","--auto",code=1)
 def test_invalid_fork(self):self.check("bad-fork","fork not isolated","--auto",code=1)
 def test_hook_inert(self):
  env={k:v for k,v in os.environ.items() if k!="COMPOSER_RALPH_RECEIPTS"}
  p=subprocess.run([sys.executable,str(ROOT/"hooks/stop.py")],input="not JSON",text=True,env=env,capture_output=True)
  self.assertEqual(p.returncode,0);self.assertEqual(p.stdout,"")
if __name__=="__main__":unittest.main()
