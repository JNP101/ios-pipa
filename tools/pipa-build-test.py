#!/usr/bin/env python3
"""Exercise the Air build controller offline. No real GitHub dispatches."""
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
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
assert test([fail, shortage]*30+[run], tries=0) == ['macos-15-intel','macos-15','macos-26']*10+['macos-15-intel']
assert test([dict(fail, conclusion='cancelled')], error='cancelled', tries=0) == ['macos-15-intel']
assert test([fail, shortage]*2, error='No macOS runner', tries=2) == ['macos-15-intel','macos-15']
assert test([dict(fail, conclusion='cancelled')], error='cancelled') == ['macos-15-intel']
assert test([fail, []], error='failure') == ['macos-15-intel']
assert test([dict(fail, jobs=[dict(name='build', steps=[1], conclusion='failure')])],
            error='failure') == ['macos-15-intel']
print('Controller passed host rotation, bounded and unlimited retries, deduplication, pinning, cancellation and compile failure tests')

# Use the real Linux cross-build and keep the current shim/out untouched.
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    probe = Path('userland/metal2/probe')
    shutil.copytree(api['ROOT']/probe, root/probe)
    with patch.dict(ctx, STATE=root):
        (root/'43.sha256').touch()
        assert not api['timing_record'](43).exists()
    for mode in ('0', '1'):
        subprocess.run(['bash', probe/'build.sh', 'ca'], cwd=root, check=True,
                       env=dict(os.environ, PIPA_CA_TIMING=mode))
        lib = (root/'shim/out/pca.dylib').read_bytes()
        try:
            api['verify_timing_probe'](lib)
        except RuntimeError as exc:
            assert mode == '0' and 'without Metal timing' in str(exc), str(exc)
        else:
            assert mode == '1'
print('CA probe passed legacy cache isolation and timed/untimed arm64 build checks')

# Exercise the real Git path filters on trees in a scratch repo.
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=root, text=True).strip()

    def tree(name, body):
        path = root/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
        git('add', name)
        return git('write-tree')

    git('init', '-q')
    base = tree('xnu/patches/kernel.patch', 'a')
    metal = tree('userland/metal2/metal2/NativeBridgeMetalFrontend.mm', 'b')
    controller = tree('pipa-build', 'c')
    new_kernel = tree('xnu/patches/kernel.patch', 'd')
    tree('xnu/patches/kernel.patch', 'a')
    new_workflow = tree('.github/workflows/xnu.yml', 'updated')
    recent = Mock(return_value=[dict(run, headSha=base)])
    request = Mock(return_value=44)
    select = api['kernel_for_package']
    with patch.dict(ctx, ROOT=root, STATE=root, recent=recent, build=request, log=Mock()):
        assert select(metal, 0) == (44, '44')  # local artifact absent
        (root/'xnu-kernel-43').mkdir()
        assert select(metal, 0) == (43, f'43-{metal}')
        assert select(controller, 0) == (43, f'43-{controller}')
        assert select(new_kernel, 0) == (44, '44')
        assert select(new_workflow, 0) == (44, '44')
        recent.return_value.insert(0, waiting)
        assert select(metal, 0) == (44, '44')
        assert request.call_count == 4
print('Verified Metal-only reuse, separate image records, CI changes and active job handling')
