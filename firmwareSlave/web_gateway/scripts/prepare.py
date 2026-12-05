Import("env")
import subprocess
subprocess.run([env.subst("$PYTHONEXE"), env.subst("$PROJECT_DIR") + "/scripts/build_ui.py"], check=True)
