import random
import time
from pathlib import Path
import subprocess as sp


music = list(Path("~/music").expanduser().glob("*.mp3"))

t0 = time.time()
p = sp.run(["mpg123", str(random.choice(music))], stdout=sp.DEVNULL, stderr=sp.DEVNULL)

quit()
# For background
p = sp.Popen(["mpg123", str(random.choice(music))], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
while time.time() - t0 < 10.0:
    time.sleep(0.1)
p.terminate()
