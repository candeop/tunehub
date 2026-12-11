
<div style="text-align: center;">
  <img src="https://www.uvlhub.io/static/img/logos/logo-light.svg" alt="Logo">
</div>

# uvlhub.io

Repository of feature models in UVL format integrated with Zenodo and flamapy following Open Science principles - Developed by DiversoLab

**Aplicación desplegada:** [Abrir TuneHub](https://tunehub-uqgu.onrender.com)

## Official documentation

You can consult the official documentation of the project at [docs.uvlhub.io](https://docs.uvlhub.io/)

## Development

### Git hooks

This project uses Git hooks to automatically validate code quality and commit messages before committing changes.

#### Installation

Install the required tools in your Python environment:

```bash
python -m pip install black==26.3.1 isort==8.0.1 ruff==0.17.6 pre-commit==4.7.0
```

Activate the hooks:

```bash
pre-commit install --hook-type pre-commit --hook-type commit-msg
```

Each developer must install the hooks in their local repository and ensure that the Python environment containing the required tools is active when committing.

#### Automated checks

| Hook | Tool | Purpose |
|---|---|---|
| pre-commit | Ruff | Python code quality |
| pre-commit | Black | Code formatting |
| pre-commit | isort | Import ordering |
| commit-msg | Python validator | Conventional Commits syntax |

Code quality checks are applied to staged Python files within the `app` and `rosemary` directories without automatically modifying them.

If any check fails, the commit is rejected.

#### Manual execution

To run the code quality checks on all tracked files covered by the configuration:

```bash
pre-commit run --all-files
```

If a check fails, fix the reported errors, stage the corrected files and retry the commit.

These local checks complement GitHub Actions by providing early feedback before changes are pushed to the remote repository.
