# The organization page

`profile/README.md` and `profile/img` are generated. Don't edit them by hand; the
next run overwrites them.

| File | What it holds |
|---|---|
| `config.toml` | The quote, the chat invite, and each project's order, name and sentence |
| `generate.py` | Lists the repositories from GitHub and draws the page (standard library only) |
| `test_generate.py` | Its tests |
| `mark-black.svg`, `mark-white.svg`, `app-icon.svg` | The brand's own files, used unaltered |
| `geist.json` | Letter outlines and kerning from Geist 1.10.0, Medium and Regular |
| `geist-LICENSE.txt` | Geist's license, the SIL Open Font License |

The `Update profile README` workflow runs every 6 hours, on demand, and on every
push that touches this folder. It commits only when the page changes.

**Picked up on their own:** renamed repositories, when `config.toml` has their
`id`, and new public ones, which go at the end with their GitHub description.
Forks and archived repositories appear only when `config.toml` lists them.
Private ones never do.

```sh
python3 readme/generate.py             # write the page, using your `gh` login
python3 readme/generate.py --check     # exit 1 if it is out of date
python3 -m unittest discover -s readme # run the tests
```

Find a repository's ID with `gh api repos/apexsur/<repo> --jq .id`.

The images are loaded from the `main` branch, so a new one shows as broken in a
pull request's preview until the pull request is merged.
