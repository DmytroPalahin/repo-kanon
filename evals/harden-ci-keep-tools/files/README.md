# weatherlog

Log the readings of home weather stations to SQLite.

```sh
pip install weatherlog
weatherlog log garden 3.5
weatherlog show garden
```

## Development

```sh
pip install -r requirements-dev.txt
black . && flake8 && mypy && pytest
```
