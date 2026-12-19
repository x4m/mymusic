# Product proposal

The README describes the currently implemented features. This document outlines the roadmap.

## Core model

- Git is the durable source of truth for the personal collection and authored feedback.
- Yandex Music is a player and a recommendation algorithm, with several source accounts.
- Spotify is another player/catalog/recommendation system, initially used for exploration.
- VK is another collection to import after its access method is established.
- Local and original recordings are first-class entries, even without catalog matches.

Two distinct activities should remain visible: exploring what exists in music and listening to already-loved music. A track can be useful for one without being useful for the other.

## First milestone: unite two Yandex accounts and VK

Start with read-only metadata imports into the Git dataset. Preserve one observation per source/account and retain unmatched or unavailable items. The first deliverable is an inventory of counts, intersections, candidate duplicates, and entries needing review. There is no need to change the music services before that inventory exists.

Read the likes list for each account with the Yandex community client. For VK, first inspect the actual music section of the account's data export or an authorized signed-in view; do not promise a full audio API before testing access. Avoid requesting unrelated messages/photos from an account archive.

A conversation with ChatGPT can help interpret eligible musical data and authored comments. The first milestone does not require a separate local model or an LLM API inside the application. Keep provider data eligible for analysis separate from data restricted to transfer/display.

## Next milestone: comments before vectors

Start with 10–15 freely written comments; expand toward roughly 100 if the workflow is useful. Do not require a fixed questionnaire before the vocabulary is understood.

The original comment is the evidence. Structured labels are proposals with quoted evidence and a human-confirmation state. Embeddings, if eventually used with eligible inputs, are replaceable derived artifacts with a model/version reference.

Candidate distinctions include:

- Desire to replay versus desire to explore similar music.
- Suitability for an activity versus general enjoyment.
- What attracts attention: rhythm, voice, texture, progression, atmosphere, lyrics.
- What gets in the way: fatigue, distraction, unwanted associations, excessive predictability.
- Familiar comfort versus novelty; a judgment can change with time and context.

Missing information is unknown. A skip is an observation with context, not an automatic dislike. An imported like is not a fresh human judgment, and an app-generated service like must never become another independent positive label on reimport.

If recommendations are evaluated, collect some new judgments that were not used to invent the labels or tune the ranking. Roughly 100 annotated examples can guide a prototype; they cannot establish broad generalization or justify a custom audio model on their own.

## Integration milestones

1. Establish an actual access/export method for each source and the permitted retention/use of its data.
2. Import complete snapshots from multiple Yandex accounts, preserving account provenance and unavailable entries. Index local-file metadata; do not copy audio into Git.
3. Match a small sample across catalogs; review version differences and ambiguous cases.
4. Produce a per-account plan to add selected matches to Spotify or Yandex. Support full likes migration and narrower playlist experiments as explicit modes.
5. Apply additions idempotently and log write receipts. A second run should add nothing already present.
6. Bring new discoveries into the Git collection using a permitted export path. Revisit YouTube later.

Automatic propagation of removals is a later feature requiring real semantics for account conflicts, incomplete imports, and deliberate unlikes. Absence from a snapshot does not express a global dislike.

## Player and media

A player for local audio is compatible with the project. Original recordings are supported without a service account. Official service clients can provide subscription/offline listening; a subscription does not establish a general right to export unrestricted audio files.

No universal service downloader is promised. Torrent delivery alone says neither who owns the recording nor what permissions came with it. File indexing and personal notes can be developed independently of acquisition.

## Rough engineering effort

These are planning estimates for one developer after access is available, not delivery commitments:

| Scope | Estimate | Main uncertainty |
| --- | --- | --- |
| Free-text annotation prototype with Git export | A few focused days | Whether the labeling workflow is useful |
| Personal Yandex/Spotify transfer MVP | About 1–2 focused weeks | Authentication, matching quality, and current access/terms |
| Reliable recurring multi-account workflow | Several additional weeks | Partial failures, provenance, conflicts, and service changes |
| VK import | Estimate after an access spike | Available authorized export/API path |

The design seed in this repository is not any of these completed milestones.

## Decisions to make with real examples

Which comments actually improve selection? Which data may be public? Should a Spotify experiment be a playlist, saved tracks, or both? How much manual work is acceptable for unmatched recordings? Which permitted metadata sources can support long-term storage and future experiments?
