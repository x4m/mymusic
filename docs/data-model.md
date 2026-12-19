# Git dataset model (draft)

## Recording identity

Allocate a stable local `recording_id`. Keep the concept of a musical work distinct from a particular performance or recording. Studio/live performances, covers, edits, remixes, and remasters need version evidence; a similar title is not enough to merge them.

Multiple service listings or local files can refer to the same recording. Store the evidence for each match and make corrections reversible. ISRC, when available, is useful evidence rather than an infallible primary key. Compare artist/title, duration, album/version metadata, and human decisions. Leave ambiguous and unavailable entries unresolved rather than silently dropping them.

For files, distinguish byte identity (a content hash) from recording identity. Two encodings need not have the same hash. A self-recorded track starts with a local ID and may never have a provider ID.

## Proposed dataset entities

| Entity | Purpose |
| --- | --- |
| Recording | Stable local identity and permitted descriptive metadata |
| Listing | Provider identity plus match evidence; provider fields retain provenance |
| Account alias | A distinct service account, using an alias instead of a login/email |
| Source observation | A like, collection entry, or discovery, with account and import provenance |
| Original annotation | Human-authored free text and optional explicit context, preserved verbatim |
| Annotation revision | A new human revision linked through `supersedes`, retaining earlier text |
| Derived claim | Proposed label/vector with input references, evidence, method/version, and confirmation state |
| Media reference | Relative file/object reference, hash, and known provenance; no binary audio in normal Git |
| Match decision | Accepted/rejected correspondence between listings and recordings |
| Sync receipt | Applied operation, target account, status, and plan ID |

## Git representation

Use UTF-8 JSON/JSONL with a versioned schema. Prefer one small file per recording/annotation when edits are independent. Treat original annotations and explicit preference changes as durable records; keep derived indexes reproducible. Sort exports deterministically and do not rewrite unchanged records on every import.

Do not treat Git as an unrestricted dump of API responses. The canonical store contains data eligible for retention. Credentials belong in an OS credential store or ignored configuration, not commits. Ephemeral service caches remain outside the dataset history.

If data must expire or be deleted, never put it in immutable history in the first place. A later Git deletion does not remove historical copies. A private repository does not waive source restrictions.

## Annotations

`schemas/annotation.schema.json` describes only an original comment or a new human revision. It does not impose a universal taste vector.

Keep inferred labels separately. Each proposed label needs an evidence span or statement, extraction version, and status such as `proposed`, `confirmed`, or `rejected`. An extraction confidence is not an empirically measured probability. No label means unknown, not zero suitability.

The same recording can receive different comments on different occasions. Context includes the activity and, optionally, the observed effect. Do not infer the effect from an activity label alone.

## Service synchronization

Each operation is scoped to a provider, account alias, recording/listing, and intended action. Never collapse all accounts into one unqualified set.

- Import before planning writes; record whether pagination/import completed.
- Generate additions against the target's current state and preserve matching evidence.
- Distinguish copying a saved track, adding to a playlist, and recording a new human preference.
- Use idempotent operations, retries with rate-limit backoff, and write receipts.
- Prevent feedback loops: a propagated like is not new independent training evidence.
- A missing item can mean an incomplete import, regional unavailability, catalog removal, or an unlike. It cannot alone justify deleting from every account.
- Keep explicit negative feedback. Yandex's documented community `users_likes_tracks_add` also removes a "do not recommend" mark, so detect and report this side effect in a write plan.

Permanent storage, cross-service transfer, public publication, and model input are separate permissions. Provenance is necessary to enforce those distinctions, but does not itself grant permission. A Spotify adapter must not silently feed Spotify-derived fields into the research pipeline.
