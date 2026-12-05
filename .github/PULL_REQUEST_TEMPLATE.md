## Summary

<!-- What changed and why? -->

## Checklist

- [ ] `ruff check .` passes
- [ ] `mypy src` passes
- [ ] `pytest -q` passes
- [ ] No secrets, device tokens, rclone credentials, or personal paths in code/logs/tests
- [ ] Security boundary preserved: gateway cannot supply executables, argv, or arbitrary local paths
- [ ] Installer/update changes were tested on Windows (if applicable)
- [ ] Docs updated (if behavior or protocol changed)

## Test evidence

<!-- Commands run and results. Use NOT_RUN if a platform could not be tested. -->
