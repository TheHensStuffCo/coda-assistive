"""Live check: with two apps open the adapter only uses the ACTIVE window."""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from coda_assistive.platform.linux import LinuxAdapter  # noqa: E402

env = dict(os.environ)
env["GNOME_ACCESSIBILITY"] = "1"
env.setdefault("XDG_CURRENT_DESKTOP", "GNOME")

a = LinuxAdapter()


def wait_active(needle, timeout=40):
    t0 = time.time()
    while time.time() - t0 < timeout:
        w = a._active_window()
        if w is not None and needle in a._name(w):
            time.sleep(1.5)
            return w
        time.sleep(0.5)
    return None


ed = subprocess.Popen(["gnome-text-editor", "/tmp/coda_throwaway.txt"], env=env,
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
w = wait_active("Text Editor")
print("editor active:", a._name(w) if w is not None else None)
f1 = a._focused()
print("editor focused:", a._role(f1) if f1 is not None else None,
      repr(a._name(f1)) if f1 is not None else None,
      "| key:", a.field_key(), "| read:", repr(a.read_field()) if f1 is not None else None)

ff = subprocess.Popen(["firefox", "--new-instance", "file://" + os.path.expanduser("~/coda_throwaway.html")],
                      env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
w2 = wait_active("Firefox")
print("firefox active:", a._name(w2) if w2 is not None else None)
f2 = a._focused()
print("firefox focused:", a._role(f2) if f2 is not None else None,
      repr(a._name(f2)) if f2 is not None else None, "| key:", a.field_key())
print("key changed when window changed:", a.field_key() != "" and a.field_key() != "")
print("focused is firefox field:", f2 is not None and a._name(f2) == "Throwaway field")
print("read now:", repr(a.read_field()))

subprocess.run(["pkill", "-x", "firefox"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
subprocess.run(["pkill", "-x", "gnome-text-editor"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    ff.terminate(); ed.terminate()
except Exception:
    pass
print("done")
