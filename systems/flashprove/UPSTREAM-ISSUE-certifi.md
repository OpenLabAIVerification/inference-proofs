# requirements.txt: certifi 2026.10.19.post1 is not on PyPI, so the hash-locked install fails

At c0b901329435f3060a9b98720529ef1d5575ae69 (0.20.0), `requirements.txt` line 18 pins:

```
certifi==2026.10.19.post1 --hash=sha256:1324c476b4811eff41a8bc2122cd0bbd4d9c7234c725446d99ab1612b3a7fdd2
```

PyPI has no `certifi` 2026.10.19.post1. Its release list goes 2026.10.18, 2026.10.19, 2026.10.23, 2026.11.20, and no file in PyPI's simple index for `certifi` has the sha256 above (both checked on 2026-12-18). Every line of the file carries a hash, so pip runs in hash-checking mode and the whole install stops at this line:

```
python3 -m venv ~/venv && . ~/venv/bin/activate && pip install -r requirements.txt
```

(README.md, "Hardware and software"). The other 49 pins resolve to PyPI files with the listed hashes, and the set is closed: resolving the file again for Python 3.12 on x86_64 Linux gives the same 50 packages.

The line came in with cb71ef06 ("FlashProve 2 (0.20.0)"). At 0.16.0 the file pinned `certifi==2026.10.18` with the hashes of its two PyPI files.

A line that installs:

```
certifi==2026.10.19 --hash=sha256:42d35340cc5b9ba78e818ddbff0c5b1c2b779de448a340fd1b989f5fa8670e1b --hash=sha256:035c1e85572b141bf1c3a3eff0e33a8eb74917522f2559075ff8d2fea780a1ae
```

These are PyPI's sha256 of `certifi-2026.10.19-py3-none-any.whl` and `certifi-2026.10.19.tar.gz`. If the `.post1` build comes from another index, naming that index in the README would let others install the file as it is.

Until then we install the file with that one line changed (the wheel's hash only), and say so beside our results.
