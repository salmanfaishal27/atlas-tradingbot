from __future__ import annotations

import json
import os
import tempfile
from copy import deepcopy

import app


fd, temp_path = tempfile.mkstemp(suffix='.json')
os.close(fd)
with open(temp_path, 'w', encoding='utf-8') as fh:
    fh.write('{}')

store = app.StateStore(app.Path(temp_path))
try:
    store.state = deepcopy(app.DEFAULT_STATE)
    store.state['mt5']['handshake_verified'] = False
    store.state['runtime_daemon']['tick_count'] = 0
    before = store.get()['runtime_daemon']
    store.runtime_tick()
    after = store.get()['runtime_daemon']
    report = {
        'before_status': before.get('status'),
        'after_status': after.get('status'),
        'tick_count_incremented': (after.get('tick_count') or 0) == (before.get('tick_count') or 0) + 1,
        'started_at_present': bool(after.get('started_at')),
        'last_tick_at_present': bool(after.get('last_tick_at')),
        'next_tick_due_present': bool(after.get('next_tick_due')),
        'thread_name_snapshot_type': type(after.get('thread_name')).__name__,
    }
    assert report['tick_count_incremented']
    assert report['last_tick_at_present']
    print(json.dumps(report, indent=2))
finally:
    os.remove(temp_path)
