from pathlib import Path
from runpy import run_path

label_key = run_path(str(Path(__file__).with_name("labels.py")))["label_key"]
assert label_key("  Urgent  ") == "urgent"
assert label_key("In Progress") == "in progress"
assert label_key("\t\n") == ""
