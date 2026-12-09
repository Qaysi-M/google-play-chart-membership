"""Build the same text-only classifier invocation for pilot and production batches."""
from pathlib import Path
import shutil


def classifier_command(model, effort, schema_path, response_path):
    executable = shutil.which('codex')
    if executable is None:
        raise FileNotFoundError('Could not find the Codex CLI on PATH')
    # Run npm's Windows launcher through Node directly, without a command shell.
    if Path(executable).suffix.lower() == '.cmd':
        entry = Path(executable).parent / 'node_modules/@openai/codex/bin/codex.js'
        launcher = ['node', str(entry)]
    else:
        launcher = [executable]
    return launcher + [
        'exec', '--json', '--ephemeral', '--skip-git-repo-check', '--sandbox', 'read-only',
        '-m', model, '-c', f'model_reasoning_effort="{effort}"',
        '-c', 'features.shell_tool=false', '-c', 'features.apps=false',
        '-c', 'features.plugins=false', '-c', 'agents.enabled=false',
        '--output-schema', str(schema_path), '-o', str(response_path), '-',
    ]
