# A0 pytest run on the pushed code (real model + 30 genuine validation images)
import subprocess, sys, os, shutil
shutil.rmtree('/content/repo', ignore_errors=True)
subprocess.run(['git', 'clone', '-b', 'feature/ml-backend', 'https://github.com/ba4351127-code/Agentic-DermaGuard.git', '/content/repo'], check=True)
os.makedirs('/content/a0_samples', exist_ok=True)
for p in val_df.path.sample(30, random_state=0): shutil.copy(p, '/content/a0_samples')
env = dict(os.environ, A0_MODEL_DIR=A0_DIR, A0_SAMPLE_DIR='/content/a0_samples')
r = subprocess.run([sys.executable, '-m', 'pytest', 'tests/test_skin_validation_agent.py', '-v'], cwd='/content/repo', env=env, capture_output=True, text=True)
print(r.stdout[-5000:]); print(r.stderr[-1500:])