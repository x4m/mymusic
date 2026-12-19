# Privacy design proposal

Music preferences and free-text comments can reveal personal associations. Do not equate an artist, song title, lyrical narrator, or listening context with the listener's beliefs, health, intentions, or activities.

The product should extract musical and situational preferences supported by the author's words. It should not generate mental-health diagnoses, criminality labels, or inferred political/religious identities as taste features. Evidence, uncertainty, revisions, and user corrections remain visible.

This is a product boundary, not a way to disable an external provider's moderation systems or a guarantee about its internal classifications.

## Proposed data boundary

- Public software repository: code, schemas, generic documentation, synthetic fixtures.
- Personal dataset: separate Git repository, with visibility chosen independently from the code. Private is the proposed starting point while the content and publication scope are undecided.
- Import tools: run locally with credentials kept outside Git. Importing metadata does not require sending a collection to an LLM.
- Cloud analysis: Share only eligible metadata and comments chosen for analysis. Use account aliases and omit credentials and unrelated account data. Pseudonyms do not make a distinctive collection anonymous.
- Local analysis: a possible future alternative, not a prerequisite for the first milestone.
- Development: ChatGPT can work with the authorized musical dataset. Use synthetic fixtures for reproducible checks and keep service credentials outside model inputs.

Limit analysis to authorized music metadata and listening notes. It does not include unrelated messages, photos, or other contents of account archives. Keep outbound data visible and preserve source-specific restrictions. Cloud analysis and public dataset publication remain separate choices.
