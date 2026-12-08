# Logging Documentation

> 📚 [Docs Index](../DOCS_INDEX.md) › Guides › Logging Documentation
## Overview

The AI Video Factory now includes comprehensive logging infrastructure using Python's built-in `logging` module. This provides persistent error tracking, API call auditing, and director operation monitoring.

## Log Files

All log files are stored in the `output/logs/` directory:

- **app.log** - General application logs (INFO level and above)
- **errors.log** - Error-only logs (ERROR level and above)
- **api_calls.log** - LLM API calls (DEBUG level)
- **directors.log** - Director operations (DEBUG level)
- **llm_io.log** - Full raw wire traffic of every LLM call (final URL, redacted headers, exact JSON body, raw response)
- **llm_calls.jsonl** - Structured per-call records — the source for the [Logs Page](../features/LOGS_PAGE.md)

### Log Format

```
YYYY-MM-DD HH:MM:SS | LEVEL | module:function():line | message
```

Example:
```
2026-02-14 10:30:15 | DEBUG    | gemini_engine:ask():50 | API CALL: ask()
2026-02-14 10:30:15 | DEBUG    | gemini_engine:ask():50 |   Args: prompt="Expand this story...", response_format="application/json"
2026-02-14 10:30:16 | DEBUG    | gemini_engine:ask():50 |   Response: {"title": "Ocean's Wrath"...}
2026-02-14 10:30:16 | DEBUG    | gemini_engine:ask():50 |   Success in 1.23s
```

## Configuration

Logging is configured in `config.py`:

```python
# ==========================================
# LOGGING CONFIGURATION
# ==========================================
LOG_DIR = os.path.join(OUTPUT_DIR, "logs")  # output/logs
CONSOLE_LOG_LEVEL = "INFO"
FILE_LOG_LEVEL = "DEBUG"
LOG_MAX_BYTES = 10 * 1024 * 1024  # 10MB
LOG_BACKUP_COUNT = 5

# Raw LLM wire traffic (llm_io.log / llm_calls.jsonl)
LOG_LLM_RAW_REQUESTS = True
```

- **LOG_DIR**: Directory for log files (default: `output/logs`)
- **CONSOLE_LOG_LEVEL**: Minimum level for console output (DEBUG, INFO, WARNING, ERROR)
- **FILE_LOG_LEVEL**: Minimum level for file output
- **LOG_MAX_BYTES**: Maximum size of each log file before rotation (default: 10MB)
- **LOG_BACKUP_COUNT**: Number of backup files to keep (default: 5)
- **LOG_LLM_RAW_REQUESTS**: Record the full request/response of every LLM call (default on)

## Log Rotation

Log files automatically rotate when they reach `LOG_MAX_BYTES`:

- Current log: `app.log`
- Backups: `app.log.1`, `app.log.2`, ..., `app.log.5`

When `app.log` reaches 10MB:
- `app.log` → `app.log.1`
- `app.log.1` → `app.log.2`
- ...
- `app.log.5` is deleted
- New `app.log` is created

## Usage

### In Your Code

```python
from core.logger_config import get_logger

# Get a logger for your module
logger = get_logger(__name__)

# Use standard logging methods
logger.debug("Detailed diagnostic info")
logger.info("General information")
logger.warning("Warning message")
logger.error("Error occurred")
```

### Decorators

Three decorators are available for automatic logging:

#### @log_api_call

Logs API calls with timing, request/response preview, and errors:

```python
from core.log_decorators import log_api_call

@log_api_call
def api_function(param1, param2):
    # Automatically logs:
    # - Function call with parameters
    # - Execution time
    # - Response preview
    # - Any errors with traceback
    return result
```

#### @log_director_call

Logs director operations with parameters and results:

```python
from core.log_decorators import log_director_call

@log_director_call
def load_director_prompt(director_type, director_name):
    # Automatically logs:
    # - Director type and name
    # - Prompt length
    # - File path
    # - Execution status
    return prompt
```

#### @log_errors

Catches and logs exceptions with full traceback:

