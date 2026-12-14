import os
import tempfile

# Isolate saved games and fix the PIN before buzzard modules are imported.
os.environ.setdefault("BUZZARD_DATA", tempfile.mkdtemp(prefix="buzzard-test-"))
os.environ.setdefault("BUZZARD_PIN", "123456")
os.environ.setdefault("BUZZARD_SIM", "1")
