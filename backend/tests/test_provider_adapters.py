import json
import subprocess
from dataclasses import replace
from pathlib import Path
from threading import Event

import pytest

import app.modules.agent_runner.provider_execution as execution
from app.modules.agent_runner.provider_execution import (
    CodexAdapter,
    ProviderExecutionError,
    ProviderRequest,
    QoderAdapter,
    subprocess_runner,
)
from app.modules.agent_runner.reviews import FindingInput


def _request(home: Path, repository: Path) -> ProviderRequest:
    schema = home.parent / 'source-schema.json'
    schema.write_text('{"type":"object"}')
    return ProviderRequest(
        provider_code='qoder',
        prompt='Review the diff.',
        repository_path=repository,
        provider_home=home,
        env={'QODER_PERSONAL_ACCESS_TOKEN': 'secret', 'PATH': '/usr/bin'},
        model_id='qoder-model',
        parameters={'max_turns': 12},
        output_schema_path=schema,
    )


def test_finding_input_defaults_issue_type() -> None:
    finding = FindingInput(severity='P1', title='Title', path='a.py', line=1, body='Body', suggestion='Fix')
    assert finding.issue_type == 'other'


def test_qoder_adapter_uses_fixed_safe_arguments(tmp_path: Path) -> None:
    repository = tmp_path / 'repo'
    repository.mkdir()
    home = tmp_path / 'home'
    home.mkdir()
    captured = {}

    def runner(args, *, cwd, input_text, env, timeout):
        captured.update(args=args, cwd=cwd, input_text=input_text, env=env, timeout=timeout)
        return json.dumps({'is_error': False, 'result': '{"summary":"ok","findings":[]}'}), ''

    request = replace(_request(home, repository), provider_code='qoder')
    result = QoderAdapter(runner, command='qoder-test', max_turns=12, hook_settings='{"hooks":{}}').run(request)
    assert result == '{"summary":"ok","findings":[]}'
    assert captured['args'][:2] == ['qoder-test', '--print']
    assert 'Read,Grep,Glob' in captured['args']
    assert '--no-session-persistence' in captured['args']
    assert '--model' in captured['args']
    assert captured['env']['QODER_PERSONAL_ACCESS_TOKEN'] == 'secret'
    assert 'GITHUB_TOKEN' not in captured['env']


def test_subprocess_runner_kills_process_group_on_timeout(tmp_path: Path, monkeypatch) -> None:
    calls = []

    class Process:
        pid = 4321
        returncode = 0

        def communicate(self, input=None, timeout=None):
            calls.append('communicate')
            if len(calls) == 1:
                raise subprocess.TimeoutExpired('provider', timeout)
            return '', ''

    monkeypatch.setattr(execution.subprocess, 'Popen', lambda *args, **kwargs: Process())
    monkeypatch.setattr(execution.os, 'killpg', lambda pid, signal: calls.append((pid, signal)))
    with pytest.raises(TimeoutError):
        subprocess_runner(
            ['provider'],
            cwd=tmp_path,
            input_text='prompt',
            env={'PATH': '/usr/bin'},
            timeout=1,
        )
    assert calls == ['communicate', (4321, execution.signal.SIGKILL), 'communicate']


def test_subprocess_runner_cancels_process_group_on_stop(tmp_path: Path, monkeypatch) -> None:
    calls = []

    class Process:
        pid = 4322
        returncode = 0

        def communicate(self, input=None, timeout=None):
            calls.append('communicate')
            return '', ''

    monkeypatch.setattr(execution.subprocess, 'Popen', lambda *args, **kwargs: Process())
    monkeypatch.setattr(execution.os, 'killpg', lambda pid, signal: calls.append((pid, signal)))
    stop = Event()
    stop.set()
    with pytest.raises(TimeoutError):
        subprocess_runner(
            ['provider'], cwd=tmp_path, input_text='prompt', env={'PATH': '/usr/bin'},
            timeout=10, stop_event=stop,
        )
    assert calls == [(4322, execution.signal.SIGTERM), 'communicate']


def test_codex_adapter_requires_trusted_profile(tmp_path: Path) -> None:
    called = False

    def runner(*args, **kwargs):
        nonlocal called
        called = True
        return '', ''

    request = _request(tmp_path / 'home', tmp_path / 'repo')
    with pytest.raises(ProviderExecutionError) as caught:
        CodexAdapter(runner, command='codex-test').run(request)
    assert caught.value.code == 'provider.codex_profile_unavailable'
    assert called is False


def test_codex_adapter_writes_schema_and_reads_last_message(tmp_path: Path) -> None:
    repository = tmp_path / 'repo'
    repository.mkdir()
    home = tmp_path / 'home'
    home.mkdir()
    profile = tmp_path / 'nexa-review.config.toml'
    profile.write_text('default_permissions = "nexa-review"\n')
    captured = {}

    def runner(args, *, cwd, input_text, env, timeout):
        captured.update(args=args, cwd=cwd, input_text=input_text, env=env, timeout=timeout)
        schema_path = Path(args[args.index('--output-schema') + 1])
        last_message = Path(args[args.index('--output-last-message') + 1])
        assert schema_path.exists()
        last_message.write_text('{"summary":"ok","findings":[]}')
        return '{}', ''

    request = replace(_request(home, repository), provider_code='codex', env={'CODEX_API_KEY': 'secret', 'PATH': '/usr/bin'})
    result = CodexAdapter(runner, command='codex-test', permission_profile_path=profile).run(request)
    assert result == '{"summary":"ok","findings":[]}'
    assert '--ephemeral' in captured['args']
    assert '--output-schema' in captured['args']
    assert '--profile' in captured['args']
    assert (home / 'nexa-review.config.toml').exists()
