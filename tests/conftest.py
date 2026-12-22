"""Own temp folders, set before anything from `server` is imported, so tests never touch saved data."""
import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix='py-tests-')
os.environ['FEEDBACK_DIR'] = str(Path(_tmp) / 'feedback')
os.environ['RUNS_FILE'] = str(Path(_tmp) / 'runs.jsonl')
os.environ['CONTROL_FILE'] = str(Path(_tmp) / 'control.json')
os.environ['INBOX_FILE'] = str(Path(_tmp) / 'inbox.jsonl')
os.environ['RETRY_BASE_MS'] = '1'
os.environ.pop('ADMIN_TOKEN', None)
# The earlier tests exercise the former orchestrator with scripted workers; tests/test_deep.py covers the Deep Agent runtime.
os.environ['AGENT_RUNTIME'] = 'legacy'
os.environ['LANGSMITH_TRACING'] = 'false'
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
