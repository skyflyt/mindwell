"""Exercise an installed package against fictional, disposable vaults.

Run with the Python interpreter from a fresh environment containing the built wheel.
This script never registers schedules, contacts a model, or accesses a real vault.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--upgrade-from-python', type=Path,
                        help='initialize a second vault with a previous installed release')
    args = parser.parse_args()
    checks = []
    with tempfile.TemporaryDirectory(prefix='mindwell-release-smoke-') as tmp:
        root = Path(tmp)
        vault = root / 'vault'
        env = dict(os.environ, MINDWELL_CACHE=str(root / 'cache'))
        # An ambient user's index/backup override must never escape this fixture.
        for key in ('MINDWELL_INDEX', 'LOBY_INDEX', 'MINDWELL_BACKUPS', 'PYTHONPATH'):
            env.pop(key, None)
        def cli(*args, python=sys.executable):
            result = subprocess.run([python, '-m', 'mindwell', *map(str, args)],
                                    cwd=root, env=env, capture_output=True, text=True, timeout=60)
            if result.returncode:
                raise RuntimeError(result.stdout + result.stderr)
            return json.loads(result.stdout)
        cli('init', vault, '--agent-name', 'Nova', '--profile', 'personal-ops',
            '--automations', 'core', '--timezone', 'UTC')
        assert (vault / 'START-HERE.md').is_file()
        assert (vault / 'automations' / 'plan.json').is_file()
        checks.append('installed personal-ops scaffold and automation plan')
        note = vault / 'wiki' / 'observatory.md'
        note.write_text('# Observatory\n\nThe observatory bulletin recipient is Morgan Example.\n', encoding='utf-8')
        cli('index', vault)
        assert cli('doctor', vault)['ready']
        result = cli('retrieve', vault, 'Who receives the observatory bulletin?', '--explain')
        assert 'Morgan Example' in result['context']
        checks.append('index, doctor, and grounded lexical retrieval')
        note.write_text('# Observatory\n\nThe observatory bulletin recipient is Casey Example.\n', encoding='utf-8')
        result = cli('retrieve', vault, 'Who receives the observatory bulletin?', '--explain')
        assert 'Casey Example' in result['context'] and 'Morgan Example' not in result['context']
        note.unlink()
        result = cli('retrieve', vault, 'Who receives the observatory bulletin?', '--explain')
        assert all(row['path'] != 'wiki/observatory.md' for row in result['results'])
        checks.append('edited and removed source refresh')
        custom = '# My own contract\nKeep this exact user wording.\n'
        (vault / 'AGENTS.md').write_text(custom, encoding='utf-8')
        install = vault / 'config' / 'installation.json'
        data = json.loads(install.read_text(encoding='utf-8'))
        old = '# Old fictional memory template\n'
        (vault / 'MEMORY.md').write_text(old, encoding='utf-8')
        data.setdefault('scaffold_hashes', {})['MEMORY.md'] = hashlib.sha256(old.encode()).hexdigest()
        install.write_text(json.dumps(data), encoding='utf-8')
        cli('upgrade', vault)
        assert (vault / 'AGENTS.md').read_text(encoding='utf-8') == custom
        assert (vault / 'MEMORY.md').read_text(encoding='utf-8') != old
        preview = cli('restore', vault)
        assert preview['ok'] and not preview['applied']
        restored = cli('restore', vault, '--yes')
        assert restored['applied']
        assert (vault / 'MEMORY.md').read_text(encoding='utf-8') == old
        assert (vault / 'AGENTS.md').read_text(encoding='utf-8') == custom
        checks.append('upgrade preserves customization; backup preview and restore work')
        if args.upgrade_from_python:
            previous = root / 'previous'
            cli('init', previous, python=args.upgrade_from_python)
            contract = previous / 'AGENTS.md'
            contract.write_bytes(custom.encode())
            for folder in ('a_b', 'axb'):
                group = previous / folder
                group.mkdir()
                (group / 'record.md').write_text('The observatory catalog entry is QX-847.', encoding='utf-8')
            cli('index', previous, python=args.upgrade_from_python)
            cli('upgrade', previous)
            scoped = cli('retrieve', previous, 'QX-847', '--folder', 'a_b', '--explain')
            assert [r['path'] for r in scoped['results']] == ['a_b/record.md']
            assert contract.read_bytes() == custom.encode()
            checks.append('previous release vault and index upgraded with customization and folder scope intact')
    print(json.dumps({'ok': True, 'checks': checks}, indent=2))


if __name__ == '__main__':
    main()
