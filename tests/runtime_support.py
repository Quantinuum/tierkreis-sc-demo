"""Isolated runtime support for graph integration tests."""

import os
from pathlib import Path
from unittest.mock import patch

from tierkreis.runtime import load_runtime_config, new_from_config


async def run_graph(graph, inputs, directory, timeout=120):
    directory = Path(directory)
    config = directory / "runtime.toml"
    config.write_text(
        'default_storage_name = "file"\ndefault_executor_name = "subprocess"\n'
        '[asset_storage.file]\ntype = "File"\n'
        f'asset_dir = "{directory}/assets"\n'
        '[executors.subprocess]\ntype = "Subprocess"\n'
        'subprocess_storage_name = "file"\noutput_storage_name = "file"\n'
        '[executors.memory]\ntype = "Memory"\noutput_storage_name = "file"\n'
        '[runtime_state]\ntype = "Sqlite"\nmemory = true\n'
        f'[logging_config]\nlog_file = "{directory}/runtime.log"\n'
        'log_format = "compact"\nlog_level = "warn"\n'
        'service_name = "fmo-test"\nservice_namespace = "tests"\n'
    )
    root = Path(__file__).resolve().parents[1]
    with patch.dict(os.environ, {"PATH": f"{root / '.venv/bin'}:{os.environ['PATH']}"}):
        runtime = await new_from_config(load_runtime_config(config))
        with runtime:
            workflow = await runtime.save_workflow(None, graph.data)
            run_id = await runtime.start_new_run(workflow, inputs)
            await runtime.wait_for(run_id, timeout=timeout)
            return await runtime.get_raw_outputs(run_id)
