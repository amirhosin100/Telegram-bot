# Project conventions

- Use type hints sparingly. Add them only when the type is not clear from the
  name, value, or surrounding code. Keep annotations required by frameworks,
  such as SQLAlchemy mappings and aiogram callback schemas.
- Limit lines to 90 characters. Wrap lines that exceed this limit.
- Do not create a separate function for every small operation. Extract a function
  when it removes meaningful duplication or makes substantial logic easier to read.
- Avoid leading underscores on function names unless marking a private boundary
  is particularly important. Do not add them to every helper by default.
- Avoid unnecessary comments and docstrings. Explain non-obvious intent or
  constraints rather than restating the code.
- Separate logical steps with a single blank line, without excessive spacing.
- Put reusable functions and classes in an appropriate module under `src/utils`.
  Reuse or extend related modules before creating new files; keep the file count low.
- Put highly complex shared logic in `src/core`. Use a module or package according
  to its size and complexity, without splitting small pieces unnecessarily.
- Keep task enums in `src/apps/task/enums.py` and conversation states in
  `src/apps/task/states.py`.

# Project structure

```text
amir-bot/
├── AGENTS.md
├── README.md
├── Makefile
├── pyproject.toml
├── uv.lock
├── docker/
│   ├── Dockerfile
│   └── compose.yaml
├── src/
│   ├── main.py
│   ├── apps/
│   │   ├── account/
│   │   │   ├── handler.py
│   │   │   ├── middlewares.py
│   │   │   ├── models.py
│   │   │   └── services.py
│   │   └── task/
│   │       ├── enums.py
│   │       ├── handler.py
│   │       ├── keyboards.py
│   │       ├── models.py
│   │       ├── services.py
│   │       ├── states.py
│   │       └── views.py
│   ├── config/
│   │   ├── logging.py
│   │   └── settings.py
│   ├── core/
│   │   ├── crud/
│   │   │   ├── README.md
│   │   │   ├── base.py
│   │   │   ├── fields.py
│   │   │   └── repository.py
│   │   ├── formatting.py
│   │   └── pagination.py
│   ├── database/
│   │   ├── alembic.ini
│   │   ├── base.py
│   │   ├── migrations/
│   │   │   ├── env.py
│   │   │   ├── script.py.mako
│   │   │   └── versions/
│   │   ├── mixins.py
│   │   ├── models/
│   │   └── session.py
│   └── utils/
│       ├── admin.py
│       ├── database.py
│       ├── dates.py
│       ├── env.py
│       ├── telegram.py
│       └── text.py
└── tests/
    ├── test_account.py
    └── test_task_refactor.py
```

Package `__init__.py` files and local environment files are omitted for clarity.
Task callback schemas live with their keyboards. Handlers coordinate conversations,
services access task data, and views build task screens.

# Validation

- Run regression tests with:
  `PYTHONPATH=src .venv/bin/python -m unittest discover -s tests`.
- Use the Ruff configuration in `pyproject.toml` when formatting or linting changed files.
- Preserve existing behavior during structural cleanup.