```python
from core.log_decorators import log_errors

@log_errors
def risky_operation(value):
    # Automatically logs:
    # - Function name and location
    # - Full exception traceback
    # - Parameters that caused error
    if value < 0:
        raise ValueError("Invalid value")
    return result
```

## Implementation Status

### Completed Modules

✅ **core/logger_config.py** - Logging infrastructure setup
✅ **core/log_decorators.py** - Decorators for automatic logging
✅ **config.py** - Logging configuration section
✅ **core/gemini_engine.py** - API calls with @log_api_call
✅ **core/director_loader.py** - Director operations with @log_director_call
✅ **core/shot_planner.py** - Shot planning with @log_director_call
✅ **core/image_generator.py** - Image generation logging
✅ **core/narration_generator.py** - TTS operations logging
✅ **core/comfy_client.py** - ComfyUI API interactions logging
✅ **core/project_manager.py** - Project state and file operations logging
✅ **web_ui/backend generation service** - Pipeline orchestration logging

### What Gets Logged

#### API Calls (api_calls.log)
- LLM API requests/responses
- Execution time for each call
- Request parameters (truncated to 200 chars)
- Response preview (truncated to 200 chars)
- All errors with full traceback

#### Director Operations (directors.log)
- Director type (story, narration, image, video)
- Director name (default, dramatic, documentary, etc.)
- File paths for director prompts
- Prompt/response lengths
- Loading status

#### Application Logs (app.log)
- Project lifecycle (creation, updates, completion)
- Workflow step progression
- Image/video generation parameters
- TTS operations
- General INFO and WARNING messages

#### Errors (errors.log)
- All ERROR level messages
- Complete exception tracebacks
- API failures
- File operation errors
- All critical issues

## Testing

### Check Logging Works

1. Start the backend (`python web_ui/start.py --backend-only`)
2. Check logs were created in `output/logs/`
3. View the log files — or browse LLM calls on the [Logs Page](../features/LOGS_PAGE.md) at `/log`

```bash
ls output/logs/
cat output/logs/app.log
cat output/logs/llm_calls.jsonl
```

### Test with Actual Operations (live LLM required)

```bash
# Test story generation (logs to api_calls.log, directors.log and llm_io.log)
python -c "from core.story_engine import build_story; print(build_story('A cat dancing'))"

# Test director loading (logs to directors.log)
python -c "from core.director_loader import DirectorLoader; DirectorLoader().list_directors('story')"
```

## Troubleshooting

### Logs Not Created

1. Check `LOG_DIR` in config.py (default `output/logs`) is writable
2. Start the backend — log files are created on first use

### Too Much Log Output

1. Increase `CONSOLE_LOG_LEVEL` to "WARNING" or "ERROR"
2. Keep `FILE_LOG_LEVEL` at "DEBUG" for troubleshooting

### Log Files Too Large

1. Check `LOG_MAX_BYTES` setting (default: 10MB)
2. Increase if needed: `LOG_MAX_BYTES = 50 * 1024 * 1024` (50MB)
3. Old logs automatically rotate based on `LOG_BACKUP_COUNT`

## Best Practices

1. **Always use get_logger()** - Don't create loggers directly
2. **Use appropriate log levels**:
   - DEBUG: Detailed diagnostic info (parameters, data structures)
   - INFO: General information (step completion, status updates)
   - WARNING: Warnings that don't stop execution (fallbacks, missing files)
   - ERROR: Errors that affect functionality (exceptions, failures)
3. **Use decorators for consistency** - @log_api_call, @log_director_call, @log_errors
4. **Keep user-facing print()** - Console output for user interaction remains as print()
5. **Don't log sensitive data** - API keys, passwords, personal information

---
**Related docs:** [Workflow Guide](WORKFLOW_GUIDE.md) · [Configuration Guide](../getting-started/CONFIGURATION.md) · [Camera LoRA Guide](CAMERA_LORA_GUIDE.md) · [API Reference](../reference/API_REFERENCE.md) · [📚 Index](../DOCS_INDEX.md)
