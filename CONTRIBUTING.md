# Working together

1. Pull before you start: `git checkout main && git pull`
2. Work on your own branch: `git checkout -b <area>/<short-name>` (for example `graph/citation-queries`, `app/trends-page`)
3. Commit small, clear changes: `git commit -m "Add explore_citations traversal"`
4. Push and open a pull request: `git push -u origin <branch>`, then "Compare & pull request" on GitHub
5. Ask one teammate to review. Merge when the tests pass.

Rules:
- Never commit `.env`, API keys, or the `data/` folder.
- Changing a field name, ID format, or tool input/output? Update `docs/DATA_CONTRACT.md` in the
  same pull request and tell the team.
- Keep `main` working: run `python -m unittest discover -s tests -t . -v` before pushing.
