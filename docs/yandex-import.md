# Import Yandex Music likes

The CLI reads likes and metadata through the unofficial
[yandex-music SDK](https://github.com/MarshalX/yandex-music-api).
It does not modify the remote library. Use a separate private Git repository
for the snapshots and ignore its `.staging/` directory.

## Import as the owner

From the software repository, install the pinned SDK and import each account
under a distinct alias. Python 3.10 or later is required.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-yandex.txt
.venv/bin/python tools/export_yandex.py --account ym-1
.venv/bin/python tools/export_yandex.py --account ym-2
```

For each run, visit the verification URL printed by the CLI and select the
intended account. The SDK's [device flow](https://ym.marshal.dev/examples.device_auth/)
uses its built-in application identity. The grant may include broader permissions
than the reads performed here. The CLI keeps tokens in process memory.
An existing authorized token can also be supplied by naming its environment
variable with `--token-env`. Never pass the token value as an argument.

Use `--expected-count N` to check against an independently known total. A
mismatch stops the import before writing a new snapshot. The count shown on
a playlist page can differ from the collection counter.

## Preview an accessible Favorites playlist

Pass `--playlist` followed by your Favorites URL or its `lk.` identifier.
The CLI checks the owner and playlist identity, reads the public likes list
and fetches any missing metadata in batches. The playlist can omit liked
tracks. The public likes API can itself omit entries even at the same
revision as the signed-in response. This mode marks the snapshot with
`access=public` and `list_complete=false`. It cannot overwrite an owner
snapshot. Use the signed-in flow for the collection.

## Output and recovery

The default destination is `../mymusic-data/sources/yandex/<alias>.json`.
An account fingerprint guards against alias mixups. It is not anonymous.
The export preserves the API order, IDs, timestamps, descriptive metadata
and availability. Missing metadata stays visible. A snapshot with
`list_complete=true` records a stable owner likes list and can still
have missing metadata.

The exporter requests up to 50 tracks at a time and checkpoints each batch.
On failure rerun the same command. Checkpoints are scoped to the account,
access mode, revision and ordered references. The likes list is checked
again before atomic replacement. An unchanged snapshot retains its capture
time. Git commits and pushes are separate operations.

## Tests

```sh
.venv/bin/python -m unittest discover -s tests -v
```
