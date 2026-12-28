#!/usr/bin/env python3
"""Exercise the Air build controller offline. No real GitHub dispatches."""
from pathlib import Path
import runpy
from unittest.mock import Mock, patch

api = runpy.run_path(str(Path(__file__).resolve().parents[1]/'pipa-build'))
build = api['build']
ctx = build.__globals__
sha = 'a'*40
run = dict(headSha=sha, headBranch=api['BRANCH'], workflowName='xnu', status='completed',
           databaseId=43, attempt=1, conclusion='success')
waiting = dict(run, status='queued', conclusion='')
fail = dict(run, conclusion='failure', jobs=[dict(name='build', databaseId=4, steps=[], conclusion='cancelled')])
shortage = [{'message': 'The job was not acquired by Runner of type hosted even after multiple attempts'}]


def test(responses, previous=(), error=None, tries=3):
    dispatch = Mock(return_value=43)
    with patch.dict(ctx, read_gh=Mock(side_effect=responses), log=Mock(),
                    recent=Mock(return_value=previous), dispatch=dispatch), patch('time.sleep'):
        try:
            assert build('xnu', sha, tries) == 43
        except RuntimeError as exc:
            assert error and error in str(exc), str(exc)
        else:
            assert not error
    return [c.args[-1] for c in dispatch.call_args_list]


assert test([fail, shortage, waiting, run]) == ['macos-15-intel', 'macos-15']
assert test([run], [waiting]) == []
assert test([run], [run]) == []
assert test([dict(run, headSha='b'*40)], error='identity mismatch') == ['macos-15-intel']
assert test([], [dict(waiting, headSha='b'*40)], error='busy') == []
assert test([fail, shortage]*2, error='No macOS runner', tries=2) == ['macos-15-intel','macos-15']
assert test([dict(fail, conclusion='cancelled')], error='cancelled') == ['macos-15-intel']
assert test([fail, []], error='failure') == ['macos-15-intel']
assert test([dict(fail, jobs=[dict(name='build', steps=[1], conclusion='failure')])],
            error='failure') == ['macos-15-intel']
print('Controller passed host rotation, bounded retries, deduplication, pinning, cancellation and compile failure tests')
